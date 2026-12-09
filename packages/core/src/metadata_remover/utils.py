"""Shared utilities for metadata-remover."""

import os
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


def collect_files(root):
    """Collect all supported image and video files from root path.
    
    Args:
        root: Path to file or directory to scan
        
    Returns:
        List of tuples (path, category) where category is 'image', 'video', or 'unsupported'
    """
    root = Path(root).resolve()
    results = []
    if root.is_file():
        ext = root.suffix.lower()
        if ext in IMAGE_EXTS:
            results.append((root, "image"))
        elif ext in VIDEO_EXTS:
            results.append((root, "video"))
        else:
            results.append((root, "unsupported"))
        return results

    for dirpath, dirnames, filenames in os.walk(str(root), followlinks=False):
        dirnames[:] = [d for d in dirnames if not os.path.islink(os.path.join(dirpath, d))]
        for fname in filenames:
            fpath = Path(dirpath) / fname
            ext = fpath.suffix.lower()
            if ext in IMAGE_EXTS:
                results.append((fpath, "image"))
            elif ext in VIDEO_EXTS:
                results.append((fpath, "video"))
            else:
                results.append((fpath, "unsupported"))
    return results
