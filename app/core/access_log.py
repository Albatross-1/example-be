"""Keep Uvicorn's one access line per response, with the request start in KST."""

import logging
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from time import time

from starlette.types import ASGIApp, Receive, Scope, Send
from uvicorn.logging import AccessFormatter

KST = timezone(timedelta(hours=9), "KST")
_received_at: ContextVar[float | None] = ContextVar("received_at", default=None)


class RequestTimeMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        # Uvicorn emits the status when the response starts, after handler work.
        token = _received_at.set(time())
        try:
            await self.app(scope, receive, send)
        finally:
            _received_at.reset(token)


class RequestAccessFormatter(AccessFormatter):
    def formatTime(self, record: logging.LogRecord, datefmt: str | None = None) -> str:
        start = _received_at.get()
        instant = datetime.fromtimestamp(
            record.created if start is None else start, KST
        )
        return instant.isoformat(sep=" ", timespec="milliseconds")


def configure_access_log() -> None:
    # Keep the common access prefix recognized by the console's Loki filters.
    for handler in logging.getLogger("uvicorn.access").handlers:
        if type(handler.formatter) is AccessFormatter:
            handler.setFormatter(
                RequestAccessFormatter(
                    fmt='%(client_addr)s - - [%(asctime)s] "%(request_line)s" %(status_code)s',
                    use_colors=False,
                )
            )
