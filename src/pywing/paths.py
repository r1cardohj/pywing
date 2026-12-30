"""Cross-platform per-user writable directories for app data."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def user_data_dir(app_id: str, *, create: bool = True) -> Path:
    """Return a writable per-user data directory for ``app_id``.

    Windows: %LOCALAPPDATA%/<app_id> (or ~/AppData/Local/<app_id>)
    macOS:   ~/Library/Application Support/<app_id>
    Linux:   $XDG_DATA_HOME/<app_id> or ~/.local/share/<app_id>
    """
    if not isinstance(app_id, str) or not app_id.strip():
        raise ValueError("app_id must be a non-empty string")
    clean = app_id.strip()
    if any(ch in clean for ch in ("/", "\\", "\x00")):
        raise ValueError(f"app_id must be a plain directory name, got {app_id!r}")

    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        xdg = os.environ.get("XDG_DATA_HOME")
        base = Path(xdg) if xdg else Path.home() / ".local" / "share"
    path = base / clean
    if create:
        path.mkdir(parents=True, exist_ok=True)
    return path
