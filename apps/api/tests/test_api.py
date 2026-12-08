"""Tests for the HTTP API."""

import io
import json
import subprocess
import zipfile

import pytest
from fastapi.testclient import TestClient

from metadata_remover_api.config import Settings
from metadata_remover_api.main import create_app
from metadata_remover_api.security import RateLimiter


def client(**overrides):
    settings = Settings(
        max_upload_mb=overrides.pop("max_upload_mb", 200),
        rate_limit_per_hour=overrides.pop("rate_limit_per_hour", 100),
        max_concurrent=overrides.pop("max_concurrent", 2),
        **overrides,
    )
    return TestClient(create_app(settings))


def test_formats_lists_supported_types():
    response = client().get("/api/v1/formats")
    assert response.status_code == 200
    body = response.json()
    assert ".jpg" in body["images"]
    assert ".mp4" in body["videos"]
    assert body["max_upload_mb"] == 200


def test_healthz_reports_tools():
    response = client().get("/healthz")
    assert response.status_code == 200
    assert response.json()["status"] in {"ok", "degraded"}
    assert "tools" in response.json()


def test_unsupported_extension_is_rejected():
    response = client().post(
        "/api/v1/clean",
        files={"file": ("notes.txt", b"secret notes", "text/plain")},
    )
    assert response.status_code == 400


def test_empty_upload_is_rejected():
    response = client().post(
        "/api/v1/clean",
        files={"file": ("empty.png", b"", "image/png")},
    )
    assert response.status_code == 422


def test_oversized_upload_is_rejected():
    api = client(max_upload_mb=1, rate_limit_per_hour=10)
    payload = b"x" * (1024 * 1024 + 1)
    response = api.post(
        "/api/v1/clean",
        files={"file": ("big.png", payload, "image/png")},
    )
    assert response.status_code == 413


def test_rate_limit_returns_429():
    api = client(rate_limit_per_hour=1)
    first = api.post(
        "/api/v1/clean",
        files={"file": ("a.txt", b"x", "text/plain")},
    )
    second = api.post(
        "/api/v1/clean",
        files={"file": ("b.txt", b"x", "text/plain")},
    )
    assert first.status_code == 400
    assert second.status_code == 429
    assert "retry-after" in second.headers


def test_turnstile_token_required_when_configured():
    api = client(turnstile_secret="test-secret")
    response = api.post(
        "/api/v1/clean",
        files={"file": ("photo.jpg", b"nope", "image/jpeg")},
    )
    assert response.status_code == 400
    assert "verification" in response.json()["detail"].lower()


def test_fake_image_content_is_rejected():
    api = client(rate_limit_per_hour=10)
    response = api.post(
        "/api/v1/clean",
        files={"file": ("photo.jpg", b"definitely not a jpeg", "image/jpeg")},
    )
    assert response.status_code == 422


@pytest.mark.skipif(
    not all(
        __import__("shutil").which(tool)
        for tool in ("exiftool", "ffmpeg", "ffprobe")
    ),
    reason="exiftool, ffmpeg and ffprobe are required",
)
def test_clean_image_returns_zip_with_report(tmp_path):
    photo = tmp_path / "photo.jpg"
    subprocess.run(
        [
            "ffmpeg", "-v", "error", "-f", "lavfi",
            "-i", "testsrc=size=64x64:rate=1", "-frames:v", "1",
            str(photo),
        ],
        check=True,
    )
    subprocess.run(
        [
            "exiftool", "-q", "-overwrite_original",
            "-Artist=Joiseph",
            "-GPSLatitude=40.7128", "-GPSLatitudeRef=N",
            str(photo),
        ],
        check=True,
    )

    api = client(rate_limit_per_hour=10)
    response = api.post(
        "/api/v1/clean",
        files={"file": ("photo.jpg", photo.read_bytes(), "image/jpeg")},
    )
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/zip"
    assert "photo-clean.zip" in response.headers["content-disposition"]
    assert int(response.headers["x-fields-removed"]) > 0
    assert int(response.headers["x-bytes-out"]) > 0
    assert response.headers["x-verified-clean"] == "true"

    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        names = archive.namelist()
        assert "photo-clean.jpg" in names
        assert "report.json" in names
        report = json.loads(archive.read("report.json"))
        assert report["category"] == "image"
        assert report["fields_removed"] > 0
        assert report["verified_clean"] is True


@pytest.mark.skipif(
    not all(
        __import__("shutil").which(tool)
        for tool in ("exiftool", "ffmpeg", "ffprobe")
    ),
    reason="exiftool, ffmpeg and ffprobe are required",
)
def test_clean_video_returns_zip_with_report(tmp_path):
    video = tmp_path / "clip.mp4"
    subprocess.run(
        [
            "ffmpeg", "-v", "error", "-f", "lavfi",
            "-i", "testsrc=size=64x64:rate=5", "-t", "1",
            "-c:v", "mpeg4", "-q:v", "5",
            "-metadata", "title=Secreto",
            "-metadata", "comment=private note",
            str(video),
        ],
        check=True,
    )

    api = client(rate_limit_per_hour=10)
    response = api.post(
        "/api/v1/clean",
        files={"file": ("clip.mp4", video.read_bytes(), "video/mp4")},
    )
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/zip"
    assert "clip-clean.zip" in response.headers["content-disposition"]
    assert int(response.headers["x-fields-removed"]) > 0
    assert response.headers["x-verified-clean"] == "true"

    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        names = archive.namelist()
        assert "clip-clean.mp4" in names
        assert "report.json" in names
        report = json.loads(archive.read("report.json"))
        assert report["category"] == "video"
        assert report["verified_clean"] is True


def test_rate_limiter_window_and_purge():
    limiter = RateLimiter(limit=2, window_seconds=3600)

    import asyncio

    async def scenario():
        assert await limiter.allow("1.2.3.4")
        assert await limiter.allow("1.2.3.4")
        assert not await limiter.allow("1.2.3.4")
        assert await limiter.allow("5.6.7.8")

    asyncio.run(scenario())
