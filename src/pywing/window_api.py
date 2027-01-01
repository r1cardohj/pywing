"""Platform-neutral window control surface for native Python callers.

The concrete controller is supplied by the active backend; this module holds
the process-wide controller reference and ``get_window`` accessor.

After ``get_window().set_close_interception(True)``, native close requests emit
``"close-requested"`` on ``pywing.on`` with ``{"window": int, "request_id": str}``.
Subscribe and call ``get_window().resolve_close(payload["request_id"], allow,
window=payload["window"])`` to close (``allow=True``) or keep the window open.
"""

from __future__ import annotations

from pywing.platforms.base import UnboundWindowController, WindowController

# The concrete methods and __abstractmethods__ reset are installed dynamically
# by platforms.base after ABCMeta has collected the abstract method names.
_UNBOUND = UnboundWindowController()  # ty: ignore[abstract-class-instantiation]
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
