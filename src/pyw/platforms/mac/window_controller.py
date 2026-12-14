"""Window operations marshalled onto AppKit's main thread."""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any

from pyw.platforms.base import WindowController
from pyw.window import WindowOptions

Schedule = Callable[[Callable[[], None]], None]


class MacWindowController(WindowController):
    """Thread-safe public controller; native objects never leave the backend."""

    def __init__(self, schedule: Schedule) -> None:
        self._schedule_on_main = schedule
        self._lock = threading.Lock()
        self._host: Any | None = None
        self._default_url = "about:blank"
        self._default_debug = False

    def bind(self, host: Any, *, default_url: str, default_debug: bool) -> None:
        with self._lock:
            self._host = host
            self._default_url = default_url
            self._default_debug = bool(default_debug)

    def unbind(self) -> None:
        with self._lock:
            self._host = None

    def _submit(self, operation: Callable[[Any], None]) -> None:
        with self._lock:
            host = self._host
        if host is None:
            raise RuntimeError("window is not available (App not running?)")

        def run() -> None:
            # The app may have closed after the operation was queued.
            with self._lock:
                if self._host is not host:
                    return
            operation(host)

        self._schedule_on_main(run)

    def show(self) -> None:
        self._submit(lambda host: host.show_primary())

    def hide(self) -> None:
        self._submit(lambda host: host.hide_primary())

    def quit(self) -> None:
        self._submit(lambda host: host.quit_app())

    def open(
        self,
        *,
        title: str = "pyw",
        width: int = 720,
        height: int = 480,
        url: str | None = None,
        debug: bool | None = None,
    ) -> None:
        with self._lock:
            default_url = self._default_url
            default_debug = self._default_debug
        options = WindowOptions(
            title=title,
            width=width,
            height=height,
            url=url or default_url,
            debug=default_debug if debug is None else bool(debug),
        )
        self._submit(lambda host: host.open_window(options))
