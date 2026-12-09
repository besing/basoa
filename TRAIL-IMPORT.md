# Adding a trail source

Create a reviewed release for each source snapshot. Keep the source files, review decisions and generated assets together so the same release can be tested locally and applied in production.

## Local checklist

- [ ] **Inventory the source.** Record the publisher, snapshot date, reuse terms and attribution for tracks, elevation and media. Reconcile every upstream record as published, equivalent to an existing trail, or withheld with a reason. Check that published routes are official, waymarked and intended for walking or shared use.
- [ ] **Review IDs and geometry.** Use stable source IDs. Check for duplicate IDs, overlapping walks, reversed tracks, misplaced starts and genuine gaps. Preserve the existing outing and URL for reviewed equivalents. Accept official Y-shaped trails as multipart geometry with the branches intact. Verify the junction and the published start, and check that the map, preview and GPX retain each branch. The outing sync labels a track circular if a connected finish is less than 500 m from the trailhead, or if the track loops back to it. Otherwise it labels the track linear. Verify this classification before publishing. See the [source preparation and overlap workflow](assets/data/trail-networks/README.md).
- [ ] **Validate elevation.** Prefer licensed publisher elevations that align with the imported geometry. Use the documented DEM workflow for missing or invalid coverage. Require one finite height per point across every segment and branch. Check plausible ranges and grades, visible spikes, ascent/descent, and consistency between the profile and GPX. Preserve elevation attribution and record corrections or withheld routes.
- [ ] **Apply schema changes and import locally.** Run `python manage.py migrate --noinput` before using importers that depend on the new schema. For additional networks, dry-run `python manage.py import_trail_network NETWORK SNAPSHOT --review REVIEW --overlaps OVERLAPS --dry-run`, check the counts, then repeat without `--dry-run`. The network importer syncs the affected outings. For FEDME, follow the [existing catalogue setup](README.local.md). Verify repeat runs preserve outing IDs and avoid duplicate records.
- [ ] **Check public transport.** Run the NAP timetable match after outing geometry is final. Check new and geometry-changed outings and review sample stops, modes and links. Export the transport snapshot with `import_public_transport --output`, then validate it with `load_public_transport SNAPSHOT --dry-run`. See [local transport setup](README.local.md#public-transport-proximity).
- [ ] **Check photos.** Review geographic relevance, image quality, reuse rights and credits. Record routes with no eligible photo. Publish approved media and validate the metadata import before applying it. See the [photo ingestion workflow](scripts/trail_photos/README.md).
- [ ] **Generate trail thumbnail SVGs.** Generate one 120 × 80 SVG per new or geometry-changed canonical track from the full source geometry, using the approved closer-radius detail of about 4–6 m. Preserve multipart geometry and the start marker. Include the SVGs in the release and spot-check short, long, circular and branched routes. Run `python manage.py generate_trail_thumbnails OUTPUT_DIRECTORY` for the whole catalogue. Repeat `--source-id SOURCE_ID` for a targeted build. The generated JSON manifest maps stable source IDs to content-addressed SVG files. Use a fresh release directory for a full build. Publish the reviewed full build with the [thumbnail uploader](README.md#publishing-trail-previews).
- [ ] **Test the release.** Record expected created, updated, equivalent and withheld counts. Spot-check nationwide and name search, map geometry and trailheads, route detail, GPX, elevation, transport, photos and thumbnails. Include a short trail, a branched trail and a revised existing outing. Check production-facing links and attribution.

For local trail cards, generate a full build into `frontend/public/trail-thumbnails` before opening the app. Astro serves its manifest and SVGs from that directory. Cards fall back to the overview geometry when a generated thumbnail is unavailable.

## Production data updates

Keep the compressed network snapshots in the catalogue release bundle. Include the matching `.review.json` files and a `SHA256SUMS` file. The reviewed metadata and preparation scripts can be tracked in Git.

To rehearse a full import in a disposable database, extract the bundle, verify its checksums and run:

```sh
python manage.py bootstrap_catalogue --trail-networks-dir PATH_TO_EXTRACTED_BUNDLE
```

Without that flag, bootstrap loads the bundled FEDME catalogue. For an existing production catalogue, apply the reviewed snapshots with `import_trail_network` in release order after verifying the schema and recovery point.

The current Render deploy on pushes to `main` runs Django schema migrations at service startup. It does not import catalogue rows or publish media. Adding trails under the existing schema is a data release and usually needs no new migration file.

### Refresh the Spain map overview

Export `/api/v1/outings/?nationwide=true&include=map` from the target catalogue with an unfiltered query. Use the same database that will serve the published routes so the overview has the correct outing IDs.

```sh
python3 scripts/build_spain_overview.py /path/to/nationwide-map-export.json
```

Include the regenerated `frontend/src/assets/spain-overview.json` in the next application build, including when a geometry edit keeps the route count the same. The build hashes the overview URL. If the published count differs from the live catalogue, the map uses the live API until the overview is refreshed.

Automate promotion of the reviewed catalogue release from CI. Use the same versioned inputs as local testing, including a manifest with source versions, checksums, expected counts and explicit withdrawals. Avoid restoring the local database over production because that would also carry local IDs and unrelated records. A release job can update catalogue data by stable source ID, keep existing production outing IDs and URLs, and preserve production accounts, sessions and caches.

Proposed deployment sequence

1. Build the release package locally and attach it to the release commit or CI artifact. CI validates its manifest and exercises the import against a staging database.
2. On a push carrying a new catalogue release, wait for the compatible production schema to be ready and capture a recovery point. Run one publication job at a time using a production credential stored in CI.
3. Validate or upload the versioned photos and SVGs before referencing them. Apply catalogue changes first, then load the checked transport snapshot and approved photo metadata. Verify rollout counts and smoke-test the public pages before recording the release as applied. Make reruns safe and keep the previous release artifacts available for recovery.
4. App-only pushes continue through normal deployment. A source omission never automatically withdraws a published outing. Review withdrawals explicitly and record what happens to their public URLs.

This automation is a proposed workflow. The repository currently has no catalogue publication CI job.
