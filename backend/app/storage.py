"""Object storage (S3 API). Files are private; clients get short-lived presigned links."""
import boto3
from botocore.config import Config

from app.config import settings

_s3 = boto3.client(
    "s3",
    endpoint_url=settings.s3_endpoint_url,
    region_name=settings.s3_region,
    aws_access_key_id=settings.s3_access_key_id,
    aws_secret_access_key=settings.s3_secret_access_key,
    config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
)


def upload_bytes(key: str, data: bytes, content_type: str) -> None:
    _s3.put_object(
        Bucket=settings.s3_bucket,
        Key=key,
        Body=data,
        ContentType=content_type,
        CacheControl="private, max-age=31536000, immutable",  # keys never change content
    )


def delete_object(key: str) -> None:
    _s3.delete_object(Bucket=settings.s3_bucket, Key=key)


def presigned_url(key: str, download_name: str | None = None) -> str:
    """A temporary link the browser can load directly from storage.

    download_name: make the browser save the file (Content-Disposition: attachment).
    """
    params = {"Bucket": settings.s3_bucket, "Key": key}
    if download_name:
        from app.media import content_disposition

        params["ResponseContentDisposition"] = content_disposition(download_name)
    return _s3.generate_presigned_url(
        "get_object", Params=params, ExpiresIn=settings.s3_url_expire_seconds
    )


UPLOAD_URL_SECONDS = 15 * 60


def presigned_put(key: str, size: int, content_type: str, disposition: str | None = None) -> dict:
    """A short-lived upload link for exactly `size` bytes of `content_type`.

    The signature covers Content-Length and Content-Type: storage refuses a bigger file or
    another type. Returns {url, headers}: the browser must send exactly these headers.
    """
    params = {
        "Bucket": settings.s3_bucket,
        "Key": key,
        "ContentLength": size,
        "ContentType": content_type,
        "CacheControl": "private, max-age=31536000, immutable",
    }
    headers = {"Content-Type": content_type, "Cache-Control": params["CacheControl"]}
    if disposition:
        params["ContentDisposition"] = disposition
        headers["Content-Disposition"] = disposition
    url = _s3.generate_presigned_url("put_object", Params=params, ExpiresIn=UPLOAD_URL_SECONDS)
    return {"url": url, "headers": headers}


def head(key: str) -> tuple[int, str] | None:
    """(size, content type) of a stored object, or None if it doesn't exist."""
    try:
        info = _s3.head_object(Bucket=settings.s3_bucket, Key=key)
    except _s3.exceptions.ClientError as e:
        if e.response["Error"]["Code"] in ("404", "NoSuchKey", "NotFound"):
            return None
        raise
    return info["ContentLength"], info.get("ContentType", "")


def read_start(key: str, n: int) -> bytes:
    """The first n bytes of an object (to check its real type)."""
    obj = _s3.get_object(Bucket=settings.s3_bucket, Key=key, Range=f"bytes=0-{n - 1}")
    return obj["Body"].read()


def total_size() -> tuple[int, int]:
    """(bytes, objects) stored in the bucket. Lists every object: fine for admin stats."""
    total = count = 0
    for page in _s3.get_paginator("list_objects_v2").paginate(Bucket=settings.s3_bucket):
        for obj in page.get("Contents", []):
            total += obj["Size"]
            count += 1
    return total, count
