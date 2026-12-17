<!-- last_verified: 2026-11-29 -->
# Feature: Delivery Links

## Purpose
Serve recent or archived outputs through short-lived presigned links, so the bucket stays private and a leaked URL expires quickly.

## Used By
- UI: "Get link" dialog on `/image` (`LinkDialog`), Library thumbnails, the job card after generation
- API: `POST /users/{user}/images/{image_id}/link` (`LinkRequest`, `PresignedLink`); `GenerationJob.links`
- CLI: `flux_store.py link <user> <image_id> [--ttl S]`

## Core Functions
- `services/api/app/service/links.py`: `LinkService.link()`, `for_record()`, `clamp_ttl()`
- `services/api/app/repo/output_store.py`: `presign_inline_png()`

## Inputs
- `expires_in_seconds?`: default `PRESIGN_TTL_SECONDS` (900), clamped to 60..3600

## Outputs
- `PresignedLink`: `image_id`, `url` (inline `image/png`), `expires_at`, `expires_in_seconds`, `key`, `tier`

## Flow
- The link is signed for the key the manifest names now, so a link minted after a move points at the archive copy
- A link minted before a move stops working once the recent copy is deleted; links are short for that reason

## Edge Cases
- TTL below 60 or above 3600 -> clamped, never rejected
- Unknown image -> 404

## UX States
- TTL segmented control 5 min / 15 min / 1 h (default from Settings, 15 min), Create link, read-only URL with Copy, expiry and tier

## Verification
- Test files: `services/api/tests/test_image_generation.py` (`test_ttl_clamping`, job links), `test_aging.py` (link after a move), `test_lifecycle_routes.py`
- Focused verify command: `pnpm test:api`
- Pass criteria: all green; the live self-test fetches every link (200, `image/png`, matching SHA-256)

## Related Docs
- [SECURITY.md](../SECURITY.md)
