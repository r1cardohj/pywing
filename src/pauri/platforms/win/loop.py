"""Win32 message pump (no .NET message loops involved)."""

from __future__ import annotations

import win32gui


def run_message_loop() -> None:
    """Classic GetMessage / Translate / Dispatch loop until WM_QUIT.

    On this pywin32 build, GetMessage returns ``[rc, msg]`` where ``rc == 0``
    means WM_QUIT.
    """
    while True:
        result = win32gui.GetMessage(None, 0, 0)
        if not result:
            break
        rc, msg = result[0], result[1]
        if rc == 0:
            break
        if rc == -1:
            raise OSError("GetMessage failed")
        win32gui.TranslateMessage(msg)
        win32gui.DispatchMessage(msg)


def quit_message_loop() -> None:
    win32gui.PostQuitMessage(0)
