"""Object key layout for outputs, manifests and erase audit records (one bucket).

    flux/outputs/recent/<user>/<YYYY-MM-DD>/<image_id>.png  (+ .json prompt sidecar)
    flux/outputs/archive/<user>/<YYYY-MM>/<image_id>.png    (+ .json), month from created_at
    flux/manifests/<user>.jsonl                             one ImageRecord per line
    flux/audit/erase/<YYYY-MM-DD>/<erase_id>.json           one record per applied erase

Every key this app writes is built here, so the layout has one definition and
the bucket explorer guard has one list of prefixes to protect.
"""

import re
from datetime import datetime

APP_ROOT = "flux/"
OUTPUTS_PREFIX = f"{APP_ROOT}outputs/"
RECENT_PREFIX = f"{OUTPUTS_PREFIX}recent/"
ARCHIVE_PREFIX = f"{OUTPUTS_PREFIX}archive/"
MANIFEST_PREFIX = f"{APP_ROOT}manifests/"
AUDIT_PREFIX = f"{APP_ROOT}audit/"
ERASE_AUDIT_PREFIX = f"{AUDIT_PREFIX}erase/"

USER_PATTERN = r"^[a-z0-9][a-z0-9_-]{0,62}$"
USER_RE = re.compile(USER_PATTERN)
IMAGE_ID_RE = re.compile(r"^\d{8}T\d{6}Z-[0-9a-f]{8}$")

# Why the bucket explorer refuses to delete under each protected prefix: the
# object belongs to a manifest entry or is an append-only audit record.
_GUARDS: tuple[tuple[str, str], ...] = (
    (
        OUTPUTS_PREFIX,
        "belongs to a generated image. Delete it from the Library (image detail page) "
        "so its manifest entry and every stored version go with it.",
    ),
    (
        MANIFEST_PREFIX,
        "is a user manifest. Erase the user from the Users page so their outputs, "
        "manifest and every stored version are removed together, with an audit record.",
    ),
    (AUDIT_PREFIX, "is an erase audit record. Audit records are append-only."),
)


def is_valid_user(user: str) -> bool:
    return bool(USER_RE.fullmatch(user))


def is_valid_image_id(image_id: str) -> bool:
    return bool(IMAGE_ID_RE.fullmatch(image_id))


def make_image_id(created_at: datetime, token_hex8: str) -> str:
    return f"{created_at.strftime('%Y%m%dT%H%M%SZ')}-{token_hex8}"


def user_recent_prefix(user: str) -> str:
    # Trailing slash: "alice" never matches "alice2".
    return f"{RECENT_PREFIX}{user}/"


def user_archive_prefix(user: str) -> str:
    return f"{ARCHIVE_PREFIX}{user}/"


def recent_keys(user: str, image_id: str, created_at: datetime) -> tuple[str, str]:
    base = f"{user_recent_prefix(user)}{created_at.strftime('%Y-%m-%d')}/{image_id}"
    return f"{base}.png", f"{base}.json"


def archive_keys(user: str, image_id: str, created_at: datetime) -> tuple[str, str]:
    base = f"{user_archive_prefix(user)}{created_at.strftime('%Y-%m')}/{image_id}"
    return f"{base}.png", f"{base}.json"


def manifest_key(user: str) -> str:
    return f"{MANIFEST_PREFIX}{user}.jsonl"


def user_from_manifest_key(key: str) -> str | None:
    if not key.startswith(MANIFEST_PREFIX) or not key.endswith(".jsonl"):
        return None
    name = key[len(MANIFEST_PREFIX) : -len(".jsonl")]
    return name if is_valid_user(name) else None


def user_from_output_key(key: str) -> str | None:
    """The user segment of a key under outputs/recent/ or outputs/archive/."""
    for prefix in (RECENT_PREFIX, ARCHIVE_PREFIX):
        if key.startswith(prefix):
            name = key[len(prefix) :].split("/", 1)[0]
            return name if is_valid_user(name) else None
    return None


def erase_audit_key(erase_id: str, at: datetime) -> str:
    return f"{ERASE_AUDIT_PREFIX}{at.strftime('%Y-%m-%d')}/{erase_id}.json"


def erase_scope(user: str) -> tuple[list[str], str]:
    """The prefixes and the exact manifest key an erase of `user` covers.

    `flux/audit/` is never part of it: the audit trail outlives the user.
    """
    return [user_recent_prefix(user), user_archive_prefix(user)], manifest_key(user)


def guard_reason(key: str) -> str | None:
    """Why the bucket explorer must not delete `key`, or None when it may."""
    for prefix, reason in _GUARDS:
        if key.startswith(prefix):
            return f"'{key}' {reason}"
    return None
