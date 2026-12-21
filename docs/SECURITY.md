<!-- last_verified: 2026-11-29 -->
# Security

Security principles and implementation for flux-generated-image-storage.

## Trust Boundaries
- **Frontend -> API**: CORS-restricted to configured origins, scoped to `GET/POST/DELETE/OPTIONS`. `allow_credentials` is `False` (no cookie/session auth today); enable it only alongside real auth and a tightened origin allowlist.
- **API -> B2**: Authenticated via `B2_APPLICATION_KEY_ID` + `B2_APPLICATION_KEY`, signature v4, user agent `b2ai-flux-generation-output-lifecycle`
- **API -> huggingface.co**: model weights only, at pinned 40-hex revisions, authenticated with `HF_TOKEN`. Any `HF_ENDPOINT` other than `https://huggingface.co` is refused before a download starts
- **Client -> B2**: presigned GETs only. Delivery links are inline `image/png`, 60 s to 1 h (default `PRESIGN_TTL_SECONDS`, 900); explorer downloads force `Content-Disposition: attachment`. The bucket stays private and nothing is ever written from the browser

## Authentication & Multi-Tenancy
- **No auth by design.** Every route (`/images`, `/users`, `/users/{user}/erase`, `/age`, `/audit/erase`, `/files`, `/files-by-key`) is unauthenticated and bucket-wide. A "user" is a plain identifier string matching `^[a-z0-9][a-z0-9_-]{0,62}$`, not an account: anyone who reaches the API can generate for, read, archive or **erase** any user. Acceptable for a single-tenant demo on a private network; never expose the API publicly (the GPU runbook reaches it through an SSH tunnel).
- **Adding auth to a clone does not close this automatically.** You must both (1) require auth on every route and (2) bind the `user` path and body values to the authenticated principal, and scope the explorer to the caller's own prefixes. Skipping either lets one signed-in user read or erase another's images.


## Generated Content, Links and Erase

- **No browser writes.** Images enter B2 only through the model (no upload route), so every object under `flux/outputs/` has a manifest line and known provenance.
- **Prompts stay out of metadata.** S3 object metadata and PNG `tEXt` chunks carry `ai-generated`, model, revision, quantization, seed and image id, never the prompt. The prompt lives in the user's manifest and image sidecar, both inside an erase scope, and in retained in-memory generation jobs. A successful user erase removes that user's completed jobs before returning, so neither job route can return the erased prompt afterward.
- **Short links.** Delivery links default to 15 minutes and are clamped to 60..3600 s, so a leaked URL expires quickly; a link is bound to one key, and moving or erasing the image ends it.
- **Explorer guard.** The bucket explorer refuses (409) to delete under `flux/outputs/`, `flux/manifests/` and `flux/audit/`, so a stray click cannot orphan a manifest line or remove an erase record.
- **Erase scope.** An erase deletes every version and delete marker under `flux/outputs/recent/<user>/`, `flux/outputs/archive/<user>/` (trailing slash, so `alice` never matches `alice2`) and the exact manifest key, then lists again and records `remaining_versions`. `flux/audit/` is never in scope.
- **Audit contents.** An erase audit record holds the user id, erase id, timestamps, counts and the deleted keys with version ids; never prompts or image bytes. Audit records are append-only from the app.
- **Superseded manifest versions are pruned on a best-effort basis** after each successful manifest write. Prune failures are logged; old versions, including removed prompts, may remain until a later successful prune or user erase.

## Rate Limiting

- Per-IP fixed-window limiter (`app/runtime/ratelimit.py`), configurable via `RATE_LIMIT_PER_MINUTE` (reads) and `RATE_LIMIT_WRITE_PER_MINUTE` (every POST and DELETE: generation, links, age, erase, deletes; plus downloads, previews and detail recomputes). Guards against DoS and Backblaze transaction/egress cost amplification on the unauthenticated endpoints.
- The limiter keys on the transport peer. The supported direct/SSH-tunnel API launch disables Uvicorn proxy-header processing (`--no-proxy-headers`), so caller-supplied `X-Forwarded-For` cannot change that identity. Keep that flag on any direct Uvicorn invocation; honoring forwarded headers requires a separate, explicitly trusted proxy that overwrites them.
- In-process, per replica. Horizontal scaling needs a shared store (e.g. Redis): see [RELIABILITY.md](RELIABILITY.md).

## File Key Validation

- Empty keys rejected
- Path traversal patterns rejected (`../`, `%2e%2e`, backslashes, null bytes)
- Optional prefix confinement: set `ALLOWED_KEY_PREFIX` (e.g. `flux/`) to restrict key-addressed reads/deletes when the bucket is shared with other workloads. Empty by default: the by-key routes otherwise accept arbitrary folder and reserved-word keys by design.

## Download Safety

- Explorer download URLs force `Content-Disposition: attachment`
- Delivery links render inline, but only for PNGs the model produced, with `ResponseContentType: image/png` signed in

## Response Hardening

- Baseline headers on every API response: `X-Content-Type-Options: nosniff` and `Referrer-Policy: no-referrer`
- Interactive API docs (`/docs`, `/redoc`, `/openapi.json`) are on by default but can be disabled with `ENABLE_DOCS=false` to hide the API surface in production

## CI Permissions

- `.github/workflows/ci.yml` sets `permissions: contents: read` at the workflow level, so `GITHUB_TOKEN` is read-only in every job. Without an explicit block the token inherits the repository default, which can be read/write: a compromised dependency or action could then push commits or edit issues.
- Widen per job, never at the top level: a job that must write (annotations, PR comments, releases) gets its own `permissions` block scoped to just that need.

## Secrets Management

- All secrets loaded via environment variables (pydantic-settings)
- Never committed to source control
- `.env.example` documents required variables without values

## Dependency and Secret Detection

- [`.github/dependabot.yml`](../.github/dependabot.yml) opens weekly update
  PRs for the root pnpm workspace and `services/api` Python dependencies. Review
  each dependency and lockfile change before merging.
- [`.pre-commit-config.yaml`](../.pre-commit-config.yaml) runs a pinned
  `detect-secrets` hook against staged changes. It is a lightweight local guard,
  not a reason to commit a secret baseline or scan findings. The generated pnpm
  lockfile is excluded because its integrity hashes are not credentials.
- GitHub secret scanning and push protection are provider-level settings. A
  repository or organization administrator should enable them when available;
  their state cannot be enforced by repository files. Do not represent those
  settings as enabled until an administrator confirms them.

## Deployment Configuration
There are no Railway or Vercel targets. On a GPU host, follow
[infra/gpu-vm/README.md](../infra/gpu-vm/README.md): `.env` stays on the host,
`B2_APPLICATION_KEY_ID`, `B2_APPLICATION_KEY` and `HF_TOKEN` are secrets, and the
API and web ports are reached through an SSH tunnel, never opened publicly. Use a
dedicated bucket and an application key scoped to it.

## Agent Security Rules

- Never commit `.env`, credentials, or API keys
- Never print them either: the canonical rule lives in
  [AGENTS.md §12: Secret Handling](../AGENTS.md#12-secret-handling) (agents
  read AGENTS.md first); don't restate it here, it only drifts. The link is
  anchored and `pnpm check:agent-docs` verifies that it still resolves, so
  renumbering that section fails the build instead of silently dropping the
  reader at the top of the file
- The user request and trusted repository instructions are authoritative; see
  [AGENTS.md: Instruction Authority](../AGENTS.md#instruction-authority).
- Never weaken validation without explicit instruction
- Never bypass CORS, auth, or input sanitization
- Always validate at system boundaries
