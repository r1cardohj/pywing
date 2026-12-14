from __future__ import annotations

import ctypes
import uuid
from ctypes import wintypes
from dataclasses import dataclass
from typing import Callable

import win32api
import win32con
import win32gui

user32 = ctypes.windll.user32

WndProc = Callable[[int, int, int, int], int]


@dataclass
class NativeWindow:
    hwnd: int
    class_name: str


def create_main_window(
    *,
    title: str,
    width: int,
    height: int,
    wndproc: WndProc,
    class_name: str | None = None,
) -> NativeWindow:
    """Create a top-level Win32 window centered on the primary screen."""
    hinstance = win32api.GetModuleHandle(None)
    resolved_class = class_name or f"pauri_host_{uuid.uuid4().hex}"

    wc = win32gui.WNDCLASS()
    wc.hInstance = hinstance
    wc.lpszClassName = resolved_class
    wc.style = win32con.CS_HREDRAW | win32con.CS_VREDRAW
    wc.hCursor = win32gui.LoadCursor(0, win32con.IDC_ARROW)
    wc.hbrBackground = win32con.COLOR_WINDOW + 1
    wc.lpfnWndProc = wndproc
    win32gui.RegisterClass(wc)

    screen_w = user32.GetSystemMetrics(win32con.SM_CXSCREEN)
    screen_h = user32.GetSystemMetrics(win32con.SM_CYSCREEN)

    style = win32con.WS_OVERLAPPEDWINDOW
    rect = wintypes.RECT(0, 0, width, height)
    user32.AdjustWindowRect(ctypes.byref(rect), style, False)
    win_w = rect.right - rect.left
    win_h = rect.bottom - rect.top
    x = max(0, (screen_w - win_w) // 2)
    y = max(0, (screen_h - win_h) // 2)

    hwnd = win32gui.CreateWindow(
        resolved_class,
        title,
        style,
        x,
        y,
        win_w,
        win_h,
        0,
        0,
        hinstance,
        None,
    )
    if not hwnd:
        raise OSError("CreateWindow failed")

    return NativeWindow(hwnd=hwnd, class_name=resolved_class)


def show_window(hwnd: int) -> None:
    win32gui.ShowWindow(hwnd, win32con.SW_SHOW)
    win32gui.UpdateWindow(hwnd)


def get_client_size(hwnd: int) -> tuple[int, int]:
    left, top, right, bottom = win32gui.GetClientRect(hwnd)
    return max(0, right - left), max(0, bottom - top)


def message_box_error(title: str, text: str) -> None:
    win32api.MessageBox(0, text, title, win32con.MB_ICONERROR | win32con.MB_OK)


def close_window(hwnd: int) -> None:
    win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
