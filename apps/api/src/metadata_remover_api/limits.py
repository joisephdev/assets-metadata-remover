"""Admission control applied before an upload is read."""

import asyncio

from fastapi import HTTPException
from fastapi.responses import JSONResponse

# Room for multipart boundaries, headers and the Turnstile token.
MULTIPART_OVERHEAD = 1024 * 1024


class UploadGate:
    """Hold a processing slot from the first body byte until the response is sent.

    Uploads and results live in RAM-backed ``/tmp``, so the slot has to cover the
    whole request. Starlette stores the full body before the endpoint runs, which
    is why this cannot be done inside the endpoint.
    """

    def __init__(self, app, paths, slots, settings, queue_timeout_s):
        self.app = app
        self.paths = frozenset(paths)
        self.slots = slots
        self.settings = settings
        self.queue_timeout_s = queue_timeout_s

    async def __call__(self, scope, receive, send):
        if (
            scope["type"] != "http"
            or scope["method"] != "POST"
            or scope["path"] not in self.paths
        ):
            await self.app(scope, receive, send)
            return

        try:
            async with asyncio.timeout(self.queue_timeout_s):
                await self.slots.acquire()
        except TimeoutError:
            busy = JSONResponse(
                status_code=503,
                content={"detail": "The server is busy. Please try again shortly."},
            )
            await busy(scope, receive, send)
            return

        try:
            await self.app(scope, self._limited(receive), send)
        finally:
            self.slots.release()

    def _limited(self, receive):
        """Bound the size and duration of the request body."""
        deadline = asyncio.get_running_loop().time() + self.settings.upload_timeout_s
        max_bytes = self.settings.max_upload_bytes + MULTIPART_OVERHEAD
        received = 0
        done = False

        async def limited():
            nonlocal received, done
            if done:
                return await receive()
            try:
                async with asyncio.timeout_at(deadline):
                    message = await receive()
            except TimeoutError as exc:
                raise HTTPException(status_code=408, detail="Upload timed out.") from exc
            received += len(message.get("body", b""))
            if received > max_bytes:
                raise HTTPException(
                    status_code=413,
                    detail=f"File exceeds the {self.settings.max_upload_mb} MB limit.",
                )
            done = not message.get("more_body", False)
            return message

        return limited
