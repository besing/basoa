# Trail photo ingestion

Run from the repository root with the project's Python environment. Install
`scripts/trail_photos/requirements.txt` into that environment. Working files live
in `.local/trail-photos` by default. Set `BASOA_PHOTO_WORK` to use another directory.

1. Run `python scripts/trail_photos/discover.py prepare` to create the fixed
   200-track pilot manifest. Add `--full` when preparing the nationwide run.
2. Run `python scripts/trail_photos/discover.py run --limit 50` for the
   next 50 pending tracks. Completed tracks are skipped. Missing results and
   results with failed search stages are automatically retried on the next run.
   Leave discovery and processing in separate, non-overlapping runs.
3. Run `python scripts/trail_photos/process.py` to create the gallery,
   `processed.json` and `selections.json`. The job requests Commons renditions
   large enough for a 1,000-pixel shorter side, then encodes local WebP files.
   Install `open-clip-torch` in the processing environment and use the ViT-B/32 LAION weights
   at `openclip-model/model.safetensors` in the work directory. The worker ranks
   geographically eligible candidates and checks up to four per route locally.
   Only photos marked Prefer are selected. Each visual decision is cached by image
   checksum and policy version. Update `VISUAL_POLICY` when changing the model or rules.
   Run `visual_pilot.py` in the same environment to score existing processed photos.
4. With boto3 installed and S3 credentials configured, run
   `python scripts/trail_photos/upload.py .local/trail-photos/selections.json --bucket BUCKET --prefix photos`.
   Add `--apply` to upload. Set `BASOA_PHOTO_S3_ENDPOINT` if required.
5. Apply staging migrations, then run
   `python manage.py import_outing_photos .local/trail-photos/processed.json .local/trail-photos/selections.json --media-base https://MEDIA_HOST/photos`.
   Add `--apply` to verify served checksums and install the selections.

The gallery is diagnostic. The generated selection manifest drives upload and import.

After HTTP 429 on media downloads the run finishes with cached files. Resume by
running processing again after the rate limit clears.


Each invocation has a 200-request API budget and a six-second interval between
uncached API requests. Media downloads have a separate 200-request budget and a two-second interval. A timeout,
429 or retryable server error writes the affected phase's cooldown to disk. The
cooldown is at least one minute and honors longer Retry-After values. Resume with
the same work directory. Successful cache entries and WebP files are reused.
`media-pending.json` lists unfinished tracks after processing. Tracks with
transient discovery or download failures stay out of the import manifest until
they finish. Set `BASOA_PHOTO_USER_AGENT` to identify the project and its contact.

Discovery shares geographic queries between nearby tracks and filters the
results back to each track's requested radius. If the shared query reaches its
result cap, discovery uses the exact location. Metadata is cached per Commons
page, and rendition URLs per file revision and requested width. A track paused
by a Commons search-backend error goes to the end of the next batch order.

### Serve the gallery locally with Docker

With the processed files in `.local/trail-photos`, start the stack with
`docker compose up -d`. The backend serves the mounted WebPs in debug mode.
With the default backend port, import the selections into the local database:

```sh
docker compose exec backend python manage.py import_outing_photos \
  .local/trail-photos/processed.json .local/trail-photos/selections.json \
  --local --media-base http://127.0.0.1:8000/photos --apply
```

The importer verifies the files over HTTP before saving the gallery URLs.
Open `http://localhost:4321/outings/2913/` to view the pilot gallery.

### Optional offline Commons discovery

Build the index once from the official compressed geo-tags dump. The builder
streams the SQL data without executing it or expanding the entire dump on disk.

```sh
python scripts/trail_photos/offline_geo.py .local/trail-photos/commons-geo-tags.sql.gz .local/trail-photos/commons-geo.sqlite
BASOA_COMMONS_GEO_INDEX="$PWD/.local/trail-photos/commons-geo.sqlite" python scripts/trail_photos/discover.py run --limit 50
```

With the index enabled, discovery uses local coordinates for nearby candidates
and batches Commons page lookups to resolve titles and confirm file namespace.
Named highlights can match local file titles. The offline mode skips live
full-text search, so imagery without coordinates may be missed. File metadata
and downloads still use Commons, with the same request budgets and cooldowns.
The index is a snapshot and needs an explicit rebuild when refreshed.
