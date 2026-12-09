import csv
import gzip
import json
from math import isfinite
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

from django.contrib.gis.geos import GEOSException, GEOSGeometry, LineString, MultiLineString, Point
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from trails.management.commands.import_fedme import ELEVATION_FIELDS, elevation_summary, point_elevations
from trails.models import Outing, Province, Trail


class Command(BaseCommand):
    help = "Audit a national trail GeoJSON snapshot and import stages approved in a review manifest."

    @staticmethod
    def load_features(path):
        opener = gzip.open if path.suffix == ".gz" else open
        with opener(path, "rt", encoding="utf-8") as file:
            return json.load(file)["features"]

    def add_arguments(self, parser):
        parser.add_argument("network", choices=["CN", "VV", "CS", "CD", "CG", "PN"])
        parser.add_argument("snapshot", type=Path)
        parser.add_argument("--review", type=Path)
        parser.add_argument("--overlaps", type=Path)
        parser.add_argument("--compare-caminos", type=Path, help="Compare Vías Verdes with the full Caminos Naturales snapshot.")
        parser.add_argument("--dry-run", action="store_true")

    @transaction.atomic
    def handle(self, *args, **options):
        network = options["network"]
        path = options["snapshot"]
        try:
            features = self.load_features(path)
            manifest = json.loads(options["review"].read_text()) if options["review"] else {}
            reviews = manifest.get("routes", {})
            rows, counts = self.read_snapshot(network, features, reviews)
            compare = options["compare_caminos"]
            if compare and (network != "VV" or not options["overlaps"]):
                raise ValueError("--compare-caminos requires a Vías Verdes overlap report.")
            if options["overlaps"]:
                candidates = self.read_snapshot("CN", self.load_features(compare), {})[0] if compare else []
                self.write_overlaps(options["overlaps"], rows, reviews, candidates)
            if options["dry_run"]:
                self.stdout.write(str(dict(counts)))
                return
            if not reviews:
                raise ValueError("A route review manifest is required for publication.")
            self.publish(rows, manifest)
        except (GEOSException, KeyError, OSError, TypeError, ValidationError, ValueError) as error:
            raise CommandError(str(error)) from error
        self.stdout.write(str(dict(counts)))

    def read_snapshot(self, network, features, reviews):
        if not features:
            raise ValueError("The snapshot has no features.")
        counts = Counter(features=len(features))
        ids = Counter(str(feature["properties"]["id"] or "").strip() for feature in features)
        rows = []
        seen = set()
        for feature in features:
            props = feature["properties"]
            key = str(props["id"] or "").strip()
            if not key or ids[key] != 1:
                counts["ambiguous_ids"] += 1
                continue
            seen.add(key)
            review = reviews.get(key, {})
            use = review.get("use", "unreviewed")
            if use not in {"walking", "shared", "cycling", "unreviewed"}:
                raise ValueError(f"{key}: unsupported intended use.")
            counts["chiefly_paved_cycleway" if review.get("chiefly_paved_cycleway") else use] += 1
            shape = GEOSGeometry(json.dumps(feature["geometry"]), srid=4326)
            if shape.geom_type not in {"LineString", "MultiLineString"} or shape.empty:
                raise ValueError(f"{key}: expected a non-empty line geometry.")
            lines = [shape] if shape.geom_type == "LineString" else list(shape)
            heights = point_elevations([line.coords for line in lines])
            geometry = MultiLineString(
                *(LineString([point[:2] for point in line.coords]) for line in lines), srid=4326,
            )
            west, south, east, north = geometry.extent
            if not geometry.valid or not (-19 < west <= east < 6 and 27 < south <= north < 45):
                raise ValueError(f"{key}: invalid line geometry or coordinates outside the Spain snapshot.")
            if network == "CN":
                name = props["camino"]
                stage = props.get("etapa")
                if stage and stage != name:
                    name = f"{name} · {stage}"
                km = props.get("long_etapa")
            else:
                name = props["name"]
                km = props.get("length_km")
            km = float(km) if km not in ("", None) else None
            if km is not None and (not isfinite(km) or km <= 0):
                raise ValueError(f"{key}: invalid published length.")
            row = Trail(
                source_id=f"{network}:{key}", category=network, name=name, geometry=geometry,
                published_length_m=round(km * 1000) if km is not None else None,
                walking_use=use, suitability_url=review.get("evidence", ""),
                published_surface=review.get("surface", ""),
                track_point_elevations_m=heights,
                **dict(zip(ELEVATION_FIELDS, elevation_summary(heights))),
            )
            rows.append((key, row))
        if set(reviews) - seen:
            raise ValueError(f"Unknown or ambiguous reviewed IDs: {sorted(set(reviews) - seen)}")
        return rows, counts

    def publish(self, rows, manifest):
        published_ids = []
        elevation_sources = defaultdict(list)
        imported = 0
        for key, row in rows:
            review = manifest["routes"].get(key, {})
            use_approved = row.walking_use in {"walking", "shared"} or (
                row.category in {"CN", "VV"} and row.walking_use == "unreviewed"
                and review.get("include_unverified_use") is True
            )
            if not use_approved or review.get("chiefly_paved_cycleway"):
                continue
            if not row.suitability_url or (len(row.geometry) > 1 and not review.get("multipart_checked")):
                raise ValueError(f"{key}: evidence and a reviewed start are required for multipart routes.")
            if not row.track_point_elevations_m:
                raise ValueError(f"{key}: a complete elevation profile is required for publication.")
            if review.get("reverse"):
                row.geometry = MultiLineString(
                    *(LineString(line.coords[::-1]) for line in reversed(list(row.geometry))), srid=4326,
                )
                row.track_point_elevations_m = [
                    heights[::-1] for heights in reversed(row.track_point_elevations_m)
                ]
                row.track_ascent_m, row.track_descent_m = row.track_descent_m, row.track_ascent_m
            target = None
            if target_id := review.get("equivalent_to"):
                target = Trail.objects.select_for_update().filter(
                    source_id=target_id, equivalent_to__isnull=True, outings__isnull=False,
                ).first()
                if not target or target.category == row.category:
                    raise ValueError(f"{key}: expected a published equivalent from another network.")
                existing = Trail.objects.filter(source_id=row.source_id).first()
                if existing and Outing.objects.filter(trail=existing).exists():
                    raise ValueError(f"{key}: linking would retire an existing outing; review its URL first.")
            row.equivalent_to = target
            row.source_url = review.get("geometry_source", manifest["source_url"])
            row.attribution = review.get("geometry_attribution", manifest["attribution"])
            source_date = review.get("source_date", manifest["source_date"])
            row.source_date = date.fromisoformat(source_date) if source_date else None
            row.start_province = Province.objects.filter(
                boundary__covers=Point(*row.geometry[0][0], srid=4326),
            ).order_by("code").first()
            row.full_clean(validate_unique=False)
            fields = (
                "category", "name", "geometry", "published_length_m", "equivalent_to",
                "source_url", "attribution", "source_date", "start_province",
                "walking_use", "suitability_url", "published_surface",
                "track_point_elevations_m", *ELEVATION_FIELDS,
            )
            Trail.objects.update_or_create(
                source_id=row.source_id, defaults={field: getattr(row, field) for field in fields},
            )
            imported += 1
            if target is None:
                published_ids.append(row.source_id)
                if elevation_source := review.get("elevation_source", manifest.get("elevation_source")):
                    elevation_sources[elevation_source].append(row.source_id)
        if published_ids:
            call_command("sync_catalogue_outings", source_ids=published_ids, stdout=self.stdout)
            for source, source_ids in elevation_sources.items():
                Outing.objects.filter(trail__source_id__in=source_ids).update(elevation_source=source)
        self.stdout.write(f"Imported {imported} reviewed records.")

    def write_overlaps(self, path, rows, reviews, candidates):
        with path.open("w", newline="", encoding="utf-8") as file, connection.cursor() as cursor:
            cursor.execute("""
                CREATE TEMPORARY TABLE trail_overlap_snapshot (
                    source_id text, name text, geometry geometry(MultiLineString, 4326)
                ) ON COMMIT DROP
            """)
            if candidates:
                cursor.executemany(
                    "INSERT INTO trail_overlap_snapshot VALUES (%s, %s, ST_GeomFromEWKB(%s))",
                    [(row.source_id, row.name, bytes(row.geometry.ewkb)) for _, row in candidates],
                )
                cursor.execute("CREATE INDEX ON trail_overlap_snapshot USING GIST (geometry)")
            report = csv.writer(file)
            report.writerow([
                "source_id", "name", "candidate_id", "candidate_name", "source_coverage",
                "candidate_coverage", "endpoint_gap_m", "classification", "decision",
            ])
            for key, row in rows:
                track = bytes(row.geometry.ewkb)
                excluded = [row.category, "CN"] if candidates else [row.category]
                cursor.execute("""
                    WITH incoming AS (
                        SELECT ST_Transform(ST_GeomFromEWKB(%s), 3035) AS track
                    ), tracks AS (
                        SELECT source_id, name, ST_Transform(geometry, 3035) AS track
                        FROM trails_trail
                        WHERE category <> ALL(%s) AND geometry && ST_Expand(ST_GeomFromEWKB(%s), 0.001)
                        UNION ALL
                        SELECT source_id, name, ST_Transform(geometry, 3035)
                        FROM trail_overlap_snapshot
                        WHERE geometry && ST_Expand(ST_GeomFromEWKB(%s), 0.001)
                    ), scores AS (
                        SELECT source_id, name,
                            ST_Length(ST_Intersection(a.track, ST_Buffer(b.track, 30))) / NULLIF(ST_Length(a.track), 0) AS a_cover,
                            ST_Length(ST_Intersection(b.track, ST_Buffer(a.track, 30))) / NULLIF(ST_Length(b.track), 0) AS b_cover,
                            CASE WHEN ST_NumGeometries(a.track) = 1 AND ST_NumGeometries(b.track) = 1
                            THEN LEAST(
                                GREATEST(ST_Distance(ST_StartPoint(ST_GeometryN(a.track, 1)), ST_StartPoint(ST_GeometryN(b.track, 1))),
                                         ST_Distance(ST_EndPoint(ST_GeometryN(a.track, 1)), ST_EndPoint(ST_GeometryN(b.track, 1)))),
                                GREATEST(ST_Distance(ST_StartPoint(ST_GeometryN(a.track, 1)), ST_EndPoint(ST_GeometryN(b.track, 1))),
                                         ST_Distance(ST_EndPoint(ST_GeometryN(a.track, 1)), ST_StartPoint(ST_GeometryN(b.track, 1))))
                            ) END AS endpoints,
                            ST_Equals(a.track, b.track) AS exact
                        FROM incoming a CROSS JOIN tracks b
                    )
                    SELECT source_id, name, a_cover, b_cover, endpoints, exact
                    FROM scores WHERE a_cover >= 0.25 OR b_cover >= 0.25
                    ORDER BY source_id
                """, [track, excluded, track, track])
                for candidate, name, coverage, reverse_coverage, endpoints, exact in cursor.fetchall():
                    classification = "exact" if exact else "shared corridor"
                    if not exact and min(coverage, reverse_coverage) >= 0.9 and endpoints is not None and endpoints <= 100:
                        classification = "near match"
                    decision = "link" if reviews.get(key, {}).get("equivalent_to") == candidate else "keep separate"
                    report.writerow([
                        row.source_id, row.name, candidate, name, round(coverage, 3),
                        round(reverse_coverage, 3), round(endpoints, 1) if endpoints is not None else "",
                        classification, decision,
                    ])
            cursor.execute("DROP TABLE trail_overlap_snapshot")
