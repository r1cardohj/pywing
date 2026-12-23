"""Platform-neutral runtime menu update surface (set_checked / set_enabled).

Backends install a controller whose callbacks run on the UI thread; Python
callers and frontend ``invoke`` commands share the same functions here.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from pywing.commands import CommandRegistry, get_global_registry


def _validate_item_id(item_id: Any) -> str:
    if not isinstance(item_id, str) or not item_id.strip():
        raise ValueError("item_id must be a non-empty string")
    return item_id.strip()


class RuntimeMenuController:
    """Marshals menu mutations onto the host UI thread."""

    def __init__(
        self,
        run_on_ui: Callable[[Callable[[], bool]], bool],
        apply_checked: Callable[[str, bool], bool],
        apply_enabled: Callable[[str, bool], bool],
    ) -> None:
        self._run_on_ui = run_on_ui
        self._apply_checked = apply_checked
        self._apply_enabled = apply_enabled

    def set_checked(self, item_id: str, checked: bool) -> bool:
        clean_id = _validate_item_id(item_id)
        value = bool(checked)
        return bool(self._run_on_ui(lambda: bool(self._apply_checked(clean_id, value))))

    def set_enabled(self, item_id: str, enabled: bool) -> bool:
        clean_id = _validate_item_id(item_id)
        value = bool(enabled)
        return bool(self._run_on_ui(lambda: bool(self._apply_enabled(clean_id, value))))


_controller: RuntimeMenuController | None = None


def install_menu_controller(controller: RuntimeMenuController) -> None:
    """Install the active host's runtime menu controller (called by host)."""
    global _controller
    _controller = controller


def reset_menu_controller() -> None:
    """Clear the active menu controller (called on host shutdown / tests)."""
    global _controller
    _controller = None


def _require_controller() -> RuntimeMenuController:
    if _controller is None:
        raise RuntimeError("menu is not available (App not running?)")
    return _controller


def set_checked(item_id: str, checked: bool) -> bool:
    """Set checkmark state on a menu item by its ``MenuItem.id``.

    Returns ``True`` when the item was found and updated, ``False`` if no item
    with that ``id`` exists. Raises ``RuntimeError`` when the app is not running.
    """
    return _require_controller().set_checked(item_id, checked)


def set_enabled(item_id: str, enabled: bool) -> bool:
    """Set enabled/disabled state on a menu item by its ``MenuItem.id``."""
    return _require_controller().set_enabled(item_id, enabled)


def install_menu_commands(registry: CommandRegistry | None = None) -> None:
    """Register built-in IPC commands for frontend runtime menu updates."""
    reg = registry or get_global_registry()
    existing = set(reg.names())
    for name, handler in (
        ("menu_set_checked", set_checked),
        ("menu_set_enabled", set_enabled),
    ):
        if name not in existing:
            reg.register(name, handler)
