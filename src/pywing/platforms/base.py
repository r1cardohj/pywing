"""Contracts every pywing platform backend must satisfy.

Rules that keep the framework portable:

- Nothing outside ``pywing/platforms/<name>/`` may import OS-specific modules
  (``win32*``, ``ctypes`` bindings, AppKit, GTK, ...).
- Public API deals in *window ids* (ints), never in native handle types.
  On Windows the id happens to be the HWND; on other platforms it will be
  whatever the backend assigns.
- Optional platform capabilities (custom URL schemes, splash, background
  color) are configured through platform-neutral option objects; a backend
  may degrade gracefully instead of failing.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from pywing.app import App
    from pywing.ui.view import NativeView

# A window reference accepted by every operation: None targets the primary
# window, an int is a window id and a str is a window label.
WindowRef = int | str | None


class Host(Protocol):
    """Owns the platform event loop and the native window(s)."""

    def run(self) -> None:
        """Create the primary window and block until the app exits."""
        ...


class WindowController(ABC):
    """Window operations exposed to commands, tray actions and user code.

    Every operation accepts ``window=`` to select a window: ``None`` is the
    primary window, an ``int`` is a window id (the value returned by
    :meth:`open`) and a ``str`` is the window's label.
    """

    @abstractmethod
    def show(self, window: WindowRef = None) -> None:
        """Show (and focus, where allowed) a window."""

    @abstractmethod
    def hide(self, window: WindowRef = None) -> None:
        """Hide a window without destroying it."""

    @abstractmethod
    def close(self, window: WindowRef = None, *, force: bool = False) -> None:
        """Close a window (the app exits when the last one closes)."""

    @abstractmethod
    def set_close_interception(self, enabled: bool, *, window: WindowRef = None) -> None:
        """Enable or disable frontend close-request interception for a window."""

    @abstractmethod
    def resolve_close(
        self, request_id: str, allow: bool, *, window: WindowRef = None
    ) -> None:
        """Resolve a pending close request; stale request ids are ignored."""

    @abstractmethod
    def focus(self, window: WindowRef = None) -> None:
        """Bring a window to the front and make it key."""

    @abstractmethod
    def quit(self) -> None:
        """Close all windows and leave the event loop."""

    @abstractmethod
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
        content: NativeView | None = None,
    ) -> int:
        """Open an additional window, returning its window id."""

    @abstractmethod
    def list_windows(self) -> list[dict[str, Any]]:
        """Return state dictionaries for every open window."""

    @abstractmethod
    def get_info(self, *, window: WindowRef = None) -> dict[str, Any]:
        """Return the state dictionary for one window."""

    @abstractmethod
    def get_label(self, *, window: WindowRef = None) -> str:
        """Return the stable label of a window."""

    @abstractmethod
    def set_title(self, title: str, *, window: WindowRef = None) -> None:
        ...

    @abstractmethod
    def get_title(self, *, window: WindowRef = None) -> str:
        ...

    @abstractmethod
    def get_bounds(self, *, window: WindowRef = None) -> dict[str, int]:
        """Outer frame in screen coordinates, top-left origin."""

    @abstractmethod
    def set_bounds(
        self,
        *,
        x: int | None = None,
        y: int | None = None,
        width: int | None = None,
        height: int | None = None,
        window: WindowRef = None,
    ) -> None:
        ...

    @abstractmethod
    def get_position(self, *, window: WindowRef = None) -> dict[str, int]:
        ...

    @abstractmethod
    def set_position(
        self, x: int, y: int, *, window: WindowRef = None
    ) -> None:
        ...

    @abstractmethod
    def get_size(self, *, window: WindowRef = None) -> dict[str, int]:
        ...

    @abstractmethod
    def set_size(
        self, width: int, height: int, *, window: WindowRef = None
    ) -> None:
        ...

    @abstractmethod
    def center(self, *, window: WindowRef = None) -> None:
        ...

    @abstractmethod
    def set_min_size(
        self, width: int, height: int, *, window: WindowRef = None
    ) -> None:
        ...

    @abstractmethod
    def set_max_size(
        self, width: int, height: int, *, window: WindowRef = None
    ) -> None:
        ...

    @abstractmethod
    def get_min_size(self, *, window: WindowRef = None) -> dict[str, int]:
        ...

    @abstractmethod
    def get_max_size(self, *, window: WindowRef = None) -> dict[str, int]:
        ...

    @abstractmethod
    def minimize(self, *, window: WindowRef = None) -> None:
        ...

    @abstractmethod
    def maximize(self, *, window: WindowRef = None) -> None:
        ...

    @abstractmethod
    def restore(self, *, window: WindowRef = None) -> None:
        ...

    @abstractmethod
    def is_minimized(self, *, window: WindowRef = None) -> bool:
        ...

    @abstractmethod
    def is_maximized(self, *, window: WindowRef = None) -> bool:
        ...

    @abstractmethod
    def set_fullscreen(
        self, fullscreen: bool, *, window: WindowRef = None
    ) -> None:
        ...

    @abstractmethod
    def is_fullscreen(self, *, window: WindowRef = None) -> bool:
        ...

    @abstractmethod
    def set_decorations(
        self, decorations: bool, *, window: WindowRef = None
    ) -> None:
        ...

    @abstractmethod
    def has_decorations(self, *, window: WindowRef = None) -> bool:
        ...

    @abstractmethod
    def set_resizable(
        self, resizable: bool, *, window: WindowRef = None
    ) -> None:
        ...

    @abstractmethod
    def is_resizable(self, *, window: WindowRef = None) -> bool:
        ...

    @abstractmethod
    def set_always_on_top(
        self, always_on_top: bool, *, window: WindowRef = None
    ) -> None:
        ...

    @abstractmethod
    def is_always_on_top(self, *, window: WindowRef = None) -> bool:
        ...

    @abstractmethod
    def set_theme(self, theme: str, *, window: WindowRef = None) -> None:
        ...

    @abstractmethod
    def get_theme(self, *, window: WindowRef = None) -> str:
        ...

    @abstractmethod
    def set_icon(
        self, icon: str | Path | None, *, window: WindowRef = None
    ) -> None:
        ...

    @abstractmethod
    def is_focused(self, *, window: WindowRef = None) -> bool:
        ...

    @abstractmethod
    def is_visible(self, *, window: WindowRef = None) -> bool:
        ...

    @abstractmethod
    def current_monitor(self, *, window: WindowRef = None) -> dict[str, Any] | None:
        """The monitor a window is on, or None if it is not on any monitor."""

    @abstractmethod
    def primary_monitor(self) -> dict[str, Any] | None:
        """The primary monitor, or None if there is none."""

    @abstractmethod
    def available_monitors(self) -> list[dict[str, Any]]:
        """All connected monitors."""

    @abstractmethod
    def execute_js(self, script: str, *, window: WindowRef = None) -> None:
        """Evaluate JavaScript in a window's webview on the UI thread (no return value)."""

    @abstractmethod
    def screenshot(self, path: str | Path, *, window: WindowRef = None) -> str:
        """Capture a window's webview to a PNG file and return its path.

        Raises NotSupportedError on platforms without webview capture support.
        """


_UNBOUND_METHODS = [
    "show",
    "hide",
    "close",
    "set_close_interception",
    "resolve_close",
    "focus",
    "quit",
    "open",
    "list_windows",
    "get_info",
    "get_label",
    "set_title",
    "get_title",
    "get_bounds",
    "set_bounds",
    "get_position",
    "set_position",
    "get_size",
    "set_size",
    "center",
    "set_min_size",
    "set_max_size",
    "get_min_size",
    "get_max_size",
    "minimize",
    "maximize",
    "restore",
    "is_minimized",
    "is_maximized",
    "set_fullscreen",
    "is_fullscreen",
    "set_decorations",
    "has_decorations",
    "set_resizable",
    "is_resizable",
    "set_always_on_top",
    "is_always_on_top",
    "set_theme",
    "get_theme",
    "set_icon",
    "is_focused",
    "is_visible",
    "current_monitor",
    "primary_monitor",
    "available_monitors",
    "execute_js",
    "screenshot",
]


class UnboundWindowController(WindowController):
    """Placeholder used before the backend installs its controller."""

    @staticmethod
    def _unavailable(*args, **kwargs) -> None:
        raise RuntimeError("window is not available (App not running?)")


def _make_unbound_method(name: str):
    def method(self, *args, **kwargs):
        self._unavailable()

    method.__name__ = name
    return method


for _name in _UNBOUND_METHODS:
    setattr(UnboundWindowController, _name, _make_unbound_method(_name))
del _name
# Methods were attached after ABCMeta collected abstract names.
UnboundWindowController.__abstractmethods__ = frozenset()


__all__ = [
    "App",
    "Host",
    "UnboundWindowController",
    "WindowController",
    "WindowRef",
]
