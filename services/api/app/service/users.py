"""Per-user stats, read from the manifests (the per-user source of truth)."""

from app.config import layout
from app.repo.manifest_store import ManifestStore
from app.types.images import UserSummary


class UserService:
    def __init__(self, manifests: ManifestStore):
        self.manifests = manifests

    def summaries(self) -> list[UserSummary]:
        out = []
        for name in self.manifests.list_users():
            records = self.manifests.read(name)
            out.append(
                UserSummary(
                    user=name,
                    image_count=len(records),
                    recent_count=sum(r.tier == "recent" for r in records),
                    archive_count=sum(r.tier == "archive" for r in records),
                    bytes_stored=sum(r.size_bytes for r in records),
                    manifest_key=layout.manifest_key(name),
                    last_generated_at=max((r.created_at for r in records), default=None),
                )
            )
        return out
