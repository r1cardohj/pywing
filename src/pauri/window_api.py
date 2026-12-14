"""Thread-safe window control surface for commands / tray actions."""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass

import win32con
import win32gui

from pauri.commands import CommandRegistry, get_global_registry
from pauri.window import WindowOptions

logger = logging.getLogger("pauri.window")

# Posted to the UI hwnd; wparam selects the op.
WM_PAURI_WIN_OP = win32con.WM_APP + 21
OP_SHOW = 1
OP_HIDE = 2
OP_QUIT = 3
OP_OPEN = 4


@dataclass
class _OpenRequest:
    options: WindowOptions


class WindowController:
    """Marshal show/hide/quit/open onto the Win32 UI thread."""

    def __init__(self) -> None:
        self._hwnd = 0
        self._lock = threading.Lock()
        self._open_queue: list[_OpenRequest] = []
        self._default_url = "about:blank"
        self._default_debug = False

    def configure(self, *, default_url: str, default_debug: bool = False) -> None:
        """Inherit primary-window URL/debug for ``open()`` defaults."""
        with self._lock:
            self._default_url = default_url
            self._default_debug = bool(default_debug)

    def bind(self, hwnd: int) -> None:
        with self._lock:
            self._hwnd = int(hwnd)

    def unbind(self) -> None:
        with self._lock:
            self._hwnd = 0

    def _post(self, op: int) -> None:
        with self._lock:
            hwnd = self._hwnd
        if not hwnd or not win32gui.IsWindow(hwnd):
            raise RuntimeError("window is not available (App not running?)")
        win32gui.PostMessage(hwnd, WM_PAURI_WIN_OP, op, 0)

    def show(self) -> None:
        self._post(OP_SHOW)

    def hide(self) -> None:
        self._post(OP_HIDE)

    def quit(self) -> None:
        self._post(OP_QUIT)

    def open(
        self,
        *,
        title: str = "pauri",
        width: int = 720,
        height: int = 480,
        url: str | None = None,
        debug: bool | None = None,
    ) -> None:
        """Open an additional window (processed on the UI thread)."""
        with self._lock:
            default_url = self._default_url
            default_debug = self._default_debug

        opts = WindowOptions(
            title=title,
            width=width,
            height=height,
            url=url or default_url,
            debug=default_debug if debug is None else bool(debug),
        )
        with self._lock:
            self._open_queue.append(_OpenRequest(options=opts))
            hwnd = self._hwnd
        if not hwnd or not win32gui.IsWindow(hwnd):
            raise RuntimeError("window is not available (App not running?)")
        win32gui.PostMessage(hwnd, WM_PAURI_WIN_OP, OP_OPEN, 0)

    def take_open_requests(self) -> list[WindowOptions]:
        with self._lock:
            reqs = self._open_queue
            self._open_queue = []
        return [r.options for r in reqs]


_CONTROLLER = WindowController()


def get_window() -> WindowController:
    return _CONTROLLER


def install_window_commands(registry: CommandRegistry | None = None) -> None:
    """Register ``show_window`` / ``hide_window`` / ``quit_app`` / ``open_window``."""
    reg = registry or get_global_registry()
    existing = set(reg.names())

    def show_window() -> str:
        get_window().show()
        return "ok"

    def hide_window() -> str:
        get_window().hide()
        return "ok"

    def quit_app() -> str:
        get_window().quit()
        return "ok"

    def open_window(
        title: str = "pauri",
        width: int = 720,
        height: int = 480,
        url: str | None = None,
    ) -> str:
        get_window().open(title=title, width=int(width), height=int(height), url=url)
        return "ok"

    mapping = {
        "show_window": show_window,
        "hide_window": hide_window,
        "quit_app": quit_app,
        "open_window": open_window,
    }
    for name, handler in mapping.items():
        if name not in existing:
            reg.register(name, handler)
