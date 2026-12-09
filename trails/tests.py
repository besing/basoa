import gzip
import json
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Trail


class FoundationTests(TestCase):
    def test_home_and_database_health(self):
        self.assertContains(self.client.get("/api/v1/origins/"), "Bilbao")
        self.assertEqual(self.client.get(reverse("health")).json(), {"database": "ready"})


class ImportTests(TestCase):
    def test_compressed_3d_import_preserves_xy_and_calculates_elevation(self):
        lines = [
            [[-2.9, 43.2, 100], [-2.89, 43.2, 120], [-2.88, 43.2, 110]],
            [[-2.87, 43.2, 200], [-2.86, 43.2, 205]],
            [[-2.85, 43.2, 300], [-2.85, 43.2, 400]],
        ]
        feature = {
            "type": "Feature",
            "properties": {"id": "PRBI0001_00E000_0", "nombre": "Example trail", "Tipo": "PR"},
            "geometry": {"type": "MultiLineString", "coordinates": lines},
        }
        with TemporaryDirectory() as directory:
            path = Path(directory) / "trails.geojson.gz"
            with gzip.open(path, "wt", encoding="utf-8") as snapshot:
                json.dump({"type": "FeatureCollection", "features": [feature]}, snapshot)
            call_command("import_fedme", str(path), stdout=StringIO())

        trail = Trail.objects.get()
        self.assertEqual(trail.geometry.coords, tuple(
            tuple(tuple(point[:2]) for point in line) for line in lines[:2]
        ))
        self.assertEqual((trail.track_ascent_m, trail.track_descent_m), (25, 10))
        self.assertEqual((trail.track_elevation_min_m, trail.track_elevation_max_m), (100, 205))
        self.assertEqual(trail.track_point_elevations_m, [[100, 120, 110], [200, 205]])

    def test_repeat_import_and_duplicate_rejection(self):
        feature = {
            "type": "Feature",
            "properties": {
                "id": "PRBI0001_00E000_0", "nombre": "Example trail",
                "Tipo": "PR", "longitud": 1.0, "fecha_edi": "20260331",
            },
            "geometry": {
                "type": "LineString", "coordinates": [[-2.9, 43.2], [-2.89, 43.2]],
            },
        }

        with TemporaryDirectory() as directory:
            path = Path(directory) / "trails.geojson"
            path.write_text(json.dumps({"type": "FeatureCollection", "features": [feature]}))
            call_command("import_fedme", str(path), dry_run=True, stdout=StringIO())
            self.assertFalse(Trail.objects.exists())
            call_command("import_fedme", str(path), stdout=StringIO())
            original = Trail.objects.get()

            feature["properties"]["nombre"] = "Updated trail"
            path.write_text(json.dumps({"type": "FeatureCollection", "features": [feature]}))
            call_command("import_fedme", str(path), stdout=StringIO())
            updated = Trail.objects.get()
            self.assertEqual(updated.pk, original.pk)
            self.assertEqual(updated.name, "Updated trail")
            self.assertEqual(updated.published_length_m, 1000)

            feature["properties"]["nombre"] = "Rejected trail"
            path.write_text(json.dumps({"type": "FeatureCollection", "features": [feature, feature]}))
            with self.assertRaisesMessage(CommandError, "invalid or duplicate trail metadata"):
                call_command("import_fedme", str(path), stdout=StringIO())
            self.assertEqual(Trail.objects.get().name, "Updated trail")


@override_settings(OPEN_METEO_ENABLED=False)
class OutingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        from django.contrib.gis.geos import LineString, MultiLineString, Point
        from .models import Outing

        cls.points = ((-2.9, 43.2), (-2.89, 43.2), (-2.9, 43.2))
        geometry = MultiLineString(LineString(cls.points), srid=4326)
        trail = Trail.objects.create(
            source_id="PRBI0254_00E000_0", name="Pilot trail", category="PR",
            geometry=geometry, source_url="https://example.com/trail", attribution="FEDME",
        )
        cls.outing = Outing.objects.create(
            trail=trail, name="Larrabideak", geometry=geometry,
            walking_start=Point(*cls.points[0], srid=4326),
            walking_length_m=1600, return_plan="Return along the loop.",
        )

    def test_nearby_search_uses_the_same_results_for_list_and_map(self):
        params = {"lat": 43.2, "lon": -2.9, "radius_km": 1}
        response = self.client.get("/api/v1/outings/", params).json()
        mapped = self.client.get("/api/v1/outings/", {**params, "include": "geometry"}).json()
        self.assertEqual([record["id"] for record in response["results"]], [self.outing.pk])
        self.assertEqual([record["id"] for record in mapped["results"]], [self.outing.pk])

    def test_map_and_gpx_share_the_same_ordered_track(self):
        from xml.etree import ElementTree as ET

        detail = self.client.get(f"/api/v1/outings/{self.outing.pk}/track/")
        response = self.client.get(reverse("outing-gpx", args=[self.outing.pk]))
        self.assertEqual(response["Content-Type"], "application/gpx+xml")
        self.assertIn("larrabideak.gpx", response["Content-Disposition"])
        points = ET.fromstring(response.content).findall(".//{*}trkpt")
        exported = tuple((float(p.get("lon")), float(p.get("lat"))) for p in points)
        displayed = tuple(tuple(point) for point in detail.json()["coordinates"][0])
        self.assertEqual(exported, displayed)
        self.assertEqual(exported[0], exported[-1])
        self.assertTrue(all(point.find("{*}ele") is None for point in points))

        trail = self.outing.trail
        trail.track_point_elevations_m = [[100.25, 120, 110]]
        trail.save()
        from trails.elevation_data import MAPA_ELEVATION_ARCHIVE
        self.outing.elevation_source = MAPA_ELEVATION_ARCHIVE
        self.outing.save(update_fields=["elevation_source"])
        response = self.client.get(reverse("outing-gpx", args=[self.outing.pk]))
        document = ET.fromstring(response.content)
        self.assertIn("© Ministerio de Agricultura", document.findtext(".//{*}metadata/{*}desc"))
        self.assertIn(MAPA_ELEVATION_ARCHIVE, [
            link.attrib["href"] for link in document.findall(".//{*}metadata/{*}link")
        ])
        elevations = document.findall(".//{*}trkpt/{*}ele")
        self.assertEqual([element.text for element in elevations], ["100.25", "120", "110"])

    def test_catalogue_outing_uses_only_imported_elevation(self):
        self.outing.ascent_m = 376
        self.outing.elevation_source = "https://example.com/old-pilot-source"
        self.outing.save()
        detail = reverse("outing-detail", args=[self.outing.pk])
        self.assertIsNone(self.client.get(detail).json()["elevation"]["ascent"])

        trail = self.outing.trail
        trail.track_ascent_m = 350
        trail.save()
        elevation = self.client.get(detail).json()["elevation"]
        self.assertEqual(elevation["ascent"], 350)
        self.assertEqual(elevation["source"], trail.source_url)

    def test_directions_and_maps_use_trailhead_when_parking_exists(self):
        from urllib.parse import parse_qs, urlsplit

        from django.contrib.gis.geos import Point

        self.outing.parking = Point(-2.8, 43.3, srid=4326)
        self.outing.save(update_fields=["parking"])
        detail = self.client.get(reverse("outing-detail", args=[self.outing.pk]))
        parameters = parse_qs(urlsplit(detail.json()["maps_url"]).query)
        self.assertEqual(parameters["destination"], ["43.2,-2.9"])
        self.assertEqual(parameters["travelmode"], ["driving"])
        self.assertNotIn("parking", detail.json())
        self.assertNotIn("parking", self.client.get("/api/v1/outings/", {"lat":43.2,"lon":-2.9}).json()["results"][0])

    def test_active_closure_marks_outing_and_blocks_gpx(self):
        from datetime import timedelta

        from django.utils import timezone
        from .models import AccessNotice

        today = timezone.localdate()
        notice = AccessNotice.objects.create(
            trail=self.outing.trail, authority="Park authority", source_url="https://example.com/closure",
            summary="Closed for works.", starts_on=today, checked_on=today,
        )
        detail = reverse("outing-detail", args=[self.outing.pk])
        download = reverse("outing-gpx", args=[self.outing.pk])
        self.assertContains(self.client.get("/api/v1/outings/", {"lat":43.2,"lon":-2.9}), notice.summary)
        self.assertContains(self.client.get(detail), notice.summary)
        self.assertEqual(self.client.get(download).status_code, 404)
        notice.starts_on = today - timedelta(days=2)
        notice.ends_on = today - timedelta(days=1)
        notice.save()
        self.assertContains(self.client.get("/api/v1/outings/", {"lat":43.2,"lon":-2.9}), self.outing.name)
        self.assertEqual(self.client.get(download).status_code, 200)


    @override_settings(OPEN_METEO_ENABLED=True)
    def test_detail_persists_and_reuses_forecast(self):
        from datetime import timedelta
        from unittest.mock import patch

        from django.utils import timezone
        from .models import ForecastSnapshot

        today = timezone.localdate()
        days = [
            {"date": (today + timedelta(days=i)).isoformat(),
             "low": 5, "high": 12, "rain_chance": 0, "rain_mm": 0, "gusts": 20}
            for i in range(7)
        ]
        url = f"/api/v1/outings/{self.outing.pk}/weather/"
        forecasts = [{
            "timezone": "Europe/Madrid", "days": days, "hours": [], "elevation": 100,
            "grid_latitude": 43.2, "grid_longitude": -2.9,
        }]
        with patch("trails.weather.fetch_forecast", return_value=forecasts) as fetch:
            for _ in range(2):
                response = self.client.get(url)
                self.assertEqual(response.json()["forecast"]["locations"][0]["days"][0]["rain_chance"], 0)
                self.assertEqual(len(response.json()["forecast"]["locations"][0]["days"]), 7)
        fetch.assert_called_once()
        self.assertEqual(ForecastSnapshot.objects.get(outing=self.outing).days, days)

    @override_settings(OPEN_METEO_ENABLED=True)
    def test_highest_point_daily_cache_and_failed_refresh(self):
        from datetime import timedelta
        from unittest.mock import patch
        from zoneinfo import ZoneInfo

        from django.utils import timezone
        from .models import ForecastSnapshot
        from .weather import forecast_locations

        trail = self.outing.trail
        trail.track_point_elevations_m = [[100, 600, 100]]
        trail.save()
        locations = forecast_locations(self.outing)
        self.assertEqual(locations[1]["longitude"], -2.89)
        self.assertEqual(locations[1]["elevation"], 600)
        today = timezone.now().astimezone(ZoneInfo("Atlantic/Canary")).date()
        forecasts = [
            {"timezone": "Atlantic/Canary", "elevation": location["elevation"],
             "days": [{"date": (today + timedelta(days=i)).isoformat(), "low": 5, "high": 12,
                       "rain_chance": 0, "rain_mm": 0, "wind": 10, "gusts": 20,
                       "weather_code": 0} for i in range(14)]}
            for location in locations
        ]
        url = f"/api/v1/outings/{self.outing.pk}/weather/"
        with patch("trails.weather.fetch_forecast", return_value=forecasts) as fetch:
            self.assertContains(self.client.get(url), "Highest point on route")
            response = self.client.get(url)
            locations = response.json()["forecast"]["locations"]
            self.assertEqual(len(locations), 2)
            for location in locations:
                self.assertEqual(len(location["days"]), 14)
                self.assertEqual(location["days"][0]["wind"], 10)
                self.assertNotIn("hours", location["days"][0])
        fetch.assert_called_once()
        snapshot = ForecastSnapshot.objects.get(outing=self.outing)
        self.assertEqual(snapshot.forecasts, forecasts)
        snapshot.fetched_at = timezone.now() - timedelta(hours=4)
        snapshot.attempted_at = snapshot.fetched_at
        snapshot.save()
        with patch("trails.weather.fetch_forecast", side_effect=OSError):
            self.assertEqual(self.client.get(url).json()["status"], "stale")

        trail.track_point_elevations_m = []
        trail.save()
        with patch("trails.weather.fetch_forecast", side_effect=OSError):
            self.assertEqual(self.client.get(url).json()["status"], "unavailable")

    def test_read_api_search_validation_and_metadata_do_not_fetch_weather(self):
        from unittest.mock import patch
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        query = {"lat": 43.2, "lon": -2.9, "radius_km": 1}
        with patch("trails.weather.fetch_forecast") as provider:
            with CaptureQueriesContext(connection) as queries:
                response = self.client.get("/api/v1/outings/", query)
            self.assertEqual(response.status_code, 200)
            self.assertLessEqual(len(queries), 5)
            result = response.json()
            self.assertEqual(result["results"][0]["id"], self.outing.pk)
            self.assertNotIn("geometry", result["results"][0])
            geometry = self.client.get("/api/v1/outings/", {**query, "include": "geometry"}).json()
            self.assertEqual(geometry["results"][0]["id"], result["results"][0]["id"])
            detail = self.client.get(f"/api/v1/outings/{self.outing.pk}/").json()
            self.assertEqual(detail["gpx_url"], f"/outings/{self.outing.pk}/track.gpx")
            provider.assert_not_called()
        self.assertEqual(self.client.get("/api/v1/outings/", {"lat": 91, "lon": 1}).status_code, 400)
        self.assertEqual(self.client.get("/api/v1/outings/", {"lat": 1}).status_code, 400)
        self.assertEqual(self.client.get("/api/v1/outings/", {**query, "page": 99}).status_code, 400)
        self.assertEqual(self.client.get("/api/v1/outings/999999/").status_code, 404)
        self.assertEqual(self.client.get("/api/v1/outings/", {"lat": 0, "lon": 0}).json()["count"], 0)


class CatalogueMetadataTests(TestCase):
    def test_fedme_codes_distinguish_route_from_stage_and_variant(self):
        from .catalogue import route_code

        self.assertEqual(route_code("GRXX0131_00E010_0"), "GR 131")
        self.assertEqual(route_code("PRBI0016_00E000_0"), "PR-BI 16")
        self.assertEqual(route_code("SLXC0110_02E000_0"), "SL-C 110.2")
        self.assertEqual(route_code("PRHU0114_0BE000_0"), "PR-HU 114.B")
        self.assertEqual(route_code("unknown"), "")
