"""Tests for CLI argument handling, safety checks, and exit codes."""

import json
import sys

import pytest

from metadata_remover import cli

ALL_TOOLS = {"exiftool": True, "ffmpeg": True, "ffprobe": True}
NO_TOOLS = {"exiftool": False, "ffmpeg": False, "ffprobe": False}


def run_cli(monkeypatch, *argv):
    monkeypatch.setattr(sys, "argv", ["assets-metadata-remover", *argv])
    with pytest.raises(SystemExit) as exc_info:
        cli.main()
    return exc_info.value.code


def test_clean_rejects_missing_input(monkeypatch, tmp_path):
    assert run_cli(monkeypatch, "clean", str(tmp_path / "nope")) == 2


def test_clean_rejects_output_equal_to_input(monkeypatch, tmp_path, capsys):
    (tmp_path / "photo.jpg").write_bytes(b"x")
    monkeypatch.setattr(cli, "check_tools", lambda: ALL_TOOLS)

    code = run_cli(monkeypatch, "clean", str(tmp_path), "-o", str(tmp_path))

    assert code == 2
    assert "different from the input" in capsys.readouterr().err


def test_clean_rejects_output_parent_of_input(monkeypatch, tmp_path, capsys):
    child = tmp_path / "child"
    child.mkdir()
    monkeypatch.setattr(cli, "check_tools", lambda: ALL_TOOLS)

    code = run_cli(monkeypatch, "clean", str(child), "-o", str(tmp_path))

    assert code == 2
    assert "cannot be a parent" in capsys.readouterr().err


def test_clean_exits_2_when_everything_is_skipped_for_missing_tools(
    monkeypatch, tmp_path
):
    (tmp_path / "photo.jpg").write_bytes(b"x")
    monkeypatch.setattr(cli, "check_tools", lambda: NO_TOOLS)

    code = run_cli(
        monkeypatch, "clean", str(tmp_path), "-o", str(tmp_path / "out")
    )

    assert code == 2


def test_clean_dry_run_writes_nothing(monkeypatch, tmp_path, capsys):
    (tmp_path / "photo.jpg").write_bytes(b"x")
    monkeypatch.setattr(cli, "check_tools", lambda: ALL_TOOLS)
    output = tmp_path / "out"

    code = run_cli(
        monkeypatch, "clean", str(tmp_path), "-o", str(output), "--dry-run"
    )

    assert code == 0
    assert not output.exists()
    assert "WOULD CLEAN" in capsys.readouterr().out


def test_clean_returns_1_when_a_file_fails(monkeypatch, tmp_path):
    (tmp_path / "photo.jpg").write_bytes(b"x")
    monkeypatch.setattr(cli, "check_tools", lambda: ALL_TOOLS)

    def failing_clean(src, dst):
        raise RuntimeError("boom")

    monkeypatch.setattr(cli, "clean_image", failing_clean)

    code = run_cli(
        monkeypatch, "clean", str(tmp_path), "-o", str(tmp_path / "out")
    )

    assert code == 1


def test_read_rejects_missing_input(monkeypatch, tmp_path):
    assert run_cli(monkeypatch, "read", str(tmp_path / "nope")) == 2


def test_read_json_includes_location(monkeypatch, tmp_path, capsys):
    (tmp_path / "photo.jpg").write_bytes(b"x")
    monkeypatch.setattr(cli, "check_tools", lambda: ALL_TOOLS)
    monkeypatch.setattr(
        cli,
        "read_metadata",
        lambda src, category: {
            "Make": "Canon",
            "GPSLatitude": '40 deg 42\' 46.08" N',
            "GPSLatitudeRef": "North",
            "GPSLongitude": '74 deg 0\' 21.60" W',
            "GPSLongitudeRef": "West",
        },
    )

    code = run_cli(monkeypatch, "read", str(tmp_path), "--json")

    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload[0]["metadata"]["Make"] == "Canon"
    assert payload[0]["location"]["latitude"] == 40.7128


def test_read_returns_2_when_tool_is_missing(monkeypatch, tmp_path):
    (tmp_path / "photo.jpg").write_bytes(b"x")
    monkeypatch.setattr(cli, "check_tools", lambda: NO_TOOLS)

    assert run_cli(monkeypatch, "read", str(tmp_path)) == 2
