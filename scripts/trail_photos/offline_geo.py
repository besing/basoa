"""Build a local Commons coordinate index from the geo_tags SQL dump."""
import argparse
from contextlib import closing
import gzip
import re
import sqlite3
from pathlib import Path

# Consume whole SQL tuples, including quoted names containing commas or parentheses.
ROW = re.compile(rb"\((?:[^()'\\]|'(?:[^'\\]|\\.)*')*\)")
PREFIX = re.compile(rb"\(\d+,(\d+),'earth',\d+,(-?[\d.]+),(-?[\d.]+),")
# Iberia plus the bordering areas and the Canary Islands.
REGIONS = ((35.5, 44.5, -10.0, 5.2), (26.5, 30.0, -19.0, -12.0))


def coordinates(source):
    columns = []
    schema = False
    in_insert = False
    for line in source:
        if line.startswith(b"CREATE TABLE `geo_tags`"):
            schema = True
        elif schema and line.startswith(b"  `"):
            columns.append(line.split(b"`", 2)[1])
        elif schema and line.startswith(b")"):
            schema = False
        if line.startswith(b"INSERT INTO `geo_tags` VALUES"):
            if columns[:6] != [b"gt_id", b"gt_page_id", b"gt_globe", b"gt_primary", b"gt_lat", b"gt_lon"]:
                raise ValueError("Unexpected Commons geo_tags schema")
            in_insert = True
            line = line.partition(b" VALUES")[2]
        if in_insert:
            # Current dumps place one tuple per line. Keep the general
            # parser for compact inserts and quoted tuple-like text.
            if line.startswith(b"(") and (
                (line.endswith(b"),\n") and line.count(b"),") == 1)
                or (line.endswith(b");\n") and b")," not in line)
            ):
                rows = (line,)
            else:
                rows = (row[0] for row in ROW.finditer(line))
            for row in rows:
                match = PREFIX.match(row)
                if match is None:
                    continue
                page, latitude, longitude = match.groups()
                lat, lon = float(latitude), float(longitude)
                if any(s <= lat <= n and w <= lon <= e for s, n, w, e in REGIONS):
                    yield int(page), lat, lon
            if line.rstrip().endswith(b";"):
                in_insert = False
    if not columns or in_insert:
        raise ValueError("Missing or incomplete Commons dump")


def build(dump, output):
    temporary = output.with_suffix(output.suffix + ".building")
    temporary.unlink(missing_ok=True)
    try:
        with closing(sqlite3.connect(temporary)) as db, db, gzip.open(dump, "rb") as source:
            db.execute("CREATE TABLE coordinates (pageid INTEGER, lat REAL, lon REAL)")
            db.executemany("INSERT INTO coordinates VALUES (?, ?, ?)", coordinates(source))
            db.execute("CREATE INDEX location ON coordinates(lat, lon)")
            count = db.execute("SELECT COUNT(*) FROM coordinates").fetchone()[0]
            if not count:
                raise ValueError("No Iberian or Canary Islands geo-tags found")
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dump", type=Path)
    parser.add_argument("index", type=Path)
    args = parser.parse_args()
    print(f"Indexed {build(args.dump, args.index):,} coordinates in {args.index}")


if __name__ == "__main__":
    main()
