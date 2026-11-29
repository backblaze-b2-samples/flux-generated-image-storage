<!-- last_verified: 2026-11-29 -->
# Reliability

Reliability expectations and practices for this project.

## Health Checks

- `GET /health` verifies B2 connectivity and returns `healthy` or `degraded`
- Health endpoint is always available, even when B2 is down
- The B2 client bounds connection attempts to 5 seconds, socket reads to 30
  seconds, and standard retries to 3 total attempts. Normal tests mock this
  boundary and deny network access; real connectivity is opt-in through
  `RUN_LIVE_B2_TESTS=1 pnpm test:live:b2`.

## Error Handling

- HTTP handlers return structured error responses with appropriate status codes
- External service failures (B2) are caught and surfaced as 500/503 responses
- No unhandled exceptions leak stack traces to clients
- Uncaught exceptions are converted to a typed JSON 500 (`{"detail": "Internal server error"}`, modeled by `app.types.ErrorResponse`) by the catch-all in `timing_middleware`
- **Error responses carry CORS headers.** `CORSMiddleware` is registered LAST in `main.py` so it is the outermost middleware and wraps every response, including uncaught-exception 500s produced by the inner catch-all. This is intentional and load-bearing: if a 500 shipped without `Access-Control-Allow-Origin`, the browser would block it and the frontend would surface only an opaque "network error", hiding the real server bug. Regression-guarded by `tests/test_error_handling.py::test_unhandled_exception_500_carries_cors_headers`.

## Logging

- Structured JSON logging via Python stdlib
- Every request gets a `request_id` for tracing
- Log levels: ERROR for failures, WARNING for degraded state, INFO for requests

## Observability

- Request timing middleware logs duration for every request
- `/metrics` endpoint exposes basic Prometheus-format counters
- Generation counters: `images_generated_total`, `generation_jobs_succeeded_total`, `generation_jobs_failed_total`

## Stateful Counters: durability caveats

The download counter and the `/metrics` counters are **in-process, per replica**. Consequences to plan for before scaling:

- **Download counter** (`app/repo/counter.py`) persists to a JSON file at `DOWNLOAD_COUNT_FILE` (default `.data/download_count.json`, resolved from the repo root: deliberately outside `services/api/`, which `uvicorn --reload` watches, so a download never writes into the dev reloader's watch tree). On an ephemeral filesystem (a container without a mounted volume) it **resets to 0 on every redeploy**. With multiple replicas each keeps its own file/count. For durable, shared counts: mount a persistent volume or swap the adapter for Redis/DB.
- **`/metrics` counters** live in process memory and reset on restart. Behind a load balancer, each replica reports only its own slice: scrape with an instance label and aggregate, or push to a shared collector.

## Single Writer and Ordering

- **Single manifest writer.** B2 has no append, so each manifest change rewrites `flux/manifests/<user>.jsonl` under a per-user `threading.Lock` in the API process. Run one API process per bucket; do not run the CLI (`flux_store.py`) against users a live API is writing, or one rewrite can lose another's line.
- **One GPU job at a time.** `service/jobs.py` is an in-process FIFO with one worker thread. Jobs live in memory and are lost on restart; images already written are not.
- **Generation order.** The whole batch is generated first; then per image the PNG and its sidecar, then all manifest lines in one rewrite. A failure at any step deletes every version already written, so a failed job leaves no object and no manifest line.
- **One per-user exclusion.** Erase, single-image delete and the age job's pass over a user all hold that user's manifest lock (a reentrant lock, so the holder can still rewrite the manifest). Erase marks the user as "erasing" under its admission guard and releases the guard before taking the user lock; the age job takes the user lock and then checks the mark, so no thread waits for one while holding the other.
- **Age move order.** Copy PNG and sidecar -> head-verify size and `sha256` -> rewrite the manifest keys -> delete every version of the recent keys. A user being erased is skipped. If the manifest line disappeared, the new archive copies are deleted and the image is not counted. A failed image is reported in `failures` and the run continues. A crash or failure leaves at most an unreferenced copy in either tier; the next applied run sweeps both tiers (older than 10 minutes, skipped for users with an active job) and prunes noncurrent versions under referenced archive keys. Re-running is idempotent. Age comes from the manifest's `created_at`, never `LastModified` (a copy resets it).
- **Erase order.** 409 while a queued or running job targets the user (and new jobs for a user being erased get 409) -> take the user lock -> list every version and delete marker -> dry run returns the list; apply batch-deletes by `VersionId` (1000 per request) -> list again -> write the audit record with `remaining_versions`. If B2 refuses part of the batch, the erase does not stop: it lists again and audits what is left. Anything left marks the erase `incomplete` and the API answers 500 naming the audit key, so a partial erase is never reported as done.
- **Delivery links and moves.** A link minted before a move stops working once the recent copy is deleted; mint a new one (it signs the archive key). Links are short for this reason.

## Rate Limiting

- Per-IP fixed-window limiter (`app/runtime/ratelimit.py`); `RATE_LIMIT_PER_MINUTE` / `RATE_LIMIT_WRITE_PER_MINUTE` are the budgets. Rejected requests get `429` with a `Retry-After` header.
- Counters are in-process per replica; horizontal scaling needs a shared store (e.g. Redis) for a global limit.
- Library thumbnails each mint a delivery link (a POST, write tier), so the grid renders 24 images at a time and grows with "Show more".

## Graceful Degradation

- File listing returns empty list (not error) when B2 has no objects
- Metadata extraction failures return partial metadata with a warning instead of failing
- Frontend shows skeleton states while loading, error states on failure, and, for the bucket-listing waits that can run for seconds, on-screen copy that escalates instead of silent skeletons (`lib/loading-progress.ts`)
- A full bucket listing (needed by both `/files` and `/files/stats`) is cached, warmed at startup, and served **stale-while-revalidate**: after the first scan, an expired entry is returned immediately while a background thread refreshes it, so a slow or failing B2 list never turns into a user-visible 8-20s wait. `LIST_CACHE_TTL_SECONDS` (default 300) bounds staleness for changes made outside this app; the app's own writes and deletes invalidate the cache outright. A failed background refresh keeps serving the previous snapshot and is logged
- `WARM_LIST_CACHE_ON_STARTUP=false` skips the startup scan (offline dev, or when startup must not touch B2)

## Deployment
- `/health` confirms process readiness; the response is still HTTP 200 when B2 is
  degraded, so a run also requires `b2_connected: true`.
- The API needs a GPU host: [infra/gpu-vm/README.md](../infra/gpu-vm/README.md)
  covers the driver check, `HF_HOME` on local disk (the weights are tens of GB),
  `pnpm gpu:preflight` (fails on CUDA bf16 without offload above 46 GiB peak), the
  validation run and teardown.
- Environment-specific configuration lives in the host's `.env`; no environment
  values are committed to the repository.
