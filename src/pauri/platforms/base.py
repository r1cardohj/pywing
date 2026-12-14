"""Contracts every pauri platform backend must satisfy.

Rules that keep the framework portable:

- Nothing outside ``pauri/platforms/<name>/`` may import OS-specific modules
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
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from pauri.app import App


class Host(Protocol):
    """Owns the platform event loop and the native window(s)."""

    def run(self) -> None:
        """Create the primary window and block until the app exits."""
        ...


class WindowController(ABC):
    """Window operations exposed to commands, tray actions and user code."""

    @abstractmethod
    def show(self) -> None:
        """Show (and focus, where allowed) the primary window."""

    @abstractmethod
    def hide(self) -> None:
        """Hide the primary window without destroying it."""

    @abstractmethod
    def quit(self) -> None:
        """Close all windows and leave the event loop."""

    @abstractmethod
    def open(
        self,
        *,
        title: str = "pauri",
        width: int = 720,
        height: int = 480,
        url: str | None = None,
        debug: bool | None = None,
    ) -> None:
        """Open an additional window, inheriting unset options."""


class UnboundWindowController(WindowController):
    """Placeholder used before the backend installs its controller."""

    @staticmethod
    def _unavailable() -> None:
        raise RuntimeError("window is not available (App not running?)")

    def show(self) -> None:
        self._unavailable()

    def hide(self) -> None:
        self._unavailable()

    def quit(self) -> None:
        self._unavailable()

    def open(self, **kwargs) -> None:
        self._unavailable()


__all__ = [
    "App",
    "Host",
    "UnboundWindowController",
    "WindowController",
]
