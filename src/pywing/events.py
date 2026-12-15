"""Thread-safe Python -> JavaScript event push.

``emit()`` is the outbound counterpart of ``@command``: commands answer a single
``invoke()``, events reach every ``pywing.listen()`` subscriber. Use them for
progress, streaming tokens and other server-initiated updates.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from typing import Any

logger = logging.getLogger("pywing.events")

# Called on the emitting thread with (target window id | None, message).
# ``None`` means "every open window"; the host expands it on the UI thread.
# Window ids are platform-neutral: on Windows the id is the HWND.
Transport = Callable[[int | None, dict[str, Any]], None]


def _resolve_target(window: int | None, hwnd: int | None) -> int | None:
    """``hwnd`` is a deprecated alias for the platform-neutral ``window``."""
    if window is not None and hwnd is not None and window != hwnd:
        raise ValueError("pass either window= or hwnd=, not conflicting values")
    return window if window is not None else hwnd


class EventEmitter:
    """Hands event messages to the window host, from any thread.

    The host attaches a transport on startup and detaches it on shutdown. While
    no transport is attached events are dropped instead of raising, so a worker
    that outlives its window never crashes on a late ``emit()``.
    """

    def __init__(self) -> None:
        self._transport: Transport | None = None
        self._lock = threading.Lock()

    def set_transport(self, transport: Transport | None) -> None:
        with self._lock:
            self._transport = transport

    @property
    def is_bound(self) -> bool:
        with self._lock:
            return self._transport is not None

    def emit(
        self,
        event: str,
        payload: Any = None,
        *,
        window: int | None = None,
        hwnd: int | None = None,
    ) -> bool:
        """Send ``payload`` to ``pywing.listen(event, ...)`` in the frontend.

        ``window`` targets a single window id (the HWND on Windows); by default
        every open window receives the event. Payloads are JSON-serialized by
        the host (``default=str``). Returns ``False`` when the event was dropped
        because no host is attached.
        """
        target = _resolve_target(window, hwnd)
        if not isinstance(event, str) or not event:
            raise ValueError("event name must be a non-empty string")

        with self._lock:
            transport = self._transport
        if transport is None:
            logger.debug("dropping event %r: no window host attached", event)
            return False

        # No "id" key: the bridge routes messages with an id to invoke()
        # settlements, everything with an "event" key to listeners.
        message = {"event": event, "payload": payload}
        try:
            transport(target, message)
        except Exception:  # noqa: BLE001 — emitting must not break the caller
            logger.exception("failed to deliver event %r", event)
            return False
        return True


EMITTER = EventEmitter()


def emit(
    event: str,
    payload: Any = None,
    *,
    window: int | None = None,
    hwnd: int | None = None,
) -> bool:
    """Push an event to the frontend. See :meth:`EventEmitter.emit`."""
    return EMITTER.emit(event, payload, window=window, hwnd=hwnd)
