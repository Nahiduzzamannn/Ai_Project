"""Where uploaded files live: a folder on this machine (default) or an S3-compatible bucket (Cloudflare R2).

A file has a kind: "pdf" (textbooks), "ocr" (scanned papers) or "media" (pictures in questions).
Callers may pass a bare name or an old stored path; only the file name is used, so rows saved
before this module existed keep working.
"""

import tempfile
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path

from app.core.config import settings


def folder(kind: str) -> Path:
    return Path({"pdf": settings.PDF_DIR, "ocr": settings.OCR_UPLOAD_DIR, "media": settings.MEDIA_DIR}[kind])


def _use_r2() -> bool:
    if settings.STORAGE not in ("folder", "r2"):
        raise RuntimeError(f"STORAGE must be 'folder' or 'r2', not '{settings.STORAGE}'")
    return settings.STORAGE == "r2"


@lru_cache(maxsize=1)
def _client():
    import boto3

    needed = ("R2_ACCOUNT_ID", "R2_BUCKET", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY")
    missing = [key for key in needed if not getattr(settings, key)]
    if missing:
        raise RuntimeError(f"STORAGE=r2 needs {', '.join(missing)} in .env")
    return boto3.client(
        "s3", endpoint_url=f"https://{settings.R2_ACCOUNT_ID}.r2.cloudflarestorage.com",
        aws_access_key_id=settings.R2_ACCESS_KEY_ID, aws_secret_access_key=settings.R2_SECRET_ACCESS_KEY,
        region_name="auto",
    )


def _is_missing(exc) -> bool:
    return exc.response.get("Error", {}).get("Code") in ("NoSuchKey", "NotFound", "404")


def _key(kind: str, name: str) -> str:
    return f"{kind}/{Path(name).name}"


def save(kind: str, name: str, data: bytes) -> None:
    if _use_r2():
        _client().put_object(Bucket=settings.R2_BUCKET, Key=_key(kind, name), Body=data)
        return
    folder(kind).mkdir(parents=True, exist_ok=True)
    (folder(kind) / Path(name).name).write_bytes(data)


def read(kind: str, name: str) -> bytes:
    """The file's bytes; FileNotFoundError when it is not there."""
    if not _use_r2():
        return (folder(kind) / Path(name).name).read_bytes()
    from botocore.exceptions import ClientError

    try:
        return _client().get_object(Bucket=settings.R2_BUCKET, Key=_key(kind, name))["Body"].read()
    except ClientError as exc:
        if _is_missing(exc):
            raise FileNotFoundError(name) from exc
        raise


def exists(kind: str, name: str) -> bool:
    if not _use_r2():
        return (folder(kind) / Path(name).name).is_file()
    from botocore.exceptions import ClientError

    try:
        _client().head_object(Bucket=settings.R2_BUCKET, Key=_key(kind, name))
        return True
    except ClientError as exc:
        if _is_missing(exc):
            return False
        raise


def delete(kind: str, name: str) -> None:
    """Remove the file; a file that is already gone is fine."""
    if _use_r2():
        _client().delete_object(Bucket=settings.R2_BUCKET, Key=_key(kind, name))
    else:
        (folder(kind) / Path(name).name).unlink(missing_ok=True)


@contextmanager
def local_file(kind: str, name: str):
    """A real file on disk for libraries that need a path (PyMuPDF, PIL). For a bucket it is a
    temporary copy that is removed afterwards. Raises FileNotFoundError when there is no such file."""
    if not _use_r2():
        path = folder(kind) / Path(name).name
        if not path.is_file():
            raise FileNotFoundError(name)
        yield path
        return
    data = read(kind, name)
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / Path(name).name  # the suffix tells PDFs from pictures
        path.write_bytes(data)
        yield path
