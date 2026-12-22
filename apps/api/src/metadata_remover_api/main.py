"""FastAPI application exposing Ghostfile, the metadata remover, over HTTP."""

import asyncio
import shutil
import tempfile
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from starlette.background import BackgroundTask

from metadata_remover.categories import CATEGORIES, classify_key, normalize_selection
from metadata_remover.cleaner import clean_asset, verify_clean
from metadata_remover.metadata import extract_gps_location, read_metadata
from metadata_remover.utils import (
    IMAGE_EXTS,
    VIDEO_EXTS,
    category_for_suffix,
    check_tools,
    sanitize_filename,
)
from metadata_remover_api import __version__
from metadata_remover_api.cleaning import (
    EmptyUpload,
    UploadTooLarge,
    build_zip,
    save_upload,
)
from metadata_remover_api.config import Settings
from metadata_remover_api.limits import UploadGate
from metadata_remover_api.security import (
    RateLimiter,
    TurnstileUnavailable,
    client_ip,
    verify_turnstile,
)
from metadata_remover_api.tracker import Tracker, UsageTracker
from metadata_remover_api.validation import InvalidAsset, validate_asset

TURNSTILE_HEADER = "X-Turnstile-Token"
QUEUE_TIMEOUT_S = 30.0
TEMP_PREFIX = "mr-"
ANALYZE_TIMEOUT_S = 90.0
MAX_DISPLAY_VALUE_CHARS = 500
SWEEP_INTERVAL_S = 300.0
# Time nginx may still take to deliver the result (proxy_send_timeout) plus slack.
DOWNLOAD_GRACE_S = 390.0


def _count_removed(metadata, selection):
    """How many metadata fields the chosen categories cover."""
    if not metadata:
        return 0
    if selection is None:
        return len(metadata)
    return sum(1 for key in metadata if classify_key(key) in selection)


def _display_value(value):
    """Make an exiftool/ffprobe value safe and bounded for the JSON response."""
    if isinstance(value, bool | int | float):
        return value
    text = value if isinstance(value, str) else str(value)
    if len(text) > MAX_DISPLAY_VALUE_CHARS:
        return text[: MAX_DISPLAY_VALUE_CHARS - 1] + "…"
    return text


def _cleanup(path):
    shutil.rmtree(path, ignore_errors=True)


def _stale_age_s(settings):
    """Longest a request can legitimately keep its temporary directory."""
    return (
        settings.upload_timeout_s
        + QUEUE_TIMEOUT_S
        + settings.process_timeout_s
        + 15
        + DOWNLOAD_GRACE_S
    )


def _purge_stale_tempdirs(max_age_s):
    now = time.time()
    tmp_root = Path(tempfile.gettempdir())
    for entry in tmp_root.glob(f"{TEMP_PREFIX}*"):
        if not entry.is_dir():
            continue
        try:
            if now - entry.stat().st_mtime > max_age_s:
                shutil.rmtree(entry, ignore_errors=True)
        except OSError:
            pass


async def _sweep_forever(max_age_s, tracker):
    """Safety net for directories orphaned by a crash or a failed cleanup."""
    while True:
        await asyncio.sleep(SWEEP_INTERVAL_S)
        await asyncio.to_thread(_purge_stale_tempdirs, max_age_s)
        await asyncio.to_thread(tracker.purge)


def _note(request, **fields):
    """Attach file details to the usage event of the current request."""
    request.state.track.update(fields)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    tracker = Tracker(settings.tracker_db, settings.tracker_retention_days)

    @asynccontextmanager
    async def _lifespan(_app: FastAPI):
        max_age_s = _stale_age_s(settings)
        _purge_stale_tempdirs(max_age_s)
        sweeper = asyncio.create_task(_sweep_forever(max_age_s, tracker))
        try:
            yield
        finally:
            sweeper.cancel()
            tracker.close()

    app = FastAPI(
        title="Ghostfile API",
        description="Remove metadata from images and videos and download the result as a ZIP.",
        version=__version__,
        lifespan=_lifespan,
        docs_url="/docs" if settings.enable_docs else None,
        redoc_url="/redoc" if settings.enable_docs else None,
        openapi_url="/openapi.json" if settings.enable_docs else None,
    )

    # Added before CORS so that CORS headers also wrap its error responses.
    app.add_middleware(
        UploadGate,
        paths=("/api/v1/clean", "/api/v1/analyze"),
        slots=asyncio.Semaphore(max(1, settings.max_concurrent)),
        settings=settings,
        queue_timeout_s=QUEUE_TIMEOUT_S,
    )

    if settings.web_origin:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=[origin.strip() for origin in settings.web_origin.split(",") if origin.strip()],
            allow_methods=["GET", "POST"],
            allow_headers=["*"],
            expose_headers=[
                "Content-Disposition",
                "X-Fields-Removed",
                "X-Bytes-Out",
                "X-Verified-Clean",
            ],
        )

    # Outermost, so it also counts requests rejected by the other middlewares.
    app.add_middleware(UsageTracker, tracker=tracker, trust_proxy=settings.trust_proxy)

    app.state.settings = settings
    app.state.tracker = tracker
    app.state.rate_limiter = RateLimiter(settings.rate_limit_per_hour)
    # Analysing is not a cleaning, so it does not eat into the cleaning quota.
    app.state.analyze_limiter = RateLimiter(settings.rate_limit_per_hour)

    @app.get("/healthz")
    async def healthz():
        # Public through the proxy, so it only says whether the service can work.
        tools = check_tools()
        return {"status": "ok" if tools["exiftool"] and tools["ffmpeg"] else "degraded"}

    @app.get("/api/v1/formats")
    async def formats():
        return {
            "images": sorted(IMAGE_EXTS),
            "videos": sorted(VIDEO_EXTS),
            "max_upload_mb": settings.max_upload_mb,
            "turnstile": bool(settings.turnstile_secret),
        }

    async def _admit(request, limiter, token):
        """Bot check and rate limit shared by every endpoint that takes an upload."""
        ip = client_ip(request, settings.trust_proxy)
        if settings.turnstile_secret:
            if not token:
                raise HTTPException(status_code=400, detail="Missing bot verification token.")
            try:
                human = await verify_turnstile(token, settings, ip)
            except TurnstileUnavailable as exc:
                raise HTTPException(
                    status_code=503, detail="Bot verification is unavailable."
                ) from exc
            if not human:
                raise HTTPException(status_code=403, detail="Bot verification failed.")

        if not await limiter.allow(ip):
            raise HTTPException(
                status_code=429,
                detail="Too many requests. Please try again later.",
                headers={"Retry-After": str(limiter.window_seconds)},
            )

    def _classify(file):
        original_name = sanitize_filename(file.filename, fallback="asset")
        category = category_for_suffix(Path(original_name).suffix)
        if category == "unsupported":
            raise HTTPException(
                status_code=400,
                detail="Unsupported file type. Only images and videos are accepted.",
            )
        return original_name, category

    async def _store_upload(file, workdir, original_name, category):
        """Save the upload into ``workdir`` and check that it really is media."""
        upload_path = workdir / f"input{Path(original_name).suffix.lower()}"
        try:
            bytes_in = await save_upload(file, upload_path, settings.max_upload_bytes)
        except UploadTooLarge as exc:
            raise HTTPException(
                status_code=413,
                detail=f"File exceeds the {settings.max_upload_mb} MB limit.",
            ) from exc
        except EmptyUpload as exc:
            raise HTTPException(
                status_code=422, detail="The uploaded file is empty."
            ) from exc

        # Drop Starlette's spooled copy now to free its share of /tmp.
        await file.close()

        try:
            await asyncio.to_thread(validate_asset, upload_path, category)
        except InvalidAsset as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(
                status_code=503,
                detail="Processing tools are unavailable.",
            ) from exc
        return upload_path, bytes_in

    @app.post("/api/v1/analyze")
    async def analyze(
        request: Request,
        file: Annotated[UploadFile, File(...)],
        turnstile_token: Annotated[str, Form()] = "",
        x_turnstile_token: Annotated[str | None, Header(alias=TURNSTILE_HEADER)] = None,
    ):
        """Report the metadata a file carries, without cleaning or keeping it."""
        token = (turnstile_token or x_turnstile_token or "").strip()
        await _admit(request, app.state.analyze_limiter, token)
        _note(request, file_name=sanitize_filename(file.filename, fallback="asset"))
        original_name, category = _classify(file)
        _note(request, category=category)

        workdir = Path(tempfile.mkdtemp(prefix=TEMP_PREFIX))
        try:
            upload_path, bytes_in = await _store_upload(file, workdir, original_name, category)
            _note(request, bytes_in=bytes_in)
            try:
                metadata = await asyncio.wait_for(
                    asyncio.to_thread(read_metadata, upload_path, category),
                    timeout=ANALYZE_TIMEOUT_S,
                )
            except Exception as exc:
                raise HTTPException(
                    status_code=500, detail="Failed to read metadata."
                ) from exc
            location = extract_gps_location(metadata)
            _note(request, fields_found=len(metadata), has_gps=int(location is not None))
            return JSONResponse(
                {
                    "file": original_name,
                    "category": category,
                    "bytes": bytes_in,
                    "count": len(metadata),
                    "fields": [
                        {
                            "key": str(key),
                            "value": _display_value(value),
                            "group": classify_key(key),
                        }
                        for key, value in metadata.items()
                    ],
                    "groups": list(CATEGORIES),
                    "location": location,
                },
                headers={"Cache-Control": "no-store"},
            )
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=500, detail="Unexpected server error."
            ) from exc
        finally:
            _cleanup(str(workdir))
            await file.close()

    @app.post("/api/v1/clean")
    async def clean(
        request: Request,
        file: Annotated[UploadFile, File(...)],
        turnstile_token: Annotated[str, Form()] = "",
        x_turnstile_token: Annotated[str | None, Header(alias=TURNSTILE_HEADER)] = None,
        remove: Annotated[str, Form()] = "",
    ):
        token = (turnstile_token or x_turnstile_token or "").strip()
        # Comma-separated categories to remove; empty means everything.
        try:
            selection = (
                sorted(normalize_selection(item for item in remove.split(",")))
                if remove.strip()
                else None
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        await _admit(request, app.state.rate_limiter, token)
        _note(request, file_name=sanitize_filename(file.filename, fallback="asset"))
        original_name, category = _classify(file)
        _note(request, category=category)

        workdir = Path(tempfile.mkdtemp(prefix=TEMP_PREFIX))
        try:
            upload_path, bytes_in = await _store_upload(file, workdir, original_name, category)
            _note(request, bytes_in=bytes_in)

            # Separate directory so a name like "input.jpg" cannot hit the upload.
            cleaned_path = workdir / "output" / original_name
            cleaned_path.parent.mkdir()
            try:
                pre_metadata = await asyncio.to_thread(read_metadata, upload_path, category)
            except Exception:
                pre_metadata = None

            try:
                await asyncio.wait_for(
                    asyncio.to_thread(
                        clean_asset,
                        upload_path,
                        cleaned_path,
                        category,
                        settings.process_timeout_s,
                        selection,
                    ),
                    timeout=settings.process_timeout_s + 15,
                )
            except TimeoutError as exc:
                raise HTTPException(
                    status_code=504,
                    detail="Processing timed out for this file.",
                ) from exc
            except Exception as exc:
                raise HTTPException(
                    status_code=500, detail="Failed to remove metadata."
                ) from exc
            upload_path.unlink()

            if not cleaned_path.exists() or cleaned_path.stat().st_size == 0:
                raise HTTPException(
                    status_code=500, detail="Processing produced an empty output."
                )

            try:
                residual = await asyncio.to_thread(
                    verify_clean, cleaned_path, category, check_tools(), selection
                )
            except Exception:
                residual = None

            manifest = {
                "file": original_name,
                "category": category,
                "bytes_in": bytes_in,
                "bytes_out": cleaned_path.stat().st_size,
                "fields_removed": _count_removed(pre_metadata, selection),
                "removed_groups": selection or list(CATEGORIES),
                "verified_clean": None if residual is None else not residual,
                "residual": residual or [],
            }

            _note(
                request,
                bytes_out=manifest["bytes_out"],
                fields_found=manifest["fields_removed"],
                has_gps=int(bool(pre_metadata and extract_gps_location(pre_metadata))),
                verified_clean=None if residual is None else int(not residual),
            )

            zip_path = workdir / "result.zip"
            arcname = f"{Path(original_name).stem}-clean{Path(original_name).suffix.lower()}"
            await asyncio.to_thread(build_zip, cleaned_path, zip_path, arcname, manifest)
            cleaned_path.unlink()

            download_name = f"{Path(original_name).stem}-clean.zip"
            verified = "unknown" if residual is None else ("true" if not residual else "false")
            return FileResponse(
                zip_path,
                media_type="application/zip",
                filename=download_name,
                headers={
                    "X-Fields-Removed": str(manifest["fields_removed"]),
                    "X-Bytes-Out": str(manifest["bytes_out"]),
                    "X-Verified-Clean": verified,
                },
                background=BackgroundTask(_cleanup, str(workdir)),
            )
        except (HTTPException, asyncio.CancelledError):
            _cleanup(str(workdir))
            raise
        except Exception as exc:
            _cleanup(str(workdir))
            raise HTTPException(
                status_code=500, detail="Unexpected server error."
            ) from exc
        finally:
            await file.close()

    @app.exception_handler(Exception)
    async def unhandled_exception(request, exc):
        return JSONResponse(
            status_code=500, content={"detail": "Unexpected server error."}
        )

    return app


app = create_app()
