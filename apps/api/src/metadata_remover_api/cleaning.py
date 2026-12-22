"""Upload handling for the API."""

from pathlib import Path

CHUNK_SIZE = 1024 * 1024


class UploadTooLarge(Exception):
    """The uploaded file exceeds the configured limit."""


class EmptyUpload(Exception):
    """The uploaded file has no content."""


async def save_upload(upload, dest, max_bytes):
    """Stream an UploadFile to ``dest`` enforcing a byte limit."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    total = 0
    try:
        with dest.open("wb") as out:
            while True:
                chunk = await upload.read(CHUNK_SIZE)
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    raise UploadTooLarge
                out.write(chunk)
    except UploadTooLarge:
        dest.unlink(missing_ok=True)
        raise

    if total == 0:
        dest.unlink(missing_ok=True)
        raise EmptyUpload

    return total
