"""Tests for reading metadata through exiftool/ffprobe JSON output."""

import json
from types import SimpleNamespace

import pytest

from metadata_remover import metadata as metadata_module
from metadata_remover.metadata import _is_video_metadata


def fake_run(stdout, returncode=0, stderr=""):
    def _run(cmd, **kwargs):
        return SimpleNamespace(returncode=returncode, stdout=stdout, stderr=stderr)

    return _run


def test_read_image_metadata_filters_structural_keys(monkeypatch):
    payload = json.dumps(
        [
            {
                "SourceFile": "photo.jpg",
                "EncodingProcess": "Baseline DCT, Huffman coding",
                "YCbCrSubSampling": "YCbCr4:4:4 (1 1)",
                "ExifVersion": "0232",
                "Make": "Canon",
                "GPSLatitude": '40 deg 42\' 46.08" N',
            }
        ]
    )
    monkeypatch.setattr(metadata_module.subprocess, "run", fake_run(payload))

    result = metadata_module.read_image_metadata("photo.jpg")

    assert result == {
        "Make": "Canon",
        "GPSLatitude": '40 deg 42\' 46.08" N',
    }


def test_read_image_metadata_raises_on_tool_failure(monkeypatch):
    monkeypatch.setattr(
        metadata_module.subprocess, "run", fake_run("", returncode=1, stderr="boom")
    )

    with pytest.raises(RuntimeError, match="boom"):
        metadata_module.read_image_metadata("photo.jpg")


def test_read_video_metadata_filters_structural_tags(monkeypatch):
    payload = json.dumps(
        {
            "format": {
                "tags": {
                    "major_brand": "isom",
                    "encoder": "Lavf63.1.102",
                    "title": "Secreto",
                }
            },
            "streams": [
                {
                    "index": 0,
                    "tags": {
                        "handler_name": "VideoHandler",
                        "language": "und",
                        "comment": "private note",
                    },
                }
            ],
        }
    )
    monkeypatch.setattr(metadata_module.subprocess, "run", fake_run(payload))

    result = metadata_module.read_video_metadata("clip.mp4")

    assert result == {
        "title": "Secreto",
        "comment (stream 0)": "private note",
    }


def test_read_metadata_rejects_unsupported_category(tmp_path):
    with pytest.raises(ValueError, match="Unsupported category"):
        metadata_module.read_metadata(tmp_path / "file.bin", "audio")


def test_epoch_placeholder_is_not_metadata_but_real_dates_are():
    assert not _is_video_metadata("creation_time", "1970-01-01T00:00:00.000000Z")
    assert _is_video_metadata("creation_time", "2024-05-01T10:20:30.000000Z")
