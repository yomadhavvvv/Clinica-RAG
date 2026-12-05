"""Bound public-demo writes before request bodies reach FastAPI."""

from asyncio import timeout
from collections import deque
from time import monotonic

from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send


class DemoLimits:
    def __init__(self, app: ASGIApp, max_upload_bytes: int):
        self.app = app
        self.max_upload_bytes = max_upload_bytes
        self.writes: deque[float] = deque()
        self.signups: deque[float] = deque()
        self.active_writes = 0

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] not in {"POST", "PUT", "PATCH", "DELETE"}:
            await self.app(scope, receive, send)
            return

        now = monotonic()
        for events in (self.writes, self.signups):
            while events and now - events[0] >= 60:
                events.popleft()
        signup = scope["path"] == "/api/auth/register"
        if self.active_writes >= 2 or len(self.writes) >= 60 or (signup and len(self.signups) >= 10):
            response = JSONResponse(
                {"detail": "The public demo is busy. Try again in a minute."},
                status_code=429, headers={"Retry-After": "60"},
            )
            await response(scope, receive, send)
            return

        max_bytes = 16 * 1024
        if scope["path"] == "/api/documents":
            max_bytes += self.max_upload_bytes
        length = Headers(scope=scope).get("content-length", "")
        too_large = JSONResponse({"detail": "The request exceeds the demo size limit."}, status_code=413)
        if length.isascii() and length.isdecimal() and int(length) > max_bytes:
            await too_large(scope, receive, send)
            return

        self.writes.append(now)
        if signup:
            self.signups.append(now)
        self.active_writes += 1
        try:
            body = bytearray()
            try:
                async with timeout(15):
                    while True:
                        message = await receive()
                        if message["type"] == "http.disconnect":
                            return
                        body.extend(message.get("body", b""))
                        if len(body) > max_bytes:
                            await too_large(scope, receive, send)
                            return
                        if not message.get("more_body"):
                            break
            except TimeoutError:
                response = JSONResponse({"detail": "The upload timed out."}, status_code=408)
                await response(scope, receive, send)
                return

            sent = False

            async def read_body():
                nonlocal sent
                if sent:
                    return await receive()
                sent = True
                return {"type": "http.request", "body": bytes(body)}

            await self.app(scope, read_body, send)
        finally:
            self.active_writes -= 1
