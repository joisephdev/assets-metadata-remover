"""Tests for GPS parsing and location extraction."""

import pytest

from metadata_remover.metadata import extract_gps_location, parse_gps_coordinate


@pytest.mark.parametrize(
    ("coord", "ref", "expected"),
    [
        ('40 deg 42\' 46.08" N', "North", 40.7128),
        ('40 deg 42\' 46.08" N', "South", -40.7128),
        ('74 deg 0\' 21.60" W', "West", -74.006),
        ('74 deg 0\' 21.60" W', "East", 74.006),
    ],
)
def test_parse_gps_coordinate(coord, ref, expected):
    assert parse_gps_coordinate(coord, ref) == expected


def test_parse_gps_coordinate_returns_none_for_invalid_input():
    assert parse_gps_coordinate("", "North") is None
    assert parse_gps_coordinate("not a coordinate", "North") is None
    assert parse_gps_coordinate(None, "North") is None


def test_extract_gps_location_builds_decimal_coordinates_and_link():
    metadata = {
        "GPSLatitude": '40 deg 42\' 46.08" N',
        "GPSLatitudeRef": "North",
        "GPSLongitude": '74 deg 0\' 21.60" W',
        "GPSLongitudeRef": "West",
    }

    location = extract_gps_location(metadata)

    assert location == {
        "latitude": 40.7128,
        "longitude": -74.006,
        "maps_link": "https://www.google.com/maps?q=40.7128,-74.006",
    }


def test_extract_gps_location_returns_none_without_coordinates():
    assert extract_gps_location({}) is None
    assert extract_gps_location({"GPSLatitude": '40 deg 42\' 46.08" N'}) is None
