"""Tests for file collection helpers."""

from metadata_remover.utils import collect_files


def test_collect_files_single_supported_file(tmp_path):
    photo = tmp_path / "photo.JPG"
    photo.write_bytes(b"x")

    assert collect_files(photo) == [(photo.resolve(), "image")]


def test_collect_files_single_unsupported_file(tmp_path):
    notes = tmp_path / "notes.txt"
    notes.write_text("x")

    assert collect_files(notes) == [(notes.resolve(), "unsupported")]


def test_collect_files_walks_directories_case_insensitively(tmp_path):
    (tmp_path / "nested").mkdir()
    (tmp_path / "photo.JPEG").write_bytes(b"x")
    (tmp_path / "nested" / "clip.MP4").write_bytes(b"x")
    (tmp_path / "nested" / "notes.txt").write_text("x")

    collected = {path.name: category for path, category in collect_files(tmp_path)}

    assert collected == {
        "photo.JPEG": "image",
        "clip.MP4": "video",
        "notes.txt": "unsupported",
    }


def test_collect_files_does_not_follow_directory_symlinks(tmp_path, tmp_path_factory):
    outside = tmp_path_factory.mktemp("outside")
    (outside / "outside.jpg").write_bytes(b"x")
    (tmp_path / "link").symlink_to(outside, target_is_directory=True)
    (tmp_path / "photo.jpg").write_bytes(b"x")

    names = [path.name for path, _ in collect_files(tmp_path)]

    assert names == ["photo.jpg"]
