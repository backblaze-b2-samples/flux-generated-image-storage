<!-- last_verified: 2026-08-06 -->
# Architecture

## Components

<!-- gen:begin arch-components -->
Generate images with FLUX.1 [schnell] on your own GPU and keep every output in Backblaze B2, served by short-lived links, archived by age, findable through a per-user manifest and erasable per user with an audit record.

- **apps/web/**: Next.js 16, React 19, Tailwind v4, shadcn/ui, TanStack Query
  - Image Generation (`/generate`): FLUX.1 [schnell] batches on one GPU, stored with prompt metadata
  - Image Library (`/`): browse outputs by user and tier with their manifest entries
  - Archive Age Job (`/archive`): move older outputs to the archive prefix, dry run first
  - User Erase (`/users`): delete every version of a user's outputs and manifest, with an audit record
  - Bucket Explorer (`/files`): browse, preview and download every object in the bucket
  - Settings (`/settings`): theme, default user and default link lifetime
- **services/api/**: FastAPI, Python 3.12+, boto3, Pydantic v2, Diffusers, PyTorch
  - REST API for every operation the frontend consumes, exported to `docs/api/openapi.json`
  - Backblaze B2 (S3-compatible API) access isolated in the `repo/` layer
  - Per-User Manifest: one JSONL per user that resolves every output in either tier
  - Delivery Links: short-lived presigned links for recent or archived outputs
  - Metadata Extraction: image dimensions, PNG text, EXIF, PDF info, checksums in the explorer
  - Structured JSON logging with request tracing, plus `/health` and Prometheus `/metrics`
- **packages/shared/**: TypeScript types generated from the API contract by `pnpm gen:api`, consumed by `apps/web/` as a workspace dependency (pnpm workspaces)
<!-- gen:end arch-components -->

## Backend Layering

The API follows a strict layered architecture:

```
types/     Pydantic models: no logic, no imports from other layers
  |
config/    Settings (pydantic-settings): depends only on types
  |
repo/      Adapters: boto3 B2 client, versioned output store, manifests,
           audit records, PNG encoding, the lazy FLUX pipeline: no business logic
  |
service/   Business logic: generation, aging, links, erase, users, job queue
  |
runtime/   FastAPI routes: calls service, never repo directly
```

### Layering Rules

1. Dependencies flow downward only: `types` -> `config` -> `repo` -> `service` -> `runtime`
2. No backward imports (e.g., service must not import from runtime)
3. `boto3` and the ML stack (`torch`, `diffusers`, `transformers`, `gguf`, `huggingface_hub`) only allowed in `repo/`, and the ML stack only inside functions (lazy import)
4. All boundary data uses Pydantic models (no raw dicts across layers)
5. Authored Python files under `services/api/app/` stay under 300 lines

### Directory Structure

<!-- gen:begin arch-directory -->
```
services/api/
  main.py                  App entrypoint, middleware, router registration
  app/
    types/                 Pydantic models, and the response-model base
    config/                Settings loaded from environment
    repo/                  B2 S3 client (data access layer)
    service/               Business logic
    runtime/               FastAPI route handlers
  scripts/                 Operational scripts (OpenAPI export, bucket CORS)
  tests/                   pytest tests (structural + integration)
```
<!-- gen:end arch-directory -->

## Boundary Invariants

- **No external SDK leakage**: `boto3` and the ML stack are only imported in `app/repo/`; torch and diffusers are imported inside `repo/flux_pipeline.py` functions, so the API, the unit tests and CI run without them (`tests/test_structure.py` enforces both).
- **No raw dicts at boundaries**: all data crossing layer boundaries uses typed Pydantic models or frozen dataclasses (`types/generation.py`).
- **One key layout**: every key under `flux/` is built in `app/config/layout.py`; the explorer guard reads its protected prefixes from there.
- **Single manifest writer**: the API process is the only writer of `flux/manifests/<user>.jsonl`; each user has a `threading.Lock`, and the one job worker thread keeps one model on the GPU. Intra-layer state (listing cache, connectivity cache, download counter, rate-limit and metrics state, the in-memory job list) is module-local and lock-guarded.
- **Validated inputs**: all HTTP inputs are validated by FastAPI/Pydantic. User ids match `^[a-z0-9][a-z0-9_-]{0,62}$`; file keys reject empty and path-traversal patterns; optional prefix confinement via `ALLOWED_KEY_PREFIX` (set it to `flux/` on a shared bucket).

## Deployment

- **Local dev**: `pnpm dev` runs both services via `concurrently`
  - Web: `localhost:3000`
  - API: `localhost:8000`; generation runs on the local accelerator (CUDA, then Apple MPS with the GGUF transformer, then CPU)
- **GPU host**: the API needs a GPU to generate, so `deployment_targets` is empty and there is no Vercel or Railway configuration. The reference configuration uses a single NVIDIA A40 48 GB on a GPU cloud of your choice with bf16 weights; [infra/gpu-vm/README.md](infra/gpu-vm/README.md) covers the driver check, venv, `HF_HOME`, `pnpm gpu:preflight`, the CLI validation run, the SSH tunnel to the UI and teardown.

External provisioning and deployment remain explicit user-approved actions.

## Data Stores

<!-- gen:begin arch-data-stores -->
- **Backblaze B2 (S3-compatible API)**: the only data store; there is no application database
  - Every object this app writes lives under the `flux/` key prefix of one bucket
  - Listing, per-key metadata and presigned URLs all come from the S3 surface below
  - The primary entity is `ImageRecord`; one image is one object
<!-- gen:end arch-data-stores -->

## External Services

<!-- gen:begin arch-external-services -->
- **Backblaze B2 (S3-compatible API)**: reached only through `services/api/app/repo/`, using:
  - `put_object`: store an image, its prompt sidecar, the rewritten user manifest and erase audit records
  - `get_object`: read a user manifest, a sidecar or an audit record
  - `head_object`: verify an archive copy before removing the recent copy, and the /health probe
  - `copy_object`: move an output from outputs/recent/ to outputs/archive/ keeping its metadata
  - `delete_object`: remove a moved recent copy, delete one image, prune superseded manifest versions
  - `delete_objects`: erase every version and delete marker of a user's outputs and manifest
  - `list_objects_v2`: list user manifests and audit records, and back the full-bucket explorer
  - `list_object_versions`: find every stored version before an erase and prove none remain after
  - `presigned GET`: short-lived delivery links and explorer downloads without a public bucket
<!-- gen:end arch-external-services -->

## Trust Boundaries

See [docs/SECURITY.md](docs/SECURITY.md) for full security documentation.

- **Frontend -> API**: CORS-restricted to configured origins. `CORSMiddleware` is registered LAST in `main.py` (outermost) so it wraps **every** response, including uncaught-exception 500s; see [docs/RELIABILITY.md](docs/RELIABILITY.md#error-handling). A per-IP rate-limit middleware sits inner to CORS; see [docs/SECURITY.md](docs/SECURITY.md#rate-limiting). The API is unauthenticated: a user is a plain identifier string, and anyone who reaches the API can erase one.
- **API -> B2**: authenticated via application keys, signature v4, user agent `b2ai-flux-generation-output-lifecycle`
- **API -> huggingface.co**: model weights only, at pinned revisions, with `HF_TOKEN`; any other `HF_ENDPOINT` is refused
- **Client -> B2**: presigned GETs only (delivery links 60 s to 1 h, explorer downloads); the bucket stays private

## Data Flows

- **Generate**: Browser -> `POST /images` (validate, 202 job) -> job worker runs FLUX.1 [schnell] -> per image `put_object` PNG + sidecar -> one manifest rewrite (superseded versions pruned) -> presigned links on the job -> Browser polls `GET /jobs/{job_id}`
- **Find**: Browser -> `GET /images` / `GET /users/{user}/images/{image_id}` -> manifests -> `POST .../link` for the image bytes
- **Age**: `POST /age` -> per due image: `copy` (`MetadataDirective=COPY`) -> `head` verify size and `sha256` -> manifest rewrite -> delete every version of the recent keys -> orphan sweep
- **Erase**: `POST /users/{user}/erase` -> 409 if a job targets the user -> user lock -> `list_object_versions` over the user's prefixes and manifest -> dry run returns the list, or `delete_objects` by `VersionId` -> re-list -> audit record under `flux/audit/erase/`
- **Explorer**: `GET /files`, previews and downloads of any object; `DELETE /files/{key}` returns 409 under `flux/outputs/`, `flux/manifests/` and `flux/audit/`

## Observability

- Structured JSON logging on all requests with `request_id`; generation, age and erase log one summary line each
- Request timing middleware (logs duration per request; also the catch-all that converts uncaught exceptions to a typed JSON 500)
- `/metrics` endpoint (Prometheus format: request count, latency, `images_generated_total`, `generation_jobs_succeeded_total`, `generation_jobs_failed_total`)
- `/health` endpoint (B2 connectivity check)
- `GET /jobs` (in-memory job history) and the erase audit records under `flux/audit/erase/`

## API Contract

<!-- gen:begin arch-api-contract -->
- Checked-in OpenAPI artifact: `docs/api/openapi.json`
- Export / check: `pnpm contract:export` / `pnpm contract:check`
- Generate the client seam from it: `pnpm gen:api` (drift gate: `pnpm gen:check`)
- FastAPI freshness test: `services/api/tests/test_openapi_contract.py`
- Frontend route drift test: `apps/web/src/lib/api-contract.test.ts`

The FastAPI routers and Pydantic models are the single source of truth. The
frontend's `API_CLIENT_ROUTES` registry, the `qk` query-key factory and the
shared TypeScript types are **generated** from the exported artifact by
`pnpm gen:api`, so the client cannot drift from the backend: there is no
hand-written copy left to disagree. The two contract tests are kept as a
belt-and-braces check that the generated files and the committed artifact are
still in step.

| Route | Returns | Generated client route |
| --- | --- | --- |
| `DELETE /files-by-key` | `DeleteFileResponse` | `fileByKeyDelete` |
| `DELETE /files/{key}` | `DeleteFileResponse` | `legacyFileDelete` |
| `DELETE /users/{user}/images/{image_id}` | `DeleteImageResponse` | `deleteImage` |
| `GET /age/progress` | `AgeProgress` | `ageProgress` |
| `GET /audit/erase` | `EraseAuditRecord[]` | `eraseAudit` |
| `GET /files` | `FileMetadata[]` | `files` |
| `GET /files-by-key/detail` | `FileMetadataDetail` | `fileByKeyDetail` |
| `GET /files-by-key/download` | `FileUrlResponse` | `fileByKeyDownload` |
| `GET /files-by-key/metadata` | `FileMetadata` | `fileByKeyMetadata` |
| `GET /files-by-key/preview` | `FileUrlResponse` | `fileByKeyPreview` |
| `GET /files/{key}` | `FileMetadata` | `legacyFileMetadata` |
| `GET /files/{key}/download` | `FileUrlResponse` | `legacyFileDownload` |
| `GET /files/{key}/preview` | `FileUrlResponse` | `legacyFilePreview` |
| `GET /files/stats` | `UploadStats` | `fileStats` |
| `GET /health` | `HealthStatus` | `health` |
| `GET /images` | `ImageList` | `images` |
| `GET /jobs` | `GenerationJob[]` | `jobs` |
| `GET /jobs/{job_id}` | `GenerationJob` | `job` |
| `GET /metrics` | n/a | _server-only_ |
| `GET /models` | `ModelInfo[]` | `models` |
| `GET /users` | `UserSummary[]` | `users` |
| `GET /users/{user}/images/{image_id}` | `ImageRecord` | `image` |
| `POST /age` | `AgeJobResult` | `ageJob` |
| `POST /images` | n/a | `generateImages` |
| `POST /users/{user}/erase` | `EraseResult` | `eraseUser` |
| `POST /users/{user}/images/{image_id}/link` | `PresignedLink` | `imageLink` |
<!-- gen:end arch-api-contract -->

## Canonical Files

<!-- gen:begin arch-canonical-files -->
Hand-written: this is the file to edit:

- Layered API handler: `services/api/app/runtime/`
- Service orchestration: `services/api/app/service/`
- B2 data access (repo layer): `services/api/app/repo/b2_client.py`
- Pydantic models: `services/api/app/types/` (`base.py` carries the response-model config)
- Config (pydantic-settings): `services/api/app/config/settings.py`
- Structural tests: `services/api/tests/test_structure.py`
- OpenAPI exporter: `services/api/scripts/export_openapi.py`
- Frontend API client (error policy, transport, fallback): `apps/web/src/lib/api-client.ts`
- Frontend data layer (caching, invalidation, polling): `apps/web/src/lib/queries.ts`
- Shared type barrel: `packages/shared/src/types.ts`
- Generator policy: `scripts/gen/api-gen.config.json`
- Sample manifest behind the generated docs: `docs/exec-plans/sample.json`

Generated: **never hand-edit**; change the source and re-run the command:

- `docs/api/openapi.json`: `pnpm contract:export` (source: the routers and models)
- `packages/shared/src/generated/api-types.ts`: `pnpm gen:api`
- `apps/web/src/lib/generated/api-routes.ts`: `pnpm gen:api`
- `apps/web/src/lib/generated/query-keys.ts`: `pnpm gen:api`
- The marker-delimited regions of this file, `AGENTS.md`, `README.md` and the 0 `infra/` runbooks: `pnpm gen:docs`
<!-- gen:end arch-canonical-files -->

## Core Features

<!-- gen:begin arch-core-features -->
- [Image Generation](docs/features/image-generation.md): FLUX.1 [schnell] batches on one GPU, stored with prompt metadata
- [Image Library](docs/features/image-library.md): browse outputs by user and tier with their manifest entries
- [Per-User Manifest](docs/features/manifest.md): one JSONL per user that resolves every output in either tier
- [Archive Age Job](docs/features/archive-age-job.md): move older outputs to the archive prefix, dry run first
- [Delivery Links](docs/features/delivery-links.md): short-lived presigned links for recent or archived outputs
- [User Erase](docs/features/user-erase.md): delete every version of a user's outputs and manifest, with an audit record
- [Bucket Explorer](docs/features/file-browser.md): browse, preview and download every object in the bucket
- [Metadata Extraction](docs/features/metadata-extraction.md): image dimensions, PNG text, EXIF, PDF info, checksums in the explorer
- [Settings](docs/features/settings.md): theme, default user and default link lifetime
<!-- gen:end arch-core-features -->

## References

<!-- gen:begin arch-references -->
- [docs/SECURITY.md](docs/SECURITY.md): security principles and implementation
- [docs/RELIABILITY.md](docs/RELIABILITY.md): reliability expectations
- [AGENTS.md](AGENTS.md): architectural invariants and agent instructions
<!-- gen:end arch-references -->
