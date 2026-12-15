"""Win32 notification-area (tray) icon helpers."""

from __future__ import annotations

import logging
from pathlib import Path

import win32con
import win32gui

logger = logging.getLogger("pywing.win.tray")

# Shell_NotifyIcon flags / messages (pywin32 may not export all names).
NIM_ADD = 0x00000000
NIM_MODIFY = 0x00000001
NIM_DELETE = 0x00000002
NIF_MESSAGE = 0x00000001
NIF_ICON = 0x00000002
NIF_TIP = 0x00000004

WM_TRAYICON = win32con.WM_APP + 20
TRAY_ICON_ID = 1


def load_icon(path: str | Path | None) -> int:
    """Load an .ico file, or fall back to the application icon."""
    if path is not None:
        icon_path = str(Path(path))
        try:
            # large, small
            large, small = win32gui.ExtractIconEx(icon_path, 0)
            if small:
                if large:
                    for handle in large:
                        win32gui.DestroyIcon(handle)
                return int(small[0])
            if large:
                return int(large[0])
        except Exception:  # noqa: BLE001
            logger.exception("failed to load tray icon from %s", icon_path)
    return int(win32gui.LoadIcon(0, win32con.IDI_APPLICATION))


def add_tray_icon(
    hwnd: int,
    *,
    tooltip: str,
    icon_path: str | Path | None = None,
    callback_msg: int = WM_TRAYICON,
    icon_id: int = TRAY_ICON_ID,
) -> int:
    """Add a tray icon bound to ``hwnd``. Returns the HICON used."""
    hicon = load_icon(icon_path)
    tip = (tooltip or "pywing")[:127]
    flags = NIF_MESSAGE | NIF_ICON | NIF_TIP
    win32gui.Shell_NotifyIcon(
        NIM_ADD,
        (hwnd, icon_id, flags, callback_msg, hicon, tip),
    )
    return hicon


def remove_tray_icon(hwnd: int, *, icon_id: int = TRAY_ICON_ID) -> None:
    try:
        # pywin32 expects the full notify tuple even for NIM_DELETE.
        win32gui.Shell_NotifyIcon(
            NIM_DELETE,
            (hwnd, icon_id, 0, 0, 0, ""),
        )
    except Exception:  # noqa: BLE001
        logger.debug("tray icon already removed or missing", exc_info=True)
