"""Process discovered Commons originals and write a review gallery and manifest."""

import argparse
from hashlib import sha256
from html import escape
import io
import json
import re
from pathlib import Path
import tempfile
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

from PIL import Image, ImageCms, ImageOps

from discover import MAX_ROUTE_CANDIDATES, ROOT, UA, BatchPaused, RequestBudget, api, save

MEDIA_BUDGET = RequestBudget("media", interval=2)

MAX_INPUT = 50_000_000
Image.MAX_IMAGE_PIXELS = 60_000_000
WEBP_QUALITY = 68
RECIPE = f"webp-q{WEBP_QUALITY}-short1000-v1"


def check_url(url):
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.netloc not in {"upload.wikimedia.org", "thumb.wikimedia.org"}:
        raise ValueError("Expected a Wikimedia media URL")


class WikimediaRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def encode(original, output):
    with Image.open(original, formats=["JPEG", "PNG", "WEBP", "TIFF"]) as source:
        if source.width * source.height > Image.MAX_IMAGE_PIXELS:
            raise ValueError("Original exceeds the pixel budget")
        if getattr(source, "n_frames", 1) != 1 or min(source.size) < 1000:
            raise ValueError(
                "Expected a single photograph with a 1,000 px shorter side"
            )
        capture_date = source.getexif().get_ifd(34665).get(36867)
        upright = ImageOps.exif_transpose(source)
        profile = upright.info.get("icc_profile")
        if profile:
            upright = ImageCms.profileToProfile(
                upright,
                ImageCms.getOpenProfile(io.BytesIO(profile)),
                ImageCms.createProfile("sRGB"),
                outputMode="RGB",
            )
        elif upright.mode in {"RGB", "L"}:
            upright = upright.convert("RGB")
        else:
            raise ValueError("Unsupported untagged colour mode")
        scale = 1000 / min(upright.size)
        size = tuple(round(edge * scale) for edge in upright.size)
        if size != upright.size:
            upright = upright.resize(size, Image.Resampling.LANCZOS)
        upright.save(output, format="WEBP", quality=WEBP_QUALITY, method=6)
    with Image.open(output, formats=["WEBP"]) as verified:
        verified.load()
        if verified.size != size or min(verified.size) != 1000:
            raise ValueError("Invalid processed geometry")
    if capture_date:
        capture_date = str(capture_date)[:10].replace(":", "-")
    return {
        "width": size[0],
        "height": size[1],
        "bytes": output.stat().st_size,
        "capture_date": capture_date,
    }


def rendition_width(width, height):
    required = (1000 * width + min(width, height) - 1) // min(width, height)
    return next((size for size in (1280, 1920, 3840) if size >= required), required)


def get_renditions(candidates):
    from collections import defaultdict

    groups = defaultdict(dict)
    cache = ROOT / "cache" / "renditions"
    cache.mkdir(parents=True, exist_ok=True)
    urls = {}
    for photo in candidates:
        page_id, revision = photo["pageid"], photo["revision"]
        width = rendition_width(photo["width"], photo["height"])
        path = cache / f"{asset_key(page_id, revision)}-{width}.json"
        if path.exists():
            urls[page_id, revision] = json.loads(path.read_text())
        else:
            groups[width][page_id] = revision
    for width, revisions in sorted(groups.items()):
        ids = sorted(revisions)
        for offset in range(0, len(ids), 40):
            result = api({"pageids": "|".join(map(str, ids[offset:offset + 40])),
                          "prop": "imageinfo", "iiprop": "url|size|sha1", "iiurlwidth": width})
            for page in result.get("query", {}).get("pages", {}).values():
                info = (page.get("imageinfo") or [{}])[0]
                revision = info.get("sha1")
                if not revision or revision != revisions.get(page.get("pageid")):
                    continue
                if min(info.get("thumbwidth", 0), info.get("thumbheight", 0)) >= 1000:
                    urls[page["pageid"], revision] = info["thumburl"]
                elif not info.get("thumburl") and info.get("size", MAX_INPUT) <= 1_000_000:
                    urls[page["pageid"], revision] = info["url"]
                url = urls.get((page["pageid"], revision))
                if url:
                    save(cache / f"{asset_key(page['pageid'], revision)}-{width}.json", url)
    return urls


def eligible(photo):
    metadata = " ".join([photo["title"], photo.get("description", ""), *photo.get("categories", [])])
    if re.search(
        r"\b(contenedor(?: de tapones| solidario)|collection bin|cartel luminoso)\b"
        r"|inaturalist\.org/observations/",
        metadata, re.I,
    ):
        return False
    return (min(photo["width"], photo["height"]) >= 1000 and photo.get("author")
            and photo.get("revision") and not re.search(
                r"\b(portraits?|selfies?|posed groups?|retratos?|press conferences?|award ceremon(?:y|ies))\b",
                metadata, re.I))


def rank(photo):
    featured = any(category.startswith(("Category:Featured pictures", "Category:Quality images",
                                        "Category:Valued images")) for category in photo.get("categories", []))
    score = photo.get("score", 0)
    return (photo.get("discovery") == "highlight", round(score), featured, score)


def asset_key(page_id, revision):
    return sha256(f"{page_id}:{revision}:{RECIPE}".encode()).hexdigest()


def needs_rendition(photo, objects):
    output = objects / f"{asset_key(photo['pageid'], photo['revision'])}.webp"
    record = output.with_suffix(".json")
    return not (output.exists() and record.exists()
                and sha256(output.read_bytes()).hexdigest() == json.loads(record.read_text())["sha256"])


def process(candidate, objects, *, download_url=None):
    original = candidate["original"]
    check_url(original)
    revision = candidate.get("revision")
    if not revision:
        raise ValueError("Missing source revision")
    asset_id = asset_key(candidate["pageid"], revision)
    output = objects / f"{asset_id}.webp"
    record = output.with_suffix(".json")
    if output.exists() and record.exists():
        info = json.loads(record.read_text())
        if sha256(output.read_bytes()).hexdigest() == info["sha256"]:
            return info
    if not download_url:
        return None
    check_url(download_url)
    MEDIA_BUDGET.before_request()
    opener = build_opener(WikimediaRedirect())
    with tempfile.TemporaryDirectory(dir=objects) as directory:
        source_path = Path(directory) / "original"
        source_digest = sha256()
        with opener.open(
            Request(download_url, headers={"User-Agent": UA}), timeout=30
        ) as response:
            with source_path.open("wb") as stream:
                size = 0
                for chunk in iter(lambda: response.read(65536), b""):
                    size += len(chunk)
                    if size > MAX_INPUT:
                        raise ValueError("Original exceeds the download budget")
                    source_digest.update(chunk)
                    stream.write(chunk)
        prepared = Path(directory) / "image.webp"
        info = encode(source_path, prepared)
        metadata_date = candidate.get("capture_date", "")
        if (
            re.fullmatch(r"\d{4}(?:-\d{2}(?:-\d{2})?)?", metadata_date or "")
            and not info["capture_date"]
        ):
            info["capture_date"] = metadata_date
        info.update(
            key=output.name,
            sha256=sha256(prepared.read_bytes()).hexdigest(),
            input_sha256=source_digest.hexdigest(),
            input_url=download_url,
            input_bytes=size,
        )
        prepared.replace(output)
    save(record, info)
    return info


def gallery(routes, root):
    sections = []
    for route in routes:
        cards = []
        for photo in route["photos"]:
            key = escape(photo["key"])
            source = escape(photo["url"], quote=True)
            credit = escape(f"{photo['author']} · {photo['license']}")
            title = escape(photo["title"])
            date = escape(str(photo.get("capture_date") or ""))
            cards.append(
                f'<figure><img loading="lazy" src="objects/{key}" alt="{title}">'
                f'<figcaption><a href="{source}">{title}</a><br>{credit}'
                f"<br>{date}<br>{photo['width']} × {photo['height']}"
                "</figcaption></figure>"
            )
        status = escape(route["status"])
        sections.append(
            f'<section data-id="{escape(route["id"])}"><h2>{escape(route["name"])}</h2>'
            f"<p>{status}</p><div>{''.join(cards)}</div></section>"
        )
    (root / "review.html").write_text(
        '<!doctype html><meta charset="utf-8"><title>Basoa photo pilot</title>'
        "<style>body{font:16px system-ui;max-width:75rem;margin:2rem auto;padding:0 1rem}"
        "section>div{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:1rem}"
        "figure{margin:0}img{width:100%;height:auto}button{position:sticky;top:0;padding:1rem}</style>"
        "<h1>Basoa photo pilot</h1><p>Automatically selected Commons photos. "
        "No review is required. The pipeline generates selections.json automatically.</p>"
        + "".join(sections),
        encoding="utf-8",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--cached-only", action="store_true")
    args = parser.parse_args()
    from visual_pilot import VISUAL_POLICY, VisualScorer

    scorer = VisualScorer(ROOT)
    visual_cache = ROOT / "cache" / "visual" / VISUAL_POLICY
    visual_cache.mkdir(parents=True, exist_ok=True)
    sample = json.loads((ROOT / "sample.json").read_text())["sample"]
    objects = ROOT / "objects"
    objects.mkdir(exist_ok=True)
    routes = []
    downloads_paused = args.cached_only
    sample = sample[:args.limit]
    results = {}
    for route in sample:
        path = ROOT / "results" / f"{route['id']}.json"
        results[route["id"]] = json.loads(path.read_text()) if path.exists() else {}
    candidates_by_route = {
        route_id: sorted(
            (photo for photo in data.get("candidates", []) if eligible(photo)),
            key=rank,
            reverse=True,
        )[:MAX_ROUTE_CANDIDATES]
        for route_id, data in results.items()
    }
    urls = {}
    if not downloads_paused:
        try:
            urls = get_renditions(photo for candidates in candidates_by_route.values()
                                  for photo in candidates
                                  if needs_rendition(photo, objects))
        except (OSError, RuntimeError, ValueError) as error:
            print(f"Rendition lookup stopped: {error}", flush=True)
            downloads_paused = True
    for route in sample:
        data = results[route["id"]]
        entry = {"id": route["id"], "name": route["name"], "photos": [], "errors": []}
        missing_after_pause = False
        for candidate in candidates_by_route[route["id"]]:
            try:
                key = candidate["pageid"], candidate["revision"]
                info = process(candidate, objects, download_url=None if downloads_paused else urls.get(key))
                if not info:
                    missing_after_pause |= downloads_paused
                    continue
                cache_file = visual_cache / f"{info['sha256']}.json"
                if cache_file.exists():
                    decision = json.loads(cache_file.read_text())
                else:
                    decision, = scorer.score([objects / info["key"]])
                    save(cache_file, decision)
                if decision["decision"] == "prefer":
                    entry["photos"].append(dict(candidate, **info, visual_label=decision["reason"]))
            except BatchPaused as error:
                missing_after_pause = True
                downloads_paused = True
                entry["errors"].append(str(error))
            except (URLError, TimeoutError) as error:
                entry["errors"].append(f"{candidate['title']}: {error}")
                if not isinstance(error, HTTPError) or error.code in {429, 500, 502, 503, 504}:
                    missing_after_pause = True
                    try:
                        MEDIA_BUDGET.defer(error, error.headers.get("Retry-After") if isinstance(error, HTTPError) else None)
                    except BatchPaused as paused:
                        downloads_paused = True
                        print(str(paused), flush=True)
            except (
                OSError,
                ValueError,
                KeyError,
                Image.DecompressionBombError,
                ImageCms.PyCMSError,
            ) as error:
                entry["errors"].append(f"{candidate['title']}: {error}")
        entry["photos"].sort(
            key=lambda photo: (photo.get("discovery") == "highlight", photo["visual_label"] == "landscape"),
            reverse=True,
        )
        entry["status"] = (
            f"{len(entry['photos'])} processed · {len(entry['errors'])} processing errors"
            if data and not data.get("error")
            else "Discovery incomplete"
        )
        pending = (
            not data or any(data.get(key) for key in ("error", "search_errors", "fallback_error"))
            or missing_after_pause
        )
        entry["pending"] = pending
        if pending:
            entry["status"] += " · queued for retry"
        routes.append(entry)
        print(route["id"], entry["status"], flush=True)
    save(ROOT / "processed.json", routes)
    save(ROOT / "media-pending.json", [route["id"] for route in routes if route["pending"]])
    save(ROOT / "selections.json", {route["id"]: [photo["key"] for photo in route["photos"]] for route in routes if not route["pending"]})
    unique = {photo["key"]: photo for route in routes for photo in route["photos"]}
    save(ROOT / "processing-summary.json", {
        "sample_size": len(routes),
        "routes_with_processed_candidates": sum(bool(route["photos"]) for route in routes),
        "unique_images": len(unique),
        "output_bytes": sum(photo["bytes"] for photo in unique.values()),
        "input_bytes": sum(photo.get("input_bytes", photo.get("original_bytes", 0)) for photo in unique.values()),
        "downloads_paused": downloads_paused,
    })
    gallery(routes, ROOT)


if __name__ == "__main__":
    main()
