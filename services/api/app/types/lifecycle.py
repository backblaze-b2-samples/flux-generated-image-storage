"""Request and response models for the archive age job and per-user erase."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.types.base import ResponseModel
from app.types.images import USER_PATTERN

EraseStatus = Literal["planned", "completed", "incomplete"]


class AgeJobRequest(BaseModel):
    user: str | None = Field(default=None, pattern=USER_PATTERN, description="Omit for all users.")
    older_than_days: int | None = Field(
        default=None, ge=0, le=3650, description="Defaults to ARCHIVE_AFTER_DAYS."
    )
    as_of: datetime | None = Field(
        default=None, description="Clock override; a future date previews aging."
    )
    dry_run: bool = True


class ArchiveMove(ResponseModel):
    user: str
    image_id: str
    from_key: str
    to_key: str
    created_at: datetime


class ObjectVersionRef(ResponseModel):
    key: str
    version_id: str
    is_delete_marker: bool


class AgeFailure(ResponseModel):
    user: str
    image_id: str
    error: str


class AgeProgress(ResponseModel):
    """The latest age run in this API process, readable while it runs."""

    running: bool = False
    dry_run: bool = True
    due: int = Field(default=0, description="Images due to move, counted per user as reached.")
    moved: int = 0
    failed: int = 0
    current_user: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None


class AgeJobResult(ResponseModel):
    as_of: datetime
    cutoff: datetime
    older_than_days: int
    dry_run: bool
    moves: list[ArchiveMove]
    kept_count: int = Field(description="Recent outputs younger than the cutoff.")
    orphans_removed: int = Field(
        description="Recent or archive objects no manifest line references, removed "
        "(0 on a dry run)."
    )
    stale_versions_pruned: int = Field(
        default=0,
        description="Noncurrent versions under referenced archive keys, left by a re-copy, "
        "removed (0 on a dry run).",
    )
    orphan_keys: list[str] = Field(
        default_factory=list,
        description="Unreferenced keys the sweep removed, or would remove on a dry run.",
    )
    stale_versions: list[ObjectVersionRef] = Field(
        default_factory=list,
        description="Noncurrent archive versions the sweep pruned, or would prune on a dry run.",
    )
    failures: list[AgeFailure] = Field(
        default_factory=list,
        description="Images that could not be moved; they stay recent and the run continues.",
    )
    skipped_users: list[str] = Field(
        default_factory=list, description="Users skipped because an erase of them is running."
    )


class EraseRequest(BaseModel):
    dry_run: bool = True


class EraseResult(ResponseModel):
    erase_id: str
    user: str
    dry_run: bool
    versions: list[ObjectVersionRef]
    version_count: int
    manifest_key: str
    audit_key: str | None = None
    remaining_versions: int | None = None
    status: EraseStatus


class EraseAuditRecord(ResponseModel):
    """What an applied erase removed. Never holds prompts or image bytes."""

    erase_id: str
    user: str
    requested_at: datetime
    completed_at: datetime
    version_count: int = Field(description="Versions and delete markers the erase planned.")
    object_count: int = Field(description="Distinct keys B2 confirmed as deleted.")
    remaining_versions: int | None = Field(
        description="Versions still present when re-listed; null when the re-list failed."
    )
    status: EraseStatus
    audit_key: str
    deleted: list[ObjectVersionRef] = Field(
        default_factory=list, description="Only the versions B2 confirmed as deleted."
    )
    remaining: list[ObjectVersionRef] = Field(
        default_factory=list, description="Versions still present when re-listed."
    )
