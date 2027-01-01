from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from pywing.content import Content, WebView

if TYPE_CHECKING:
    from pywing.menu import Menu
    from pywing.tray import TrayOptions

THEMES = ("system", "light", "dark")


class WindowNotFoundError(LookupError):
    """Raised when a window id or label does not match an open window."""


def normalize_theme(theme: str | None) -> str:
    """Validate a window theme name: ``system``, ``light`` or ``dark``."""
    if theme is None:
        return "system"
    value = str(theme).strip().lower()
    if value not in THEMES:
        raise ValueError(f"theme must be one of {', '.join(THEMES)}, got {theme!r}")
    return value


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

    title: str = "pywing"
    width: int = 960
    height: int = 640
    url: str = "about:blank"
    debug: bool = False
    close_to_tray: bool = False
    label: str | None = None
    x: int | None = None
    y: int | None = None
    min_width: int | None = None
    min_height: int | None = None
    max_width: int | None = None
    max_height: int | None = None
    resizable: bool = True
    decorations: bool = True
    always_on_top: bool = False
    fullscreen: bool = False
    theme: str = "system"
    icon: str | Path | None = None
    # Window background material: "glass", "glass-clear", "vibrancy" on macOS,
    # mapped to Acrylic / low-tint Acrylic / Mica on Windows.
    # None keeps the opaque default; ignored on other platforms.
    material: str | None = None
    # Windows WebView2 browser-chrome accelerators (print/find/reload etc.).
    # Default off outside debug mode; DOM keydown events still reach the page.
    # Ignored by non-Windows hosts. WindowOptions is experimental.
    browser_accelerator_keys: bool = False
    content: Content | None = None


def window_content(options: WindowOptions) -> Content:
    return options.content if options.content is not None else WebView(options.url)


@dataclass(frozen=True)
class AppWindowConfig:
    """Top-level app chrome: primary window + optional tray/menu."""

    window: WindowOptions
    tray: TrayOptions | None = None
    menu: Menu | None = None
