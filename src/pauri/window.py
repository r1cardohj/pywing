from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pauri.menu import Menu
    from pauri.tray import TrayOptions


def parse_hex_color(value: str) -> tuple[int, int, int]:
    """Parse ``#rrggbb`` (or shorthand ``#rgb``) into an (r, g, b) tuple."""
    text = value.strip().lstrip("#")
    if len(text) == 3:
        text = "".join(ch * 2 for ch in text)
    if len(text) != 6:
        raise ValueError(f"expected a #rrggbb color, got {value!r}")
    try:
        r, g, b = (int(text[i : i + 2], 16) for i in (0, 2, 4))
    except ValueError as exc:
        raise ValueError(f"expected a #rrggbb color, got {value!r}") from exc
    return r, g, b


def colorref(rgb: tuple[int, int, int]) -> int:
    """Win32 COLORREF (0x00bbggrr, note the byte order)."""
    r, g, b = rgb
    return r | (g << 8) | (b << 16)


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
