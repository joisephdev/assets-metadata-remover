"""Rate limiting, client IP resolution and Turnstile verification."""

import asyncio
import ipaddress
import logging
import time
from collections import deque

import httpx

MAX_TRACKED_CLIENTS = 20_000

logger = logging.getLogger(__name__)


class TurnstileUnavailable(Exception):
    """The verification service could not be reached or gave no valid answer."""


class RateLimiter:
    """In-memory sliding-window limiter, one window per client key."""

    def __init__(self, limit, window_seconds=3600):
        self.limit = max(1, limit)
        self.window_seconds = window_seconds
        self._hits = {}
        self._lock = asyncio.Lock()

    async def allow(self, key):
        now = time.monotonic()
        async with self._lock:
            if len(self._hits) > MAX_TRACKED_CLIENTS:
                self._purge(now)
            hits = self._hits.setdefault(key, deque())
            while hits and now - hits[0] > self.window_seconds:
                hits.popleft()
            if len(hits) >= self.limit:
                return False
            hits.append(now)
            return True

    def _purge(self, now):
        stale = [
            key
            for key, hits in self._hits.items()
            if not hits or now - hits[-1] > self.window_seconds
        ]
        for key in stale:
            self._hits.pop(key, None)


def _valid_ip(value):
    try:
        return str(ipaddress.ip_address(value.strip()))
    except ValueError:
        return None


def client_ip(request, trust_proxy):
    """Resolve the client address, using only values written by our own proxy.

    Everything left of the last ``X-Forwarded-For`` entry is client-controlled.
    """
    if trust_proxy:
        real_ip = _valid_ip(request.headers.get("x-real-ip", ""))
        if real_ip:
            return real_ip
        forwarded = _valid_ip(request.headers.get("x-forwarded-for", "").split(",")[-1])
        if forwarded:
            return forwarded
    return request.client.host if request.client else "unknown"


async def verify_turnstile(token, settings, remote_ip):
    data = {"secret": settings.turnstile_secret, "response": token}
    if remote_ip and remote_ip != "unknown":
        data["remoteip"] = remote_ip
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.post(settings.turnstile_verify_url, data=data)
            response.raise_for_status()
            return bool(response.json().get("success"))
    except Exception as exc:
        logger.error("Turnstile verification request failed: %s", type(exc).__name__)
        raise TurnstileUnavailable from exc
