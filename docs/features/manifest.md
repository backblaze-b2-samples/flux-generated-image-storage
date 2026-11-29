<!-- last_verified: 2026-11-29 -->
# Feature: Per-User Manifest

## Purpose
Keep one JSONL file per user that resolves every output to its current key, so an image is still found after the age job moves it and an erase knows exactly what the user owns.

## Used By
- Every image, archive and erase operation; `GET /users` (per-user stats)

## Core Functions
- `services/api/app/repo/manifest_store.py`: `ManifestStore.read()`, `update()`, `append_many()`, `remove()`, `prune()`, `locked()`, `list_users()`
- `services/api/app/config/layout.py`: `manifest_key()`, `user_from_manifest_key()`
- `services/api/app/service/users.py`: `UserService.summaries()`

## Canonical Files
- Single-writer read-modify-write: `services/api/app/repo/manifest_store.py`

## Inputs
- `ImageRecord` lines (schema below)

## Outputs
- `flux/manifests/<user>.jsonl`, one `ImageRecord` per line: `schema_version`, `image_id`, `user`, `prompt`, `seed`, `model`, `model_revision`, `quantization`, `model_license`, `diffusers_version`, `torch_version`, `device`, `width`, `height`, `num_inference_steps`, `guidance_scale`, `batch_index`, `output_key`, `metadata_key`, `tier`, `sha256`, `size_bytes`, `created_at`, `archived_at`, `ai_generated`, `generation_seconds`
- `UserSummary`: `image_count`, `recent_count`, `archive_count`, `bytes_stored`, `manifest_key`, `last_generated_at`

## Flow
- B2 has no append, so every change rewrites the whole file under a per-user `threading.Lock`; the API process is the single writer
- After a successful write, pruning attempts to delete every superseded version of the manifest key. A prune failure is logged with exception information and the update still succeeds, preserving the objects the saved manifest references. Old versions, including removed prompts, remain until a later successful prune or user erase. Manifest write failures still propagate to the caller
- Removing the last line deletes every version of the manifest

## Edge Cases
- Two processes writing the same user (API plus CLI) can lose an update: run one writer (see [RELIABILITY.md](../RELIABILITY.md))
- `alice` and `alice2` never share a key: user prefixes end in `/`, manifest keys are exact

## Verification
- Test files: `services/api/tests/test_manifest_store.py`, `test_key_layout.py`
- Required cases: only the latest manifest version remains, last line removal deletes the manifest, user summaries, prefix isolation
- Focused verify command: `pnpm test:api`
- Pass criteria: all green

## Related Docs
- [archive-age-job.md](archive-age-job.md)
- [user-erase.md](user-erase.md)
