#!/usr/bin/env python3
"""Read-only catalogue / Wikimedia photo discovery trial. Standard library only."""

import os, argparse, collections, csv, gzip, hashlib, html, io, json, math, random, re, statistics, time, urllib.error, urllib.parse, urllib.request, zipfile
from pathlib import Path

ROOT = Path(os.environ.get("BASOA_PHOTO_WORK", ".local/trail-photos")).resolve()
ROOT.mkdir(parents=True, exist_ok=True)
MAX_ROUTE_CANDIDATES = 4
CACHE = ROOT / "cache"
CACHE.mkdir(exist_ok=True)
SEED = 20261130
API = "https://commons.wikimedia.org/w/api.php"
UA = os.environ.get("BASOA_PHOTO_USER_AGENT", "BasoaPhotoStudy/0.2 (https://basoa.eu/)")
METRICS = (
    json.loads((ROOT / "request_metrics.json").read_text())
    if (ROOT / "request_metrics.json").exists()
    else []
)
class BatchPaused(RuntimeError):
    """The queue can resume after a cooldown or a fresh request budget."""


class RequestBudget:
    def __init__(self, phase, limit=200, interval=6):
        self.path = ROOT / f"{phase}-cooldown.json"
        self.remaining = limit
        self.interval = interval
        self.last = None

    def before_request(self):
        if self.path.exists():
            deadline = json.loads(self.path.read_text())["resume_at"]
            if deadline > time.time():
                raise BatchPaused(f"Cooldown until {time.strftime('%Y-%m-%d %H:%M:%S %Z', time.localtime(deadline))}")
        if self.remaining <= 0:
            raise BatchPaused("Request budget reached")
        if self.last is not None:
            time.sleep(max(0, self.interval - (time.monotonic() - self.last)))
        self.last = time.monotonic()
        self.remaining -= 1

    def defer(self, reason, retry_after=None):
        delay = max(60, retry_delay(retry_after, 0))
        save(self.path, {"resume_at": time.time() + delay, "reason": str(reason)})
        raise BatchPaused(f"{reason}. Checkpoint saved. Cooldown {delay:g}s")


API_BUDGET = RequestBudget("api")

def save(path, data):
    p = Path(path)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2))
    tmp.replace(p)


def plain(s):
    return html.unescape(re.sub("<[^>]*>", "", s or "")).strip()


def distance(a, b):
    lat1, lon1 = a
    lat2, lon2 = b
    x = math.radians(lon2 - lon1) * math.cos(math.radians((lat1 + lat2) / 2))
    y = math.radians(lat2 - lat1)
    return math.hypot(x, y) * 6371008.8


def retry_delay(header, attempt):
    from email.utils import parsedate_to_datetime

    try:
        value = float(header or 0)
    except (TypeError, ValueError):
        try:
            value = max(0, parsedate_to_datetime(header).timestamp() - time.time())
        except (TypeError, ValueError, OverflowError):
            value = 0
    return max(value, min(45, 5 * 2**attempt))


def api(params):
    params = dict(params, action="query", format="json", maxlag=5)
    key = hashlib.sha256(json.dumps(params, sort_keys=True).encode()).hexdigest()
    path = CACHE / (key + ".json")
    if path.exists():
        return json.loads(path.read_text())
    API_BUDGET.before_request()
    start = time.monotonic()
    kind = params.get("list", params.get("prop", "page_lookup"))
    status = 200
    retry = None
    err = ""
    try:
        req = urllib.request.Request(
            API + "?" + urllib.parse.urlencode(params),
            headers={"User-Agent": UA, "Accept-Encoding": "gzip"},
        )
        with urllib.request.urlopen(req, timeout=35) as response:
            raw = response.read()
            raw = (
                gzip.decompress(raw)
                if response.headers.get("Content-Encoding") == "gzip"
                else raw
            )
            result = json.loads(raw)
        if "error" in result:
            err = result["error"].get("code", "apierror")
            status = 503 if err in ("maxlag", "ratelimited", "cirrussearch-too-busy-error") else 400
            if status == 400:
                METRICS.append(
                    {
                        "status": 400,
                        "seconds": round(time.monotonic() - start, 3),
                        "error": err,
                    }
                )
                raise ValueError(str(result["error"]))
        else:
            save(path, result)
            METRICS.append(
                {
                    "status": 200,
                    "seconds": round(time.monotonic() - start, 3),
                    "kind": kind,
                }
            )
            return result
    except urllib.error.HTTPError as e:
        status = e.code
        err = str(e)
        retry = e.headers.get("Retry-After")
        if status not in (429, 500, 502, 503, 504):
            raise
    except (urllib.error.URLError, TimeoutError) as e:
        status = 0
        err = str(e)
    METRICS.append({"status": status, "seconds": round(time.monotonic() - start, 3), "error": err, "kind": kind})
    save(ROOT / "request_metrics.json", METRICS)
    API_BUDGET.defer(f"Commons API {status}: {err}", retry)


def geonames():
    path = ROOT / "ES.zip"
    if not path.exists():
        req = urllib.request.Request(
            "https://download.geonames.org/export/dump/ES.zip",
            headers={"User-Agent": UA},
        )
        with urllib.request.urlopen(req, timeout=90) as r:
            path.write_bytes(r.read())
    places = []
    with zipfile.ZipFile(path) as z:
        for line in io.TextIOWrapper(z.open("ES.txt"), encoding="utf8"):
            v = line.rstrip("\n").split("\t")
            if v[6] == "P" and v[7] in (
                "PPL",
                "PPLA",
                "PPLA2",
                "PPLA3",
                "PPLA4",
                "PPLC",
                "PPLL",
            ):
                places.append(
                    {
                        "id": v[0],
                        "name": v[1],
                        "lat": float(v[4]),
                        "lon": float(v[5]),
                        "population": int(v[14]),
                        "feature": v[7],
                    }
                )
    return places


def inring(p, ring):
    x, y = p
    inside = False
    for a, b in zip(ring, ring[1:] + ring[:1]):
        x1, y1 = a[:2]
        x2, y2 = b[:2]
        if ((y1 > y) != (y2 > y)) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def prepare(repo, full=False, tracks=None):
    with gzip.open(tracks or repo / "assets/data/fedme-track-elevations.geojson.gz") as f:
        features = json.load(f)["features"]
    with gzip.open(repo / "assets/data/ign-provinces.geojson.gz") as f:
        provinces = json.load(f)["features"]
    polygons = []
    for f in provinces:
        polys = (
            f["geometry"]["coordinates"]
            if f["geometry"]["type"] == "MultiPolygon"
            else [f["geometry"]["coordinates"]]
        )
        for poly in polys:
            pts = poly[0]
            polygons.append(
                (
                    min(p[0] for p in pts),
                    min(p[1] for p in pts),
                    max(p[0] for p in pts),
                    max(p[1] for p in pts),
                    poly,
                    f["properties"],
                )
            )
    grid = collections.defaultdict(list)
    for p in geonames():
        grid[(int(math.floor(p["lat"])), int(math.floor(p["lon"])))].append(p)
    routes = []
    for f in features:
        lines = f["geometry"]["coordinates"]
        lines = lines if f["geometry"]["type"] == "MultiLineString" else [lines]
        lon, lat = lines[0][0][:2]
        province = "Outside Spanish boundaries"
        community = "Cross-border start"
        for west, south, east, north, poly, props in polygons:
            if (
                west <= lon <= east
                and south <= lat <= north
                and inring((lon, lat), poly[0])
                and not any(inring((lon, lat), hole) for hole in poly[1:])
            ):
                province = props["NAMEUNIT"]
                community = props["Comunidad_Autónoma"]
                break
        nearby = [
            p
            for a in range(math.floor(lat) - 1, math.floor(lat) + 2)
            for b in range(math.floor(lon) - 1, math.floor(lon) + 2)
            for p in grid[(a, b)]
        ]
        village = (
            min(nearby, key=lambda p: distance((lat, lon), (p["lat"], p["lon"])))
            if nearby
            else None
        )
        village = (
            dict(
                village,
                distance_m=round(
                    distance((lat, lon), (village["lat"], village["lon"]))
                ),
            )
            if village
            else None
        )
        # Preserve segment boundaries, and endpoints during display simplification.
        shape = [
            [[p[1], p[0]] for p in line[:: max(1, len(line) // 150)]]
            + ([[line[-1][1], line[-1][0]]] if len(line) > 1 else [])
            for line in lines
        ]
        points = [p for line in shape for p in line]
        lengths = [distance(a, b) for line in shape for a, b in zip(line, line[1:])]
        midpoint = points[len(points) // 2]
        total = sum(lengths)
        acc = 0
        for line in shape:
            for a, b in zip(line, line[1:]):
                length = distance(a, b)
                if acc <= total / 2 <= acc + length:
                    t = (total / 2 - acc) / length if length else 0
                    midpoint = [a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])]
                acc += length
        routes.append(
            {
                "id": f["properties"]["id"],
                "name": f["properties"]["nombre"],
                "province": province,
                "community": community,
                "start": [lat, lon],
                "midpoint": midpoint,
                "geometry": shape,
                "nearest_settlement": village,
                "island_group": "Canary Islands"
                if lat < 30
                else "Balearic Islands"
                if 1 < lon < 5 and lat < 40.2
                else "Mainland",
            }
        )
    rng = random.Random(SEED)
    base = rng.sample(routes, min(150, len(routes)))
    chosen = {r["id"] for r in base}
    supp = []

    def add(r, reason):
        if r["id"] not in chosen:
            chosen.add(r["id"])
            supp.append(dict(r, supplement_reason=reason))

    for group in ["Canary Islands", "Balearic Islands"]:
        pool = [
            r for r in routes if r["island_group"] == group and r["id"] not in chosen
        ]
        rng.shuffle(pool)
        islands = {}
        for r in pool:
            island = re.search(r"\(([^)]+)\)$", r["name"])
            key = island.group(1) if island else "Menorca"
            islands.setdefault(key, r)
        for key in sorted(islands):
            add(islands[key], "Island coverage")
        for r in pool:
            if sum(x["island_group"] == group for x in supp) >= 8:
                break
            add(r, "Island coverage")
    for com in sorted({r["community"] for r in routes}):
        count = sum(r["community"] == com for r in base + supp)
        pool = [r for r in routes if r["community"] == com and r["id"] not in chosen]
        rng.shuffle(pool)
        for r in pool[: max(0, 2 - count)]:
            add(
                r,
                "Cross-border route stress case"
                if com == "Cross-border start"
                else "Autonomous community coverage",
            )
    for province in sorted({r["province"] for r in routes}):
        if len(supp) >= 40:
            break
        if any(r["province"] == province for r in base + supp):
            continue
        pool = [
            r for r in routes if r["province"] == province and r["id"] not in chosen
        ]
        if pool:
            add(rng.choice(pool), "Province coverage")
    pool = [r for r in routes if r["id"] not in chosen and r["nearest_settlement"]]
    pool.sort(key=lambda r: r["nearest_settlement"]["distance_m"], reverse=True)
    for r in pool:
        if len(supp) >= 50:
            break
        add(r, "Remote trailhead stress case (distance from settlement)")
    sample = [dict(r, cohort="random") for r in base] + [
        dict(r, cohort="supplement") for r in supp[:50]
    ]
    if full:
        sample = [dict(r, cohort="catalogue") for r in routes]
    save(
        ROOT / "sample.json",
        {
            "seed": SEED,
            "population": len(routes),
            "catalogue_communities": dict(
                collections.Counter(r["community"] for r in routes)
            ),
            "sample": sample,
        },
    )
    print(
        "Prepared",
        len(sample),
        "outings",
        collections.Counter(r["island_group"] for r in sample),
        collections.Counter(r["community"] for r in sample),
        flush=True,
    )


BAD = re.compile(
    r"ISS\d|View of Earth|satellite|orthophoto|coat.of.arms|escudo|bandera|logo|mapa|map of|locator|flag|demogr|population|poblaci[oó]n|document|moneda|c[eé]ntimos|coin|portrait|retrato",
    re.I,
)
SCENIC = re.compile(
    r"peak|pico|puig|cima|lake|lago|estany|ib[oó]n|laguna|mount|monta|sierra|valle|vall |forest|bosque|bosc|hayed|paisaj|landscape|panor|view|vista|sender|trail|camino|cami|cascad|waterfall|barranc|gorge|refug|costa|playa|roque|dehesa|r[ií]o|river",
    re.I,
)


def offline_geo(point, radius, index):
    from contextlib import closing
    import sqlite3

    lat, lon = point
    dy = radius / 111000
    dx = dy / math.cos(math.radians(lat))
    with closing(sqlite3.connect(index.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        rows = db.execute(
            "SELECT pageid, lat, lon FROM coordinates "
            "WHERE lat BETWEEN ? AND ? AND lon BETWEEN ? AND ?",
            (lat - dy, lat + dy, lon - dx, lon + dx),
        ).fetchall()
    nearby = {}
    for page_id, y, x in rows:
        meters = distance(point, (y, x))
        if meters <= radius and (page_id not in nearby or meters < nearby[page_id]["dist"]):
            nearby[page_id] = dict(pageid=page_id, lat=y, lon=x, dist=meters)
    ranked = sorted(nearby.values(), key=lambda hit: hit["dist"])[:100]
    titles = CACHE / "titles"
    titles.mkdir(exist_ok=True)
    missing = [hit["pageid"] for hit in ranked if not (titles / f"{hit['pageid']}.json").exists()]
    for offset in range(0, len(missing), 50):
        batch = sorted(missing[offset:offset + 50])
        result = api({"pageids": "|".join(map(str, batch))})
        pages = result.get("query", {}).get("pages", {})
        for page_id in batch:
            page = pages.get(str(page_id), {})
            save(titles / f"{page_id}.json", page.get("title") if page.get("ns") == 6 else None)
    hits = []
    for hit in ranked:
        title = json.loads((titles / f"{hit['pageid']}.json").read_text())
        if title:
            hits.append(dict(hit, title=title))
    return hits


def _geo_query(point, radius):
    return api({
        "list": "geosearch",
        "gscoord": f"{point[0]:.6f}|{point[1]:.6f}",
        "gsradius": radius,
        "gsnamespace": 6,
        "gslimit": 100,
    }).get("query", {}).get("geosearch", [])


def geo(point, radius=5000):
    index = os.environ.get("BASOA_COMMONS_GEO_INDEX")
    if index:
        return offline_geo(point, radius, Path(index))
    # Reuse a slightly larger search for nearby trailheads. A full response
    # may have truncated local hits and therefore requires the exact query.
    center = tuple(round(value, 2) for value in point)
    hits = _geo_query(center, radius + 900)
    if len(hits) >= 100:
        return _geo_query(point, radius)
    nearby = []
    for hit in hits:
        meters = distance(point, (hit["lat"], hit["lon"]))
        if meters <= radius:
            nearby.append(dict(hit, dist=meters))
    return sorted(nearby, key=lambda hit: hit["dist"])


def metadata(hits):
    if not hits:
        return []
    files = CACHE / "files"
    files.mkdir(exist_ok=True)
    ids = sorted({hit["pageid"] for hit in hits})
    missing = [key for key in ids if not (files / f"{key}.json").exists()]
    for offset in range(0, len(missing), 20):
        batch = missing[offset : offset + 20]
        d = api(
            {
                "pageids": "|".join(map(str, batch)),
                "prop": "imageinfo|coordinates|categories",
                "iiprop": "url|size|sha1|extmetadata",
                "iiurlwidth": 640,
                "iiextmetadatafilter": "Artist|LicenseShortName|LicenseUrl|ImageDescription|GPSLatitude|GPSLongitude|ObjectName|AttributionRequired|DateTimeOriginal",
                "cllimit": 30,
                "colimit": "max",
            }
        )
        pages = d.get("query", {}).get("pages", {})
        for key in batch:
            if str(key) in pages:
                save(files / f"{key}.json", pages[str(key)])
    out = []
    for h in hits:
        path = files / f"{h['pageid']}.json"
        p = json.loads(path.read_text()) if path.exists() else {}
        info = p.get("imageinfo", [{}])[0]
        m = info.get("extmetadata", {})
        coords = [
            (c["lat"], c["lon"]) for c in p.get("coordinates", []) if "lat" in c
        ]
        for latkey, lonkey in [("GPSLatitude", "GPSLongitude")]:
            try:
                coords.append(
                    (float(m[latkey]["value"]), float(m[lonkey]["value"]))
                )
            except (ValueError, KeyError):
                pass
        if "lat" in h:
            coords.insert(0, (h["lat"], h["lon"]))
        out.append(
            dict(
                h,
                url=info.get("descriptionurl"),
                thumbnail=info.get("thumburl"),
                original=info.get("url"),
                revision=info.get("sha1"),
                capture_date=plain(m.get("DateTimeOriginal", {}).get("value", "")),
                width=info.get("width", 0),
                height=info.get("height", 0),
                author=plain(m.get("Artist", {}).get("value", "")),
                license=plain(m.get("LicenseShortName", {}).get("value", "")),
                license_url=m.get("LicenseUrl", {}).get("value", ""),
                description=plain(m.get("ImageDescription", {}).get("value", ""))[
                    :1200
                ],
                categories=[c["title"] for c in p.get("categories", [])],
                coordinates=coords,
            )
        )
    return out


def shortlist(hits, n=6):
    valid = [
        h
        for h in hits
        if re.search(r"\.(jpe?g|webp)$", h["title"], re.I)
        and not BAD.search(h["title"])
    ]
    valid.sort(key=lambda h: (-bool(SCENIC.search(h["title"])), h.get("dist", 1e6)))
    out = []
    seen = set()
    for h in valid:
        # Limit repeated frames of the same subject before metadata requests.
        stem = re.sub(r"\d+|\([^)]*\)|\.[^.]+$", "", h["title"]).lower().strip()
        if stem in seen:
            continue
        out.append(h)
        seen.add(stem)
        if len(out) >= n:
            break
    return out


def nearby_distance(photo, route):
    coords = photo["coordinates"]
    if not coords:
        return None
    # Approximate distance to the display polyline segments (sufficient for loose locality checks).
    best = 1e20
    for lat, lon in coords:
        scale = math.cos(math.radians(lat))
        for line in route["geometry"]:
            for a, b in zip(line, line[1:]):
                ax = (a[1] - lon) * scale
                ay = a[0] - lat
                bx = (b[1] - lon) * scale
                by = b[0] - lat
                dx = bx - ax
                dy = by - ay
                t = (
                    max(0, min(1, -(ax * dx + ay * dy) / (dx * dx + dy * dy)))
                    if dx * dx + dy * dy
                    else 0
                )
                best = min(best, math.hypot(ax + t * dx, ay + t * dy) * 111195)
    return round(best) if best < 1e20 else None


def run(limit=None):
    sample = json.loads((ROOT / "sample.json").read_text())["sample"]
    attempted = 0
    pending = ROOT / "discovery-pending.json"
    previous_pause = json.loads(pending.read_text()) if pending.exists() else {}
    deferred = previous_pause.get("id")
    untouched, retries = [], []
    results = ROOT / "results"
    results.mkdir(exist_ok=True)
    for i, route in enumerate(sample, 1):
        path = results / f"{route['id']}.json"
        previous = json.loads(path.read_text()) if path.exists() else None
        if previous is not None and not any(
            previous.get(key) for key in ("error", "search_errors", "fallback_error")
        ):
            continue
        if previous is None and route["id"] == deferred:
            previous = dict(route, error=previous_pause["reason"], deferred_at=time.time())
            save(path, previous)
        entry = (i, route, path, previous)
        if previous is None and route["id"] != deferred:
            untouched.append(entry)
        else:
            retries.append(entry)
    # Retry the least recently deferred tracks first so a recurring backend
    # failure cannot keep the rest of the retry queue waiting.
    retries.sort(key=lambda entry: (entry[1]["id"] == deferred,
                                   (entry[3] or {}).get("deferred_at", 0)))
    for i, route, outpath, previous in untouched + retries:
        if limit is not None and attempted >= limit:
            break
        attempted += 1
        started = time.monotonic()
        result = dict(route)
        try:
            search_errors = []

            def safegeo(point, radius=5000):
                try:
                    return geo(point, radius)
                except BatchPaused:
                    raise
                except Exception as e:
                    search_errors.append(str(e))
                    return []

            start = safegeo(route["start"])
            mid = (
                safegeo(route["midpoint"])
                if distance(route["start"], route["midpoint"]) > 4000
                else []
            )
            union = {
                h["pageid"]: dict(h, discovery="track_geosearch") for h in start + mid
            }
            trail = shortlist(list(union.values()), 6)
            village = route["nearest_settlement"]
            if village and village["distance_m"] <= 3500 and len(start) < 100 and start:
                villagehits = [
                    h
                    for h in start
                    if distance((h["lat"], h["lon"]), (village["lat"], village["lon"]))
                    <= 1500
                ]
                result["settlement_query_reused"] = True
            else:
                villagehits = (
                    safegeo((village["lat"], village["lon"]), 1500) if village else []
                )
            for h in villagehits:
                union.setdefault(h["pageid"], dict(h, discovery="settlement_geosearch"))
            settlement = shortlist(villagehits, 4)
            for h in settlement:
                h = dict(h, discovery="settlement_geosearch")
                union[h["pageid"]] = h
            ids = {h["pageid"] for h in trail + settlement}
            selected = [union[k] for k in ids]
            # Name fallback is deliberately separate: metadata coordinates must confirm locality.
            fallback = []
            highlight = re.search(
                r"\b(?:Pico|Monte|Sierra|Cuevas?|Lago|Laguna|Ibón|Estany|Refugio|Cascada|Puig)\s+[^.,()/–—-]+",
                route["name"],
                re.I,
            )
            if highlight and os.environ.get("BASOA_COMMONS_GEO_INDEX"):
                feature = highlight.group().strip().casefold()
                for hit in selected:
                    if feature in hit["title"].replace("_", " ").casefold():
                        hit["discovery"] = "highlight"
            if not os.environ.get("BASOA_COMMONS_GEO_INDEX") and (highlight or (len(trail) < 3 and village)):
                name = (
                    highlight.group().strip() if highlight else village["name"]
                ).replace('"', "")
                try:
                    d = api(
                        {
                            "list": "search",
                            "srsearch": f'"{name}" filetype:bitmap -intitle:ISS -intitle:Escudo -intitle:Bandera',
                            "srnamespace": 6,
                            "srlimit": 12,
                        }
                    )
                except BatchPaused:
                    raise
                except Exception as e:
                    result["fallback_error"] = str(e)
                    d = {}
                fallback = shortlist(
                    [
                        dict(h, discovery="highlight" if highlight else "name_search")
                        for h in d.get("query", {}).get("search", [])
                    ],
                    5,
                )
                selected.extend(h for h in fallback if h["pageid"] not in ids)
            candidates = metadata(selected)
            rejected = []
            accepted = []
            unverified = []
            for p in candidates:
                p["distance_to_track_m"] = nearby_distance(p, route)
                p["distance_to_settlement_m"] = (
                    round(
                        min(
                            distance(c, (village["lat"], village["lon"]))
                            for c in p["coordinates"]
                        )
                    )
                    if p["coordinates"] and village
                    else None
                )
                reason = None
                if BAD.search(p["title"] + " " + p["description"]):
                    reason = "Excluded subject (map, space image, symbol, portrait or document)"
                elif not p["thumbnail"] or p["width"] < 1000 or p["height"] < 1000:
                    reason = "Missing thumbnail or insufficient dimensions"
                elif not p["license"] or not (
                    p["license"].startswith(("CC BY", "CC0", "Public domain"))
                ):
                    reason = "Licence needs review"
                elif not p["coordinates"]:
                    p["geography"] = "unverified"
                    unverified.append(p)
                    continue
                elif p["distance_to_track_m"] > 10000 and (
                    p["distance_to_settlement_m"] is None
                    or p["distance_to_settlement_m"] > 2000
                ):
                    reason = "Coordinates outside local area"
                if reason:
                    p["rejection_reason"] = reason
                    rejected.append(p)
                    continue
                p["role"] = (
                    "landscape"
                    if SCENIC.search(p["title"] + " " + p["description"])
                    else "nearby subject"
                )
                p["settlement_candidate"] = (
                    p["distance_to_settlement_m"] is not None
                    and p["distance_to_settlement_m"] <= 1500
                )
                p["geography"] = (
                    "coordinates confirm nearby location; subject still needs visual review"
                )
                p["score"] = (
                    4 * bool(SCENIC.search(p["title"]))
                    + 2 * bool(SCENIC.search(p["description"]))
                    + min(2, p["width"] / 2000)
                    - p["distance_to_track_m"] / 10000
                )
                accepted.append(p)
            accepted.sort(
                key=lambda p: (p["discovery"] == "highlight", p["score"]), reverse=True
            )
            result.update(
                search_errors=search_errors,
                raw_start_hits=len(start),
                raw_midpoint_hits=len(mid),
                raw_settlement_hits=len(villagehits),
                candidate_count=len(accepted),
                candidates=accepted[:MAX_ROUTE_CANDIDATES],
                unverified_candidates=unverified,
                rejected=rejected,
                fallback_used=bool(fallback),
                elapsed_seconds=round(time.monotonic() - started, 2),
            )
        except BatchPaused as error:
            reason = str(error)
            if reason.startswith("Commons API "):
                checkpoint = dict(previous or route)
                checkpoint["error"] = reason
                checkpoint["deferred_at"] = time.time()
                save(outpath, checkpoint)
                save(pending, {"id": route["id"], "reason": reason})
            print(f"{route['id']} remains queued: {reason}", flush=True)
            break
        except Exception as e:
            result["error"] = str(e)
        if any(result.get(key) for key in ("error", "search_errors", "fallback_error")):
            result["deferred_at"] = time.time()
        save(outpath, result)
        if route["id"] == deferred:
            pending.unlink(missing_ok=True)
        save(ROOT / "request_metrics.json", METRICS)
        print(
            f"{i}/{len(sample)} {route['id']} candidates={result.get('candidate_count', 0)} {result.get('error', '')}",
            flush=True,
        )
    report()


def report():
    s = json.loads((ROOT / "sample.json").read_text())
    results = []
    for r in s["sample"]:
        p = ROOT / "results" / f"{r['id']}.json"
        results.append(
            json.loads(p.read_text()) if p.exists() else dict(r, pending=True)
        )
    for r in results:
        for p in r.get("candidates", []):
            p["trail_category_hints"] = [
                c
                for c in p.get("categories", [])
                if re.search(
                    r"trail|footpath|hiking|sendero|Category:GR[ _-]?\d|Category:PR[ _-]",
                    c,
                    re.I,
                )
            ]
    metrics = (
        json.loads((ROOT / "request_metrics.json").read_text())
        if (ROOT / "request_metrics.json").exists()
        else []
    )

    def stats(rs):
        completed = [r for r in rs if not r.get("pending") and not r.get("error")]
        return {
            "sampled": len(rs),
            "fully_searched": sum(
                not r.get("search_errors") and not r.get("fallback_error")
                for r in completed
            ),
            "fully_searched_one_candidate": sum(
                not r.get("search_errors")
                and not r.get("fallback_error")
                and r.get("candidate_count", 0) >= 1
                for r in completed
            ),
            "fully_searched_two_candidates": sum(
                not r.get("search_errors")
                and not r.get("fallback_error")
                and r.get("candidate_count", 0) >= 2
                for r in completed
            ),
            "zero_candidates_with_search_errors": sum(
                not r.get("candidate_count")
                and bool(r.get("search_errors") or r.get("fallback_error"))
                for r in completed
            ),
            "completed": len(completed),
            "partial_searches": sum(bool(r.get("search_errors")) for r in completed),
            "failed": sum(bool(r.get("error")) for r in rs),
            "one_candidate": sum(r.get("candidate_count", 0) >= 1 for r in completed),
            "two_candidates": sum(r.get("candidate_count", 0) >= 2 for r in completed),
            "landscape_candidate": sum(
                any(p["role"] == "landscape" for p in r.get("candidates", []))
                for r in completed
            ),
            "settlement_candidate": sum(
                any(p.get("settlement_candidate") for p in r.get("candidates", []))
                for r in completed
            ),
            "direct_trail_category_hint": sum(
                any(p.get("trail_category_hints") for p in r.get("candidates", []))
                for r in completed
            ),
            "fallback_errors": sum(bool(r.get("fallback_error")) for r in completed),
            "fallback_used": sum(r.get("fallback_used", False) for r in completed),
            "unverified_images": sum(
                len(r.get("unverified_candidates", [])) for r in completed
            ),
            "rejected_images": sum(len(r.get("rejected", [])) for r in completed),
        }

    summary = {
        "seed": s["seed"],
        "population": s["population"],
        "total": stats(results),
        "random": stats([r for r in results if r["cohort"] == "random"]),
        "supplement": stats([r for r in results if r["cohort"] == "supplement"]),
        "by_community": {
            c: stats([r for r in results if r["community"] == c])
            for c in sorted({r["community"] for r in results})
        },
        "by_island_group": {
            c: stats([r for r in results if r["island_group"] == c])
            for c in sorted({r["island_group"] for r in results})
        },
        "api": {
            "attempts_recorded": len(metrics),
            "http_429": sum(m["status"] == 429 for m in metrics),
            "median_seconds": round(
                statistics.median([m["seconds"] for m in metrics]), 3
            )
            if metrics
            else None,
        },
        "note": "Automated geographically plausible candidates, not human-approved photo coverage. Name-only results without coordinates are held for review.",
    }
    save(ROOT / "summary.json", summary)
    save(ROOT / "results.json", results)
    with (ROOT / "coverage.csv").open("w") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "id",
                "name",
                "cohort",
                "community",
                "province",
                "island_group",
                "nearest_settlement",
                "settlement_distance_m",
                "settlement_population",
                "candidate_count",
                "landscape_candidates",
                "settlement_candidates",
                "unverified",
                "error",
            ]
        )
        for r in results:
            v = r.get("nearest_settlement") or {}
            ps = r.get("candidates", [])
            writer.writerow(
                [
                    r["id"],
                    r["name"],
                    r["cohort"],
                    r["community"],
                    r["province"],
                    r["island_group"],
                    v.get("name"),
                    v.get("distance_m"),
                    v.get("population"),
                    r.get("candidate_count", 0),
                    sum(p.get("role") == "landscape" for p in ps),
                    sum(bool(p.get("settlement_candidate")) for p in ps),
                    len(r.get("unverified_candidates", [])),
                    r.get("error", ""),
                ]
            )
    print(json.dumps(summary["total"]), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["prepare", "run", "report"])
    parser.add_argument(
        "--repo", type=Path, default=Path(__file__).resolve().parents[2]
    )
    parser.add_argument("--limit", type=int)
    parser.add_argument("--retry-partial", action="store_true")
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--tracks", type=Path, help="Gzipped GeoJSON with id and nombre properties")
    args = parser.parse_args()
    if args.command == "prepare":
        prepare(args.repo, args.full, args.tracks)
    elif args.command == "run":
        run(args.limit)
    else:
        report()
