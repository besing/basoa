"""Upload reviewed WebP files to an S3-compatible media bucket."""

import argparse
from hashlib import sha256
import json
import os

from discover import ROOT


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("approvals")
    parser.add_argument("--bucket", required=True)
    parser.add_argument("--prefix", default="")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    with open(args.approvals) as stream:
        approvals = json.load(stream)
    manifest = json.loads((ROOT / "processed.json").read_text())
    routes = {
        route["id"]: {photo["key"]: photo for photo in route["photos"]}
        for route in manifest
    }
    selected = {}
    for route_id, keys in approvals.items():
        if len(keys) > 4:
            parser.error(f"Too many photos for {route_id}")
        for key in keys:
            photo = routes.get(route_id, {}).get(key)
            if not photo:
                parser.error(f"Unknown candidate for {route_id}: {key}")
            selected[key] = photo
    if args.apply:
        import boto3

        storage = boto3.client(
            "s3", endpoint_url=os.environ.get("BASOA_PHOTO_S3_ENDPOINT")
        )
    for key, photo in selected.items():
        local = ROOT / "objects" / key
        if sha256(local.read_bytes()).hexdigest() != photo["sha256"]:
            parser.error(f"Processed file checksum mismatch: {key}")
        object_key = "/".join(filter(None, (args.prefix.strip("/"), key)))
        if args.apply:
            storage.upload_file(
                str(local),
                args.bucket,
                object_key,
                ExtraArgs={
                    "ContentType": "image/webp",
                    "CacheControl": "public, max-age=31536000, immutable",
                    "Metadata": {"sha256": photo["sha256"]},
                },
            )
    print(
        f"{'Uploaded' if args.apply else 'Validated'} {len(selected)} unique reviewed files"
    )


if __name__ == "__main__":
    main()
