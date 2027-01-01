"""Native menu model (window menu bar + tray context menu)."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Literal

from pywing.menu_api import popup_menu, set_checked, set_enabled

MenuAction = Literal["show", "hide", "quit"] | Callable[[], None]


@dataclass(frozen=True)
class MenuItem:
    """One menu entry.

    - Leaf: set ``action`` (``show`` / ``hide`` / ``quit`` or a zero-arg callable).
    - Parent: set ``submenu`` to nest another ``Menu`` (``action`` is ignored).
    - ``accelerator``: optional display-only hint text (e.g. ``"Ctrl+S"``) shown
      next to leaf labels. It does not register or route keyboard shortcuts;
      handle keys with widget ``on_key`` callbacks or the global shortcut plugin.
    - ``checked``: optional initial checkmark shown on leaf menu items. Use
      ``pywing.menu.set_checked(id, value)`` and ``set_enabled(id, value)`` for
      runtime updates.
    """

    id: str
    label: str
    action: MenuAction | None = None
    enabled: bool = True
    submenu: Menu | None = None
    accelerator: str | None = None
    checked: bool = False

    def __post_init__(self) -> None:
        if self.accelerator is None:
            return
        clean = str(self.accelerator).strip()
        if any(ord(ch) < 32 for ch in clean):
            raise ValueError("MenuItem.accelerator must not contain control characters")
        object.__setattr__(self, "accelerator", clean or None)


def menu_display_label(item: MenuItem, separator: str = "\t") -> str:
    """Native label with optional display-only accelerator hint (leaves only)."""
    if item.submenu is not None or not item.accelerator:
        return item.label
    return f"{item.label}{separator}{item.accelerator}"


@dataclass(frozen=True)
class Menu:
    """Ordered menu entries; use ``None`` for a separator."""

    items: Sequence[MenuItem | None] = field(default_factory=tuple)

    @staticmethod
    def tray_default() -> Menu:
        """Default right-click tray menu: Show, Hide, separator, and Quit."""
        return Menu(
            (
                MenuItem("show", "Show", action="show"),
                MenuItem("hide", "Hide", action="hide"),
                None,
                MenuItem("quit", "Quit", action="quit"),
            )
        )


__all__ = ["Menu", "MenuItem", "menu_display_label", "popup_menu", "set_checked", "set_enabled"]
