"""Window operations marshalled onto AppKit's main thread."""

from __future__ import annotations

import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeVar

from pywing.content import Content
from pywing.platforms.base import WindowController, WindowRef
from pywing.platforms.capabilities import NotSupportedError
from pywing.ui.view import NativeView
from pywing.window import WindowOptions

T = TypeVar("T")
Call = Callable[[Callable[[], T]], T]


class MacWindowController(WindowController):
    """Thread-safe public controller; native objects never leave the backend."""

    def __init__(self, call: Call) -> None:
        self._call_on_main = call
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

    def _submit(self, operation: Callable[[Any], T]) -> T:
        with self._lock:
            host = self._host
        if host is None:
            raise RuntimeError("window is not available (App not running?)")

        def run() -> T:
            # The app may have closed after the operation was queued.
            with self._lock:
                if self._host is not host:
                    raise RuntimeError("window is not available (App not running?)")
            return operation(host)

        return self._call_on_main(run)

    def show(self, window: WindowRef = None) -> None:
        self._submit(lambda host: host.show_window(window))

    def hide(self, window: WindowRef = None) -> None:
        self._submit(lambda host: host.hide_window(window))

    def close(self, window: WindowRef = None, *, force: bool = False) -> None:
        self._submit(lambda host: host.close_window(window, force=force))

    def set_close_interception(self, enabled: bool, *, window: WindowRef = None) -> None:
        self._submit(
            lambda host: host.set_close_interception(enabled, window=window)
        )

    def resolve_close(
        self, request_id: str, allow: bool, *, window: WindowRef = None
    ) -> None:
        self._submit(
            lambda host: host.resolve_close(request_id, allow, window=window)
        )

    def focus(self, window: WindowRef = None) -> None:
        self._submit(lambda host: host.focus_window(window))

    def quit(self) -> None:
        self._submit(lambda host: host.quit_app())

    def open(
        self,
        *,
        label: str | None = None,
        title: str = "pywing",
        width: int = 720,
        height: int = 480,
        url: str | None = None,
        debug: bool | None = None,
        x: int | None = None,
        y: int | None = None,
        min_width: int | None = None,
        min_height: int | None = None,
        max_width: int | None = None,
        max_height: int | None = None,
        resizable: bool = True,
        decorations: bool = True,
        always_on_top: bool = False,
        fullscreen: bool = False,
        theme: str = "system",
        icon: str | Path | None = None,
        content: Content | None = None,
    ) -> int:
        if isinstance(content, NativeView):
            raise NotSupportedError("NativeView is currently supported on Windows only")
        with self._lock:
            default_url = self._default_url
            default_debug = self._default_debug
        options = WindowOptions(
            title=title,
            width=width,
            height=height,
            url=url or default_url,
            debug=default_debug if debug is None else bool(debug),
            label=label,
            x=x,
            y=y,
            min_width=min_width,
            min_height=min_height,
            max_width=max_width,
            max_height=max_height,
            resizable=bool(resizable),
            decorations=bool(decorations),
            always_on_top=bool(always_on_top),
            fullscreen=bool(fullscreen),
            theme=theme,
            icon=icon,
            content=content,
        )
        return self._submit(lambda host: int(host.open_window(options)))

    def list_windows(self) -> list[dict[str, Any]]:
        return self._submit(lambda host: host.list_windows())

    def get_info(self, *, window: WindowRef = None) -> dict[str, Any]:
        return self._submit(lambda host: host.window_info(window))

    def get_label(self, *, window: WindowRef = None) -> str:
        return self._submit(lambda host: host.get_label(window))

    def set_title(self, title: str, *, window: WindowRef = None) -> None:
        self._submit(lambda host: host.set_title(title, window))

    def get_title(self, *, window: WindowRef = None) -> str:
        return self._submit(lambda host: host.get_title(window))

    def get_bounds(self, *, window: WindowRef = None) -> dict[str, int]:
        return self._submit(lambda host: host.get_bounds(window))

    def set_bounds(
        self,
        *,
        x: int | None = None,
        y: int | None = None,
        width: int | None = None,
        height: int | None = None,
        window: WindowRef = None,
    ) -> None:
        self._submit(lambda host: host.set_bounds(x=x, y=y, width=width, height=height, window=window))

    def get_position(self, *, window: WindowRef = None) -> dict[str, int]:
        return self._submit(lambda host: host.get_position(window))

    def set_position(
        self, x: int, y: int, *, window: WindowRef = None
    ) -> None:
        self._submit(lambda host: host.set_position(x, y, window=window))

    def get_size(self, *, window: WindowRef = None) -> dict[str, int]:
        return self._submit(lambda host: host.get_size(window))

    def set_size(
        self, width: int, height: int, *, window: WindowRef = None
    ) -> None:
        self._submit(lambda host: host.set_size(width, height, window=window))

    def center(self, *, window: WindowRef = None) -> None:
        self._submit(lambda host: host.center(window=window))

    def set_min_size(
        self, width: int, height: int, *, window: WindowRef = None
    ) -> None:
        self._submit(lambda host: host.set_min_size(width, height, window=window))

    def set_max_size(
        self, width: int, height: int, *, window: WindowRef = None
    ) -> None:
        self._submit(lambda host: host.set_max_size(width, height, window=window))

    def get_min_size(self, *, window: WindowRef = None) -> dict[str, int]:
        return self._submit(lambda host: host.get_min_size(window))

    def get_max_size(self, *, window: WindowRef = None) -> dict[str, int]:
        return self._submit(lambda host: host.get_max_size(window))

    def minimize(self, *, window: WindowRef = None) -> None:
        self._submit(lambda host: host.minimize_window(window))

    def maximize(self, *, window: WindowRef = None) -> None:
        self._submit(lambda host: host.maximize_window(window))

    def restore(self, *, window: WindowRef = None) -> None:
        self._submit(lambda host: host.restore_window(window))

    def is_minimized(self, *, window: WindowRef = None) -> bool:
        return self._submit(lambda host: host.is_minimized(window))

    def is_maximized(self, *, window: WindowRef = None) -> bool:
        return self._submit(lambda host: host.is_maximized(window))

    def set_fullscreen(
        self, fullscreen: bool, *, window: WindowRef = None
    ) -> None:
        self._submit(lambda host: host.set_fullscreen(fullscreen, window))

    def is_fullscreen(self, *, window: WindowRef = None) -> bool:
        return self._submit(lambda host: host.is_fullscreen(window))

    def set_decorations(
        self, decorations: bool, *, window: WindowRef = None
    ) -> None:
        self._submit(lambda host: host.set_decorations(decorations, window))

    def has_decorations(self, *, window: WindowRef = None) -> bool:
        return self._submit(lambda host: host.has_decorations(window))

    def set_resizable(
        self, resizable: bool, *, window: WindowRef = None
    ) -> None:
        self._submit(lambda host: host.set_resizable(resizable, window))

    def is_resizable(self, *, window: WindowRef = None) -> bool:
        return self._submit(lambda host: host.is_resizable(window))

    def set_always_on_top(
        self, always_on_top: bool, *, window: WindowRef = None
    ) -> None:
        self._submit(lambda host: host.set_always_on_top(always_on_top, window))

    def is_always_on_top(self, *, window: WindowRef = None) -> bool:
        return self._submit(lambda host: host.is_always_on_top(window))

    def set_theme(self, theme: str, *, window: WindowRef = None) -> None:
        self._submit(lambda host: host.set_theme(theme, window))

    def get_theme(self, *, window: WindowRef = None) -> str:
        return self._submit(lambda host: host.get_theme(window))

    def set_icon(
        self, icon: str | Path | None, *, window: WindowRef = None
    ) -> None:
        self._submit(lambda host: host.set_icon(icon, window))

    def is_focused(self, *, window: WindowRef = None) -> bool:
        return self._submit(lambda host: host.is_focused(window))

    def is_visible(self, *, window: WindowRef = None) -> bool:
        return self._submit(lambda host: host.is_visible(window))

    def current_monitor(self, *, window: WindowRef = None) -> dict[str, Any] | None:
        return self._submit(lambda host: host.current_monitor(window))

    def primary_monitor(self) -> dict[str, Any] | None:
        return self._submit(lambda host: host.primary_monitor())

    def available_monitors(self) -> list[dict[str, Any]]:
        return self._submit(lambda host: host.available_monitors())

    def execute_js(self, script: str, *, window: WindowRef = None) -> None:
        self._submit(lambda host: host.execute_js(str(script), window))

    def screenshot(self, path: str | Path, *, window: WindowRef = None) -> str:
        return self._submit(lambda host: host.screenshot(str(path), window))
