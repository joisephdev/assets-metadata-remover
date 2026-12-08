"""FastAPI application exposing the metadata remover over HTTP."""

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

from metadata_remover.cleaner import clean_asset, verify_clean
from metadata_remover.metadata import read_metadata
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
from metadata_remover_api.security import RateLimiter, client_ip, verify_turnstile
from metadata_remover_api.validation import InvalidAsset, validate_asset

TURNSTILE_HEADER = "X-Turnstile-Token"
QUEUE_TIMEOUT_S = 30.0
TEMP_PREFIX = "mr-"
STALE_TEMP_AGE_S = 3600


def _cleanup(path):
    shutil.rmtree(path, ignore_errors=True)


def _purge_stale_tempdirs(max_age_s=STALE_TEMP_AGE_S):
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


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    _purge_stale_tempdirs()
    yield


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()

    app = FastAPI(
        title="Metadata Remover API",
        description="Remove metadata from images and videos and download the result as a ZIP.",
        version=__version__,
        lifespan=_lifespan,
        docs_url="/docs" if settings.enable_docs else None,
        redoc_url="/redoc" if settings.enable_docs else None,
        openapi_url="/openapi.json" if settings.enable_docs else None,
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

    app.state.settings = settings
    app.state.rate_limiter = RateLimiter(settings.rate_limit_per_hour)
    app.state.semaphore = asyncio.Semaphore(max(1, settings.max_concurrent))

    @app.get("/healthz")
    async def healthz():
        tools = check_tools()
        ready = tools["exiftool"] and tools["ffmpeg"]
        return {
            "status": "ok" if ready else "degraded",
            "version": __version__,
            "tools": tools,
            "turnstile": bool(settings.turnstile_secret),
        }

    @app.get("/api/v1/formats")
    async def formats():
        return {
            "images": sorted(IMAGE_EXTS),
            "videos": sorted(VIDEO_EXTS),
            "max_upload_mb": settings.max_upload_mb,
            "turnstile": bool(settings.turnstile_secret),
        }

    @app.post("/api/v1/clean")
    async def clean(
        request: Request,
        file: Annotated[UploadFile, File(...)],
        turnstile_token: Annotated[str, Form()] = "",
        x_turnstile_token: Annotated[str | None, Header(alias=TURNSTILE_HEADER)] = None,
    ):
        token = (turnstile_token or x_turnstile_token or "").strip()
        if settings.turnstile_secret:
            if not token:
                raise HTTPException(status_code=400, detail="Missing bot verification token.")
            ip = client_ip(request, settings.trust_proxy)
            if not await verify_turnstile(token, settings, ip):
                raise HTTPException(status_code=403, detail="Bot verification failed.")

        ip = client_ip(request, settings.trust_proxy)
        if not await app.state.rate_limiter.allow(ip):
            raise HTTPException(
                status_code=429,
                detail="Too many requests. Please try again later.",
                headers={"Retry-After": str(app.state.rate_limiter.window_seconds)},
            )

        original_name = sanitize_filename(file.filename, fallback="asset")
        category = category_for_suffix(Path(original_name).suffix)
        if category == "unsupported":
            raise HTTPException(
                status_code=400,
                detail="Unsupported file type. Only images and videos are accepted.",
            )

        workdir = Path(tempfile.mkdtemp(prefix="mr-"))
        try:
            upload_path = workdir / f"input{Path(original_name).suffix.lower()}"
            try:
                bytes_in = await save_upload(
                    file, upload_path, settings.max_upload_bytes
                )
            except UploadTooLarge as exc:
                raise HTTPException(
                    status_code=413,
                    detail=f"File exceeds the {settings.max_upload_mb} MB limit.",
                ) from exc
            except EmptyUpload as exc:
                raise HTTPException(
                    status_code=422, detail="The uploaded file is empty."
                ) from exc

            try:
                validate_asset(upload_path, category)
            except InvalidAsset as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            except Exception as exc:
                raise HTTPException(
                    status_code=503,
                    detail="Processing tools are unavailable.",
                ) from exc

            try:
                async with asyncio.timeout(QUEUE_TIMEOUT_S):
                    await app.state.semaphore.acquire()
            except TimeoutError as exc:
                raise HTTPException(
                    status_code=503,
                    detail="The server is busy. Please try again shortly.",
                ) from exc

            try:
                cleaned_path = workdir / original_name
                pre_metadata = None
                try:
                    pre_metadata = read_metadata(upload_path, category)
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
            finally:
                app.state.semaphore.release()

            if not cleaned_path.exists() or cleaned_path.stat().st_size == 0:
                raise HTTPException(
                    status_code=500, detail="Processing produced an empty output."
                )

            try:
                residual = verify_clean(cleaned_path, category, check_tools())
            except Exception:
                residual = None

            manifest = {
                "file": original_name,
                "category": category,
                "bytes_in": bytes_in,
                "bytes_out": cleaned_path.stat().st_size,
                "fields_removed": len(pre_metadata) if pre_metadata else 0,
                "verified_clean": None if residual is None else not residual,
                "residual": residual or [],
            }

            zip_path = workdir / "result.zip"
            arcname = f"{Path(original_name).stem}-clean{Path(original_name).suffix.lower()}"
            build_zip(cleaned_path, zip_path, arcname, manifest)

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
        except HTTPException:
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
