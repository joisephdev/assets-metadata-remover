"""End-to-end tests against real exiftool/ffmpeg binaries.

These are skipped automatically when the system tools are not installed.
"""

import subprocess
from argparse import Namespace

import pytest

from metadata_remover.cli import main_clean, verify_clean
from metadata_remover.metadata import read_metadata
from metadata_remover.utils import check_tools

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
