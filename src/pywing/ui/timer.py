"""Thread-backed ``Timer`` that dispatches callbacks onto the native UI loop."""

from __future__ import annotations

import logging
import math
import threading
from collections.abc import Callable
from typing import Any

from pywing.ui.async_bridge import schedule_awaitable
from pywing.ui.dispatch import run_on_ui

logger = logging.getLogger("pywing.ui.timer")


class Timer:
    """Periodic or one-shot timer (interval in seconds) firing on the UI thread.

    With no ``post`` scheduler and no active native UI loop, callbacks run
    directly on the timer's background thread. ``start()`` restarts an active
    timer; generation tracking prevents stale ticks from earlier runs.
    """

    def __init__(
        self,
        interval: float,
        callback: Callable[[], Any] | None = None,
        *,
        repeat: bool = True,
        on_timeout: Callable[[], Any] | None = None,
        post: Callable[[Callable[[], None]], None] | None = None,
    ) -> None:
        if callback is not None and on_timeout is not None:
            raise ValueError("pass either callback or on_timeout, not both")
        interval_value = float(interval)
        if not math.isfinite(interval_value) or interval_value < 0:
            raise ValueError("Timer interval must be a non-negative finite number")
        if repeat and interval_value <= 0:
            raise ValueError("repeat Timer interval must be > 0")
        cb = callback if callback is not None else on_timeout
        if cb is not None and not callable(cb):
            raise TypeError("Timer callback must be callable")
        self.interval = interval_value
        self.callback = cb
        self.repeat = bool(repeat)
        self._post = post
        self._lock = threading.RLock()
        self._timer: threading.Timer | None = None
        self._active = False
        self._gen = 0

    @property
    def on_timeout(self) -> Callable[[], Any] | None:
        return self.callback

    @on_timeout.setter
    def on_timeout(self, value: Callable[[], Any] | None) -> None:
        self.callback = value

    @property
    def is_active(self) -> bool:
        with self._lock:
            return self._active

    def _schedule_locked(self, gen: int) -> None:
        timer = threading.Timer(self.interval, self._tick, args=(gen,))
        timer.daemon = True
        self._timer = timer
        timer.start()

    def start(self) -> Timer:
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()
            self._gen += 1
            self._active = True
            self._schedule_locked(self._gen)
        return self

    def stop(self) -> None:
        with self._lock:
            self._active = False
            self._gen += 1
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None

    def __enter__(self) -> Timer:
        return self.start()

    def __exit__(self, *exc: Any) -> None:
        self.stop()

    @classmethod
    def single_shot(cls, delay: float, callback: Callable[[], Any]) -> Timer:
        timer = cls(delay, callback, repeat=False)
        timer.start()
        return timer

    def _run_callback(self) -> None:
        callback = self.callback
        if callback is None:
            return
        try:
            schedule_awaitable(callback())
        except Exception:  # noqa: BLE001 — timer errors must not kill loops
            logger.exception("Timer callback failed")

    def _tick(self, gen: int) -> None:
        with self._lock:
            if not self._active or gen != self._gen:
                return
            if not self.repeat:
                self._active = False
                self._timer = None

        try:
            if self._post is not None:
                self._post(self._run_callback)
            else:
                run_on_ui(self._run_callback)
        except Exception:  # noqa: BLE001 — loop may already be stopping
            logger.debug("Timer callback dispatch skipped", exc_info=True)

        with self._lock:
            if self._active and gen == self._gen:
                self._schedule_locked(gen)
