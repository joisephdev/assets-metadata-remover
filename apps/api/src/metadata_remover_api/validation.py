"""Content validation based on the real file type, not the extension."""

import json
import shutil
import subprocess

from metadata_remover.utils import FFMPEG_INPUT_GUARDS


class InvalidAsset(Exception):
    """The uploaded content does not match a supported image or video."""


IMAGE_FILE_TYPES = {
    "jpeg",
    "png",
    "tiff",
    "webp",
    "heic",
    "heif",
    "gif",
    "avif",
}

VIDEO_FORMAT_HINTS = {
    "mp4",
    "mov",
    "m4v",
    "3gp",
    "3g2",
    "matroska",
    "webm",
    "avi",
    "asf",
    "flv",
}


def validate_asset(path, category, timeout=30):
    """Raise InvalidAsset when ``path`` is not readable as ``category``."""
    if category == "image":
        _validate_image(path, timeout)
    elif category == "video":
        _validate_video(path, timeout)
    else:
        raise InvalidAsset("unsupported media category")


def _validate_image(path, timeout):
    if not shutil.which("exiftool"):
        raise RuntimeError("exiftool is not installed")
    cmd = ["exiftool", "-json", "-FileType", "-MIMEType", str(path)]
    result = subprocess.run(cmd, check=False, capture_output=True, text=True, timeout=timeout)
    if result.returncode != 0:
        raise InvalidAsset("file is not a readable image")
    try:
        info = json.loads(result.stdout)[0]
    except (ValueError, IndexError, KeyError) as exc:
        raise InvalidAsset("file is not a readable image") from exc
    file_type = str(info.get("FileType", "")).strip().lower()
    if file_type not in IMAGE_FILE_TYPES:
        raise InvalidAsset(
            f"content is not a supported image (detected: {file_type or 'unknown'})"
        )


def _validate_video(path, timeout):
    if not shutil.which("ffprobe"):
        raise RuntimeError("ffprobe is not installed")
    cmd = [
        "ffprobe",
        "-v",
        "error",
        *FFMPEG_INPUT_GUARDS,
        "-show_entries",
        "format=format_name",
        "-of",
        "json",
        str(path),
    ]
    result = subprocess.run(cmd, check=False, capture_output=True, text=True, timeout=timeout)
    if result.returncode != 0:
        raise InvalidAsset("file is not a readable video")
    try:
        format_name = json.loads(result.stdout)["format"]["format_name"]
    except (ValueError, KeyError, TypeError) as exc:
        raise InvalidAsset("file is not a readable video") from exc
    names = {part.strip() for part in str(format_name).split(",") if part.strip()}
    if not (names & VIDEO_FORMAT_HINTS):
        raise InvalidAsset(
            "content is not a supported video format"
        )
