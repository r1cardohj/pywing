from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pauri.menu import Menu
    from pauri.tray import TrayOptions


@dataclass(frozen=True)
class WindowOptions:
    """Platform-agnostic window configuration."""

    title: str = "pauri"
    width: int = 960
    height: int = 640
    url: str = "about:blank"
    debug: bool = False
    close_to_tray: bool = False


@dataclass(frozen=True)
class AppWindowConfig:
    """Top-level app chrome: primary window + optional tray/menu."""

    window: WindowOptions
    tray: TrayOptions | None = None
    menu: Menu | None = None
