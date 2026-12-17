"""Short-lived delivery links: presigned GETs for recent or archived outputs.

The link is signed for the key the manifest names right now, so a link minted
after the age job moved an image points at the archive copy. A link minted
before a move stops working when the recent copy is deleted; links are short
(60 s to 1 h) for that reason, and because a leaked URL should expire quickly.
"""

from collections.abc import Callable
from datetime import datetime, timedelta

from app.repo.output_store import OutputStore
from app.service.images import ImageService
from app.types.images import ImageRecord, PresignedLink

MIN_TTL_SECONDS = 60
MAX_TTL_SECONDS = 3600


def clamp_ttl(requested: int | None, default: int) -> int:
    value = default if requested is None else requested
    return max(MIN_TTL_SECONDS, min(MAX_TTL_SECONDS, value))


class LinkService:
    def __init__(
        self,
        images: ImageService,
        store: OutputStore,
        default_ttl: int,
        clock: Callable[[], datetime],
    ):
        self.images = images
        self.store = store
        self.default_ttl = default_ttl
        self.clock = clock

    def for_record(self, record: ImageRecord, ttl: int | None = None) -> PresignedLink:
        seconds = clamp_ttl(ttl, self.default_ttl)
        url = self.store.presign_inline_png(record.output_key, seconds)
        return PresignedLink(
            image_id=record.image_id,
            url=url,
            expires_at=self.clock() + timedelta(seconds=seconds),
            expires_in_seconds=seconds,
            key=record.output_key,
            tier=record.tier,
        )

    def link(self, user: str, image_id: str, ttl: int | None = None) -> PresignedLink:
        return self.for_record(self.images.get(user, image_id), ttl)
