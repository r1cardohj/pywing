"""System tray configuration."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from pywing.menu import Menu


@dataclass(frozen=True)
class TrayOptions:
    """Tray icon in the Windows notification area or macOS menu bar status item.

    Left-click toggles primary window visibility; right-click opens ``menu``
    (default Show / Hide / Quit), which runs item actions.
    """

    tooltip: str = ""
    icon: str | Path | None = None
    menu: Menu | None = None
    """Right-click menu. Defaults to Show / Hide / Quit when omitted."""
