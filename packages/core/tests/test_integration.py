"""End-to-end tests against real exiftool/ffmpeg binaries.

These are skipped automatically when the system tools are not installed.
"""

import subprocess
from argparse import Namespace

import pytest

from metadata_remover.cleaner import clean_image, clean_video
from metadata_remover.cli import main_clean, verify_clean
from metadata_remover.metadata import read_metadata
from metadata_remover.utils import category_for_suffix, check_tools

pytestmark = pytest.mark.skipif(
    not all(check_tools().values()),
    reason="exiftool, ffmpeg and ffprobe are required",
)


def make_photo(path):
    subprocess.run(
        [
            "ffmpeg", "-v", "error", "-f", "lavfi",
            "-i", "testsrc=size=64x64:rate=1", "-frames:v", "1",
            str(path),
        ],
        check=True,
    )
    subprocess.run(
        [
            "exiftool", "-q", "-overwrite_original",
            "-Make=Canon", "-Model=Canon EOS 5D Mark IV",
            "-Artist=Joiseph",
            "-GPSLatitude=40.7128", "-GPSLatitudeRef=N",
            "-GPSLongitude=-74.0060", "-GPSLongitudeRef=W",
            str(path),
        ],
        check=True,
    )


def make_video(path):
    subprocess.run(
        [
            "ffmpeg", "-v", "error", "-f", "lavfi",
            "-i", "testsrc=size=64x64:rate=5", "-t", "1",
            "-c:v", "mpeg4", "-q:v", "5",
            "-metadata", "title=Secreto",
            "-metadata", "comment=private note",
            str(path),
        ],
        check=True,
    )


def clean_args(src, dst, verify=True):
    return Namespace(
        input=str(src),
        output=str(dst),
        dry_run=False,
        verbose=False,
        verify=verify,
        report=False,
    )


def test_clean_image_removes_metadata_and_verifies_clean(tmp_path, capsys):
    src = tmp_path / "photo.jpg"
    make_photo(src)
    original = src.read_bytes()
    output = tmp_path / "clean"

    code = main_clean(clean_args(src, output))

    captured = capsys.readouterr()
    dst = output / "photo.jpg"
    assert code == 0
    assert dst.exists()
    assert read_metadata(dst, "image") == {}
    assert verify_clean(dst, "image", check_tools()) == []
    assert "VERIFY WARNING" not in captured.out
    assert "VERIFY OK" not in captured.out
    assert src.read_bytes() == original


def test_clean_video_removes_metadata_and_verifies_clean(tmp_path, capsys):
    src = tmp_path / "clip.mp4"
    make_video(src)
    original = src.read_bytes()
    output = tmp_path / "clean"

    code = main_clean(clean_args(src, output))

    capsys.readouterr()
    dst = output / "clip.mp4"
    assert code == 0
    assert dst.exists()
    assert read_metadata(dst, "video") == {}
    assert verify_clean(dst, "video", check_tools()) == []
    assert src.read_bytes() == original


def test_clean_image_keeps_orientation(tmp_path):
    src = tmp_path / "rotated.jpg"
    make_photo(src)
    subprocess.run(
        ["exiftool", "-q", "-overwrite_original", "-n", "-Orientation=6", str(src)],
        check=True,
    )
    dst = tmp_path / "clean.jpg"

    clean_image(src, dst)

    orientation = subprocess.run(
        ["exiftool", "-s3", "-n", "-Orientation", str(dst)],
        check=True, capture_output=True, text=True,
    ).stdout.strip()
    assert orientation == "6"
    assert read_metadata(dst, "image") == {}


def test_clean_video_keeps_all_audio_tracks(tmp_path):
    src = tmp_path / "two-audio.mkv"
    subprocess.run(
        [
            "ffmpeg", "-v", "error",
            "-f", "lavfi", "-i", "testsrc=size=64x64:rate=5:duration=1",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
            "-f", "lavfi", "-i", "sine=frequency=880:duration=1",
            "-map", "0", "-map", "1", "-map", "2", "-c:v", "mpeg4",
            str(src),
        ],
        check=True,
    )
    dst = tmp_path / "clean.mkv"

    clean_video(src, dst)

    streams = subprocess.run(
        [
            "ffprobe", "-v", "error", "-show_entries", "stream=codec_type",
            "-of", "csv=p=0", str(dst),
        ],
        check=True, capture_output=True, text=True,
    ).stdout.split()
    assert streams == ["video", "audio", "audio"]


def test_bmp_is_not_advertised_as_supported():
    assert category_for_suffix(".bmp") == "unsupported"
