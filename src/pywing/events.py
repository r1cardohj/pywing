"""In-process native event bus for Python components and plugins.

Native UI interactions (buttons, sliders, select, text input, menus) use Python
callbacks and ``Signal`` directly. ``EventBus`` complements them for decoupled
process-wide notifications such as global shortcuts and second-instance events.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from typing import Any

logger = logging.getLogger("pywing.events")

Handler = Callable[[Any], None]


class EventBus:
    """Thread-safe pub/sub bus: sync handlers inline, async handlers scheduled."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._listeners: dict[str, list[Handler]] = {}

    def on(self, event: str, callback: Handler) -> Callable[[], None]:
        if not isinstance(event, str) or not event.strip():
            raise ValueError("event name must be a non-empty string")
        if not callable(callback):
            raise TypeError("event callback must be callable")
        with self._lock:
            self._listeners.setdefault(event, []).append(callback)

        def unsubscribe() -> None:
            self.off(event, callback)

        return unsubscribe

    def off(self, event: str, callback: Handler) -> None:
        with self._lock:
            listeners = self._listeners.get(event)
            if not listeners:
                return
            self._listeners[event] = [cb for cb in listeners if cb != callback]
            if not self._listeners[event]:
                self._listeners.pop(event, None)

    def emit(self, event: str, payload: Any = None) -> int:
        """Publish ``payload`` to current subscribers; return notified count.

        Coroutine return values from handlers are scheduled on the shared
        asyncio loop without changing the returned delivery count.
        """
        from pywing.ui.async_bridge import schedule_awaitable

        with self._lock:
            listeners = list(self._listeners.get(event, ()))
        delivered = 0
        for cb in listeners:
            try:
                schedule_awaitable(cb(payload))
                delivered += 1
            except Exception:  # noqa: BLE001 — isolate subscriber failures
                logger.exception("event handler for %r failed", event)
        return delivered

    def clear(self) -> None:
        with self._lock:
            self._listeners.clear()


_BUS = EventBus()


def on(event: str, callback: Handler) -> Callable[[], None]:
    """Subscribe to a process-wide event; returns a zero-arg unsubscribe callable."""
    return _BUS.on(event, callback)


def off(event: str, callback: Handler) -> None:
    """Unsubscribe a previously registered process-wide event handler."""
    _BUS.off(event, callback)


def emit(event: str, payload: Any = None) -> int:
    """Publish an event on the default process-wide bus."""
    return _BUS.emit(event, payload)


__all__ = ["EventBus", "emit", "off", "on"]
