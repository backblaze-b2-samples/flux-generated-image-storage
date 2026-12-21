"""Generate, look up and delete images; every stored image has a manifest line.

Write order for a batch: generate every image first, then per image the PNG and
its prompt sidecar, and the manifest lines last, in one rewrite. Upload failures
clean up confirmed output writes. Once a manifest PUT is attempted, an error may
mean its response was lost; keep the outputs for reconciliation.
"""

import hashlib
import json
import logging
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from app.config import layout
from app.config.models import GUIDANCE_SCALE, LICENSE, MAX_SEQUENCE_LENGTH, MODEL_NAME, resolution
from app.repo.image_encode import encode_png
from app.repo.manifest_store import ManifestStore
from app.repo.output_store import OutputStore
from app.service.errors import InvalidRequestError, NotFoundError
from app.types.formatting import humanize_bytes
from app.types.generation import (
    GeneratedBatch,
    GenerationSpec,
    ImageGenerator,
    StageCallback,
    StepCallback,
)
from app.types.images import DeleteImageResponse, GenerateImagesRequest, ImageRecord

logger = logging.getLogger(__name__)

SIDECAR_EXCLUDE = {"output_key", "metadata_key", "tier", "archived_at"}


def utcnow() -> datetime:
    return datetime.now(UTC)


def check_user(user: str) -> None:
    if not layout.is_valid_user(user):
        raise InvalidRequestError(
            f"user must match {layout.USER_PATTERN} (lowercase letters, digits, '_' and '-')"
        )


def object_metadata(record: ImageRecord) -> dict[str, str]:
    """S3 user metadata on every image and sidecar. The prompt is never in it."""
    return {
        "ai-generated": "true",
        "sha256": record.sha256,
        "image-id": record.image_id,
        "user": record.user,
        "model": record.model,
        "model-revision": record.model_revision,
        "quantization": record.quantization,
        "seed": str(record.seed),
    }


def png_text(batch: GeneratedBatch, seed: int, image_id: str) -> dict[str, str]:
    return {
        "ai_generated": "true",
        "model": MODEL_NAME,
        "model_revision": batch.revision,
        "quantization": batch.quantization,
        "seed": str(seed),
        "image_id": image_id,
    }


@dataclass(frozen=True)
class PreparedBatch:
    """A validated generation, ready to queue. Built before the job is accepted."""

    user: str
    spec: GenerationSpec


class ImageService:
    def __init__(
        self,
        store: OutputStore,
        manifests: ManifestStore,
        generator: ImageGenerator,
        clock: Callable[[], datetime] = utcnow,
        token: Callable[[], str] = lambda: secrets.token_hex(4),
        random_seed: Callable[[], int] = lambda: secrets.randbelow(2**32 - 4),
    ):
        self.store = store
        self.manifests = manifests
        self.generator = generator
        self.clock = clock
        self._token = token
        self._random_seed = random_seed

    def prepare(self, req: GenerateImagesRequest) -> PreparedBatch:
        check_user(req.user)
        preset = resolution(req.resolution)
        if preset is None:
            raise InvalidRequestError(f"Unknown resolution {req.resolution!r}")
        probe = self.generator.probe()
        if probe.device is None:
            raise InvalidRequestError(probe.error or "No generation device could be detected.")
        seed = req.seed if req.seed is not None else self._random_seed()
        spec = GenerationSpec(
            prompt=req.prompt,
            seed=seed,
            num_images=req.num_images,
            width=preset.width,
            height=preset.height,
            num_inference_steps=req.num_inference_steps,
            guidance_scale=GUIDANCE_SCALE,
            max_sequence_length=MAX_SEQUENCE_LENGTH,
        )
        return PreparedBatch(req.user, spec)

    def run(
        self, prepared: PreparedBatch, on_step: StepCallback, on_stage: StageCallback | None = None
    ) -> list[ImageRecord]:
        spec = prepared.spec
        started = time.monotonic()
        batch = self.generator.generate(spec, on_step, on_stage)
        per_image = round((time.monotonic() - started) / max(1, len(batch.images)), 3)
        created_at = self.clock()
        items: list[tuple[ImageRecord, bytes]] = []
        for index, image in enumerate(batch.images):
            image_id = layout.make_image_id(created_at, self._token())
            seed = spec.seed + index
            data = encode_png(image, png_text(batch, seed, image_id))
            png_key, json_key = layout.recent_keys(prepared.user, image_id, created_at)
            record = ImageRecord(
                image_id=image_id, user=prepared.user, prompt=spec.prompt, seed=seed,
                model=MODEL_NAME, model_revision=batch.revision, quantization=batch.quantization,
                model_license=LICENSE, diffusers_version=batch.diffusers_version,
                torch_version=batch.torch_version, device=batch.device,
                width=image.width, height=image.height,
                num_inference_steps=spec.num_inference_steps, guidance_scale=spec.guidance_scale,
                batch_index=index, output_key=png_key, metadata_key=json_key, tier="recent",
                sha256=hashlib.sha256(data).hexdigest(), size_bytes=len(data),
                created_at=created_at, generation_seconds=per_image,
            )
            items.append((record, data))
        self._persist(prepared.user, items, on_stage)
        logger.info("Images stored: user=%s count=%d", prepared.user, len(items))
        return [record for record, _ in items]

    def _persist(
        self, user: str, items: list[tuple[ImageRecord, bytes]],
        on_stage: StageCallback | None = None,
    ) -> None:
        """Upload each PNG and sidecar, then the manifest: one reported unit per put."""
        report = on_stage or (lambda *_args, **_kwargs: None)
        total = 2 * len(items) + 1
        written: list[str] = []
        try:
            for index, (record, data) in enumerate(items):
                which = f"Uploading image {index + 1} of {len(items)} to B2"
                metadata = object_metadata(record)
                sidecar = json.dumps(
                    record.model_dump(mode="json", exclude=SIDECAR_EXCLUDE), indent=2
                ).encode("utf-8")
                report("saving", f"{which}: PNG ({humanize_bytes(len(data))})", 2 * index, total)
                self.store.put(record.output_key, data, "image/png", metadata)
                written.append(record.output_key)
                report("saving", f"{which}: metadata sidecar", 2 * index + 1, total)
                self.store.put(record.metadata_key, sidecar, "application/json", metadata)
                written.append(record.metadata_key)
            report("saving", "Writing the manifest line" + ("" if len(items) == 1 else "s"),
                   total - 1, total)
        except Exception:
            for key in written:
                try:
                    self.store.delete_versions(self.store.key_versions(key))
                except RuntimeError:
                    logger.error("Cleanup failed for %s", key, exc_info=True)
            raise

        # An append exception cannot prove the PUT failed: the server may have
        # committed it and lost its response. Never delete bytes a manifest may name.
        with self.manifests.locked(user):
            try:
                self.manifests.append_many(user, [record for record, _ in items])
            except Exception:
                image_ids = {record.image_id for record, _ in items}
                try:
                    found = {record.image_id for record in self.manifests.read(user)}
                except Exception:
                    logger.error("Manifest outcome unknown for %s; outputs retained", user,
                                 exc_info=True)
                else:
                    logger.error("Manifest append failed for %s; %d/%d image IDs visible; "
                                 "outputs retained for age reconciliation", user,
                                 len(image_ids & found), len(image_ids))
                raise

    def get(self, user: str, image_id: str) -> ImageRecord:
        check_user(user)
        for record in self.manifests.read(user):
            if record.image_id == image_id:
                return record
        raise NotFoundError(f"Image {image_id} not found for user {user}")

    def list_images(
        self, user: str | None = None, tier: str = "all", q: str | None = None
    ) -> list[ImageRecord]:
        if user:
            check_user(user)
        users = [user] if user else self.manifests.list_users()
        needle = (q or "").strip().lower()
        items = [
            r
            for u in users
            for r in self.manifests.read(u)
            if (tier == "all" or r.tier == tier)
            and (not needle or needle in r.prompt.lower() or needle in r.image_id.lower())
        ]
        items.sort(key=lambda r: (r.created_at, r.batch_index), reverse=True)
        return items

    def delete(self, user: str, image_id: str) -> DeleteImageResponse:
        # Under the user lock, so an age move or an erase of this user cannot
        # interleave: the keys read here are the keys deleted.
        with self.manifests.locked(user):
            record = self.get(user, image_id)
            keys = [record.output_key, record.metadata_key]
            # Manifest line first: a crash midway leaves an orphaned object (which
            # the age job removes), never a manifest entry pointing at nothing.
            self.manifests.remove(user, image_id)
            versions = [v for key in keys for v in self.store.key_versions(key)]
            deleted = len(self.store.delete_versions(versions))
        return DeleteImageResponse(image_id=image_id, deleted_keys=keys, deleted_versions=deleted)
