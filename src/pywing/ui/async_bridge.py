"""Shared process-wide asyncio loop bridge for async UI callbacks."""

from __future__ import annotations

import asyncio
import concurrent.futures
import inspect
import logging
import threading
from collections.abc import Callable, Coroutine
from typing import Any

logger = logging.getLogger("pywing.ui.async_bridge")

_lock = threading.Lock()
_loop: asyncio.AbstractEventLoop | None = None
_thread: threading.Thread | None = None


def _run_loop(loop: asyncio.AbstractEventLoop, ready: threading.Event) -> None:
    asyncio.set_event_loop(loop)
    loop.call_soon(ready.set)
    try:
        loop.run_forever()
    finally:
        asyncio.set_event_loop(None)


def _ensure_loop() -> asyncio.AbstractEventLoop:
    global _loop, _thread
    with _lock:
        if _loop is not None and _loop.is_running():
            return _loop
        loop = asyncio.new_event_loop()
        ready = threading.Event()
        thread = threading.Thread(
            target=_run_loop,
            args=(loop, ready),
            name="pywing-asyncio",
            daemon=True,
        )
        thread.start()
        if not ready.wait(5.0):
            raise RuntimeError("timed out starting pywing asyncio loop thread")
        _loop = loop
        _thread = thread
        return loop


def _consume_future(
    future: concurrent.futures.Future[Any],
    on_error: Callable[[BaseException], None] | None,
) -> None:
    if future.cancelled():
        return
    exc = future.exception()
    if exc is None:
        return
    logger.error(
        "async UI callback failed",
        exc_info=(type(exc), exc, exc.__traceback__),
    )
    if on_error is not None:
        try:
            on_error(exc)
        except Exception:  # noqa: BLE001 — error hook must not raise into callback
            logger.exception("async UI callback on_error hook failed")


def run_coroutine(
    coro: Coroutine[Any, Any, Any] | Callable[[], Coroutine[Any, Any, Any]],
    *,
    on_error: Callable[[BaseException], None] | None = None,
) -> concurrent.futures.Future[Any]:
    """Schedule a coroutine (or zero-arg coroutine factory) on the shared loop.

    Returns the resulting ``concurrent.futures.Future``; exceptions are logged
    (and forwarded to ``on_error`` if given) so fire-and-forget tasks never emit
    unretrieved Future warnings. Sync callers may block on ``.result(timeout=...)``.
    """
    loop = _ensure_loop()

    async def _runner() -> Any:
        value = coro() if callable(coro) else coro
        if inspect.isawaitable(value):
            return await value
        return value

    future = asyncio.run_coroutine_threadsafe(_runner(), loop)
    future.add_done_callback(lambda f: _consume_future(f, on_error))
    return future


def schedule_awaitable(result: Any) -> bool:
    """Schedule ``result`` if it is an awaitable; return True when scheduled."""
    if not inspect.isawaitable(result):
        return False
    run_coroutine(result)  # type: ignore[arg-type]
    return True


__all__ = ["run_coroutine", "schedule_awaitable"]
