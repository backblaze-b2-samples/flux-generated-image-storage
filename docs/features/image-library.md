<!-- last_verified: 2026-11-29 -->
# Feature: Image Library

## Purpose
Find any generated image by user, tier, prompt or id, and see its full manifest entry, wherever the image sits now.

## Used By
- UI: `/` (`ImageLibrary`; `/?user=<name>` opens it filtered to that user), `/image?user=&id=` (`ImageDetail`)
- API: `GET /images?user=&tier=recent|archive|all&q=`, `GET /users/{user}/images/{image_id}`, `DELETE /users/{user}/images/{image_id}`
- CLI: `flux_store.py lookup <user> <image_id>`

## Core Functions
- `services/api/app/service/images.py`: `list_images()`, `get()`, `delete()`
- `apps/web/src/components/images/image-library.tsx`, `image-detail.tsx`
- `apps/web/src/lib/queries.ts`: `useImages()`, `useImage()`, `useImageLink()`

## Canonical Files
- Asset explorer scoped to `flux/outputs/`: `apps/web/src/components/images/image-library.tsx`

## Inputs
- Filters: user (Select, or all users), tier, search text (matches prompt or image id, case-insensitive, debounced 300 ms)

## Outputs
- `ImageList.items`: `ImageRecord[]`, newest first
- Thumbnails and the detail image load through `POST /users/{user}/images/{image_id}/link` (short-lived presigned GET), never a public URL

## Flow
- The list reads the manifests (one per user), not a bucket listing, so an archived image shows with its archive key
- Detail shows the image, the manifest entry (keys, checksum, seed, model, revision, quantization, device, versions) and actions: Get link, Use these settings, Preview archiving (recent only), Delete
- Delete removes the manifest line first, then every stored version of the PNG and sidecar

## Edge Cases
- Unknown image id (deleted, or its user erased) -> 404 and a "not found" state with "Back to the Library" and "Generate images" instead of Retry, which only shows for errors that can pass
- Invalid user filter -> 400
- Edit is not offered: an image's prompt, seed, model and revision are its provenance. "Use these settings" opens `/generate` pre-filled to make a new image

## UX States
- Loading skeletons, error state with retry, empty state linking to Generate, "no match" state for filters, stale grid dimmed while a new filter loads

## Verification
- Test files: `services/api/tests/test_image_generation.py`, `test_lifecycle_routes.py`, `apps/web/src/lib/image-links.test.ts`
- Required cases: filter by user, tier and query; delete removes every version and the line; "Use these settings" round-trips through the URL
- Focused verify command: `pnpm test:api && pnpm test:web`
- Pass criteria: all green

## Related Docs
- [manifest.md](manifest.md)
- [delivery-links.md](delivery-links.md)
