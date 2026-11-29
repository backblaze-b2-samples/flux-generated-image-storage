"""Object operations on outputs, sidecars, manifests and audit records (S3 API).

`OutputStore` wraps any boto3-shaped S3 client so the service layer and the
unit tests share one code path: production passes the tagged client from
`b2_client.get_s3_client()`, tests pass an in-memory versioned fake.

B2 keeps every version of an object by default, and a plain delete only adds a
delete marker (a "hide"), so anything that must really disappear is deleted by
`VersionId`, version by version.
"""

from __future__ import annotations

import io
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from boto3.s3.transfer import TransferConfig
from botocore.exceptions import ClientError

from app.repo.list_cache import invalidate as _invalidate_list_cache

# Images are megabytes; keep every managed copy a single CopyObject so
# `MetadataDirective=COPY` carries the provenance metadata across verbatim.
_SINGLE_PART_COPY = TransferConfig(multipart_threshold=4 * 1024**3)
# DeleteObjects accepts at most 1000 keys per request.
_DELETE_BATCH = 1000


@dataclass(frozen=True)
class ObjectHead:
    key: str
    size: int
    content_type: str
    metadata: dict[str, str]
    last_modified: datetime | None


@dataclass(frozen=True)
class ObjectSummary:
    key: str
    size: int
    last_modified: datetime


@dataclass(frozen=True)
class ObjectVersion:
    key: str
    version_id: str
    is_delete_marker: bool
    is_latest: bool
    last_modified: datetime | None


def _is_not_found(err: ClientError) -> bool:
    code = err.response.get("Error", {}).get("Code", "")
    return code in ("404", "NoSuchKey", "NotFound")


class OutputStore:
    def __init__(self, client: Any, bucket: str):
        self._client = client
        self._bucket = bucket

    def put(
        self, key: str, data: bytes, content_type: str, metadata: dict[str, str] | None = None
    ) -> None:
        try:
            self._client.put_object(
                Bucket=self._bucket,
                Key=key,
                Body=io.BytesIO(data),
                ContentType=content_type,
                Metadata=metadata or {},
            )
        except ClientError as e:
            raise RuntimeError(f"B2 put failed for '{key}': {e}") from e
        _invalidate_list_cache()

    def get(self, key: str) -> bytes | None:
        try:
            response = self._client.get_object(Bucket=self._bucket, Key=key)
        except ClientError as e:
            if _is_not_found(e):
                return None
            raise RuntimeError(f"B2 get failed for '{key}': {e}") from e
        return response["Body"].read()

    def head(self, key: str) -> ObjectHead | None:
        try:
            r = self._client.head_object(Bucket=self._bucket, Key=key)
        except ClientError as e:
            if _is_not_found(e):
                return None
            raise RuntimeError(f"B2 head failed for '{key}': {e}") from e
        return ObjectHead(
            key=key,
            size=int(r["ContentLength"]),
            content_type=r.get("ContentType", "application/octet-stream"),
            metadata={k.lower(): v for k, v in (r.get("Metadata") or {}).items()},
            last_modified=r.get("LastModified"),
        )

    def copy(self, src_key: str, dst_key: str) -> None:
        """Managed server-side copy that keeps content type and user metadata."""
        try:
            self._client.copy(
                CopySource={"Bucket": self._bucket, "Key": src_key},
                Bucket=self._bucket,
                Key=dst_key,
                ExtraArgs={"MetadataDirective": "COPY"},
                Config=_SINGLE_PART_COPY,
            )
        except ClientError as e:
            raise RuntimeError(f"B2 copy failed '{src_key}' -> '{dst_key}': {e}") from e
        _invalidate_list_cache()

    def delete_version(self, key: str, version_id: str) -> None:
        try:
            self._client.delete_object(Bucket=self._bucket, Key=key, VersionId=version_id)
        except ClientError as e:
            raise RuntimeError(f"B2 delete failed for '{key}' ({version_id}): {e}") from e
        _invalidate_list_cache()

    def list(self, prefix: str) -> list[ObjectSummary]:
        out: list[ObjectSummary] = []
        kwargs: dict = {"Bucket": self._bucket, "Prefix": prefix, "MaxKeys": 1000}
        try:
            while True:
                r = self._client.list_objects_v2(**kwargs)
                for obj in r.get("Contents", []):
                    out.append(ObjectSummary(obj["Key"], int(obj["Size"]), obj["LastModified"]))
                if not r.get("IsTruncated"):
                    break
                kwargs["ContinuationToken"] = r["NextContinuationToken"]
        except ClientError as e:
            raise RuntimeError(f"B2 list failed for '{prefix}': {e}") from e
        return out

    def list_versions(self, prefix: str) -> list[ObjectVersion]:
        """Every version and delete marker under `prefix`."""
        out: list[ObjectVersion] = []
        kwargs: dict = {"Bucket": self._bucket, "Prefix": prefix, "MaxKeys": 1000}
        try:
            while True:
                r = self._client.list_object_versions(**kwargs)
                for v in r.get("Versions", []):
                    out.append(self._version(v, False))
                for m in r.get("DeleteMarkers", []):
                    out.append(self._version(m, True))
                if not r.get("IsTruncated"):
                    break
                kwargs["KeyMarker"] = r.get("NextKeyMarker")
                if r.get("NextVersionIdMarker"):
                    kwargs["VersionIdMarker"] = r["NextVersionIdMarker"]
        except ClientError as e:
            raise RuntimeError(f"B2 list versions failed for '{prefix}': {e}") from e
        return out

    def key_versions(self, key: str) -> list[ObjectVersion]:
        """Every version of exactly `key` (listed by prefix, filtered to the key)."""
        return [v for v in self.list_versions(key) if v.key == key]

    def delete_versions(self, versions: Iterable[ObjectVersion]) -> int:
        """Batch-delete by VersionId. Returns how many B2 confirmed."""
        items = [{"Key": v.key, "VersionId": v.version_id} for v in versions]
        deleted = 0
        for start in range(0, len(items), _DELETE_BATCH):
            batch = items[start : start + _DELETE_BATCH]
            try:
                r = self._client.delete_objects(
                    Bucket=self._bucket, Delete={"Objects": batch, "Quiet": False}
                )
            except ClientError as e:
                raise RuntimeError(f"B2 batch delete failed: {e}") from e
            deleted += len(r.get("Deleted", []))
            errors = r.get("Errors", [])
            if errors:
                first = errors[0]
                raise RuntimeError(
                    f"B2 batch delete left {len(errors)} versions: "
                    f"{first.get('Key')} ({first.get('Code')}: {first.get('Message')})"
                )
        if items:
            _invalidate_list_cache()
        return deleted

    def presign_inline_png(self, key: str, expires_in: int) -> str:
        """Presigned GET that a browser renders in place (inline `image/png`)."""
        filename = key.rsplit("/", 1)[-1]
        try:
            return self._client.generate_presigned_url(
                "get_object",
                Params={
                    "Bucket": self._bucket,
                    "Key": key,
                    "ResponseContentType": "image/png",
                    "ResponseContentDisposition": f'inline; filename="{filename}"',
                },
                ExpiresIn=expires_in,
            )
        except ClientError as e:
            raise RuntimeError(f"B2 presign failed for '{key}': {e}") from e

    @staticmethod
    def _version(v: dict, marker: bool) -> ObjectVersion:
        return ObjectVersion(
            key=v["Key"],
            version_id=str(v.get("VersionId") or "null"),
            is_delete_marker=marker,
            is_latest=bool(v.get("IsLatest")),
            last_modified=v.get("LastModified"),
        )
