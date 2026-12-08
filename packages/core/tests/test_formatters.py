"""Tests for output formatting."""

import json

from metadata_remover.formatters import (
    format_json,
    format_removal_table,
    format_table,
    truncate_value,
)


def test_truncate_value_keeps_short_values():
    assert truncate_value("Canon") == "Canon"


def test_truncate_value_shortens_long_values():
    result = truncate_value("x" * 100)

    assert len(result) == 60
    assert result.endswith("...")


def test_format_table_without_metadata():
    assert "(no metadata found)" in format_table("photo.jpg", {})


def test_format_table_shows_location_summary():
    metadata = {
        "Make": "Canon",
        "GPSLatitude": '40 deg 42\' 46.08" N',
        "GPSLatitudeRef": "North",
        "GPSLongitude": '74 deg 0\' 21.60" W',
        "GPSLongitudeRef": "West",
    }

    output = format_table("photo.jpg", metadata)

    assert "Location: 40.7128, -74.006" in output
    assert "maps?q=40.7128,-74.006" in output


def test_format_json_includes_location():
    metadata = {
        "GPSLatitude": '40 deg 42\' 46.08" N',
        "GPSLatitudeRef": "North",
        "GPSLongitude": '74 deg 0\' 21.60" W',
        "GPSLongitudeRef": "West",
    }

    payload = json.loads(format_json("photo.jpg", metadata))

    assert payload["file"] == "photo.jpg"
    assert payload["location"]["latitude"] == 40.7128
    assert payload["location"]["longitude"] == -74.006


def test_format_removal_table_lists_removed_fields():
    output = format_removal_table("photo.jpg", {"Make": "Canon"})

    assert "Metadata removed" in output
    assert "Make" in output
    assert "Canon" in output
