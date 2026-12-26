"""Time HTTP requests up to response headers without buffering streaming bodies."""

import time

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from src.core.logging import logger


class RequestTimingMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        start = time.perf_counter()

        async def send_timed(message: Message) -> None:
            if message["type"] == "http.response.start":
                elapsed = time.perf_counter() - start
                ms = round(elapsed * 1000, 2)
                headers = MutableHeaders(scope=message)
                headers["X-Process-Time"] = f"{elapsed:.4f}"
                headers["Server-Timing"] = f"total;dur={ms}"
                log = logger.warning if ms > 200 else logger.debug
                log(
                    "%s: %s %s - %sms (Status: %s)",
                    "Slow request detected" if ms > 200 else "Request completed",
                    scope["method"],
                    scope["path"],
                    ms,
                    message["status"],
                )
            await send(message)

        await self.app(scope, receive, send_timed)
