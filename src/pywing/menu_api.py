"""Platform-neutral runtime menu update surface (set_checked / set_enabled).

Backends install a controller whose callbacks run on the UI thread; Python
callers and frontend ``invoke`` commands share the same functions here.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from pywing.commands import CommandRegistry, get_global_registry
from pywing.platforms.capabilities import NotSupportedError

if TYPE_CHECKING:
    from pywing.menu import Menu


def _validate_item_id(item_id: Any) -> str:
    if not isinstance(item_id, str) or not item_id.strip():
        raise ValueError("item_id must be a non-empty string")
    return item_id.strip()


class RuntimeMenuController:
    """Marshals menu mutations onto the host UI thread."""

    def __init__(
        self,
        run_on_ui: Callable[[Callable[[], Any]], Any],
        apply_checked: Callable[[str, bool], bool],
        apply_enabled: Callable[[str, bool], bool],
        apply_popup: Callable[[Any, float | None, float | None], str | None] | None = None,
        run_popup: Callable[[Callable[[], Any]], Any] | None = None,
    ) -> None:
        self._run_on_ui = run_on_ui
        self._apply_checked = apply_checked
        self._apply_enabled = apply_enabled
        self._apply_popup = apply_popup
        self._run_popup = run_popup if run_popup is not None else run_on_ui

    def set_checked(self, item_id: str, checked: bool) -> bool:
        clean_id = _validate_item_id(item_id)
        value = bool(checked)
        return bool(self._run_on_ui(lambda: bool(self._apply_checked(clean_id, value))))

    def set_enabled(self, item_id: str, enabled: bool) -> bool:
        clean_id = _validate_item_id(item_id)
        value = bool(enabled)
        return bool(self._run_on_ui(lambda: bool(self._apply_enabled(clean_id, value))))

    def popup(self, model: Any, x: float | None, y: float | None) -> str | None:
        if self._apply_popup is None:
            raise NotSupportedError(
                "context popup menus are not supported on this platform yet"
            )
        return self._run_popup(lambda: self._apply_popup(model, x, y))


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

    def _menu_popup_command(
        items: Any = None, x: float | None = None, y: float | None = None
    ) -> str | None:
        return popup_menu(items, x=x, y=y)

    for name, handler in (
        ("menu_set_checked", set_checked),
        ("menu_set_enabled", set_enabled),
        ("menu_popup", _menu_popup_command),
    ):
        if name not in existing:
            reg.register(name, handler)


def _popup_entries_to_dicts(entries: Any) -> list[Any]:
    converted: list[Any] = []
    for entry in entries:
        if entry is None:
            converted.append(None)
        else:
            row: dict[str, Any] = {
                "id": entry.id,
                "label": entry.label,
                "enabled": entry.enabled,
                "checked": entry.checked,
                "accelerator": entry.accelerator,
            }
            if entry.submenu is not None:
                row["submenu"] = _popup_entries_to_dicts(entry.submenu.items)
            converted.append(row)
    return converted


def normalize_popup_items(items: Any) -> "Menu":
    """Validate popup item dicts (or a ``Menu``) and build a Menu with action=None.

    Popup never executes ``MenuItem.action`` — it only returns the selected id.
    Every leaf/submenu id must be a non-empty string and unique across the tree.
    """
    from pywing.menu import Menu, MenuItem

    if isinstance(items, Menu):
        rows = _popup_entries_to_dicts(items.items)
    elif isinstance(items, (list, tuple)):
        rows = list(items)
    else:
        raise ValueError("items must be a Menu or a list of item dicts / None separators")

    seen_ids: set[str] = set()

    def _build(entries: list[Any], depth: int) -> Menu:
        if depth > 8:
            raise ValueError("popup menu nesting exceeds maximum depth of 8")
        if not entries:
            raise ValueError("popup menu entries must not be empty")
        built: list[MenuItem | None] = []
        for entry in entries:
            if entry is None:
                built.append(None)
                continue
            if not isinstance(entry, dict):
                raise ValueError("each popup item must be a dict or None")
            raw_id = entry.get("id")
            if not isinstance(raw_id, str) or not raw_id.strip():
                raise ValueError("popup item id must be a non-empty string")
            if raw_id in seen_ids:
                raise ValueError(f"duplicate popup item id: {raw_id}")
            seen_ids.add(raw_id)
            raw_label = entry.get("label", "")
            if not isinstance(raw_label, str):
                raise ValueError("popup item label must be a string")
            sub_raw = entry.get("submenu")
            if sub_raw is not None and not isinstance(sub_raw, (list, tuple)):
                raise ValueError("popup item submenu must be a list")
            if isinstance(sub_raw, (list, tuple)) and len(sub_raw) == 0:
                raise ValueError("popup item submenu must not be empty")
            sub_menu = _build(list(sub_raw), depth + 1) if sub_raw else None
            built.append(
                MenuItem(
                    id=raw_id,
                    label=raw_label,
                    action=None,  # popup returns id only; never auto-runs actions
                    enabled=bool(entry.get("enabled", True)),
                    submenu=sub_menu,
                    accelerator=entry.get("accelerator"),
                    checked=bool(entry.get("checked", False)),
                )
            )
        return Menu(items=tuple(built))

    return _build(rows, 1)


def _clean_coord(value: Any, label: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be a number or None")
    import math

    if not math.isfinite(value):
        raise ValueError(f"{label} must be finite")
    return float(value)


def popup_menu(
    items: Any,
    x: float | None = None,
    y: float | None = None,
) -> str | None:
    """Show a context popup and return the selected item id, or None if dismissed.

    ``x``/``y`` are optional CSS client coordinates (both or neither).
    """
    cx = _clean_coord(x, "x")
    cy = _clean_coord(y, "y")
    if (cx is None) != (cy is None):
        raise ValueError("x and y must be provided together")
    model = normalize_popup_items(items)
    return _require_controller().popup(model, cx, cy)


def ns_view_location(
    x_css: float, y_css: float, view_height: float, is_flipped: bool
) -> tuple[float, float]:
    """Convert CSS top-left client coords to AppKit NSView coordinates (points)."""
    return (
        float(x_css),
        float(y_css) if is_flipped else float(view_height) - float(y_css),
    )


def gtk_root_position(
    x_css: float,
    y_css: float,
    origin_x: float,
    origin_y: float,
    scale: float = 1.0,
) -> tuple[int, int, bool]:
    """Convert CSS client coords to GTK root-window pixels and push-in=True."""
    return (
        int(round(origin_x + x_css * scale)),
        int(round(origin_y + y_css * scale)),
        True,
    )
