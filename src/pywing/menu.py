"""Native menu model (window menu bar + tray context menu)."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from pywing.ui.action import Action

from pywing.menu_api import popup_menu, set_checked, set_enabled

MenuAction = Literal["show", "hide", "quit"] | Callable[[], None]


@dataclass(frozen=True)
class MenuItem:
    """One menu entry.

    - Leaf: set ``action`` (``show`` / ``hide`` / ``quit``, a zero-arg callable,
      or an ``Action`` / ``Shortcut`` from ``pywing.ui``). ``Menu`` items also
      accept ``Action`` entries directly.
    - Parent: set ``submenu`` to nest another ``Menu`` (``action`` is ignored).
    - ``accelerator``: optional hint text (e.g. ``"Ctrl+S"``) shown next to leaf
      labels. When it parses as a window shortcut chord it also routes key
      presses; non-chord display strings such as ``"⌘S"`` stay display-only.
    - ``checked``: optional initial checkmark shown on leaf menu items. Use
      ``pywing.menu.set_checked(id, value)`` and ``set_enabled(id, value)`` for
      runtime updates.
    """

    id: str
    label: str
    action: MenuAction | Action | None = None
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


def menu_display_label(item: MenuItem | Action, separator: str = "\t") -> str:
    """Native label with optional accelerator hint (leaves only)."""
    if item.submenu is not None:
        return item.label
    accelerator = item.accelerator
    item_action = getattr(item, "action", None)
    if not accelerator and hasattr(item_action, "trigger"):
        accelerator = getattr(item_action, "shortcut", None)
    if not accelerator:
        return item.label
    return f"{item.label}{separator}{accelerator}"


@dataclass(frozen=True)
class Menu:
    """Ordered menu entries; use ``None`` for a separator."""

    items: Sequence[MenuItem | Action | None] = field(default_factory=tuple)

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
