"""HTTP request hardening and protective response headers middleware."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from starlette.responses import JSONResponse


class HardeningMiddleware:
    """Enforce JSON content-type, payload size cap, and protective security headers."""

    MAX_BODY_BYTES = 131_072  # 128 KB ceiling for JSON analysis/shock payloads

    def __init__(self, app: Callable[..., Awaitable[Any]]) -> None:
        self.app = app

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_headers(message: dict[str, Any]) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                headers.extend(
                    [
                        (b"x-content-type-options", b"nosniff"),
                        (b"x-frame-options", b"DENY"),
                        (b"referrer-policy", b"strict-origin-when-cross-origin"),
                        (b"permissions-policy", b"camera=(), microphone=(), geolocation=()"),
                        (b"cache-control", b"no-store"),
                    ]
                )
                message = {**message, "headers": headers}
            await send(message)

        if scope["method"] == "POST":
            req_headers = dict(scope.get("headers", []))
            raw_ct = req_headers.get(b"content-type", b"")
            media_type = raw_ct.split(b";")[0].strip().lower()
            if media_type != b"application/json":
                resp = JSONResponse(
                    {"detail": "Unsupported Media Type: expected application/json"},
                    status_code=415,
                )
                await resp(scope, receive, send_with_headers)
                return

            chunks: list[bytes] = []
            total_size = 0
            while True:
                msg = await receive()
                if msg["type"] == "http.disconnect":
                    return
                chunk = msg.get("body", b"")
                total_size += len(chunk)
                if total_size > self.MAX_BODY_BYTES:
                    resp = JSONResponse(
                        {"detail": "Payload Too Large: max 128 KB allowed"},
                        status_code=413,
                    )
                    await resp(scope, receive, send_with_headers)
                    return
                chunks.append(chunk)
                if not msg.get("more_body", False):
                    break

            full_body = b"".join(chunks)
            replayed = False

            async def replay_receive() -> dict[str, Any]:
                nonlocal replayed
                if not replayed:
                    replayed = True
                    return {"type": "http.request", "body": full_body, "more_body": False}
                return await receive()

            await self.app(scope, replay_receive, send_with_headers)
            return

        await self.app(scope, receive, send_with_headers)
