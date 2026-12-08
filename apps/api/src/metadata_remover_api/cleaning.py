"""Upload handling and ZIP packaging for the API."""

import json
import zipfile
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


def build_zip(source, zip_path, arcname, manifest=None):
    """Store a single cleaned file plus an optional JSON manifest in a ZIP."""
    with zipfile.ZipFile(
        zip_path, "w", compression=zipfile.ZIP_STORED, allowZip64=True
    ) as archive:
        archive.write(source, arcname=arcname)
        if manifest is not None:
            archive.writestr(
                "report.json",
                json.dumps(manifest, indent=2, ensure_ascii=False),
            )
