# Combined Render service

The existing `basoa-web` service is the survivor.
Four Gunicorn threads leave request capacity for liveness during concurrent
map/transport requests; a two-thread constrained run showed health queue starvation. `Dockerfile.combined` runs
Caddy on `$PORT`, Astro on loopback 4321 and Gunicorn on loopback 8000. A Python
PID 1 runs migrations first, forwards shutdown, reaps children and exits if a
required process dies. Local Compose and the separate Dockerfiles remain usable.

`GET /live/` checks both application processes without SQL. Use this endpoint for
Render health checks and the external monitor. `/health/` remains the explicit
PostGIS diagnostic; never use it for routine keep-alive. HEAD is deliberately not
accepted for combined liveness. No self-pinger or scheduled database work runs.

Caddy negotiates gzip for anonymous public output (including API, assets and GPX).
Admin, authenticated requests and cookie-bearing requests are excluded. Caddy
overwrites forwarded protocol with HTTPS because Render terminates TLS. Set
`PUBLIC_SCHEME=http` only for local verification. Django retains Host validation
and secure CSRF/session cookies; list any custom domain in DJANGO_ALLOWED_HOSTS
and its HTTPS origin in DJANGO_CSRF_TRUSTED_ORIGINS.

## Verify locally

Build with `docker build -f Dockerfile.combined -t basoa-combined:test .`.
Run against the local PostGIS database, with `--memory 512m --memory-swap 512m
--cpus 0.1`, a local-only secret, the local database configuration, and
`PUBLIC_SCHEME=http`. Expose only ingress, e.g. `-p 127.0.0.1:18134:10000`.
No hosted credentials are needed for local validation. Runtime uses one Gunicorn
worker with four threads; catalogue/GTFS imports stay local.

Run `python3 scripts/check_combined.py http://127.0.0.1:18134` for ingress,
compression integrity, static files, admin CSRF and a bounded three-visitor run.
Set the local CSRF trusted origin to this URL for the admin check.
Run `python3 scripts/measure_http.py http://127.0.0.1:18134` to record the response
matrix (raw/wire sizes, gzip experiment, timings, counts). It saves no payloads.
Weather deliberately stays disabled during repeatable local load tests; existing
weather success/failure unit tests cover its behavior.

## Response contracts

Search `results` retains the card contract. `map_results` contains every matching
route with geometry, route identity, trailhead, distance, elevation and notices
used by maps/popups. Display simplification does not change PostGIS distance
filters, full tracks, elevations or GPX. The map query selects scalar elevation
summaries instead of fetching source tracks or transport snapshots.

The transport overlay response has a `websites` lookup. Features use
`website_ids` referencing full metadata records in that lookup; names, operators,
verification, booking warnings and per-outing distances are retained. Internal
platform membership remains in source/grouping data but is omitted from public
overlays. Detail-page transport remains compatible with its existing contract.
Generated API types describe the new shapes.

The browser retains one map result set, limited to 8 MiB serialized, for at most
five minutes and never across the Europe/Madrid day boundary. Sorting/card
pagination can reuse geometry. Transport reuse ignores sorting/pagination but
retains all membership filters. Repeated anonymous search/transport JSON is cached for at most 60 seconds,
with eight entries, 3 MiB per response and a 12 MiB total body budget. Keys include
the full PostgreSQL transaction snapshot, all query parameters, content negotiation
and the Madrid date. Catalogue commits change the snapshot and invalidate results;
release restarts also clear the cache. A striped lock coalesces concurrent identical
requests. Cookie/authenticated/HTML/atomic-transaction requests bypass it. The cache
performs one read-only snapshot query on real API visits; it never runs for health
checks. Responses remain private/no-store at HTTP caches. Weather caching is unchanged.

## Controlled rollout

1. Check actual remaining Render hours/bandwidth/build minutes and Neon usage.
   Inspect every free service/preview; do not infer headroom from published quotas.
2. Capture the currently live web/API deploy IDs and settings. Copy the existing
   API secret key, database configuration and provider settings securely to web.
   Preserve the existing secret key. Never paste values into Git or reports.
3. Configure the existing web service: Docker context `.`, Dockerfile
   `./Dockerfile.combined`, command `python deploy/combined.py`, health `/live/`.
   `render.yaml` describes this survivor; do not create a replacement web service.
   Use a reviewed remote Blueprint plan if the service is Blueprint-managed.
4. Deploy the tested revision. Wait until Render reports `live`; verify the
   existing hostname, compression, admin/CSRF/static, search, detail, transport,
   elevation, GPX and database persistence. Keep the old API available until then.
5. Suspend `basoa-api` and turn off its automatic deploy. Removing it from YAML
   alone does not suspend/delete it. Verify suspended status and loopback SSR
   origin; record that it no longer consumes free hours.
6. Configure an external HTTP **GET** monitor for
   `https://basoa-web.onrender.com/live/` at five minutes, expecting 200 and
   `processes: ready`. Enable failure notifications through the monitor account.
   On UptimeRobot's free plan, use **Keyword monitoring**: it sends GET, while
   free HTTP monitoring uses HEAD. Alert when `"processes": "ready"` is absent.
   Keep email alerts enabled and the interval at five minutes. Do not ping the
   homepage or database diagnostic. Do not start the monitor before step 5.
7. Observe idle Neon scale-to-zero and public Render responsiveness, then a real
   database wake on browsing. Check usage at 24–48 hours and after one week.
   Missed pings or platform restarts can still cause cold starts.

## Rollback

Resume the old API first, restore the previous web Dockerfile/context/command,
backend HTTPS origin, and `/frontend-health/`, then redeploy the retained working
web revision. Verify before disabling the combined deployment. Migrations are
unchanged. Budget dual-service hours and pause the external monitor if necessary.
Keep credentials private and preserve catalogue data.

## Local verification result

On 30 November 2026 all 56 Django tests, 13 frontend unit tests, 34 desktop
Playwright tests and two mobile consolidation tests passed. The final combined
image handled 142 mixed requests from three continuous visitors in 90 seconds
under 512 MiB and 0.1 CPU with no errors: p95 7.299 seconds, maximum 14.185
seconds, cgroup memory peak 362.1 MiB, no OOM. Heavy cold searches can still take
seconds on this CPU. The live cutover and external monitoring were subsequently verified as described below.

## Live rollout verified

On 30 November 2026 the combined service went live at
https://basoa.benjaminsinger.de/ . The standalone API is suspended with automatic
deploys off. The existing web service stays on the free plan; its automatic deploys
and Blueprint auto-sync are restored. No additional Render service was created.

Production checks passed for liveness, search, transport, elevation, full track, GPX,
static files and admin CSRF. The image removes Caddy's inherited file capability so
it executes in Render's restricted runtime. Admin responses carry
`private, no-store, no-transform` to prevent edge compression.

A free five-minute UptimeRobot keyword monitor checks the ready process response
using GET and has email alerts enabled. Its initial check reported Up (234 ms).
Neon was observed suspended while liveness still returned 200 in 0.23 seconds.
A subsequent real homepage visit woke the database and rendered 25 route cards
with HTTP 200 in 3.29 seconds. Platform restarts or missed monitor checks can still
cause cold starts; later usage reviews remain manual.
