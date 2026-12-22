"""Metadata reading functions for images and videos."""

import json
import re
import subprocess
from pathlib import Path

from metadata_remover.utils import FFMPEG_INPUT_GUARDS

STRUCTURAL_IMAGE_KEYS = {
    "SourceFile", "ExifToolVersion", "FileName", "Directory", "FileSize",
    "FileModifyDate", "FileAccessDate", "FileInodeChangeDate",
    "FilePermissions", "FileType", "FileTypeExtension", "MIMEType",
    "ImageWidth", "ImageHeight", "BitsPerSample", "ColorComponents",
    "Compression", "Orientation", "XResolution", "YResolution",
    "ResolutionUnit", "ExifByteOrder", "JFIFVersion", "JFIFResolution",
    "ColorSpace", "PixelAspectRatio", "Duration", "AvgBitrate",
    "BitDepth", "ColorType", "Filter", "Interlace", "ImageSize",
    "Megapixels",
    # Container/encoding markers that survive metadata stripping and are not
    # personal data. Without these, a cleaned file still looks "dirty".
    "EncodingProcess", "YCbCrPositioning", "YCbCrSubSampling",
    "ComponentsConfiguration", "ExifVersion", "FlashpixVersion",
    "InteropIndex", "InteropVersion",
}

STRUCTURAL_VIDEO_KEYS = {
    "major_brand", "minor_version", "compatible_brands",
    "handler_name", "vendor_id", "encoder", "language",
    "filename", "nb_streams", "nb_programs", "format_name",
    "format_long_name", "start_time", "duration", "size",
    "bit_rate", "probe_score",
}


# The ASF/WMV muxer always writes a creation_time, using the Unix epoch when no
# real date is known. That is a placeholder, not information about the author.
EPOCH_PLACEHOLDER = "1970-01-01T00:00:00"


def _is_video_metadata(key, value):
    if key.lower() in STRUCTURAL_VIDEO_KEYS:
        return False
    return not (key.lower() == "creation_time" and str(value).startswith(EPOCH_PLACEHOLDER))


def parse_gps_coordinate(coord_str, ref):
    """Parse GPS coordinate from exiftool format to decimal degrees.
    
    Args:
        coord_str: Coordinate string like "40 deg 42' 46.08\" N"
        ref: Reference like "North" or "South"
        
    Returns:
        Decimal degrees as float, or None if parsing fails
    """
    if not coord_str:
        return None
    
    try:
        match = re.search(r'(\d+)\s+deg\s+(\d+)\'\s+([\d.]+)"', coord_str)
        if not match:
            return None
        
        degrees = float(match.group(1))
        minutes = float(match.group(2))
        seconds = float(match.group(3))
        
        decimal = degrees + (minutes / 60) + (seconds / 3600)
        
        # The Ref tag wins; without it, the value may carry its own ("... W").
        hemisphere = (ref or coord_str.strip()[-1:]).lower()
        if hemisphere in {'south', 'west', 's', 'w'}:
            decimal = -decimal
        
        return round(decimal, 6)
    except (ValueError, AttributeError):
        return None


# Videos store a single ISO 6709 string in decimal degrees: "+40.7000-074.0000/".
_ISO6709 = re.compile(r"^([+-]\d{1,2}(?:\.\d+)?)([+-]\d{1,3}(?:\.\d+)?)(?:[+-]\d+(?:\.\d+)?)?/?$")


def _parse_video_location(metadata):
    for key, value in metadata.items():
        name = str(key).split(" (stream")[0].lower()
        if not (name.startswith("location") or name == "com.apple.quicktime.location.iso6709"):
            continue
        match = _ISO6709.match(str(value).strip())
        if match:
            lat, lon = float(match.group(1)), float(match.group(2))
            if abs(lat) <= 90 and abs(lon) <= 180:
                return round(lat, 6), round(lon, 6)
    return None, None


def extract_gps_location(metadata):
    """Extract GPS location from metadata and return as dict.
    
    Args:
        metadata: Dict of metadata key-value pairs
        
    Returns:
        Dict with 'latitude', 'longitude', 'maps_link' or None if no GPS
    """
    lat_str = metadata.get('GPSLatitude')
    lat_ref = metadata.get('GPSLatitudeRef')
    lon_str = metadata.get('GPSLongitude')
    lon_ref = metadata.get('GPSLongitudeRef')
    
    if lat_str and lon_str:
        lat = parse_gps_coordinate(lat_str, lat_ref)
        lon = parse_gps_coordinate(lon_str, lon_ref)
    else:
        lat, lon = _parse_video_location(metadata)

    if lat is None or lon is None:
        return None
    
    maps_link = f"https://www.google.com/maps?q={lat},{lon}"
    
    return {
        'latitude': lat,
        'longitude': lon,
        'maps_link': maps_link
    }


def read_image_metadata(path):
    """Read metadata from an image file using exiftool -j.
    
    Args:
        path: Path to image file
        
    Returns:
        Dict of metadata key-value pairs (structural keys filtered out)
        
    Raises:
        RuntimeError: If exiftool fails
    """
    cmd = ["exiftool", "-j", str(path)]
    result = subprocess.run(cmd, check=False, capture_output=True, text=True, timeout=60)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip())
    
    data = json.loads(result.stdout)
    if not data:
        return {}
    
    metadata = data[0]
    return {k: v for k, v in metadata.items() if k not in STRUCTURAL_IMAGE_KEYS}


def probe_video(path):
    """Run ffprobe on a video and return its parsed JSON (format and streams).

    Raises:
        RuntimeError: If ffprobe fails
    """
    cmd = [
        "ffprobe", "-v", "quiet",
        *FFMPEG_INPUT_GUARDS,
        "-print_format", "json",
        "-show_format", "-show_streams",
        str(path)
    ]
    result = subprocess.run(cmd, check=False, capture_output=True, text=True, timeout=60)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "ffprobe error")
    return json.loads(result.stdout)


def read_video_metadata(path):
    """Read metadata from a video file using ffprobe.
    
    Args:
        path: Path to video file
        
    Returns:
        Dict of metadata key-value pairs (structural keys filtered out)
        
    Raises:
        RuntimeError: If ffprobe fails
    """
    data = probe_video(path)
    metadata = {}
    
    if "format" in data and "tags" in data["format"]:
        for k, v in data["format"]["tags"].items():
            if _is_video_metadata(k, v):
                metadata[k] = v
    
    for stream in data.get("streams", []):
        if "tags" in stream:
            for k, v in stream["tags"].items():
                if _is_video_metadata(k, v):
                    key = f"{k} (stream {stream.get('index', '?')})"
                    metadata[key] = v
    
    return metadata


def read_image_tags(path):
    """Read image metadata with group-qualified names (``IFD0:Make``).

    Same filtering as ``read_image_metadata``, but the keys keep the exiftool
    group so individual tags can be deleted precisely. Composite tags are
    derived and cannot be written, so they are left out.
    """
    cmd = ["exiftool", "-j", "-G1", str(path)]
    result = subprocess.run(cmd, check=False, capture_output=True, text=True, timeout=60)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip())

    data = json.loads(result.stdout)
    if not data:
        return {}

    tags = {}
    for key, value in data[0].items():
        group, _, name = key.rpartition(":")
        if group in {"Composite", "ExifTool", "System"} or name in STRUCTURAL_IMAGE_KEYS:
            continue
        if name == "SourceFile":
            continue
        tags[key] = value
    return tags


def read_metadata(path, category):
    """Read metadata from a file based on its category.
    
    Args:
        path: Path to file
        category: 'image' or 'video'
        
    Returns:
        Dict of metadata key-value pairs
        
    Raises:
        RuntimeError: If underlying tool fails
        ValueError: If category is unsupported
    """
    path = Path(path)
    if category == "image":
        return read_image_metadata(path)
    elif category == "video":
        return read_video_metadata(path)
    else:
        raise ValueError(f"Unsupported category: {category}")
