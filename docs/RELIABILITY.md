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
- **Generation order.** The whole batch is generated first; then per image the PNG and its sidecar, then all manifest lines in one rewrite. A failure before the manifest write is attempted deletes every confirmed output version already written. If the manifest append raises, generation fails and re-reads the manifest for the batch image IDs, but retains the outputs: a lost PUT response does not prove the write failed, even when a later read does not yet show the record. A committed manifest can still serve its images; otherwise the next applied age run removes unreferenced outputs after the 10-minute grace period. The failure and observed image-ID count are logged for reconciliation. After the manifest write succeeds, pruning superseded manifest versions is best-effort: failures are logged with exception information, and generation keeps its objects and succeeds. Old manifest versions remain until a later successful prune or user erase.
- **One per-user exclusion.** Erase, single-image delete and the age job's pass over a user all hold that user's manifest lock, a `threading.RLock` (reentrant, so the holder can still rewrite the manifest). Lock order is always: the per-user lock first, then the erase guard, then the job-queue lock; never the reverse. The age job checks "is this user being erased" while holding the user lock; generation admission takes the erase guard and then enqueues under the job-queue lock; erase takes the erase guard for its busy check and releases it before it takes the user lock, so it never holds the guard while waiting for a user lock.
- **Age move order.** Copy PNG and sidecar -> head-verify size and `sha256` -> rewrite the manifest keys -> delete every version of the recent keys. A user being erased is skipped. If the manifest line disappeared, the new archive copies are deleted and the image is not counted. A failed image is reported in `failures` and the run continues. A crash or failure leaves at most an unreferenced copy in either tier; the next applied run sweeps both tiers (older than 10 minutes, skipped for users with an active job) and prunes noncurrent versions under referenced archive keys. An all-users run also finds users from the output prefixes, so outputs of a user whose manifest is gone are swept. A dry run lists the same sweep candidates without deleting them. The sidecar copy is verified by size against its source. Re-running is idempotent. Age comes from the manifest's `created_at`, never `LastModified` (a copy resets it).
- **Erase order.** 409 while a queued or running job targets the user (and new jobs for a user being erased get 409) -> take the user lock -> list every version and delete marker -> dry run returns the list; apply batch-deletes by `VersionId` (1000 per request; a refused batch does not stop the later ones, a transport error does) -> list again -> write the audit record. Once a delete was attempted the audit record is always written: whatever failed (B2 refusing versions, a timeout or lost connection mid-batch, the re-list itself), it records only the versions B2 confirmed in `deleted`, what is left in `remaining`, and `remaining_versions` (null when the re-list failed). Anything left, or an unknown remainder, marks the erase `incomplete` and the API answers 500 naming the audit key, so a partial erase is never reported as done. If the audit write itself fails, the API logs a structured error with the erase id and the planned versions and still answers 500.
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
