from __future__ import annotations

from typing import Any

import pythoncom
import win32con
import win32gui


def wait_dotnet_task(task: Any) -> Any:
    """Block until a .NET Task completes while pumping Win32/COM messages."""
    while not task.IsCompleted:
        pythoncom.PumpWaitingMessages()
        while True:
            ok, msg = _get_peek(win32con.PM_REMOVE)
            if not ok or msg is None:
                break
            if msg[1] == win32con.WM_QUIT:
                win32gui.PostQuitMessage(msg[2] if len(msg) > 2 else 0)
                break
            win32gui.TranslateMessage(msg)
            win32gui.DispatchMessage(msg)
    if task.IsFaulted:
        raise RuntimeError(str(task.Exception))
    if task.IsCanceled:
        raise RuntimeError("task was canceled")
    return task.Result


def _get_peek(flags: int) -> tuple[bool, Any]:
    """pywin32 PeekMessage returns [ok, msg]."""
    try:
        result = win32gui.PeekMessage(None, 0, 0, flags)
    except win32gui.error:
        return False, None
    if not result:
        return False, None
    ok, msg = result[0], result[1]
    return bool(ok), msg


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
