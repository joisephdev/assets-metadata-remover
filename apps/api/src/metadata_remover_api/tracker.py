"""Internal usage tracker stored in SQLite.

It records one row per request to the upload endpoints so usage and abuse can be
measured. It never stores file contents, metadata values or GPS coordinates: only
who asked (IP, country, user agent), what kind of file (name, type, size) and how
it went. A failing database never breaks a request.
"""

import asyncio
import json
import logging
import os
import sqlite3
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

from starlette.requests import Request

from metadata_remover_api.security import client_ip

logger = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    ts             TEXT    NOT NULL,
    event          TEXT    NOT NULL,
    status         INTEGER NOT NULL,
    outcome        TEXT    NOT NULL,
    ip             TEXT,
    country        TEXT,
    user_agent     TEXT,
    file_name      TEXT,
    ext            TEXT,
    category       TEXT,
    bytes_in       INTEGER,
    bytes_out      INTEGER,
    fields_found   INTEGER,
    has_gps        INTEGER,
    verified_clean INTEGER,
    duration_ms    INTEGER,
    error          TEXT
);
CREATE INDEX IF NOT EXISTS events_ts ON events (ts);
CREATE INDEX IF NOT EXISTS events_ip ON events (ip);
"""

COLUMNS = (
    "ts", "event", "status", "outcome", "ip", "country", "user_agent", "file_name",
    "ext", "category", "bytes_in", "bytes_out", "fields_found", "has_gps",
    "verified_clean", "duration_ms", "error",
)
INSERT = f"INSERT INTO events ({', '.join(COLUMNS)}) VALUES ({', '.join(':' + c for c in COLUMNS)})"

TRACKED_PATHS = {"/api/v1/clean": "clean", "/api/v1/analyze": "analyze"}
MAX_TEXT = 255
MAX_ERROR_BODY = 2048


def outcome_for(status):
    if 200 <= status < 300:
        return "ok"
    if status == 429:
        return "rate_limited"
    if status == 499:
        return "aborted"
    if 400 <= status < 500:
        return "rejected"
    return "error"


def _clip(value, limit=MAX_TEXT):
    if value is None:
        return None
    return str(value)[:limit]


class Tracker:
    """SQLite-backed event store. Disabled when no path is configured."""

    def __init__(self, path, retention_days=90):
        self.path = path or ""
        self.retention_days = retention_days
        self._lock = threading.Lock()
        self._conn = None
        if self.path:
            self._open()

    @property
    def enabled(self):
        return self._conn is not None

    def _open(self):
        # The database holds IPs and file names, so it and its -wal/-shm companions
        # are created readable by the owner only.
        previous_umask = os.umask(0o077)
        try:
            path = Path(self.path)
            path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            conn.executescript(SCHEMA)
            self._conn = conn
        except (sqlite3.Error, OSError) as exc:
            logger.error("Usage tracker disabled, cannot open %s: %s", self.path, exc)
        finally:
            os.umask(previous_umask)

    def record(self, event):
        """Store one event. Never raises."""
        if self._conn is None:
            return
        row = {column: event.get(column) for column in COLUMNS}
        try:
            with self._lock:
                self._conn.execute(INSERT, row)
        except sqlite3.Error as exc:
            logger.error("Usage tracker write failed: %s", exc)

    def purge(self):
        """Delete events older than the retention window. Returns rows removed."""
        if self._conn is None or self.retention_days <= 0:
            return 0
        cutoff = (datetime.now(UTC) - timedelta(days=self.retention_days)).isoformat()
        try:
            with self._lock:
                return self._conn.execute("DELETE FROM events WHERE ts < ?", (cutoff,)).rowcount
        except sqlite3.Error as exc:
            logger.error("Usage tracker purge failed: %s", exc)
            return 0

    def close(self):
        with self._lock:
            if self._conn is not None:
                self._conn.close()
                self._conn = None


class UsageTracker:
    """ASGI middleware that records every request to the upload endpoints.

    It sits outside the other middlewares so that requests turned away early
    (busy server, slow or oversized upload) are counted too. Handlers add file
    details through ``request.state.track``.
    """

    def __init__(self, app, tracker, trust_proxy):
        self.app = app
        self.tracker = tracker
        self.trust_proxy = trust_proxy

    async def __call__(self, scope, receive, send):
        event = TRACKED_PATHS.get(scope.get("path"))
        if scope["type"] != "http" or scope["method"] != "POST" or event is None:
            await self.app(scope, receive, send)
            return

        request = Request(scope)
        detail = {
            "event": event,
            "ip": client_ip(request, self.trust_proxy),
            "country": self._country(request),
            "user_agent": _clip(request.headers.get("user-agent"), 200),
        }
        scope.setdefault("state", {})["track"] = detail
        status = 500
        body = bytearray()

        async def tracked_send(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            elif message["type"] == "http.response.body" and status >= 400:
                if len(body) < MAX_ERROR_BODY:
                    body.extend(message.get("body", b""))
            await send(message)

        started = time.monotonic()
        try:
            await self.app(scope, receive, tracked_send)
        except asyncio.CancelledError:
            status = 499
            raise
        finally:
            detail.update(
                ts=datetime.now(UTC).isoformat(),
                status=status,
                outcome=outcome_for(status),
                duration_ms=int((time.monotonic() - started) * 1000),
            )
            if status >= 400 and "error" not in detail:
                detail["error"] = _error_text(body)
            name = detail.get("file_name")
            if name:
                detail["file_name"] = _clip(name)
                detail["ext"] = Path(name).suffix.lower()[:16] or None
            self.tracker.record(detail)

    def _country(self, request):
        if not self.trust_proxy:
            return None
        value = request.headers.get("cf-ipcountry", "").strip().upper()
        return value if len(value) == 2 and value.isalpha() else None


def _error_text(body):
    try:
        return _clip(json.loads(bytes(body)).get("detail"))
    except (ValueError, AttributeError):
        return None
