<!-- last_verified: 2026-11-30 -->
# Feature: Image Generation

## Purpose
Generate a batch of images with FLUX.1 [schnell] on your own GPU and store every output in B2 with its prompt metadata, so nothing leaves the working folder without a manifest entry.

## Used By
- UI: `/generate` (`GenerateForm`, `JobProgress`)
- API: `POST /images` (`GenerateImagesRequest`, 202 `GenerationJob`), `GET /jobs`, `GET /jobs/{job_id}`, `GET /models`
- CLI: `services/api/scripts/flux_store.py generate --users a,b,c --prompts-file F --per-user N`

## Core Functions
- `services/api/app/repo/flux_pipeline.py`: `FluxGenerator` (lazy torch/diffusers import, `select_device()`, `resolve_offload()`, `check_hf_endpoint()`, GGUF transformer load, per-step callback, `peak_memory_bytes()`)
- `services/api/app/repo/flux_progress.py`: `weights_cached()` and `loading_detail()` (loading copy says "download" only when the pinned files are not in the local Hugging Face cache), `make_step_callback()` (waits for the device before reporting a step, then flags the VAE decode), `move_components()` (moves the pipeline onto the device one weight-holding component at a time, reporting each, so the tens-of-seconds move on MPS shows which component is in flight; `pipe.to()` afterwards changes nothing)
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
- `GenerationJob` with `status`, `stage` (`loading`, `encoding`, `generating`, `decoding`, `saving`), `stage_detail`, `stage_done / stage_total` (model parts and per-component moves while loading; each PNG and sidecar put plus the manifest while saving), `loaded_model` (whether this job loaded the model first), `width / height`, `step / total_steps`, and on success `image_ids` plus `links` (short-lived presigned GETs, `PRESIGN_TTL_SECONDS`)
- Per image: `flux/outputs/recent/<user>/<YYYY-MM-DD>/<image_id>.png` (`image/png`) and `<image_id>.json` (prompt sidecar), both with S3 metadata `ai-generated`, `sha256`, `image-id`, `user`, `model`, `model-revision`, `quantization`, `seed`
- One `ImageRecord` line per image appended to `flux/manifests/<user>.jsonl`

## Flow
- `prepare()` validates the user and resolution and refuses when no device can be detected (400); a user being erased gets 409
- The job queue runs one batch at a time: the generator loads the resolved weights once per process (bf16 on CUDA/CPU, GGUF Q8_0 transformer on MPS), with guidance 0.0 and `max_sequence_length` 256; image i uses a CPU generator seeded `seed + i`
- Stages as the job reports them: `loading` (once per process, in parts whose total is fixed before the first one: GGUF transformer, text encoders and VAE, then one part per component moved to the device), `encoding` (CLIP and T5 on the prompt, ended by a forward hook on T5 that waits for the device and reports step 0; the prompt is not encoded in a separate call because that changes the output for a given seed), `generating` (step 0 when encoding ends, then one report per denoising step, the label naming the step in flight), `decoding` (VAE to pixels), `saving` (one report per object put: each PNG with its size, then its sidecar, then the manifest)
- Every step report waits for the device first (`torch.mps.synchronize()` / `torch.cuda.synchronize()`): MPS and CUDA run asynchronously, and without the wait all steps read as done within a second while the real denoising time surfaced after the last step
- After the whole batch succeeds: per image PNG then sidecar, then all manifest lines in one rewrite, then the job mints delivery links

## Edge Cases
- Generation raises (out of memory, model stack missing, terms not accepted) -> job `failed`, nothing written
- An upload or the manifest write fails -> every version already written is deleted, job `failed`
- `HF_ENDPOINT` set to anything but `https://huggingface.co` -> the pipeline refuses to load
- CPU device -> works but is impractically slow; documented, never blocked

## UX States
- Form: prompt textarea (placeholder hint), user combobox of existing users that accepts a new id, Selects for resolution, steps and images, seed input (blank for random)
- Current job card: queued, then one bar for the whole job that never moves backwards: on the job that loads the model, loading (part n of N) fills the first half and encoding, steps, decoding and the uploads the rest; otherwise generation fills the whole bar. Inside a long unit (a load part, a denoising step, an upload) the bar creeps toward that unit's end and stops short of it, so it never freezes while the API works; it reaches the next unit's start only when the API reports that unit, and 100% only on success. A running job shows its elapsed time. On success: thumbnails at the image's own aspect ratio, each a labelled link to its image page with a loading placeholder until the PNG arrives, "Open link" per image, and "View in Library" (the Library filtered to the job's user); recent jobs list
- Coming back to `/generate`, the card shows the newest active job, else the newest finished one (`jobToShow()`)
- Device error from `/models` shows next to a disabled Generate button

## Verification
- Test files: `services/api/tests/test_image_generation.py`, `test_progress_stages.py`, `test_lifecycle_routes.py`, `test_model_registry.py`, `test_png_text.py`, `test_cli.py`
- Required cases: key layout and metadata, sidecar without keys, seeds `seed + i`, random seed recorded, failure leaves nothing, upload failure cleanup, links on success, registry pins, `HF_ENDPOINT` guard, step reported only after a device sync, per-put saving counts, per-component device moves, `loaded_model` and size on the job, cached vs download loading copy; web: `apps/web/src/lib/generation.test.ts` (bar below 100% until success and monotonic across a model load, elapsed time, stage text, job shown on return)
- Focused verify command: `pnpm test:api`
- Live: `RUN_LIVE_GPU_TESTS=1 pnpm test:live:gpu` and `pnpm gpu:preflight`
- Pass criteria: all green; the live self-test downloads each job link and matches its SHA-256 to the manifest

## Related Docs
- [manifest.md](manifest.md)
- [delivery-links.md](delivery-links.md)
- [infra/gpu-vm/README.md](../../infra/gpu-vm/README.md)
