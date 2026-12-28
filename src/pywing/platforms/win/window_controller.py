"""Win32 window controller: marshals window ops onto the UI thread."""

from __future__ import annotations

import logging
import threading
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import win32con
import win32gui

from pywing.content import Content
from pywing.platforms.base import WindowController, WindowRef
from pywing.window import WindowOptions

logger = logging.getLogger("pywing.window")

# Posted to the UI hwnd to ask it to drain queued window operations.
WM_PYWING_WIN_OP = win32con.WM_APP + 21


@dataclass
class _Request:
    op: str
    payload: dict[str, Any]
    done: threading.Event = field(default_factory=threading.Event)
    result: Any = None
    error: BaseException | None = None


class Win32WindowController(WindowController):
    """Thread-safe controller; ops run on the window's UI thread."""

    def __init__(self) -> None:
        self._hwnd = 0
        self._lock = threading.Lock()
        self._runner: Callable[[str, dict[str, Any]], Any] | None = None
        self._ui_thread: int | None = None
        self._queue: deque[_Request] = deque()
        self._default_url = "about:blank"
        self._default_debug = False

    def configure(self, *, default_url: str, default_debug: bool = False) -> None:
        """Inherit primary-window URL/debug for ``open()`` defaults."""
        with self._lock:
            self._default_url = default_url
            self._default_debug = bool(default_debug)

    def bind(
        self,
        hwnd: int,
        runner: Callable[[str, dict[str, Any]], Any] | None = None,
    ) -> None:
        with self._lock:
            self._hwnd = int(hwnd)
            if runner is not None:
                self._runner = runner
            self._ui_thread = threading.get_ident()

    def unbind(self) -> None:
        with self._lock:
            self._hwnd = 0
            self._runner = None

    def drain(self) -> None:
        """Run queued operations; must be called on the UI thread."""
        while True:
            with self._lock:
                if not self._queue:
                    return
                request = self._queue.popleft()
                runner = self._runner
            try:
                if runner is None:
                    raise RuntimeError("window is not available (App not running?)")
                result = runner(request.op, request.payload)
            except BaseException as exc:  # noqa: BLE001 — re-raised on caller
                request.error = exc
            else:
                request.result = result
            finally:
                request.done.set()

    def _call(self, op: str, **payload) -> Any:
        with self._lock:
            hwnd = self._hwnd
            runner = self._runner
            ui_thread = self._ui_thread
        if not hwnd or runner is None or not win32gui.IsWindow(hwnd):
            raise RuntimeError("window is not available (App not running?)")
        if threading.get_ident() == ui_thread:
            return runner(op, payload)
        request = _Request(op=op, payload=payload)
        with self._lock:
            self._queue.append(request)
            target = self._hwnd
        if not target or not win32gui.IsWindow(target):
            with self._lock:
                try:
                    self._queue.remove(request)
                except ValueError:
                    pass
            raise RuntimeError("window is not available (App not running?)")
        try:
            win32gui.PostMessage(target, WM_PYWING_WIN_OP, 0, 0)
        except Exception:
            with self._lock:
                try:
                    self._queue.remove(request)
                except ValueError:
                    pass
            raise
        request.done.wait()
        if request.error is not None:
            raise request.error
        return request.result

    def show(self, window: WindowRef = None) -> None:
        self._call("show", window=window)

    def hide(self, window: WindowRef = None) -> None:
        self._call("hide", window=window)

    def close(self, window: WindowRef = None, *, force: bool = False) -> None:
        self._call("close", window=window, force=bool(force))

    def set_close_interception(self, enabled: bool, *, window: WindowRef = None) -> None:
        self._call(
            "set_close_interception", enabled=bool(enabled), window=window
        )

    def resolve_close(
        self, request_id: str, allow: bool, *, window: WindowRef = None
    ) -> None:
        self._call(
            "resolve_close",
            request_id=str(request_id),
            allow=bool(allow),
            window=window,
        )

    def focus(self, window: WindowRef = None) -> None:
        self._call("focus", window=window)

    def quit(self) -> None:
        self._call("quit")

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
        return int(self._call("open", options=options))

    def list_windows(self) -> list[dict[str, Any]]:
        return self._call("list")

    def get_info(self, *, window: WindowRef = None) -> dict[str, Any]:
        return self._call("get_info", window=window)

    def get_label(self, *, window: WindowRef = None) -> str:
        return self._call("get_label", window=window)

    def set_title(self, title: str, *, window: WindowRef = None) -> None:
        self._call("set_title", title=title, window=window)

    def get_title(self, *, window: WindowRef = None) -> str:
        return self._call("get_title", window=window)

    def get_bounds(self, *, window: WindowRef = None) -> dict[str, int]:
        return self._call("get_bounds", window=window)

    def set_bounds(
        self,
        *,
        x: int | None = None,
        y: int | None = None,
        width: int | None = None,
        height: int | None = None,
        window: WindowRef = None,
    ) -> None:
        self._call(
            "set_bounds", x=x, y=y, width=width, height=height, window=window
        )

    def get_position(self, *, window: WindowRef = None) -> dict[str, int]:
        return self._call("get_position", window=window)

    def set_position(
        self, x: int, y: int, *, window: WindowRef = None
    ) -> None:
        self._call("set_position", x=x, y=y, window=window)

    def get_size(self, *, window: WindowRef = None) -> dict[str, int]:
        return self._call("get_size", window=window)

    def set_size(
        self, width: int, height: int, *, window: WindowRef = None
    ) -> None:
        self._call("set_size", width=width, height=height, window=window)

    def center(self, *, window: WindowRef = None) -> None:
        self._call("center", window=window)

    def set_min_size(
        self, width: int, height: int, *, window: WindowRef = None
    ) -> None:
        self._call("set_min_size", width=width, height=height, window=window)

    def set_max_size(
        self, width: int, height: int, *, window: WindowRef = None
    ) -> None:
        self._call("set_max_size", width=width, height=height, window=window)

    def get_min_size(self, *, window: WindowRef = None) -> dict[str, int]:
        return self._call("get_min_size", window=window)

    def get_max_size(self, *, window: WindowRef = None) -> dict[str, int]:
        return self._call("get_max_size", window=window)

    def minimize(self, *, window: WindowRef = None) -> None:
        self._call("minimize", window=window)

    def maximize(self, *, window: WindowRef = None) -> None:
        self._call("maximize", window=window)

    def restore(self, *, window: WindowRef = None) -> None:
        self._call("restore", window=window)

    def is_minimized(self, *, window: WindowRef = None) -> bool:
        return bool(self._call("is_minimized", window=window))

    def is_maximized(self, *, window: WindowRef = None) -> bool:
        return bool(self._call("is_maximized", window=window))

    def set_fullscreen(
        self, fullscreen: bool, *, window: WindowRef = None
    ) -> None:
        self._call("set_fullscreen", fullscreen=fullscreen, window=window)

    def is_fullscreen(self, *, window: WindowRef = None) -> bool:
        return bool(self._call("is_fullscreen", window=window))

    def set_decorations(
        self, decorations: bool, *, window: WindowRef = None
    ) -> None:
        self._call("set_decorations", decorations=decorations, window=window)

    def has_decorations(self, *, window: WindowRef = None) -> bool:
        return bool(self._call("has_decorations", window=window))

    def set_resizable(
        self, resizable: bool, *, window: WindowRef = None
    ) -> None:
        self._call("set_resizable", resizable=resizable, window=window)

    def is_resizable(self, *, window: WindowRef = None) -> bool:
        return bool(self._call("is_resizable", window=window))

    def set_always_on_top(
        self, always_on_top: bool, *, window: WindowRef = None
    ) -> None:
        self._call("set_always_on_top", always_on_top=always_on_top, window=window)

    def is_always_on_top(self, *, window: WindowRef = None) -> bool:
        return bool(self._call("is_always_on_top", window=window))

    def set_theme(self, theme: str, *, window: WindowRef = None) -> None:
        self._call("set_theme", theme=theme, window=window)

    def get_theme(self, *, window: WindowRef = None) -> str:
        return str(self._call("get_theme", window=window))

    def set_icon(
        self, icon: str | Path | None, *, window: WindowRef = None
    ) -> None:
        self._call("set_icon", icon=icon, window=window)

    def is_focused(self, *, window: WindowRef = None) -> bool:
        return bool(self._call("is_focused", window=window))

    def is_visible(self, *, window: WindowRef = None) -> bool:
        return bool(self._call("is_visible", window=window))

    def current_monitor(self, *, window: WindowRef = None) -> dict[str, Any] | None:
        return self._call("current_monitor", window=window)

    def primary_monitor(self) -> dict[str, Any] | None:
        return self._call("primary_monitor")

    def available_monitors(self) -> list[dict[str, Any]]:
        return list(self._call("available_monitors"))

    def execute_js(self, script: str, *, window: WindowRef = None) -> None:
        self._call("execute_js", script=str(script), window=window)

    def screenshot(self, path: str | Path, *, window: WindowRef = None) -> str:
        return str(self._call("screenshot", path=str(path), window=window))
