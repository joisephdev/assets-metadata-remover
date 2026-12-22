"""Shared utilities for metadata-remover."""

import shutil
from pathlib import Path

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".tiff", ".tif", ".webp", ".heic", ".heif", ".gif"}
VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".avi", ".m4v", ".webm", ".wmv", ".flv", ".3gp"}


# Defence in depth for ffmpeg/ffprobe on untrusted uploads: only local files, and
# only the container demuxers behind the supported video extensions. This blocks
# playlist-style inputs (HLS, DASH, concat) that can make ffmpeg read other files
# or fetch URLs.
FFMPEG_INPUT_GUARDS = (
    "-protocol_whitelist", "file",
    "-format_whitelist", "mov,matroska,avi,asf,flv",
)


def category_for_suffix(suffix):
    """Map a file extension to 'image', 'video' or 'unsupported'."""
    suffix = (suffix or "").lower()
    if suffix in IMAGE_EXTS:
        return "image"
    if suffix in VIDEO_EXTS:
        return "video"
    return "unsupported"


def sanitize_filename(name, fallback="asset"):
    """Return a safe basename for temporary files and ZIP entries."""
    name = Path(str(name or "")).name.replace("\\", "_")
    cleaned = "".join(
        char
        for char in name
        if char.isprintable() and char not in {"/", ":", "*", "?", '"', "<", ">", "|"}
    ).strip(" .")
    if not cleaned:
        return fallback
    if len(cleaned) > 120:
        cleaned = f"{Path(cleaned).stem[:100]}{Path(cleaned).suffix[:10]}"
    return cleaned


def check_tools():
    """Check availability of required system tools."""
    return {
        "exiftool": shutil.which("exiftool") is not None,
        "ffmpeg": shutil.which("ffmpeg") is not None,
        "ffprobe": shutil.which("ffprobe") is not None,
    }
