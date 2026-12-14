"""Platform-neutral window control surface for commands / tray actions.

The concrete controller is supplied by the active backend; this module only
holds the reference and the built-in invoke commands.
"""

from __future__ import annotations

from pauri.commands import CommandRegistry, get_global_registry
from pauri.platforms.base import UnboundWindowController, WindowController

_UNBOUND = UnboundWindowController()
_controller: WindowController = _UNBOUND


def install_window_controller(controller: WindowController) -> None:
    """Install the backend's controller (called by the platform host)."""
    global _controller
    _controller = controller


def reset_window_controller() -> None:
    global _controller
    _controller = _UNBOUND


def get_window() -> WindowController:
    """Window control surface; operations raise until the app is running."""
    return _controller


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
