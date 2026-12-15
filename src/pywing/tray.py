"""System tray configuration."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from pywing.menu import Menu


@dataclass(frozen=True)
class TrayOptions:
    """Tray icon shown in the Windows notification area."""

    tooltip: str = ""
    icon: str | Path | None = None
    menu: Menu | None = None
    """Right-click menu. Defaults to Show / Hide / Quit when omitted."""
