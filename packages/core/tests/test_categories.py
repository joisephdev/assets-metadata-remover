"""Selecting which metadata categories to remove."""

import subprocess

import pytest

from metadata_remover.categories import (
    CATEGORIES,
    classify_key,
    normalize_selection,
)
from metadata_remover.cleaner import clean_asset, clean_image, clean_video, verify_clean
from metadata_remover.metadata import read_metadata
from metadata_remover.utils import check_tools


@pytest.mark.parametrize(
    "key,expected",
    [
        ("GPSLatitude", "location"),
        ("GPSDateStamp", "location"),
        ("location-eng", "location"),
        ("com.apple.quicktime.location.ISO6709", "location"),
        ("Make", "device"),
        ("LensModel", "device"),
        ("ISO", "device"),
        ("ExposureTime", "device"),
        ("ShutterSpeed", "device"),
        ("SubSecTimeOriginal", "dates"),
        ("OffsetTime", "dates"),
        ("DateTimeOriginal", "dates"),
        ("creation_time (stream 1)", "dates"),
        ("Artist", "author"),
        ("Copyright", "author"),
        ("Software", "software"),
        ("CreatorTool", "software"),
        ("Comment", "description"),
        ("title", "description"),
        ("ThumbnailImage", "thumbnail"),
        ("ThumbnailOffset", "thumbnail"),
        ("IFD0:Make", "device"),
        ("SomethingUnheardOf", "other"),
    ],
)
def test_classify_key(key, expected):
    assert classify_key(key) == expected


def test_normalize_selection_validates():
    assert normalize_selection(None) == frozenset(CATEGORIES)
    assert normalize_selection(["Location", " dates "]) == {"location", "dates"}
    with pytest.raises(ValueError):
        normalize_selection(["locatoin"])
    with pytest.raises(ValueError):
        normalize_selection([])


needs_tools = pytest.mark.skipif(
    not all(check_tools().values()),
    reason="exiftool, ffmpeg and ffprobe are required",
)


def make_photo(path):
    subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=64x64:rate=1",
         "-frames:v", "1", str(path)],
        check=True,
    )
    subprocess.run(
        ["exiftool", "-q", "-overwrite_original", "-Make=Canon", "-Model=EOS",
         "-Artist=Joiseph", "-Software=Editor", "-Comment=hola",
         "-DateTimeOriginal=2020:01:01 10:00:00",
         "-GPSLatitude=40.7", "-GPSLatitudeRef=N",
         "-GPSLongitude=74.0", "-GPSLongitudeRef=W", str(path)],
        check=True,
    )


def make_video(path):
    subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=64x64:rate=5",
         "-t", "1", "-c:v", "mpeg4", "-q:v", "5",
         "-metadata", "title=Secreto", "-metadata", "artist=Joiseph",
         "-metadata", "location=+40.7000-074.0000/",
         "-metadata", "creation_time=2020-01-01T10:00:00Z", str(path)],
        check=True,
    )


@needs_tools
def test_image_removes_only_the_selected_categories(tmp_path):
    src = tmp_path / "in.jpg"
    make_photo(src)
    out = tmp_path / "out.jpg"

    clean_image(src, out, remove=["location", "author"])
    left = read_metadata(out, "image")

    assert not any(k.startswith("GPS") for k in left)
    assert "Artist" not in left
    assert left["Make"] == "Canon"
    assert left["Software"] == "Editor"
    assert left["Comment"] == "hola"
    assert "DateTimeOriginal" in left


@needs_tools
def test_image_selecting_every_category_is_a_full_strip(tmp_path):
    src = tmp_path / "in.jpg"
    make_photo(src)
    out = tmp_path / "out.jpg"

    clean_image(src, out, remove=list(CATEGORIES))

    assert read_metadata(out, "image") == {}


@needs_tools
def test_image_with_nothing_matching_is_copied_unchanged(tmp_path):
    src = tmp_path / "in.jpg"
    make_photo(src)
    out = tmp_path / "out.jpg"

    clean_image(src, out, remove=["thumbnail"])

    assert read_metadata(out, "image") == read_metadata(src, "image")


@needs_tools
def test_video_removes_only_the_selected_categories(tmp_path):
    src = tmp_path / "in.mp4"
    make_video(src)
    out = tmp_path / "out.mp4"

    clean_video(src, out, remove=["location", "dates"])
    left = read_metadata(out, "video")

    assert not any("location" in k or "creation_time" in k for k in left)
    assert left["title"] == "Secreto"
    assert left["artist"] == "Joiseph"


@needs_tools
def test_verify_only_counts_the_selected_categories(tmp_path):
    src = tmp_path / "in.jpg"
    make_photo(src)
    out = tmp_path / "out.jpg"
    tools = check_tools()

    clean_asset(src, out, "image", remove=["location"])

    assert verify_clean(out, "image", tools, remove=["location"]) == []
    assert verify_clean(out, "image", tools) != []


@needs_tools
def test_hostile_tag_names_are_not_passed_to_exiftool(tmp_path, monkeypatch):
    from metadata_remover import cleaner

    monkeypatch.setattr(
        cleaner, "read_image_tags", lambda _src: {"XMP:Evil=-o": "x", "-execute": "y"}
    )
    assert cleaner._image_delete_args("ignored", frozenset(CATEGORIES)) == []
