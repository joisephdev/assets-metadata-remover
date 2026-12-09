"""Runtime configuration for the API."""

import os
from dataclasses import dataclass, field


def _env_int(name, default):
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _env_float(name, default):
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _env_bool(name, default):
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    max_upload_mb: int = field(default_factory=lambda: _env_int("MAX_UPLOAD_MB", 200))
    process_timeout_s: float = field(
        default_factory=lambda: _env_float("PROCESS_TIMEOUT_S", 300.0)
    )
    upload_timeout_s: float = field(
        default_factory=lambda: _env_float("UPLOAD_TIMEOUT_S", 300.0)
    )
    max_concurrent: int = field(default_factory=lambda: _env_int("MAX_CONCURRENT", 2))
    rate_limit_per_hour: int = field(
        default_factory=lambda: _env_int("RATE_LIMIT_PER_HOUR", 20)
    )
    trust_proxy: bool = field(default_factory=lambda: _env_bool("TRUST_PROXY", False))
    turnstile_secret: str = field(
        default_factory=lambda: os.getenv("TURNSTILE_SECRET_KEY", "").strip()
    )
    turnstile_verify_url: str = field(
        default_factory=lambda: os.getenv(
            "TURNSTILE_VERIFY_URL",
            "https://challenges.cloudflare.com/turnstile/v0/siteverify",
        )
    )
    web_origin: str = field(
        default_factory=lambda: os.getenv("WEB_ORIGIN", "").strip()
    )
    enable_docs: bool = field(default_factory=lambda: _env_bool("ENABLE_DOCS", False))
    tracker_db: str = field(default_factory=lambda: os.getenv("TRACKER_DB", "").strip())
    tracker_retention_days: int = field(
        default_factory=lambda: _env_int("TRACKER_RETENTION_DAYS", 90)
    )

    @property
    def max_upload_bytes(self):
        return max(1, self.max_upload_mb) * 1024 * 1024
