"""Native menu model (window menu bar + tray context menu)."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Literal

MenuAction = Literal["show", "hide", "quit"] | Callable[[], None]


@dataclass(frozen=True)
class MenuItem:
    """One menu entry.

    - Leaf: set ``action`` (``show`` / ``hide`` / ``quit`` or a zero-arg callable).
    - Parent: set ``submenu`` to nest another ``Menu`` (``action`` is ignored).
    """

    id: str
    label: str
    action: MenuAction | None = None
    enabled: bool = True
    submenu: Menu | None = None


@dataclass(frozen=True)
class Menu:
    """Ordered menu entries; use ``None`` for a separator."""

    items: Sequence[MenuItem | None] = field(default_factory=tuple)

    @staticmethod
    def tray_default() -> Menu:
        return Menu(
            (
                MenuItem("show", "Show", action="show"),
                MenuItem("hide", "Hide", action="hide"),
                None,
                MenuItem("quit", "Quit", action="quit"),
            )
        )
