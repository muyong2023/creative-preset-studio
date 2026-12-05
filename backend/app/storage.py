"""Where finished images live: local disk for dev, S3 on AWS."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Protocol

_SAFE_KEY = re.compile(r"^[A-Za-z0-9_\-]+(/[A-Za-z0-9_\-]+)*\.png$")


class Storage(Protocol):
    def save(self, key: str, data: bytes) -> None: ...
    def url(self, key: str) -> str: ...


def check_key(key: str) -> str:
    if not _SAFE_KEY.match(key):
        raise ValueError(f"unsafe storage key: {key!r}")
    return key


class LocalStorage:
    def __init__(self, root: Path):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def save(self, key: str, data: bytes) -> None:
        path = self.path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def path(self, key: str) -> Path:
        return self.root / check_key(key)

    def url(self, key: str) -> str:
        return f"/api/files/{check_key(key)}"


class S3Storage:
    def __init__(self, bucket: str, prefix: str = "outputs/", url_ttl_seconds: int = 3600):
        import boto3  # optional dependency: pip install '.[s3]'

        self._s3 = boto3.client("s3")
        self._bucket = bucket
        self._prefix = prefix
        self._ttl = url_ttl_seconds

    def save(self, key: str, data: bytes) -> None:
        self._s3.put_object(
            Bucket=self._bucket,
            Key=self._prefix + check_key(key),
            Body=data,
            ContentType="image/png",
        )

    def url(self, key: str) -> str:
        return self._s3.generate_presigned_url(
            "get_object",
            Params={"Bucket": self._bucket, "Key": self._prefix + check_key(key)},
            ExpiresIn=self._ttl,
        )
