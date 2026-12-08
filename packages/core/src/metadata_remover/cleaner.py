"""File cleaning operations shared by the CLI and the API."""

import subprocess
from pathlib import Path

from metadata_remover.metadata import read_metadata

DEFAULT_TIMEOUT_S = 300


def clean_image(src, dst, timeout=DEFAULT_TIMEOUT_S):
    """Strip all metadata from an image into ``dst`` using exiftool."""
    dst = Path(dst)
    if dst.exists():
        dst.unlink()
    cmd = ["exiftool", "-all=", "-o", str(dst), str(src)]
    result = subprocess.run(cmd, check=False, capture_output=True, text=True, timeout=timeout)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip())


def clean_video(src, dst, timeout=DEFAULT_TIMEOUT_S):
    """Copy a video to ``dst`` without metadata, remuxing without re-encoding."""
    dst = Path(dst)
    if dst.exists():
        dst.unlink()
    cmd = [
        "ffmpeg", "-nostdin", "-y", "-i", str(src),
        "-map_metadata", "-1",
        "-map_chapters", "-1",
        "-fflags", "+bitexact",
        "-flags:v", "+bitexact",
        "-flags:a", "+bitexact",
        "-c", "copy",
        str(dst),
    ]
    result = subprocess.run(cmd, check=False, capture_output=True, text=True, timeout=timeout)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "ffmpeg error")


def clean_asset(src, dst, category, timeout=DEFAULT_TIMEOUT_S):
    """Clean a single file based on its category (``image`` or ``video``)."""
    if category == "image":
        clean_image(src, dst, timeout=timeout)
    elif category == "video":
        clean_video(src, dst, timeout=timeout)
    else:
        raise ValueError(f"Unsupported category: {category}")


def verify_clean(path, category, tools):
    """Return residual metadata for a cleaned file.

    An empty list means the file is clean. Returns None when the tool required
    for the check is unavailable.

    Residual metadata uses the same definition as the ``read`` command, so
    container/encoding markers are not reported as leftovers.
    """
    if category == "image":
        if not tools["exiftool"]:
            return None
    elif category == "video":
        if not tools["ffprobe"]:
            return None
    else:
        return None

    try:
        residual = read_metadata(path, category)
    except Exception as exc:
        return [f"verification failed: {exc}"]

    return [f"{key}: {value}" for key, value in residual.items()]
