"""Win32 channel used by `pywing dev` to reach the running app process."""

from __future__ import annotations

from pathlib import Path

import win32con
import win32gui

from pywing.devprotocol import hwnd_path

WM_PYWING_RELOAD_UI = win32con.WM_APP + 2
WM_PYWING_IPC_REPLY = win32con.WM_APP + 3


def request_ui_reload(root: Path, *, retries: int = 40, delay_s: float = 0.05) -> bool:
    """Post WM_PYWING_RELOAD_UI to the running app window. True on success."""
    import time

    path = hwnd_path(root)
    for _ in range(retries):
        if path.is_file():
            try:
                hwnd = int(path.read_text(encoding="utf-8").strip())
            except ValueError:
                hwnd = 0
            if hwnd and win32gui.IsWindow(hwnd):
                win32gui.PostMessage(hwnd, WM_PYWING_RELOAD_UI, 0, 0)
                return True
        time.sleep(delay_s)
    return False
