<!-- last_verified: 2026-11-30 -->
# Feature: Archive Age Job

## Purpose
Move outputs past a configurable age from the working prefix to a dated archive prefix, without ever losing track of where an image is.

## Used By
- UI: `/archive` (`ArchiveForm`)
- API: `POST /age` with `AgeJobRequest`; `GET /age/progress` (`AgeProgress`: `running`, `dry_run`, `due`, `moved`, `failed`, `current_user`) for the latest run in this process
- CLI / cron: `flux_store.py age [--user U] [--as-of ISO] [--older-than-days N] [--apply]`

## Core Functions
- `services/api/app/service/aging.py`: `AgingService.age()`, `_move()`, `_remove_orphans()`
- `services/api/app/repo/output_store.py`: `copy()` (managed copy, `MetadataDirective=COPY`, single part), `head()`, `key_versions()`, `delete_versions()`

## Canonical Files
- Copy, verify, rewrite, delete order: `services/api/app/service/aging.py`

## Inputs
- `user?` (omit for all users), `older_than_days?` (default `ARCHIVE_AFTER_DAYS`, 30), `as_of?` (clock override, default now), `dry_run` (default true)

## Outputs
- `AgeJobResult`: `as_of`, `cutoff`, `older_than_days`, `dry_run`, `moves` (`user`, `image_id`, `from_key`, `to_key`, `created_at`), `kept_count`, `orphans_removed`, `stale_versions_pruned`, `orphan_keys` and `stale_versions` (what the sweep removed, or would remove on a dry run), `failures` (`user`, `image_id`, `error`), `skipped_users`
- Moved images live at `flux/outputs/archive/<user>/<YYYY-MM>/<image_id>.png` (+ `.json`), the month from `created_at`

## Flow
- An image is due when `tier == "recent"` and `created_at <= cutoff` (age from the manifest, because a copy resets `LastModified`)
- Each user is processed under the user's lock (`ManifestStore.locked`), the same exclusion erase and single-image delete hold, and the manifest is read inside it. A user being erased is skipped and listed in `skipped_users`; an erase or delete that arrives during the user's pass waits for it
- Per image: copy PNG -> head and check size and `sha256` metadata -> copy sidecar -> head -> rewrite the manifest line (keys, `tier`, `archived_at`) -> delete every version of the recent PNG and sidecar. If the line is gone at the rewrite, the archive copies just made are deleted (every version) and the image is not counted as moved
- A failed image (copy error, failed verification) is listed in `failures` and stays recent; the run continues, and moves already done stay in the response
- Each run then sweeps the user's recent **and** archive prefixes: keys no manifest line references (a crashed or failed move), older than 10 minutes, are removed with every version, and noncurrent versions under referenced archive keys (a re-copy) are pruned. The sweep is skipped for users with a queued or running job
- An all-users run also finds users from `flux/outputs/recent/` and `flux/outputs/archive/`, not only from manifests, so outputs of a user whose manifest is gone are swept
- The sidecar copy is verified by size against its source, the PNG by size and `sha256`
- Dry run reports the same moves and the same sweep candidates (`orphan_keys`, `stale_versions`) and writes nothing; the result card lists them

## Edge Cases
- Exactly at the cutoff -> moves; one second younger -> stays
- Archive copy fails verification -> listed in `failures`, recent copy and manifest untouched, other images still move; the unreferenced archive copy is swept by a later run
- Re-running -> idempotent (already archived images are skipped)

## UX States
- User Select (all users or one), days input (hint: empty means the server default, 30), as-of date picker (hint: empty for now, a future date previews aging), dry-run switch on by default; the button turns destructive when dry run is off
- `/archive?user=<u>&days=<n>` pre-fills the form; the image page's "Preview archiving" links here with the image's age
- Starting a run clears the previous result card, so a dry run's proposed moves never stay on screen during a real run
- A real run's moves are applied to the cached user counts as the result arrives (the User Select's "(n recent)" agrees with it at once), then the users list is refetched for the server's numbers; a completed erase and an image delete update the same counts the same way
- While a real run is pending, an "Archiving" card polls `GET /age/progress` every second and shows "Moved n of N images" with a bar (`lib/age-progress.ts`); a move takes seconds per image
- Result card: cutoff, kept and orphan counts, a table of proposed or applied moves

## Verification
- Test files: `services/api/tests/test_aging.py`, `test_lifecycle_routes.py`, `test_cli.py`
- Test files also: `services/api/tests/test_aging_concurrency.py` (erase during a move, a user being erased is skipped, delete during a move, line removed mid-move, one failed move, archive sweep)
- Required cases: cutoff boundary, month bucketing from `created_at`, dry run writes nothing, applied move removes every recent version and keeps the `sha256` metadata, idempotence, user filter, orphan grace window and busy-user skip, progress counts during and after a real run (`test_progress_stages.py`, `apps/web/src/lib/age-progress.test.ts`)
- Focused verify command: `pnpm test:api`
- Pass criteria: all green; the live self-test archives with `as_of = now + ARCHIVE_AFTER_DAYS + 1` days and proves no version remains at the recent keys

## Related Docs
- [manifest.md](manifest.md)
- [RELIABILITY.md](../RELIABILITY.md)
