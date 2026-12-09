"""Build the static Spain overview from an unfiltered nationwide map API export."""

import argparse
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("export", type=Path)
    args = parser.parse_args()
    source = json.loads(args.export.read_text())
    records = source["map_results"]
    parameters = source["parameters"]
    if (
        not parameters["nationwide"]
        or parameters.get("trail_query")
        or parameters.get("circular_only")
        or parameters.get("public_transport_only")
        or any(key.startswith(("min_", "max_")) for key in parameters)
        or not records
        or len(records) != source["count"]
    ):
        parser.error("Expected a complete unfiltered nationwide map API export.")

    fields = ("id", "category", "name", "trailhead", "geometry")
    features = []
    for record in records:
        feature = {field: record[field] for field in fields}
        # Five decimals preserve roughly metre-level precision for the overview.
        feature["geometry"]["coordinates"] = [
            [[round(value, 5) for value in point[:2]] for point in line]
            for line in feature["geometry"]["coordinates"]
        ]
        features.append(feature)
    overview = {"count": len(features), "map_results": features}
    destination = Path(__file__).resolve().parents[1] / "frontend/src/assets/spain-overview.json"
    destination.write_text(json.dumps(overview, ensure_ascii=False, separators=(",", ":")) + "\n")


if __name__ == "__main__":
    main()
