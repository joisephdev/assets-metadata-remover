"""Tests for the usage tracker and its report."""

import json
import sqlite3
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from metadata_remover_api import main, stats
from metadata_remover_api.config import Settings
from metadata_remover_api.main import create_app
from metadata_remover_api.tracker import Tracker, outcome_for

HAVE_TOOLS = all(__import__("shutil").which(t) for t in ("exiftool", "ffmpeg", "ffprobe"))


def tracked_client(tmp_path, **overrides):
    db = tmp_path / "data" / "tracker.db"
    settings = Settings(
        tracker_db=str(db),
        rate_limit_per_hour=overrides.pop("rate_limit_per_hour", 100),
        **overrides,
    )
    return TestClient(create_app(settings)), db


def rows(db):
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    try:
        return [dict(row) for row in conn.execute("SELECT * FROM events ORDER BY id")]
    finally:
        conn.close()


def stub_processing(monkeypatch, metadata=None):
    metadata = metadata if metadata is not None else {"Artist": "Joiseph", "Secret": "do-not-store"}
    monkeypatch.setattr(main, "validate_asset", lambda path, category: None)
    monkeypatch.setattr(main, "read_metadata", lambda path, category: metadata)
    monkeypatch.setattr(main, "clean_asset", lambda src, dst, category, timeout, remove=None: dst.write_bytes(b"c"))
    monkeypatch.setattr(main, "verify_clean", lambda path, category, tools, remove=None: [])


def test_outcome_buckets():
    assert [outcome_for(s) for s in (200, 400, 422, 429, 499, 500, 503)] == [
        "ok", "rejected", "rejected", "rate_limited", "aborted", "error", "error",
    ]


def test_clean_request_is_recorded_with_file_details(monkeypatch, tmp_path):
    stub_processing(monkeypatch)
    api, db = tracked_client(tmp_path, trust_proxy=True)

    response = api.post(
        "/api/v1/clean",
        files={"file": ("Vacaciones Ibiza.JPG", b"x" * 100, "image/jpeg")},
        headers={"x-real-ip": "203.0.113.7", "cf-ipcountry": "es", "user-agent": "pytest-agent"},
    )

    assert response.status_code == 200
    (row,) = rows(db)
    assert row["event"] == "clean" and row["status"] == 200 and row["outcome"] == "ok"
    assert row["ip"] == "203.0.113.7" and row["country"] == "ES"
    assert row["user_agent"] == "pytest-agent"
    assert row["file_name"] == "Vacaciones Ibiza.JPG" and row["ext"] == ".jpg"
    assert row["category"] == "image" and row["bytes_in"] == 100 and row["bytes_out"] == 1
    assert row["fields_found"] == 2 and row["has_gps"] == 0 and row["verified_clean"] == 1
    assert row["duration_ms"] >= 0 and row["ts"].endswith("+00:00")


def test_analyze_records_gps_flag_but_never_the_metadata(monkeypatch, tmp_path):
    stub_processing(
        monkeypatch,
        {"GPSLatitude": "40 deg 42' 46.08\" N", "GPSLatitudeRef": "North",
         "GPSLongitude": "74 deg 0' 21.6\" W", "GPSLongitudeRef": "West", "Artist": "Secret Person"},
    )
    api, db = tracked_client(tmp_path)

    api.post("/api/v1/analyze", files={"file": ("a.jpg", b"x", "image/jpeg")})

    (row,) = rows(db)
    assert row["event"] == "analyze" and row["has_gps"] == 1 and row["fields_found"] == 5
    stored = json.dumps(row)
    for secret in ("Secret Person", "40 deg", "74 deg", "40.7"):
        assert secret not in stored
    assert b"Secret Person" not in db.read_bytes()


def test_rejected_and_rate_limited_requests_are_recorded(tmp_path):
    api, db = tracked_client(tmp_path, rate_limit_per_hour=1)
    api.post("/api/v1/clean", files={"file": ("notes.txt", b"x", "text/plain")})
    api.post("/api/v1/clean", files={"file": ("notes.txt", b"x", "text/plain")})

    first, second = rows(db)
    assert (first["status"], first["outcome"], first["file_name"]) == (400, "rejected", "notes.txt")
    assert "Unsupported" in first["error"]
    assert (second["status"], second["outcome"]) == (429, "rate_limited")


def test_other_endpoints_are_not_recorded(tmp_path):
    api, db = tracked_client(tmp_path)
    api.get("/healthz")
    api.get("/api/v1/formats")
    assert rows(db) == []


def test_forged_proxy_headers_cannot_poison_the_database(monkeypatch, tmp_path):
    stub_processing(monkeypatch)
    api, db = tracked_client(tmp_path, trust_proxy=True)

    api.post(
        "/api/v1/clean",
        files={"file": ("a.jpg", b"x", "image/jpeg")},
        headers={"x-real-ip": "1.1.1.1, <script>", "cf-ipcountry": "<b>"},
    )

    (row,) = rows(db)
    assert "<" not in str(row["ip"]) and row["country"] is None


def test_country_is_ignored_when_the_proxy_is_not_trusted(monkeypatch, tmp_path):
    stub_processing(monkeypatch)
    api, db = tracked_client(tmp_path, trust_proxy=False)
    api.post(
        "/api/v1/clean",
        files={"file": ("a.jpg", b"x", "image/jpeg")},
        headers={"x-real-ip": "9.9.9.9", "cf-ipcountry": "US"},
    )
    (row,) = rows(db)
    assert row["country"] is None and row["ip"] != "9.9.9.9"


def test_tracker_is_off_without_a_path(tmp_path):
    api = TestClient(create_app(Settings(tracker_db="")))
    assert api.post("/api/v1/clean", files={"file": ("a.txt", b"x", "text/plain")}).status_code == 400
    assert not api.app.state.tracker.enabled


def test_unwritable_database_never_breaks_requests(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("not a directory")
    api = TestClient(create_app(Settings(tracker_db=str(blocker / "tracker.db"))))

    response = api.post("/api/v1/clean", files={"file": ("a.txt", b"x", "text/plain")})

    assert response.status_code == 400
    assert not api.app.state.tracker.enabled


def test_database_files_are_private(monkeypatch, tmp_path):
    stub_processing(monkeypatch)
    api, db = tracked_client(tmp_path)
    api.post("/api/v1/clean", files={"file": ("a.jpg", b"x", "image/jpeg")})

    files = sorted(db.parent.glob("tracker.db*"))
    assert len(files) >= 2  # the database and its WAL companions
    assert all(f.stat().st_mode & 0o077 == 0 for f in files), [oct(f.stat().st_mode) for f in files]


def test_purge_removes_only_events_past_the_retention(tmp_path):
    tracker = Tracker(str(tmp_path / "t.db"), retention_days=30)
    tracker.record({"ts": "2000-01-01T00:00:00+00:00", "event": "clean", "status": 200, "outcome": "ok"})
    tracker.record({"ts": "2999-01-01T00:00:00+00:00", "event": "clean", "status": 200, "outcome": "ok"})

    assert tracker.purge() == 1
    assert [r["ts"][:4] for r in rows(tmp_path / "t.db")] == ["2999"]


def seeded(tmp_path):
    tracker = Tracker(str(tmp_path / "s.db"), retention_days=0)
    base = {"event": "clean", "status": 200, "outcome": "ok", "category": "image", "ext": ".jpg",
            "bytes_in": 1_048_576, "bytes_out": 1_000_000, "fields_found": 4, "has_gps": 1,
            "verified_clean": 1, "duration_ms": 100, "country": "ES"}
    for i in range(3):
        tracker.record({**base, "ts": f"2999-01-0{i + 1}T10:00:00+00:00", "ip": "1.1.1.1", "file_name": "a.jpg"})
    tracker.record({**base, "ts": "2999-01-04T10:00:00+00:00", "ip": "2.2.2.2", "event": "analyze",
                    "has_gps": 0, "fields_found": 0, "verified_clean": None, "country": "US"})
    tracker.record({"ts": "2999-01-05T10:00:00+00:00", "event": "clean", "status": 429,
                    "outcome": "rate_limited", "ip": "1.1.1.1", "error": "Too many requests."})
    tracker.close()
    return sqlite3.connect(tmp_path / "s.db")


def test_summary_aggregates_usage(tmp_path):
    data = stats.summary(seeded(tmp_path))

    assert data["total"] == 5 and data["unique_ips"] == 2
    assert data["files_ok"] == 4 and data["files_with_gps"] == 3 and data["files_with_metadata"] == 3
    assert data["cleaned"] == 3 and data["cleaned_verified"] == 3
    assert data["bytes_in_total"] == 4 * 1_048_576
    assert data["top_ips"][0][:4] == ("1.1.1.1", 4, 3, 1)
    assert dict(data["top_countries"]) == {"ES": 3, "US": 1}
    assert ("clean", "rate_limited", 1) in data["by_event_outcome"]
    assert data["top_errors"] == []  # rate limiting is reported on its own, not as a failure
    assert data["p50_ms"] == 100


def test_summary_respects_the_day_window(tmp_path):
    assert stats.summary(seeded(tmp_path), days=1)["total"] == 5
    conn = sqlite3.connect(tmp_path / "s.db")
    conn.execute("UPDATE events SET ts = '2000-01-01T00:00:00+00:00' WHERE id <= 3")
    assert stats.summary(conn, days=30)["total"] == 2


def test_report_and_csv_export(tmp_path, capsys):
    seeded(tmp_path)
    db = str(tmp_path / "s.db")

    assert stats.main(["--db", db]) == 0
    printed = capsys.readouterr().out
    assert "Usage report" in printed and "1.1.1.1" in printed and "ES" in printed

    out = tmp_path / "events.csv"
    assert stats.main(["--db", db, "--csv", str(out)]) == 0
    lines = out.read_text().splitlines()
    assert lines[0].startswith("id,ts,event") and len(lines) == 6


def test_report_without_a_database_fails_clearly(tmp_path, capsys):
    assert stats.main(["--db", str(tmp_path / "missing.db")]) == 2
    assert "not found" in capsys.readouterr().err


def test_stats_run_as_a_module(tmp_path):
    seeded(tmp_path)
    result = subprocess.run(
        [str(Path(".venv/bin/python")), "-m", "metadata_remover_api.stats", "--db", str(tmp_path / "s.db")],
        capture_output=True, text=True,
    )
    assert result.returncode == 0 and "unique IPs 2" in result.stdout


@pytest.mark.skipif(not HAVE_TOOLS, reason="exiftool, ffmpeg and ffprobe are required")
def test_real_clean_is_recorded_end_to_end(tmp_path):
    photo = tmp_path / "p.jpg"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=64x64", "-frames:v", "1", str(photo)], check=True)
    subprocess.run(["exiftool", "-q", "-overwrite_original", "-Artist=Someone", str(photo)], check=True)
    api, db = tracked_client(tmp_path)

    assert api.post("/api/v1/clean", files={"file": ("p.jpg", photo.read_bytes(), "image/jpeg")}).status_code == 200

    (row,) = rows(db)
    assert row["outcome"] == "ok" and row["fields_found"] >= 1 and row["verified_clean"] == 1
