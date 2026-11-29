<!-- last_verified: 2026-11-29 -->
# Feature: Archive Age Job

## Purpose
Move outputs past a configurable age from the working prefix to a dated archive prefix, without ever losing track of where an image is.

## Used By
- UI: `/archive` (`ArchiveForm`)
- API: `POST /age` with `AgeJobRequest`
- CLI / cron: `flux_store.py age [--user U] [--as-of ISO] [--older-than-days N] [--apply]`

## Core Functions
- `services/api/app/service/aging.py`: `AgingService.age()`, `_move()`, `_remove_orphans()`
- `services/api/app/repo/output_store.py`: `copy()` (managed copy, `MetadataDirective=COPY`, single part), `head()`, `key_versions()`, `delete_versions()`

## Canonical Files
- Copy, verify, rewrite, delete order: `services/api/app/service/aging.py`

## Inputs
- `user?` (omit for all users), `older_than_days?` (default `ARCHIVE_AFTER_DAYS`, 30), `as_of?` (clock override, default now), `dry_run` (default true)

## Outputs
- `AgeJobResult`: `as_of`, `cutoff`, `older_than_days`, `dry_run`, `moves` (`user`, `image_id`, `from_key`, `to_key`, `created_at`), `kept_count`, `orphans_removed`
- Moved images live at `flux/outputs/archive/<user>/<YYYY-MM>/<image_id>.png` (+ `.json`), the month from `created_at`

## Flow
- An image is due when `tier == "recent"` and `created_at <= cutoff` (age from the manifest, because a copy resets `LastModified`)
- Per image: copy PNG -> head and check size and `sha256` metadata -> copy sidecar -> head -> rewrite the manifest line (keys, `tier`, `archived_at`) -> delete every version of the recent PNG and sidecar
- An applied run then removes orphans: recent objects no manifest line references (left by a crash between the manifest rewrite and the delete), older than 10 minutes, skipped for users with a queued or running job
- Dry run reports the same moves and writes nothing

## Edge Cases
- Exactly at the cutoff -> moves; one second younger -> stays
- Archive copy fails verification -> error, recent copy and manifest untouched
- Re-running -> idempotent (already archived images are skipped)

## UX States
- User Select (all users or one), days input (hint: empty means the server default, 30), as-of date picker (hint: empty for now, a future date previews aging), dry-run switch on by default; the button turns destructive when dry run is off
- `/archive?user=<u>&days=<n>` pre-fills the form; the image page's "Preview archiving" links here with the image's age
- Result card: cutoff, kept and orphan counts, a table of proposed or applied moves

## Verification
- Test files: `services/api/tests/test_aging.py`, `test_lifecycle_routes.py`, `test_cli.py`
- Required cases: cutoff boundary, month bucketing from `created_at`, dry run writes nothing, applied move removes every recent version and keeps the `sha256` metadata, idempotence, user filter, orphan grace window and busy-user skip
- Focused verify command: `pnpm test:api`
- Pass criteria: all green; the live self-test archives with `as_of = now + ARCHIVE_AFTER_DAYS + 1` days and proves no version remains at the recent keys

## Related Docs
- [manifest.md](manifest.md)
- [RELIABILITY.md](../RELIABILITY.md)
