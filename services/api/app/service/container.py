"""Wires the repo adapters into the services, once per process.

Tests swap the whole set with `set_services(build_services(fake_client, ...))`.
"""

import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from app.config import settings
from app.repo.audit_store import AuditStore
from app.repo.b2_client import get_s3_client
from app.repo.flux_pipeline import FluxGenerator
from app.repo.manifest_store import ManifestStore
from app.repo.output_store import OutputStore
from app.service.aging import AgingService
from app.service.erase import EraseService
from app.service.errors import ConflictError
from app.service.images import ImageService, utcnow
from app.service.jobs import JobQueue
from app.service.links import LinkService
from app.service.model_info import list_models
from app.service.users import UserService
from app.types.generation import ImageGenerator
from app.types.images import GenerateImagesRequest, GenerationJob, ModelInfo


@dataclass
class Services:
    images: ImageService
    links: LinkService
    aging: AgingService
    erase: EraseService
    users: UserService
    jobs: JobQueue
    quant_setting: str

    def submit_generation(self, req: GenerateImagesRequest) -> GenerationJob:
        """Validate and queue a batch; refused with 409 while the user is being erased."""
        prepared = self.images.prepare(req)
        if self.erase.is_erasing(prepared.user):
            raise ConflictError(f"User {prepared.user} is being erased; try again afterwards.")
        return self.jobs.submit(prepared)

    def models(self) -> list[ModelInfo]:
        return list_models(self.images.generator, self.quant_setting)


def build_services(
    client: Any,
    bucket: str,
    generator: ImageGenerator,
    clock: Callable[[], datetime] = utcnow,
    quant_setting: str | None = None,
    **image_kwargs: Any,
) -> Services:
    store = OutputStore(client, bucket)
    manifests = ManifestStore(store)
    images = ImageService(store, manifests, generator, clock=clock, **image_kwargs)
    links = LinkService(images, store, settings.presign_ttl_seconds, clock)
    jobs = JobQueue(images.run, links.for_record, clock)
    return Services(
        images=images,
        links=links,
        aging=AgingService(store, manifests, settings.archive_after_days, clock, jobs.active_users),
        erase=EraseService(store, manifests, AuditStore(store), clock, jobs.active_users),
        users=UserService(manifests),
        jobs=jobs,
        quant_setting=quant_setting or settings.flux_quant,
    )


_services: Services | None = None
_lock = threading.Lock()


def get_services() -> Services:
    global _services
    with _lock:
        if _services is None:
            _services = build_services(
                get_s3_client(),
                settings.b2_bucket_name,
                FluxGenerator(settings.flux_device, settings.flux_quant, settings.flux_cpu_offload),
            )
        return _services


def peek_services() -> Services | None:
    """The services if already built (metrics must not build them)."""
    return _services


def set_services(services: Services | None) -> None:
    global _services
    with _lock:
        _services = services
