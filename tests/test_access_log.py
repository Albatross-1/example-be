import asyncio
import logging
from io import StringIO
from unittest.mock import AsyncMock, patch

from uvicorn.logging import AccessFormatter

from app.core.access_log import RequestTimeMiddleware, configure_access_log


def test_concurrent_requests_keep_separate_arrival_times() -> None:
    stream = StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(AccessFormatter())
    logger = logging.Logger("uvicorn.access")
    logger.addHandler(handler)
    with patch("app.core.access_log.logging.getLogger", return_value=logger):
        configure_access_log()
        configure_access_log()

    def respond() -> None:
        logger.info(
            '%s - "%s %s HTTP/%s" %d',
            "127.0.0.1:80",
            "GET",
            "/api/v1/items/",
            "1.1",
            200,
        )

    async def concurrent_requests() -> None:
        first_started = asyncio.Event()
        second_done = asyncio.Event()

        async def first(*_args: object) -> None:
            first_started.set()
            await second_done.wait()
            respond()

        async def second(*_args: object) -> None:
            respond()
            second_done.set()

        task = asyncio.create_task(
            RequestTimeMiddleware(first)({"type": "http"}, AsyncMock(), AsyncMock())
        )
        await first_started.wait()
        await RequestTimeMiddleware(second)({"type": "http"}, AsyncMock(), AsyncMock())
        await task

    # Midnight in Seoul falls at 15:00 UTC the preceding day.
    with patch("app.core.access_log.time", side_effect=[53999.25, 54000.0]):
        asyncio.run(concurrent_requests())
    respond()
    lines = stream.getvalue().splitlines()
    assert len(lines) == 3
    assert (
        lines[0]
        == '127.0.0.1:80 - - [1970-01-02 00:00:00.000+09:00] "GET /api/v1/items/ HTTP/1.1" 200 OK'
    )
    assert "[1970-01-01 23:59:59.250+09:00]" in lines[1]
    assert "1970-01" not in lines[2]
