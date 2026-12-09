"""Validate a generated thumbnail directory and publish it to S3-compatible storage."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re


MANIFEST_NAME = "thumbnails.json"
SVG_FILENAME = re.compile(r"[a-f0-9]{64}\.svg")


def load_release(directory):
    manifest = (directory / MANIFEST_NAME).read_bytes()
    entries = json.loads(manifest)
    if not isinstance(entries, dict) or not entries:
        raise ValueError("Expected a nonempty thumbnails.json object.")
    if any(not isinstance(name, str) or not SVG_FILENAME.fullmatch(name) for name in entries.values()):
        raise ValueError("The manifest must reference content-addressed SVG filenames.")

    objects = {}
    for name in sorted(set(entries.values())):
        content = (directory / name).read_bytes()
        if sha256(content).hexdigest() != name.removesuffix(".svg"):
            raise ValueError(f"SVG checksum mismatch: {name}")
        objects[name] = content
    return manifest, objects, len(entries)


def publish(storage, bucket, prefix, manifest, objects):
    prefix = prefix.strip("/")
    if prefix:
        prefix += "/"
    for name, content in objects.items():
        storage.put_object(
            Bucket=bucket,
            Key=prefix + name,
            Body=content,
            ContentType="image/svg+xml",
            CacheControl="public, max-age=31536000, immutable",
        )
    storage.put_object(
        Bucket=bucket,
        Key=prefix + MANIFEST_NAME,
        Body=manifest,
        ContentType="application/json",
        CacheControl="no-cache",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="Full output of generate_trail_thumbnails.")
    parser.add_argument("--bucket", help="Destination bucket (required with --apply).")
    parser.add_argument("--prefix", default="trail-thumbnails")
    parser.add_argument("--apply", action="store_true", help="Upload SVGs, then replace the public manifest.")
    args = parser.parse_args()
    if args.apply and not args.bucket:
        parser.error("--apply requires --bucket")
    try:
        manifest, objects, trail_count = load_release(args.directory)
    except (OSError, ValueError) as error:
        parser.error(str(error))

    if args.apply:
        import boto3

        storage = boto3.client(
            "s3",
            endpoint_url=os.getenv("BASOA_THUMBNAIL_S3_ENDPOINT") or os.getenv("BASOA_PHOTO_S3_ENDPOINT") or None,
        )
        publish(storage, args.bucket, args.prefix, manifest, objects)
    verb = "Published" if args.apply else "Validated"
    print(f"{verb} {len(objects)} SVGs for {trail_count} trails.")


if __name__ == "__main__":
    main()
