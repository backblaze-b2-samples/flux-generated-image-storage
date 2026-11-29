<!-- last_verified: 2026-11-29 -->
# Feature: Image Generation

## Purpose
Generate a batch of images with FLUX.1 [schnell] on your own GPU and store every output in B2 with its prompt metadata, so nothing leaves the working folder without a manifest entry.

## Used By
- UI: `/generate` (`GenerateForm`, `JobProgress`)
- API: `POST /images` (`GenerateImagesRequest`, 202 `GenerationJob`), `GET /jobs`, `GET /jobs/{job_id}`, `GET /models`
- CLI: `services/api/scripts/flux_store.py generate --users a,b,c --prompts-file F --per-user N`

## Core Functions
- `services/api/app/repo/flux_pipeline.py`: `FluxGenerator` (lazy torch/diffusers import, `select_device()`, `resolve_offload()`, `check_hf_endpoint()`, GGUF transformer load, per-step callback, `peak_memory_bytes()`)
- `services/api/app/config/models.py`: pinned weight registry, `resolve_weights()`, resolution presets, schnell settings
- `services/api/app/service/images.py`: `ImageService.prepare()`, `run()`, `_persist()`
- `services/api/app/repo/image_encode.py`: `encode_png()` with `tEXt` provenance chunks
- `services/api/app/service/jobs.py`: `JobQueue` (in-process FIFO, one worker, one GPU job at a time)

## Canonical Files
- Write order and cleanup: `services/api/app/service/images.py`
- Device and weight selection: `services/api/app/repo/flux_pipeline.py`

## Inputs
- `user` (`^[a-z0-9][a-z0-9_-]{0,62}$`, default `demo-user`), `prompt` (1 to 2000 chars), `num_images` (1 to 4, default 2), `seed?` (omitted means random, still recorded), `resolution` (`512`, `768` default, `1024`, `landscape` 1024x576, `portrait` 576x1024), `num_inference_steps` (1 to 4, default 4)
- Environment: `FLUX_DEVICE`, `FLUX_QUANT`, `FLUX_CPU_OFFLOAD`, `HF_TOKEN`, `HF_HOME`

## Outputs
- `GenerationJob` with `status`, `stage` (`loading`, `generating`, `saving`), `step / total_steps`, and on success `image_ids` plus `links` (short-lived presigned GETs, `PRESIGN_TTL_SECONDS`)
- Per image: `flux/outputs/recent/<user>/<YYYY-MM-DD>/<image_id>.png` (`image/png`) and `<image_id>.json` (prompt sidecar), both with S3 metadata `ai-generated`, `sha256`, `image-id`, `user`, `model`, `model-revision`, `quantization`, `seed`
- One `ImageRecord` line per image appended to `flux/manifests/<user>.jsonl`

## Flow
- `prepare()` validates the user and resolution and refuses when no device can be detected (400); a user being erased gets 409
- The job queue runs one batch at a time: the generator loads the resolved weights once per process (bf16 on CUDA/CPU, GGUF Q8_0 transformer on MPS), with guidance 0.0 and `max_sequence_length` 256; image i uses a CPU generator seeded `seed + i`
- After the whole batch succeeds: per image PNG then sidecar, then all manifest lines in one rewrite, then the job mints delivery links

## Edge Cases
- Generation raises (out of memory, model stack missing, terms not accepted) -> job `failed`, nothing written
- An upload or the manifest write fails -> every version already written is deleted, job `failed`
- `HF_ENDPOINT` set to anything but `https://huggingface.co` -> the pipeline refuses to load
- CPU device -> works but is impractically slow; documented, never blocked

## UX States
- Form: prompt textarea (placeholder hint), user combobox of existing users that accepts a new id, Selects for resolution, steps and images, seed input (blank for random)
- Current job card: queued, loading, step progress, saving, then thumbnails with "Open link"; recent jobs list
- Device error from `/models` shows next to a disabled Generate button

## Verification
- Test files: `services/api/tests/test_image_generation.py`, `test_lifecycle_routes.py`, `test_model_registry.py`, `test_png_text.py`, `test_cli.py`
- Required cases: key layout and metadata, sidecar without keys, seeds `seed + i`, random seed recorded, failure leaves nothing, upload failure cleanup, links on success, registry pins, `HF_ENDPOINT` guard
- Focused verify command: `pnpm test:api`
- Live: `RUN_LIVE_GPU_TESTS=1 pnpm test:live:gpu` and `pnpm gpu:preflight`
- Pass criteria: all green; the live self-test downloads each job link and matches its SHA-256 to the manifest

## Related Docs
- [manifest.md](manifest.md)
- [delivery-links.md](delivery-links.md)
- [infra/gpu-vm/README.md](../../infra/gpu-vm/README.md)
