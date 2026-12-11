"""Immutable raw-evidence store (the "E" and "L" of ELT).

Every byte we receive from a government / LYAPI endpoint is written
unmodified (gzip-compressed, content-addressed by sha256) BEFORE we parse
it. The `raw_archive` table indexes request URL → sha256 → object key, so
any number on the website can be traced back to the exact bytes we saw.
"""
from __future__ import annotations

import datetime as dt
import gzip
import hashlib
import logging
from pathlib import Path

from .config import settings

log = logging.getLogger(__name__)


class RawStore:
    def __init__(self, conn=None, root: Path | None = None, bucket: str | None = None,
                 endpoint: str | None = None):
        self.conn = conn
        self.root = Path(root or settings.raw_dir)
        self.bucket = bucket if bucket is not None else settings.raw_s3_bucket
        self._s3 = None
        if self.bucket:
            import boto3  # optional dependency: pip install .[s3]
            self._s3 = boto3.client("s3", endpoint_url=endpoint or settings.raw_s3_endpoint)

    def put(self, source: str, url: str, body: bytes, status: int, ext: str = "json") -> str:
        digest = hashlib.sha256(body).hexdigest()
        day = dt.date.today().isoformat()
        key = f"{source}/{day}/{digest}.{ext}.gz"
        path = self.root / key
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(gzip.compress(body))
            if self._s3 is not None:
                self._s3.put_object(Bucket=self.bucket, Key=key, Body=path.read_bytes(),
                                    ContentEncoding="gzip")
        if self.conn is not None:
            self.conn.execute(
                "INSERT INTO raw_archive (source, request_url, http_status, sha256, bytes, object_key)"
                " VALUES (%s, %s, %s, %s, %s, %s)",
                (source, url, status, digest, len(body), key),
            )
        return key
