<!-- last_verified: 2026-11-29 -->
<!-- gen:begin readme-header -->
# FLUX Generated Image Storage

Generated images that stay findable as they age, and disappear completely when a user asks. Generate images with FLUX.1 [schnell] on your own GPU and keep every output in Backblaze B2, served by short-lived links, archived by age, findable through a per-user manifest and erasable per user with an audit record.

Built for developers and AI coding agents: the scaffolding, the storage
wiring and the agent-facing docs are already done, so you start on your
app's own features instead of rebuilding the same shell. Storage is
**[Backblaze B2](https://www.backblaze.com/sign-up/ai-cloud-storage?utm_source=github&utm_medium=referral&utm_campaign=ai_artifacts&utm_content=b2ai-flux-generation-output-lifecycle)**, integrated through the S3-compatible API.

**What you get out of the box:**
- Full-stack dashboard UI (Next.js 16, React 19, Tailwind v4, shadcn/ui, TanStack Query)
- Image Generation: FLUX.1 [schnell] batches on one GPU, stored with prompt metadata
- Image Library: browse outputs by user and tier with their manifest entries
- Per-User Manifest: one JSONL per user that resolves every output in either tier
- Archive Age Job: move older outputs to the archive prefix, dry run first
- Delivery Links: short-lived presigned links for recent or archived outputs
- User Erase: delete every version of a user's outputs and manifest, with an audit record
- Bucket Explorer: browse, preview and download every object in the bucket
- Metadata Extraction: image dimensions, PNG text, EXIF, PDF info, checksums in the explorer
- Settings: theme, default user and default link lifetime
- Backend with a strict layered architecture and structural tests (FastAPI, Python 3.12+, boto3, Pydantic v2, Diffusers, PyTorch)
- Agent-optimized docs: your AI coding agent can read the repo and start contributing immediately
<!-- gen:end readme-header -->

This sample implements the output-persistence part of the
[B2 image generation reference architectures](https://github.com/backblaze-b2-samples/b2-image-generation-reference-architectures)
for an open model: generate on your own GPU, keep each user's outputs findable
as they age, and erase a user completely on request.

<!-- gen:begin readme-screenshots -->
## What it looks like

**Library**: every generated image across users, filterable by user and tier, with its seed, size and recent or archive badge.

![Library grid of FLUX-generated images with tier, user and seed on each card](docs/images/library.png)

**Image**: one output opened from the Library, with its full manifest entry (key, SHA-256, seed, model revision) and actions for links, archiving and delete.

![Image detail page showing a generated cabin painting next to its manifest entry](docs/images/image-detail.png)

**Generate**: prompt and FLUX.1 [schnell] settings on the left, the current job with its short-lived delivery links and recent jobs on the right.

![Generate page with prompt, settings and a finished job with delivery links](docs/images/generate.png)

**Archive**: a dry-run age job previewing which recent outputs would move to the archive prefix and their new keys.

![Archive page showing a dry-run age job with proposed moves](docs/images/archive.png)

**Users**: per-user image counts and bytes by tier, the erase form, and the audit log of completed erases.

![Users page with per-user storage counts, the erase form and the erase audit log](docs/images/users.png)
<!-- gen:end readme-screenshots -->

## How it works

```mermaid
flowchart TD
  P[prompt + seed] --> G[FLUX.1 schnell on one GPU]
  G --> E[PNG encode with tEXt provenance]
  E -->|put_object| R[(B2 recent/&lt;user&gt;/&lt;date&gt;/)]
  E --> MF[(B2 manifests/&lt;user&gt;.jsonl)]
  R -->|age job: copy, verify, rewrite manifest, delete| A[(B2 archive/&lt;user&gt;/&lt;month&gt;/)]
  R --> D[presigned GET, 1 min to 1 h]
  A --> D
  R --> X[erase: every version + manifest]
  A --> X
  X --> AU[(B2 audit/erase/&lt;date&gt;/)]
```

FLUX.1 [schnell] generates 1 to 4 images per call in 1 to 4 steps. Every output's
PNG carries tEXt provenance (`ai_generated`, model, revision, seed), and every
image lands in `flux/outputs/recent/<user>/<YYYY-MM-DD>/<image_id>.png` with a
`.json` prompt sidecar and a line in `flux/manifests/<user>.jsonl` (prompt, seed,
revision, quantization, SHA-256, current key). The age job moves outputs older
than a configurable threshold to `flux/outputs/archive/<user>/<YYYY-MM>/`. An
erase deletes every version and delete marker of a user's outputs and manifest,
re-lists to prove none remain, and records it at
`flux/audit/erase/<YYYY-MM-DD>/<erase_id>.json`.

Images enter B2 only through the model, so every output has a manifest line. The
prompt lives in the manifest and the sidecar only, never in object metadata or the
PNG, so an erase removes it with them.

## Where B2 fits

Generated images pile up per user. Once they leave the working folder nobody can
find them, and a deletion request means hunting down every copy, old version and
index entry by hand. B2 holds the images, prompt metadata, manifests and erase
audit in one bucket. The per-user manifest keeps outputs findable after they move
to the archive prefix, presigned URLs deliver them without a public bucket, and
`list_object_versions` makes an erase checkable: B2 keeps every version of an
object by default, so the erase deletes by version id and lists again to prove
nothing is left.

| Operation | Why |
| --- | --- |
| `put_object` | store an image (`image/png`), its prompt sidecar, the rewritten manifest, an erase audit record |
| `get_object` | read a user manifest, a sidecar or an audit record |
| `head_object` | verify an archive copy (size, `sha256` metadata) before removing the recent copy; `/health` |
| `copy_object` | move an output to `flux/outputs/archive/` with `MetadataDirective=COPY`, keeping its metadata |
| `delete_object` (with `VersionId`) | remove a moved recent copy, delete one image, prune superseded manifest versions |
| `delete_objects` (with `VersionId`) | erase every version and delete marker of a user's outputs and manifest |
| `list_objects_v2` | list user manifests and audit records, back the full-bucket explorer |
| `list_object_versions` | find every stored version before an erase and prove none remain after |
| presigned GET | short-lived delivery links and explorer previews and downloads |

One `boto3` client (`services/api/app/repo/b2_client.py`) carries the user agent
`b2ai-flux-generation-output-lifecycle`, and its endpoint is derived from
`B2_REGION`.

## Model and license

| `FLUX_QUANT` | Weights | Pinned revision | License | Used on |
| --- | --- | --- | --- | --- |
| `bf16` | [black-forest-labs/FLUX.1-schnell](https://huggingface.co/black-forest-labs/FLUX.1-schnell) (all components) | `169573f54945f633efbe126a40a5676b4228363c` | Apache-2.0 | CUDA (reference run), CPU |
| `gguf-q8` | transformer: [city96/FLUX.1-schnell-gguf](https://huggingface.co/city96/FLUX.1-schnell-gguf) `flux1-schnell-Q8_0.gguf`; text encoders, VAE and scheduler from the official repository | `f495746ed9c5efcf4661f53ef05401dceadc17d2` (GGUF) + the official pin | Apache-2.0 | Apple MPS (local correctness) |

- `FLUX_QUANT=auto` (default) picks `bf16` on CUDA and CPU and `gguf-q8` on MPS:
  the bf16 set is about 34 GB, which fits a 48 GB GPU but not Metal's working set
  on a 36 GB Mac; the Q8_0 transformer brings resident weights to about 22.5 GB.
  Both paths run the same Diffusers `FluxPipeline` code, and every manifest line
  records the `quantization` it was made with.
- **Accept the terms first.** FLUX.1 [schnell] is gated with automatic approval:
  sign in to Hugging Face, accept the terms on the
  [model page](https://huggingface.co/black-forest-labs/FLUX.1-schnell), then set
  `HF_TOKEN` in `.env`. A valid token still gets HTTP 403 until the terms are
  accepted for that account.
- Weights load only from huggingface.co at the pinned commits. If `HF_ENDPOINT` is
  set to anything other than `https://huggingface.co`, the pipeline refuses to
  load. Nothing from the model repositories is copied into this repo.
- **The repository license does not cover the model weights.** This repository is
  MIT-licensed; the FLUX.1 [schnell] weights and the GGUF conversion are
  distributed by their authors under Apache-2.0. Review the model card before you
  use generated output.
- Libraries: Diffusers, Transformers, Accelerate, `huggingface_hub` and boto3 are
  Apache-2.0; PyTorch is BSD-3-Clause; the `gguf` package is MIT.

## Quick Start

You need: Node.js >= 20, pnpm >= 10, Python >= 3.12, a free
**[Backblaze B2 account](https://www.backblaze.com/sign-up/ai-cloud-storage?utm_source=github&utm_medium=referral&utm_campaign=ai_artifacts&utm_content=b2ai-flux-generation-output-lifecycle)**,
and a Hugging Face account that has accepted the FLUX.1 [schnell] terms. Generation
runs on a CUDA GPU or on Apple Silicon (MPS, the GGUF path below); CPU works but
is impractically slow. For a rented 48 GB GPU see
[infra/gpu-vm/README.md](infra/gpu-vm/README.md).

### Start a new project

```bash
git clone https://github.com/backblaze-b2-samples/flux-generated-image-storage.git
cd flux-generated-image-storage
```

### Setup

**1. Run setup**

```bash
pnpm run setup
```

This copies `.env.example` to `.env` only when `.env` does not already exist,
installs workspace dependencies, creates `services/api/.venv` and installs the
locked API dependencies (no torch). Use the `pnpm run` form: `setup` and `doctor`
are built-in pnpm commands before pnpm 11.

**2. Add your B2 credentials and Hugging Face token**

Open `.env` in your editor. Then head to the
[Backblaze B2 dashboard](https://secure.backblaze.com/b2_buckets.htm?utm_source=github&utm_medium=referral&utm_campaign=ai_artifacts&utm_content=b2ai-flux-generation-output-lifecycle) and:

<!-- gen:begin readme-credentials -->
1. **Create a bucket** and an **application key** with `Read and Write`
   permission, then paste each value into `.env`:
   - `B2_APPLICATION_KEY_ID`: B2 application key ID (**keyID** in the B2 console)
   - `B2_APPLICATION_KEY`: B2 application key (**applicationKey**), shown once at creation
   - `B2_BUCKET_NAME`: bucket unique name (**Bucket Unique Name** in the B2 console)
   - `B2_REGION`: the region inside the bucket's **Endpoint** (`s3.<region>.backblazeb2.com`); the S3 endpoint is derived from it
   - `HF_TOKEN`: Hugging Face token; accept the FLUX.1 [schnell] terms on its model page first (automatic approval)

   B2 shows an application key once, at creation. The optional variables are
   documented in `.env.example` and in the delivery runbooks.
<!-- gen:end readme-credentials -->

> Want a walkthrough? See the docs for [creating a bucket](https://www.backblaze.com/docs/cloud-storage-create-and-manage-buckets) and [creating app keys](https://www.backblaze.com/docs/cloud-storage-create-and-manage-app-keys).

Keep the bucket **private** and keep the B2 default of keeping all versions:
delivery links are presigned, and erase works by version id.

**3. Install the model stack**

```bash
services/api/.venv/bin/pip install -r services/api/requirements-model.txt
```

On an Apple Silicon Mac this loads the GGUF Q8_0 transformer (about 12.7 GB)
plus the official text encoders and VAE. The first generation downloads the
pinned weights into `HF_HOME`, which takes a while; the job card shows the model
load, then each step. If GGUF fails on your Mac, set `FLUX_QUANT=bf16` and
`FLUX_CPU_OFFLOAD=on` (slow but correct). `pnpm gpu:preflight` checks the
configuration without writing to B2.

**4. Run it**

```bash
pnpm dev
```

Web at `localhost:3000`, API at `localhost:8000` (Swagger UI at `/docs`). Open
**Generate**, keep the defaults (user `demo-user`, 768x768, 4 steps, 2 images),
enter a prompt such as "A ceramic teapot on a wooden table in morning light,
product photo", and submit. The job card shows each step, then thumbnails served
through short-lived links. The **Library** lists every image with its tier; an
image's page shows its manifest entry, **Get link**, **Use these settings** and
**Delete**. **Archive** runs the age job (dry run by default; set *As of* to a
future date to preview aging). **Users** shows per-user counts and bytes, erases a
user (dry run first, then a typed confirmation) and lists the erase audit records.

The same operations work headless, which is how the GPU host and the validation
run use them:

```bash
cd services/api
printf 'A ceramic teapot on a wooden table, product photo\nA red bicycle against a brick wall\n' > prompts.txt
.venv/bin/python scripts/flux_store.py generate --users alice,bob --prompts-file prompts.txt --per-user 2
.venv/bin/python scripts/flux_store.py age --as-of 2027-01-01T00:00:00+00:00          # dry run
.venv/bin/python scripts/flux_store.py age --as-of 2027-01-01T00:00:00+00:00 --apply
.venv/bin/python scripts/flux_store.py lookup alice <image_id>
.venv/bin/python scripts/flux_store.py link alice <image_id> --ttl 300
.venv/bin/python scripts/flux_store.py erase alice            # dry run
.venv/bin/python scripts/flux_store.py erase alice --apply
.venv/bin/python scripts/flux_store.py report
```

`pnpm dev` runs the `pnpm run doctor` preflight first, which catches the usual
setup problems (Node or Python version, missing venv, placeholder `.env`, busy
ports).

### Supported local environments

Local scripts run on macOS, Linux and WSL2; see
[docs/verification.md](docs/verification.md#local-environments).

## Tested configuration

`pnpm gpu:preflight` loads the resolved configuration, generates 2 images at
512x512 in 4 steps and prints device, GPU, quantization, peak memory and images
per minute. `RUN_LIVE_GPU_TESTS=1 pnpm test:live:gpu` then runs the full
self-test against a real bucket: generate, age, link, erase, audit. The table is
filled from those runs; figures come only from a validated run.

| Date | Device | GPU | Region | Model revision | Quantization | Resolution | Steps | Images per minute | Bytes stored per user | Age result | Erase verified |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2026-12-22 | Vultr Cloud GPU (`vcg-a40-24c-120g-48vram`) | NVIDIA A40 | Los Angeles, US (AMER) | `169573f54945f633efbe126a40a5676b4228363c` | bf16 | 512x512 | 4 | 56.64 | not run — generation benchmark only | not run — generation benchmark only | not run — generation benchmark only |
| 2026-12-22 | Vultr Cloud GPU (`vcg-a40-24c-120g-48vram`) | NVIDIA A40 | Los Angeles, US (AMER) | `169573f54945f633efbe126a40a5676b4228363c` | bf16 | 1024x1024 | 4 | 16.39 | not run — generation benchmark only | not run — generation benchmark only | not run — generation benchmark only |

## Validation run

Local headless run on **this machine** (Apple M5 Pro, MPS, GGUF Q8_0) on
2026-12-18, using the configured private B2 bucket. Three distinct throwaway
users each generated three 512×512 images at four inference steps. The
nine-image `generate` command took **73.0 s**, or **7.40 images/minute**
(including model load and B2 upload).

| Test user | Images | PNG bytes stored before erase | Erase time | B2 versions erased |
| --- | ---: | ---: | ---: | ---: |
| `fluxval-20261218-a37a40-a` | 3 | 954,337 | 1.40 s | 7 |
| `fluxval-20261218-a37a40-b` | 3 | 746,879 | 1.38 s | 7 |
| `fluxval-20261218-a37a40-c` | 3 | 1,314,194 | 1.72 s | 7 |

Manifest lookup resolved all nine images to B2 PNGs with matching byte counts
and SHA-256 metadata. A dry run identified three images due for aging; applying
it moved their PNGs and sidecars to `flux/outputs/archive/` in **9.55 s**.
B2 HEAD confirmed the archive copies, and version listings showed no versions
at the old recent keys. The three archived manifest entries resolved to the
new keys; the other users' images remained recent. Sixty-second presigned
links fetched one archived and one recent PNG over HTTP 200, with matching
SHA-256 hashes. An outgoing B2 request carried the configured
`b2ai-flux-generation-output-lifecycle` user-agent.

**Storage-class finding:** B2's HEAD responses did not report a `StorageClass`
for either the recent or archive objects. The age operation copies objects to
an archive **prefix** and removes the recent versions; it does not request a
new S3 storage class. This run verifies the logical tier and B2 key transition,
not a physical storage-class change.

Applied per-user erases wrote `completed` audit records in B2 with zero
remaining versions. B2 version listings then showed no output, sidecar,
manifest or delete-marker versions for those users. The three test audit
records were removed after verification, leaving no objects from this run in
the shared bucket.

## When to use

Use this sample when you serve an open image model to many end users and must
keep each user's outputs findable as they age and erasable on request, with a
record that the erase happened. Clone it, point it at your bucket, and adapt the
age policy, the key layout or the user model.

## When not to use

It is not a hosted image service. It has no user accounts or authentication (a
user is a plain identifier string), billing, multi-GPU serving, batch scheduling
across hosts, image editing, image-to-image or CDN configuration. Jobs run one at
a time in the API process and are lost on restart (their stored images are not).
Before running an adapted version in production you own its security,
operations, capacity and compliance decisions.

## Core Features

<!-- gen:begin readme-core-features -->
- [Image Generation](docs/features/image-generation.md): FLUX.1 [schnell] batches on one GPU, stored with prompt metadata
- [Image Library](docs/features/image-library.md): browse outputs by user and tier with their manifest entries
- [Per-User Manifest](docs/features/manifest.md): one JSONL per user that resolves every output in either tier
- [Archive Age Job](docs/features/archive-age-job.md): move older outputs to the archive prefix, dry run first
- [Delivery Links](docs/features/delivery-links.md): short-lived presigned links for recent or archived outputs
- [User Erase](docs/features/user-erase.md): delete every version of a user's outputs and manifest, with an audit record
- [Bucket Explorer](docs/features/file-browser.md): browse, preview and download every object in the bucket
- [Metadata Extraction](docs/features/metadata-extraction.md): image dimensions, PNG text, EXIF, PDF info, checksums in the explorer
- [Settings](docs/features/settings.md): theme, default user and default link lifetime
<!-- gen:end readme-core-features -->
- [Design System](docs/design-system.md): tokens, primitives, and inline `ErrorState` / `EmptyState` patterns. Live preview at `/design`.
- Centralized data layer: every fetch goes through TanStack Query hooks in `apps/web/src/lib/queries.ts`; the types, route registry and query keys underneath are generated from the API contract by `pnpm gen:api`.
- Checked local API contract: [`docs/api/openapi.json`](docs/api/openapi.json) plus `pnpm contract:check`.
- Structural tests: layering rules, import boundaries, SDK containment (boto3 and the ML stack only in `repo/`, torch imported lazily) and file-size limits.
- `/health` (B2 connectivity) and `/metrics` (Prometheus counters, including `images_generated_total`).
- Per-IP rate limiting; see [SECURITY.md](docs/SECURITY.md).

## Tech Stack

- TypeScript, Next.js 16, React 19, Tailwind v4, shadcn/ui, TanStack Query
- Python 3.12+, FastAPI, Pydantic v2, boto3, Pillow
- Diffusers, PyTorch and `gguf` (in `requirements-model.txt`)
- Backblaze B2 (S3-compatible object storage)
- pnpm workspaces (monorepo)

## Commands

<!-- gen:begin readme-commands -->
| Command | What it does |
| --- | --- |
| `pnpm run setup` | One-time cold start: copy `.env.example` → `.env` (only if missing), install workspace deps, create the backend venv, install locked API deps |
| `pnpm dev` | Start frontend + backend (runs the `pnpm run doctor` preflight first) |
| `pnpm wait-ready` | Block until the running web + API answer, print one line, exit 0/1: use instead of sleeping before driving the app |
| `pnpm contract:export` | Export the FastAPI OpenAPI contract into `docs/api/openapi.json` |
| `pnpm contract:check` | Verify the exported contract and the generated client routes agree, both ways |
| `pnpm gen:api` | Regenerate the shared types, the client route registry and the query-key factory from the exported contract |
| `pnpm gen:docs` | Regenerate the marker-delimited doc regions from `docs/exec-plans/sample.json` |
| `pnpm gen:check` | Fail if any generated file or doc region is stale (first step of `pnpm verify:web`) |
| `pnpm verify` | Credential-free pre-PR suite: runs `check:agent-docs`, `verify:api`, then `verify:web` |
| `pnpm verify:full` | `pnpm verify` plus Playwright E2E; needs a live local stack, real `.env`, a free web port, and Chromium |
| `pnpm test:verify` | Run throwaway verification specs from `apps/web/e2e/verify/` against the app, with the shared browser fixtures |
<!-- gen:end readme-commands -->

`pnpm verify` is the gate to run before opening a PR. It needs
`services/api/.venv` from `pnpm run setup`, but no B2 credentials, GPU or
browser, and it breaks down into `pnpm verify:api` (backend lint, tests,
structure), `pnpm verify:web` (frontend lint, unit tests, typecheck + build), and
`pnpm check:agent-docs` (agent-doc drift). On the GPU host, `pnpm gpu:preflight`
and `pnpm test:live:gpu` are the model gates.

For the full command reference, see
[docs/dev-workflows.md](docs/dev-workflows.md#commands); for what each gate
checks, see [docs/verification.md](docs/verification.md).

## Deployment

The API needs a GPU host to generate, so this sample ships no Vercel or Railway
configuration.

<!-- gen:begin readme-deploy-button -->
_This app does not ship a one-click deploy button._
<!-- gen:end readme-deploy-button -->

Run both services on the GPU host and reach the web UI through an SSH tunnel; the
step-by-step runbook (driver check, venv, `HF_HOME` on local disk, preflight,
validation run, teardown) is [infra/gpu-vm/README.md](infra/gpu-vm/README.md). The
API is unauthenticated and bucket-wide (anyone who reaches it can erase a user),
so never expose it publicly, and use a dedicated bucket and key.

## Documentation Map

<!-- gen:begin readme-doc-map -->
| Doc | Purpose |
| --- | --- |
| [AGENTS.md](AGENTS.md) | Agent table of contents: start here |
| [ARCHITECTURE.md](ARCHITECTURE.md) | System layout, layering, data flows |
| [docs/features/](docs/features/) | Feature docs (image generation, image library, per-user manifest, archive age job, delivery links, user erase, bucket explorer, metadata extraction, settings) |
| [docs/design-system.md](docs/design-system.md) | Design tokens, primitives, loader, error/empty states |
| [docs/app-workflows.md](docs/app-workflows.md) | User journeys |
| [docs/dev-workflows.md](docs/dev-workflows.md) | Engineering workflows, command index, releases |
| [docs/verification.md](docs/verification.md) | What each gate checks, and failure recovery |
| [docs/frontend-conventions.md](docs/frontend-conventions.md) | Frontend conventions, screens, data fetching |
| [docs/SECURITY.md](docs/SECURITY.md) | Security principles |
| [docs/RELIABILITY.md](docs/RELIABILITY.md) | Reliability expectations |
| [docs/api/openapi.json](docs/api/openapi.json) | The checked-in API contract the client seam is generated from |
| [docs/exec-plans/](docs/exec-plans/) | Execution plans, tech debt, and the sample manifest |
<!-- gen:end readme-doc-map -->

## FAQ

**What does this sample do?**
It generates images with FLUX.1 [schnell] on your own GPU and stores each output
in [Backblaze B2](https://www.backblaze.com/cloud-storage?utm_source=github&utm_medium=referral&utm_campaign=ai_artifacts&utm_content=b2ai-flux-generation-output-lifecycle)
with a per-user manifest entry. An age job moves older outputs to an archive
prefix, short-lived links deliver them, and an erase removes everything one user
generated, every stored version included, with an audit record.

**Why delete by version id?**
B2 keeps every version of an object by default, and a plain delete only hides the
object behind a delete marker. Deleting each version (and each marker) by id is
what actually removes the bytes, and listing versions again proves it.

**Does the audit record keep the prompt?**
No. It records ids, timestamps, counts and the deleted keys with their version
ids, never prompts or image bytes.

**Why GGUF on a Mac?**
The full bf16 weights do not fit Metal's working set on a 36 GB Mac. The Q8_0
transformer runs the same Diffusers code with a smaller footprint, and each
manifest line records which quantization made the image.

**Is it free?**
The code is MIT-licensed, the weights are Apache-2.0, and a free B2 account is
enough to try it. You pay for your own GPU time.

**Where do I get help or report bugs?**
Report repository defects through
[GitHub Issues](https://github.com/backblaze-b2-samples/flux-generated-image-storage/issues).
For B2 account, billing, service or API help, use
[Backblaze Support](https://www.backblaze.com/help).

## Maintenance and support

Backblaze maintains this open-source sample to help developers get started with
B2. Production use is possible with caution and requires your own validation. It
is not covered by the Backblaze service level agreement, and no SLA is provided
for the repository software; any B2 service or support commitments are governed
separately by the applicable Backblaze terms and support plan.

## Contributing

Start with [AGENTS.md](AGENTS.md). For local commit hooks, follow
[the pre-commit workflow](docs/verification.md#pre-commit).

## License

MIT License, see [LICENSE](LICENSE). The license covers this repository's code
only, not the model weights; see [Model and license](#model-and-license).

## Related projects

- [B2 image generation reference architectures](https://github.com/backblaze-b2-samples/b2-image-generation-reference-architectures): output persistence and gallery delivery for image generation.
- [wan-video-generation-archive](https://github.com/backblaze-b2-samples/wan-video-generation-archive): the same output lifecycle for generated video.
- [diffusers-multi-tenant-lora-serving](https://github.com/backblaze-b2-samples/diffusers-multi-tenant-lora-serving): per-tenant LoRA adapters in B2, loaded per request onto one shared base model.
- [B2 AI data provider reference architectures](https://github.com/backblaze-b2-samples/b2-ai-data-provider-reference-architectures): collection, versioning and delivery for AI data providers.
- Built from the [vibe-coding-starter-kit](https://github.com/backblaze-b2-samples/vibe-coding-starter-kit) template.
