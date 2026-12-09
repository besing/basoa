"""Enumerate every entry in the public FFE route index and extract route-sheet facts."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from html import unescape
import json
from pathlib import Path
import re
from urllib.parse import quote, urljoin
from urllib.request import urlopen


INDEX = "https://viasverdes.com/itinerarios/"
ROWS = re.compile(r"<tr\b[^>]*>(.*?)</tr>", re.S | re.I)
CELLS = re.compile(r"<td\b[^>]*>(.*?)</td>", re.S | re.I)
COORDINATES = re.compile(r"(-?\d{1,2}\.\d+)\s*[,;]\s*(-?\d{1,2}\.\d+)")


def plain(markup):
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", markup)).split())


def fetch(url):
    for attempt in range(3):
        try:
            with urlopen(quote(url, safe=":/?&=%+#"), timeout=20) as response:
                return response.read().decode(response.headers.get_content_charset() or "latin-1", errors="replace")
        except OSError:
            if attempt == 2:
                raise


def index_page(page):
    markup = fetch(f"{INDEX}index.asp?Cat1=&Cat2=&item=&page={page}")
    pagination = re.search(r"Página\s+(\d+)\s+de\s+(\d+)\s*Total itinerarios:\s*(\d+)", plain(markup), re.I)
    if not pagination or int(pagination[1]) != page:
        raise ValueError(f"Unable to confirm FFE page {page}.")
    entries = []
    for row in ROWS.findall(markup):
        # The index includes each stable catalogue ID as a commented cell.
        identifier = re.search(r"<!--\s*<td>(\d+)</td>\s*-->", row)
        cells = CELLS.findall(re.sub(r"<!--.*?-->", "", row, flags=re.S))
        if not identifier or len(cells) != 4:
            continue
        link = re.search(r'href="([^"]+)"', cells[2], re.I)
        entries.append(dict(id=identifier[1], province=plain(cells[1]), name=plain(cells[2]),
                            listed_length=plain(cells[3]), url=urljoin(INDEX, unescape(link[1]))))
    return int(pagination[2]), int(pagination[3]), entries


def route_sheet(entry):
    try:
        markup = fetch(entry["url"])
    except OSError as error:
        return {**entry, "sheet_error": str(error)}
    fields = {}
    for row in ROWS.findall(markup):
        cells = CELLS.findall(row)
        if len(cells) != 2:
            continue
        icon = re.search(r'ico_(ciclistas|terreno|inicio|fin|longitud)\.png', cells[0], re.I)
        if icon:
            fields.setdefault(icon[1].lower(), []).append(plain(cells[1]))
    for key in ("inicio", "fin"):
        if match := COORDINATES.search(" ".join(fields.get(key, []))):
            fields[key] = [float(match[2]), float(match[1])]
    return {**entry, "fields": fields}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    pages, total, entries = index_page(1)
    with ThreadPoolExecutor(max_workers=6) as pool:
        for page_count, page_total, rows in pool.map(index_page, range(2, pages + 1)):
            if (page_count, page_total) != (pages, total):
                raise ValueError("The catalogue changed during pagination. Retry the full inventory.")
            entries.extend(rows)
        if len(entries) != total or len({row["id"] for row in entries}) != total:
            raise ValueError(f"FFE advertised {total} unique entries and the scan extracted {len(entries)} rows.")
        print(f"Verified {total} itineraries across {pages} pages", flush=True)
        inventory = list(pool.map(route_sheet, entries))
    args.output.write_text(json.dumps(inventory, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Fetched {sum('fields' in row for row in inventory)}/{total} route sheets", flush=True)


if __name__ == "__main__":
    main()
