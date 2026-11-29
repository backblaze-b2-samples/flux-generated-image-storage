<!-- last_verified: 2026-11-29 -->
# Feature: User Erase

## Purpose
Delete everything one user generated, every stored version and delete marker included, prove nothing remains, and leave an audit record that holds no prompt or image.

## Used By
- UI: `/users` (`UsersPanel`: stats table, erase form, audit log)
- API: `POST /users/{user}/erase` (`EraseRequest`, `EraseResult`), `GET /audit/erase?user=`
- CLI: `flux_store.py erase <user> [--apply]`

## Core Functions
- `services/api/app/service/erase.py`: `EraseService.erase()`, `scope_versions()`, `audit_records()`
- `services/api/app/repo/output_store.py`: `list_versions()`, `key_versions()`, `delete_versions()` (batched `DeleteObjects` with `VersionId`)
- `services/api/app/repo/audit_store.py`: `AuditStore.write()`, `list()`
- `services/api/app/config/layout.py`: `erase_scope()`, `erase_audit_key()`

## Inputs
- `user`, `dry_run` (default true)

## Outputs
- `EraseResult`: `erase_id`, `user`, `dry_run`, `versions` (`key`, `version_id`, `is_delete_marker`), `version_count`, `manifest_key`, `audit_key?`, `remaining_versions?`, `status` (`planned`, `completed`, `incomplete`)
- Applied: `flux/audit/erase/<YYYY-MM-DD>/<erase_id>.json` with `erase_id`, `user`, `requested_at`, `completed_at`, `version_count`, `object_count`, `remaining_versions` (null when the re-list failed), `status`, `audit_key`, `deleted` (only the versions B2 confirmed, with version ids) and `remaining` (versions still present)

## Flow
- Refuse with 409 while a queued or running job targets the user; new generation for a user being erased is refused with 409 too
- Take the user's manifest lock, list every version and delete marker under `flux/outputs/recent/<user>/`, `flux/outputs/archive/<user>/` and the exact manifest key
- Dry run returns that list and deletes nothing
- Apply: batch-delete by `VersionId` through every batch, list again, write the audit record. Once a delete was attempted the record is always written. Anything left, or a re-list that failed, makes the status `incomplete` and the call returns 500 naming the audit key; if the audit write itself fails, the API logs the erase id and planned versions and still returns 500
- `flux/audit/` is never in an erase scope

## Edge Cases
- `alice` vs `alice2` -> prefixes end in `/` and the manifest key is matched exactly, so `alice2` is untouched
- A user with no data -> dry run lists nothing; apply writes an audit record with zero versions
- B2 refuses some deletes -> later batches still run; the erase lists again, writes the audit record (`deleted` = confirmed only, `remaining` listed) with status `incomplete`, and answers 500 with the audit key
- Timeout or lost connection mid-batch -> later batches stop; same audit and 500, with the first batches in `deleted`
- The re-list fails -> audit with `remaining_versions: null`, status `incomplete`, 500 with the audit key

## UX States
- User Select of existing users, dry-run switch on by default, a version list after each run
- Applying opens a confirm dialog where the operator types the user id
- Audit log table below, newest first

## Verification
- Test files: `services/api/tests/test_erase.py`, `test_lifecycle_routes.py`, `test_cli.py`
- Required cases: dry run deletes nothing, apply removes versions and delete markers, `alice2` intact, audit record has no prompt, 409 while a job targets the user, 409 for generation while erasing, a submit racing the erase is refused, a partial batch failure is audited as `incomplete` with a 500 carrying the audit key, an erase during an age move waits and leaves nothing (`test_aging_concurrency.py`)
- Focused verify command: `pnpm test:api`
- Pass criteria: all green; the live self-test proves zero versions and zero delete markers remain for user A and that user B still resolves

## Related Docs
- [SECURITY.md](../SECURITY.md)
- [RELIABILITY.md](../RELIABILITY.md)
