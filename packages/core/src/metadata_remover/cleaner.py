"""File cleaning operations shared by the CLI and the API."""

import re
import subprocess
from pathlib import Path

from metadata_remover.categories import CATEGORIES, classify_key, normalize_selection
from metadata_remover.metadata import (
    _is_video_metadata,
    probe_video,
    read_image_tags,
    read_metadata,
)
from metadata_remover.utils import FFMPEG_INPUT_GUARDS

DEFAULT_TIMEOUT_S = 300


def _is_everything(remove):
    return remove is None or set(remove) >= set(CATEGORIES)


# Tag names come from the (untrusted) file, so only plain names reach exiftool.
_SAFE_TAG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*(:[A-Za-z0-9][A-Za-z0-9_.-]*)?$")


def _image_delete_args(src, remove):
    """exiftool arguments that delete only the tags in the ``remove`` categories."""
    args = []
    gps_block = False
    for key in read_image_tags(src):
        if classify_key(key) not in remove or not _SAFE_TAG.match(key):
            continue
        group, _, name = key.rpartition(":")
        if group == "GPS":
            # Deleting tag by tag would leave GPSVersionID and the refs behind.
            gps_block = True
        else:
            args.append(f"-{key}=")
    if gps_block:
        args.append("-GPS:all=")
    return args


def clean_image(src, dst, timeout=DEFAULT_TIMEOUT_S, remove=None):
    """Strip metadata from an image into ``dst`` using exiftool.

    ``remove`` limits the removal to some categories (see ``categories``); the
    default removes everything. ``Orientation`` is always kept so that rotated
    photos still display upright.
    """
    dst = Path(dst)
    if dst.exists():
        dst.unlink()
    if _is_everything(remove):
        cmd = [
            "exiftool", "-all=", "-tagsfromfile", "@", "-Orientation",
            "-o", str(dst), str(src),
        ]
    else:
        delete_args = _image_delete_args(src, normalize_selection(remove))
        # Nothing to delete: still produce the output so callers get a file.
        cmd = ["exiftool", *delete_args, "-o", str(dst), str(src)]
    result = subprocess.run(cmd, check=False, capture_output=True, text=True, timeout=timeout)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip())


def _kept_video_tags(src, remove, keep_subtitles):
    """ffmpeg ``-metadata`` arguments that re-add the tags not selected for removal.

    The output starts with no metadata at all, so keeping a tag means writing it
    back. Stream tags are addressed by output index, which follows the ``-map``
    order used in ``clean_video`` (video, audio, then subtitles).
    """
    data = probe_video(src)
    args = []

    for key, value in (data.get("format", {}).get("tags") or {}).items():
        if "=" in key or not _is_video_metadata(key, value):
            continue
        if classify_key(key) not in remove:
            args += ["-metadata", f"{key}={value}"]

    kept = {"video": [], "audio": [], "subtitle": []}
    for stream in data.get("streams", []):
        kind = stream.get("codec_type")
        if kind == "video" and stream.get("disposition", {}).get("attached_pic"):
            continue
        if kind in kept:
            kept[kind].append(stream)
    ordered = kept["video"] + kept["audio"] + (kept["subtitle"] if keep_subtitles else [])

    for out_index, stream in enumerate(ordered):
        for key, value in (stream.get("tags") or {}).items():
            if "=" in key or not _is_video_metadata(key, value):
                continue
            if classify_key(key) not in remove:
                args += [f"-metadata:s:{out_index}", f"{key}={value}"]
    return args


def clean_video(src, dst, timeout=DEFAULT_TIMEOUT_S, remove=None):
    """Copy a video to ``dst`` without metadata, remuxing without re-encoding.

    ``remove`` limits the removal to some categories; the default removes
    everything. Kept tags are written back verbatim, but a muxer may still drop
    tags it has no place for.
    """
    dst = Path(dst)
    if dst.exists():
        dst.unlink()
    # Keep every video and audio track. Data tracks stay out because they can
    # carry GPS telemetry, and so can MP4/MOV subtitle tracks (e.g. drones).
    maps = ["-map", "0:V?", "-map", "0:a?"]
    keep_subtitles = dst.suffix.lower() in {".mkv", ".webm"}
    if keep_subtitles:
        maps += ["-map", "0:s?"]
    kept = []
    if not _is_everything(remove):
        kept = _kept_video_tags(src, normalize_selection(remove), keep_subtitles)
    cmd = [
        "ffmpeg", "-nostdin", "-y", *FFMPEG_INPUT_GUARDS, "-i", str(src),
        *maps,
        "-map_metadata", "-1",
        *kept,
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


def clean_asset(src, dst, category, timeout=DEFAULT_TIMEOUT_S, remove=None):
    """Clean a single file based on its category (``image`` or ``video``).

    ``remove`` is an optional list of metadata categories; ``None`` removes all.
    """
    if category == "image":
        clean_image(src, dst, timeout=timeout, remove=remove)
    elif category == "video":
        clean_video(src, dst, timeout=timeout, remove=remove)
    else:
        raise ValueError(f"Unsupported category: {category}")


def verify_clean(path, category, tools, remove=None):
    """Return residual metadata for a cleaned file.

    With ``remove`` set, only fields in those categories count as residual.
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

    if not _is_everything(remove):
        selected = normalize_selection(remove)
        residual = {k: v for k, v in residual.items() if classify_key(k) in selected}

    return [f"{key}: {value}" for key, value in residual.items()]
