"""In-memory stand-ins for a versioned S3 bucket and the FLUX generator (no GPU, no B2)."""

import io
import itertools
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

from botocore.exceptions import ClientError, EndpointConnectionError, ReadTimeoutError
from PIL import Image

from app.service.container import Services, build_services
from app.types.generation import (
    DeviceProbe,
    GeneratedBatch,
    GenerationSpec,
    StageCallback,
    StepCallback,
)


@dataclass
class Clock:
    now: datetime = field(default_factory=lambda: datetime(2026, 3, 15, 12, 0, tzinfo=UTC))

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs) -> None:
        self.now = self.now + timedelta(**kwargs)


@dataclass
class Version:
    key: str
    version_id: str
    body: bytes | None  # None marks a delete marker
    content_type: str
    metadata: dict[str, str]
    last_modified: datetime


class InMemoryS3:
    """The subset of the boto3 S3 client OutputStore uses, with B2-style versioning:
    every put adds a version, a plain delete adds a delete marker, and a delete
    with VersionId removes exactly that version."""

    def __init__(self, clock: Clock | None = None):
        self.clock = clock or Clock()
        self.versions: list[Version] = []
        self._ids = itertools.count(1)
        self.copies: list[dict] = []
        self.presigned: list[dict] = []
        self.fail_put_for: set[str] = set()
        self.fail_delete_for: set[str] = set()
        # Raise a transport error (a BotoCoreError) on this DeleteObjects call (1-based).
        self.transport_error_on_delete_call: int | None = None
        self._delete_calls = 0
        # Raise a transport error on every ListObjectVersions call after this many.
        self.fail_list_versions_after: int | None = None
        self._list_version_calls = 0

    # --- helpers for assertions ---
    def latest(self, key: str) -> Version | None:
        found = [v for v in self.versions if v.key == key]
        return found[-1] if found else None

    def live_keys(self, prefix: str = "") -> list[str]:
        keys = sorted({v.key for v in self.versions if v.key.startswith(prefix)})
        return [k for k in keys if (v := self.latest(k)) is not None and v.body is not None]

    def versions_under(self, prefix: str) -> list[Version]:
        return [v for v in self.versions if v.key.startswith(prefix)]

    def body(self, key: str) -> bytes:
        v = self.latest(key)
        assert v is not None and v.body is not None, key
        return v.body

    def _add(self, key, body, content_type="", metadata=None) -> Version:
        v = Version(key, f"v{next(self._ids)}", body, content_type, dict(metadata or {}),
                    self.clock())
        self.versions.append(v)
        return v

    def _live(self, key: str, op: str) -> Version:
        v = self.latest(key)
        if v is None or v.body is None:
            raise ClientError({"Error": {"Code": "404", "Message": "Not Found"}}, op)
        return v

    # --- boto3 surface ---
    def put_object(self, Bucket, Key, Body, ContentType, Metadata):
        if any(Key.endswith(s) for s in self.fail_put_for):
            raise ClientError({"Error": {"Code": "500", "Message": "boom"}}, "PutObject")
        self._add(Key, Body.read(), ContentType, Metadata)

    def get_object(self, Bucket, Key):
        return {"Body": io.BytesIO(self._live(Key, "GetObject").body)}

    def head_object(self, Bucket, Key):
        v = self._live(Key, "HeadObject")
        return {"ContentLength": len(v.body), "ContentType": v.content_type,
                "Metadata": dict(v.metadata), "LastModified": v.last_modified}

    def copy(self, CopySource, Bucket, Key, ExtraArgs=None, Config=None):
        self.copies.append({"src": CopySource["Key"], "dst": Key, "extra": ExtraArgs})
        src = self._live(CopySource["Key"], "CopyObject")
        keep = (ExtraArgs or {}).get("MetadataDirective") == "COPY"
        self._add(Key, src.body, src.content_type, src.metadata if keep else {})

    def delete_object(self, Bucket, Key, VersionId=None):
        if VersionId is None:
            self._add(Key, None)
            return {}
        self.versions = [v for v in self.versions
                         if not (v.key == Key and v.version_id == VersionId)]
        return {}

    def delete_objects(self, Bucket, Delete):
        self._delete_calls += 1
        if self._delete_calls == self.transport_error_on_delete_call:
            raise ReadTimeoutError(endpoint_url="https://s3.example.backblazeb2.com")
        deleted, errors = [], []
        for item in Delete["Objects"]:
            if any(item["Key"].endswith(s) for s in self.fail_delete_for):
                errors.append({"Key": item["Key"], "Code": "AccessDenied", "Message": "no"})
                continue
            self.delete_object(Bucket, item["Key"], item.get("VersionId"))
            deleted.append(item)
        return {"Deleted": deleted, "Errors": errors}

    def list_objects_v2(self, Bucket, Prefix="", MaxKeys=1000, ContinuationToken=None):
        return {
            "Contents": [
                {"Key": k, "Size": len(self.body(k)), "LastModified": self.latest(k).last_modified}
                for k in self.live_keys(Prefix)
            ],
            "IsTruncated": False,
        }

    def list_object_versions(self, Bucket, Prefix="", MaxKeys=1000, **_):
        self._list_version_calls += 1
        limit = self.fail_list_versions_after
        if limit is not None and self._list_version_calls > limit:
            raise EndpointConnectionError(endpoint_url="https://s3.example.backblazeb2.com")
        found = self.versions_under(Prefix)
        latest_ids = {self.latest(v.key).version_id for v in found}

        def entry(v: Version) -> dict:
            return {"Key": v.key, "VersionId": v.version_id,
                    "IsLatest": v.version_id in latest_ids, "LastModified": v.last_modified}

        return {
            "Versions": [entry(v) for v in found if v.body is not None],
            "DeleteMarkers": [entry(v) for v in found if v.body is None],
            "IsTruncated": False,
        }

    def generate_presigned_url(self, op, Params, ExpiresIn):
        self.presigned.append({"op": op, "params": Params, "expires": ExpiresIn})
        query = urlencode({"X-Amz-Expires": ExpiresIn, "ct": Params.get("ResponseContentType", "")})
        return f"https://s3.example.backblazeb2.com/bucket/{Params['Key']}?{query}"


class FakeGenerator:
    """Tiny deterministic images; records every spec it was asked for."""

    def __init__(self, fail: bool = False, device_probe: DeviceProbe | None = None):
        self.fail = fail
        self.calls: list[GenerationSpec] = []
        self._loaded: str | None = None
        self.device_probe = device_probe or DeviceProbe("cuda", 48.0)

    def probe(self) -> DeviceProbe:
        return self.device_probe

    @property
    def loaded_weights_id(self):
        return self._loaded

    @property
    def device(self):
        return "cuda" if self._loaded else None

    def generate(
        self, spec: GenerationSpec, on_step: StepCallback, on_stage: StageCallback | None = None
    ) -> GeneratedBatch:
        stage = on_stage or (lambda s, d: None)
        self.calls.append(spec)
        stage("loading", "Loading fake weights")
        if self.fail:
            raise RuntimeError("out of memory")
        stage("generating", None)
        self._loaded = "bf16"
        for step in range(spec.num_inference_steps):
            on_step(step + 1, spec.num_inference_steps)
        # Small images (16 px) keep tests fast; the size is not what is under test.
        images = [
            Image.new("RGB", (16, 16), ((spec.seed + i) % 256, 40, 90))
            for i in range(spec.num_images)
        ]
        return GeneratedBatch(images, "cuda", "bf16", "bf16",
                              "169573f54945f633efbe126a40a5676b4228363c", "0.0-fake", "fake")


def make_services(generator: FakeGenerator | None = None, clock: Clock | None = None):
    clk = clock or Clock()
    s3 = InMemoryS3(clk)
    gen = generator or FakeGenerator()
    counter = itertools.count(1)
    services: Services = build_services(
        s3, "test-bucket", gen, clock=clk, quant_setting="auto",
        token=lambda: f"{next(counter):08x}", random_seed=lambda: 1234,
    )
    return services, s3, gen, clk


def generate(services: Services, user: str = "alice", n: int = 2, **kwargs) -> list:
    """Queue a batch through the real job queue and wait for it."""
    from app.types.images import GenerateImagesRequest

    req = GenerateImagesRequest(user=user, prompt=kwargs.pop("prompt", "a teapot"),
                                num_images=n, **kwargs)
    job = services.submit_generation(req)
    services.jobs.wait_idle(10)
    done = services.jobs.get(job.job_id)
    assert done is not None and done.status == "succeeded", done
    return [services.images.get(user, i) for i in done.image_ids]
