"""Tests for the HTTP API."""

import asyncio
import io
import json
import os
import subprocess
import tempfile
import threading
import time
import zipfile

import httpx
import pytest
from fastapi.testclient import TestClient

from metadata_remover_api import main
from metadata_remover_api.config import Settings
from metadata_remover_api.main import create_app
from metadata_remover_api.security import RateLimiter
from metadata_remover_api.validation import InvalidAsset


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


def test_healthz_exposes_only_the_status():
    response = client().get("/healthz")
    assert response.status_code == 200
    assert response.json().keys() == {"status"}
    assert response.json()["status"] in {"ok", "degraded"}


def test_docs_are_off_by_default():
    api = TestClient(create_app(Settings()))
    assert api.get("/docs").status_code == 404
    assert api.get("/openapi.json").status_code == 404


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

    async def scenario():
        assert await limiter.allow("1.2.3.4")
        assert await limiter.allow("1.2.3.4")
        assert not await limiter.allow("1.2.3.4")
        assert await limiter.allow("5.6.7.8")

    asyncio.run(scenario())


def test_forged_forwarded_for_does_not_bypass_rate_limit():
    api = client(rate_limit_per_hour=1, trust_proxy=True)
    statuses = [
        api.post(
            "/api/v1/clean",
            files={"file": ("a.txt", b"x", "text/plain")},
            headers={"x-forwarded-for": f"1.1.1.{index}, 9.9.9.9"},
        ).status_code
        for index in range(2)
    ]
    assert statuses == [400, 429]


@pytest.mark.skipif(
    not all(
        __import__("shutil").which(tool)
        for tool in ("exiftool", "ffmpeg", "ffprobe")
    ),
    reason="exiftool, ffmpeg and ffprobe are required",
)
def test_upload_named_like_internal_file_is_cleaned(tmp_path):
    photo = tmp_path / "input.jpg"
    subprocess.run(
        [
            "ffmpeg", "-v", "error", "-f", "lavfi",
            "-i", "testsrc=size=64x64:rate=1", "-frames:v", "1",
            str(photo),
        ],
        check=True,
    )

    response = client().post(
        "/api/v1/clean",
        files={"file": ("input.jpg", photo.read_bytes(), "image/jpeg")},
    )
    assert response.status_code == 200, response.text
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        assert "input-clean.jpg" in archive.namelist()


def test_unreachable_turnstile_returns_503():
    api = client(turnstile_secret="s", turnstile_verify_url="http://127.0.0.1:1/")
    response = api.post(
        "/api/v1/clean",
        files={"file": ("a.jpg", b"x", "image/jpeg")},
        data={"turnstile_token": "t"},
    )
    assert response.status_code == 503


def test_busy_server_rejects_before_reading_the_upload(monkeypatch):
    monkeypatch.setattr(main, "QUEUE_TIMEOUT_S", 0.05)
    app = create_app(Settings(max_concurrent=1))

    async def scenario():
        reading = asyncio.Event()
        finish = asyncio.Event()

        async def slow_body():
            reading.set()
            await finish.wait()
            yield b""

        reads = []

        async def unread_body():
            reads.append(True)
            yield b""

        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as api:
            headers = {"content-type": "multipart/form-data; boundary=x"}
            first = asyncio.create_task(
                api.post("/api/v1/clean", content=slow_body(), headers=headers)
            )
            await asyncio.wait_for(reading.wait(), timeout=5)
            second = await api.post("/api/v1/clean", content=unread_body())
            finish.set()
            await first
        return second.status_code, reads

    assert asyncio.run(scenario()) == (503, [])


def test_slow_upload_times_out():
    app = create_app(Settings(upload_timeout_s=0.05))

    async def scenario():
        async def stalled_body():
            yield b"--x\r\n"
            await asyncio.sleep(1)
            yield b""

        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as api:
            response = await api.post(
                "/api/v1/clean",
                content=stalled_body(),
                headers={"content-type": "multipart/form-data; boundary=x"},
            )
        return response.status_code

    assert asyncio.run(scenario()) == 408


def test_file_work_runs_outside_the_event_loop(monkeypatch):
    on_loop = {}

    def probe(name, result):
        def run(*args):
            try:
                asyncio.get_running_loop()
                on_loop[name] = True
            except RuntimeError:
                on_loop[name] = False
            if name == "clean_asset":
                args[1].write_bytes(b"clean")
            if name == "build_zip":
                args[1].write_bytes(b"zip")
            return result

        return run

    results = {
        "validate_asset": None,
        "read_metadata": {},
        "clean_asset": None,
        "verify_clean": [],
        "build_zip": None,
    }
    for name, result in results.items():
        monkeypatch.setattr(main, name, probe(name, result))

    response = client().post("/api/v1/clean", files={"file": ("a.jpg", b"x", "image/jpeg")})

    assert response.status_code == 200, response.text
    assert on_loop == dict.fromkeys(results, False)


def _stub_tools(monkeypatch, clean=None):
    def write_output(src, dst, category, timeout, remove=None):
        dst.write_bytes(b"clean")

    monkeypatch.setattr(main, "validate_asset", lambda path, category: None)
    monkeypatch.setattr(main, "read_metadata", lambda path, category: {})
    monkeypatch.setattr(main, "clean_asset", clean or write_output)
    monkeypatch.setattr(main, "verify_clean", lambda path, category, tools, remove=None: [])


@pytest.mark.parametrize("outcome", ["ok", "invalid", "tool-failure"])
def test_workdir_is_removed_after_every_outcome(monkeypatch, tmp_path, outcome):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    _stub_tools(monkeypatch)
    if outcome == "invalid":
        def reject(path, category):
            raise InvalidAsset("nope")

        monkeypatch.setattr(main, "validate_asset", reject)
    if outcome == "tool-failure":
        def fail(src, dst, category, timeout, remove=None):
            dst.write_bytes(b"partial")
            raise RuntimeError("boom")

        monkeypatch.setattr(main, "clean_asset", fail)

    response = client().post("/api/v1/clean", files={"file": ("a.jpg", b"x", "image/jpeg")})

    assert response.status_code == {"ok": 200, "invalid": 422, "tool-failure": 500}[outcome]
    assert list(tmp_path.iterdir()) == []


def test_workdir_is_removed_when_client_disconnects_while_processing(monkeypatch, tmp_path):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    started = threading.Event()
    release = threading.Event()

    def slow_clean(src, dst, category, timeout, remove=None):
        started.set()
        release.wait(5)
        dst.write_bytes(b"clean")

    _stub_tools(monkeypatch, clean=slow_clean)
    app = create_app(Settings())

    async def scenario():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as api:
            request = asyncio.create_task(
                api.post("/api/v1/clean", files={"file": ("a.jpg", b"x", "image/jpeg")})
            )
            while not started.is_set():
                await asyncio.sleep(0.01)
            request.cancel()
            with pytest.raises(asyncio.CancelledError):
                await request
        release.set()

    asyncio.run(scenario())
    assert list(tmp_path.iterdir()) == []


def test_sweeper_removes_orphaned_workdirs_but_keeps_fresh_ones(monkeypatch, tmp_path):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.setattr(main, "SWEEP_INTERVAL_S", 0.05)
    settings = Settings(upload_timeout_s=0, process_timeout_s=0)
    orphan = tmp_path / "mr-orphan"
    fresh = tmp_path / "mr-fresh"

    with TestClient(create_app(settings)):
        # Created after startup, so only the periodic sweep can remove it.
        orphan.mkdir()
        fresh.mkdir()
        old = time.time() - main._stale_age_s(settings) - 60
        os.utime(orphan, (old, old))
        deadline = time.time() + 5
        while orphan.exists() and time.time() < deadline:
            time.sleep(0.05)

    assert not orphan.exists()
    assert fresh.exists()


def _photo_with_metadata(tmp_path):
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
            "exiftool", "-q", "-overwrite_original", "-Artist=Joiseph",
            "-GPSLatitude=40.7128", "-GPSLatitudeRef=N",
            "-GPSLongitude=74.0060", "-GPSLongitudeRef=W",
            str(photo),
        ],
        check=True,
    )
    return photo


@pytest.mark.skipif(
    not all(__import__("shutil").which(tool) for tool in ("exiftool", "ffmpeg", "ffprobe")),
    reason="exiftool, ffmpeg and ffprobe are required",
)
def test_analyze_reports_metadata_without_cleaning(monkeypatch, tmp_path):
    photo = _photo_with_metadata(tmp_path)
    workdirs = tmp_path / "work"
    workdirs.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(workdirs))

    response = client().post(
        "/api/v1/analyze",
        files={"file": ("photo.jpg", photo.read_bytes(), "image/jpeg")},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["file"] == "photo.jpg"
    assert body["category"] == "image"
    assert body["bytes"] == photo.stat().st_size
    fields = {item["key"]: item["value"] for item in body["fields"]}
    assert fields["Artist"] == "Joiseph"
    assert body["count"] == len(body["fields"])
    assert body["location"]["latitude"] == pytest.approx(40.7128, abs=1e-3)
    assert body["location"]["longitude"] == pytest.approx(-74.006, abs=1e-3)
    assert "cache-control" in response.headers
    assert list(workdirs.iterdir()) == []


def test_analyze_validates_like_clean():
    api = client(rate_limit_per_hour=10)
    unsupported = api.post(
        "/api/v1/analyze", files={"file": ("notes.txt", b"x", "text/plain")}
    )
    empty = api.post("/api/v1/analyze", files={"file": ("e.jpg", b"", "image/jpeg")})
    fake = api.post("/api/v1/analyze", files={"file": ("p.jpg", b"not a jpeg", "image/jpeg")})
    assert (unsupported.status_code, empty.status_code, fake.status_code) == (400, 422, 422)


def test_analyze_requires_turnstile_token_when_configured():
    response = client(turnstile_secret="s").post(
        "/api/v1/analyze", files={"file": ("a.jpg", b"x", "image/jpeg")}
    )
    assert response.status_code == 400


def test_analyze_has_its_own_rate_limit():
    api = client(rate_limit_per_hour=1)
    file = {"file": ("a.txt", b"x", "text/plain")}
    statuses = [
        api.post("/api/v1/analyze", files=file).status_code,
        api.post("/api/v1/analyze", files=file).status_code,
        api.post("/api/v1/clean", files=file).status_code,
    ]
    assert statuses == [400, 429, 400]


def test_analyze_truncates_huge_values_and_removes_workdir(monkeypatch, tmp_path):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.setattr(main, "validate_asset", lambda path, category: None)
    monkeypatch.setattr(
        main, "read_metadata", lambda path, category: {"Comment": "x" * 5000, "Count": 3}
    )

    response = client().post("/api/v1/analyze", files={"file": ("a.jpg", b"x", "image/jpeg")})

    fields = {item["key"]: item["value"] for item in response.json()["fields"]}
    assert len(fields["Comment"]) == main.MAX_DISPLAY_VALUE_CHARS
    assert fields["Count"] == 3
    assert list(tmp_path.iterdir()) == []


def test_client_ip_accepts_only_valid_addresses():
    class Req:
        def __init__(self, headers, host="10.0.0.9"):
            self.headers = headers
            self.client = type("C", (), {"host": host})()

    from metadata_remover_api.security import client_ip

    assert client_ip(Req({"x-real-ip": "203.0.113.5"}), True) == "203.0.113.5"
    assert client_ip(Req({"x-real-ip": "2001:db8::1"}), True) == "2001:db8::1"
    assert client_ip(Req({"x-real-ip": "1.1.1.1, evil"}), True) == "10.0.0.9"
    assert client_ip(Req({"x-forwarded-for": "9.9.9.9, 8.8.8.8"}), True) == "8.8.8.8"
    assert client_ip(Req({"x-real-ip": "203.0.113.5"}), False) == "10.0.0.9"


@pytest.mark.skipif(not __import__("shutil").which("ffmpeg"), reason="ffmpeg is required")
def test_video_in_an_unlisted_container_is_rejected(tmp_path):
    sneaky = tmp_path / "sneaky.mkv"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=64x64:rate=5",
         "-t", "1", "-c:v", "mpeg2video", "-f", "mpegts", str(sneaky)],
        check=True,
    )
    response = client().post(
        "/api/v1/clean", files={"file": ("sneaky.mkv", sneaky.read_bytes(), "video/x-matroska")}
    )
    assert response.status_code == 422


def test_analyze_labels_each_field_with_its_group(tmp_path):
    photo = _photo_with_metadata(tmp_path)
    body = client().post(
        "/api/v1/analyze",
        files={"file": ("photo.jpg", photo.read_bytes(), "image/jpeg")},
    ).json()
    groups = {item["key"]: item["group"] for item in body["fields"]}
    assert groups["Artist"] == "author"
    assert groups["GPSLatitude"] == "location"
    assert "location" in body["groups"]


def test_clean_removes_only_the_requested_groups(tmp_path):
    photo = _photo_with_metadata(tmp_path)
    subprocess.run(
        ["exiftool", "-q", "-overwrite_original", "-Make=Canon", str(photo)], check=True
    )
    response = client().post(
        "/api/v1/clean",
        files={"file": ("photo.jpg", photo.read_bytes(), "image/jpeg")},
        data={"remove": "location,author"},
    )
    assert response.status_code == 200, response.text
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        report = json.loads(archive.read("report.json"))
        cleaned = tmp_path / "out.jpg"
        cleaned.write_bytes(archive.read("photo-clean.jpg"))
    assert report["removed_groups"] == ["author", "location"]
    assert report["verified_clean"] is True
    left = subprocess.run(
        ["exiftool", "-j", str(cleaned)], capture_output=True, text=True, check=True
    ).stdout
    assert "GPSLatitude" not in left and "Joiseph" not in left
    assert "Canon" in left


def test_clean_rejects_unknown_groups():
    response = client().post(
        "/api/v1/clean",
        files={"file": ("photo.jpg", b"x", "image/jpeg")},
        data={"remove": "locatoin"},
    )
    assert response.status_code == 422
