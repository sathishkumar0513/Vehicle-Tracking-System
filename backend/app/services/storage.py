"""Storage helpers for report exports."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Optional

from pathlib import Path

from app.core.config import get_settings

EXPORT_DIR = Path("exports")

def export_file_path(tenant_id, export_id, fmt):
    tenant_dir = EXPORT_DIR / str(tenant_id)
    tenant_dir.mkdir(parents=True, exist_ok=True)
    return tenant_dir / f"{export_id}.{fmt}"

try:
    import boto3
except Exception:  # pragma: no cover
    boto3 = None


def _is_s3() -> bool:
    settings = get_settings()
    return settings.storage_backend == "s3" and bool(settings.storage_bucket)


def _s3_client():
    settings = get_settings()
    return boto3.client(
        "s3",
        region_name=settings.storage_region,
        endpoint_url=settings.storage_endpoint_url or None,
        aws_access_key_id=settings.storage_access_key_id or None,
        aws_secret_access_key=settings.storage_secret_access_key or None,
    )


def _parse_s3(path: str) -> tuple[str, str] | None:
    if not path.startswith("s3://"):
        return None
    rest = path[len("s3://"):]
    if "/" not in rest:
        return None
    bucket, key = rest.split("/", 1)
    return bucket, key


def upload_export(tenant_id: uuid.UUID, export_id: uuid.UUID, fmt: str, data: bytes) -> str:
    settings = get_settings()
    key = f"exports/{tenant_id}/{export_id}.{fmt}"
    if _is_s3() and boto3 is not None:
        client = _s3_client()
        content_type = "application/json" if fmt == "json" else "text/csv"
        client.put_object(Bucket=settings.storage_bucket, Key=key, Body=data, ContentType=content_type)
        return f"s3://{settings.storage_bucket}/{key}"
    path = export_file_path(tenant_id, export_id, fmt)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return str(path)


def delete_export(file_path: str | None) -> bool:
    if not file_path:
        return False
    parsed = _parse_s3(file_path)
    if parsed is not None and boto3 is not None:
        bucket, key = parsed
        try:
            _s3_client().delete_object(Bucket=bucket, Key=key)
            return True
        except Exception:
            return False
    path = Path(file_path).resolve()
    try:
        path.relative_to(EXPORT_DIR.resolve())
    except ValueError:
        return False
    try:
        path.unlink()
    except FileNotFoundError:
        return False
    return True


def export_exists(file_path: str | None) -> bool:
    if not file_path:
        return False
    parsed = _parse_s3(file_path)
    if parsed is not None and boto3 is not None:
        bucket, key = parsed
        try:
            _s3_client().head_object(Bucket=bucket, Key=key)
            return True
        except Exception:
            return False
    return Path(file_path).exists()


def signed_download_url(file_path: str, filename: str) -> Optional[str]:
    if not _is_s3() or boto3 is None:
        return None
    parsed = _parse_s3(file_path)
    if parsed is None:
        return None
    bucket, key = parsed
    settings = get_settings()
    client = _s3_client()
    return client.generate_presigned_url(
        "get_object",
        Params={"Bucket": bucket, "Key": key, "ResponseContentDisposition": f'attachment; filename="{filename}"'},
        ExpiresIn=settings.storage_signed_url_expiry_seconds,
    )
