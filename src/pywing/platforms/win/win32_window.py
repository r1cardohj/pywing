from __future__ import annotations

import ctypes
import uuid
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import win32api
import win32con
import win32gui

user32 = ctypes.windll.user32

WndProc = Callable[[int, int, int, int], int]

# Window-style bits used to toggle decorations/resizable/fullscreen.
WS_VISIBLE = 0x10000000
STYLE_FRAME = (
    win32con.WS_CAPTION
    | win32con.WS_THICKFRAME
    | win32con.WS_SYSMENU
    | win32con.WS_MINIMIZEBOX
    | win32con.WS_MAXIMIZEBOX
)
STYLE_POPUP = 0x80000000  # WS_POPUP; not exported by some pywin32 builds
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
HWND_TOP = 0
HWND_TOPMOST = -1
HWND_NOTOPMOST = -2
MONITOR_DEFAULTTONEAREST = 2


class _POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class _RECT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


class _MINMAXINFO(ctypes.Structure):
    _fields_ = [
        ("ptReserved", _POINT),
        ("ptMaxSize", _POINT),
        ("ptMaxPosition", _POINT),
        ("ptMinTrackSize", _POINT),
        ("ptMaxTrackSize", _POINT),
    ]


class _MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", _RECT),
        ("rcWork", _RECT),
        ("dwFlags", wintypes.DWORD),
    ]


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
    from pywing.platforms.win.dpi import ensure_dpi_awareness

    ensure_dpi_awareness()
    hinstance = win32api.GetModuleHandle(None)
    resolved_class = class_name or f"pywing_host_{uuid.uuid4().hex}"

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
    from pywing.startup_trace import trace

    trace("show-window-command-begin")
    win32gui.ShowWindow(hwnd, win32con.SW_SHOW)
    trace("show-window-command-end")
    trace("update-window-begin")
    win32gui.UpdateWindow(hwnd)
    trace("update-window-end")


def get_client_size(hwnd: int) -> tuple[int, int]:
    left, top, right, bottom = win32gui.GetClientRect(hwnd)
    return max(0, right - left), max(0, bottom - top)


def is_zoomed(hwnd: int) -> bool:
    """Whether the window is maximized (IsZoomed is missing from win32gui)."""
    return bool(user32.IsZoomed(wintypes.HWND(hwnd)))


def message_box_error(title: str, text: str) -> None:
    win32api.MessageBox(0, text, title, win32con.MB_ICONERROR | win32con.MB_OK)


def close_window(hwnd: int) -> None:
    win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)


def destroy_window(hwnd: int) -> None:
    win32gui.DestroyWindow(hwnd)


def get_bounds(hwnd: int) -> dict[str, int]:
    left, top, right, bottom = win32gui.GetWindowRect(hwnd)
    return {
        "x": int(left),
        "y": int(top),
        "width": int(max(0, right - left)),
        "height": int(max(0, bottom - top)),
    }


def set_bounds(hwnd: int, x: int, y: int, width: int, height: int) -> None:
    win32gui.SetWindowPos(
        hwnd,
        0,
        int(x),
        int(y),
        max(1, int(width)),
        max(1, int(height)),
        SWP_NOZORDER | SWP_NOACTIVATE,
    )


def center_window(hwnd: int) -> None:
    bounds = get_bounds(hwnd)
    screen_w = user32.GetSystemMetrics(win32con.SM_CXSCREEN)
    screen_h = user32.GetSystemMetrics(win32con.SM_CYSCREEN)
    x = max(0, (screen_w - bounds["width"]) // 2)
    y = max(0, (screen_h - bounds["height"]) // 2)
    set_bounds(hwnd, x, y, bounds["width"], bounds["height"])


def get_style(hwnd: int) -> int:
    return int(win32gui.GetWindowLong(hwnd, win32con.GWL_STYLE))


def set_style(hwnd: int, style: int) -> None:
    style = (int(style) & ~WS_VISIBLE) | (get_style(hwnd) & WS_VISIBLE)
    win32gui.SetWindowLong(hwnd, win32con.GWL_STYLE, style)
    win32gui.SetWindowPos(
        hwnd,
        0,
        0,
        0,
        0,
        0,
        SWP_NOZORDER | SWP_NOACTIVATE | SWP_NOMOVE | SWP_NOSIZE | SWP_FRAMECHANGED,
    )


def desired_style(decorations: bool, resizable: bool, fullscreen: bool = False) -> int:
    if fullscreen:
        # Borderless popup that still clips its child web view.
        return int(STYLE_POPUP | 0x04000000 | 0x02000000)  # CLIPSIBLINGS|CLIPCHILDREN
    if decorations:
        style = win32con.WS_OVERLAPPEDWINDOW
        if not resizable:
            style &= ~(win32con.WS_THICKFRAME | win32con.WS_MAXIMIZEBOX)
        return int(style)
    style = STYLE_POPUP
    if resizable:
        style |= win32con.WS_THICKFRAME
    return int(style)


def set_always_on_top(hwnd: int, always_on_top: bool) -> None:
    win32gui.SetWindowPos(
        hwnd,
        HWND_TOPMOST if always_on_top else HWND_NOTOPMOST,
        0,
        0,
        0,
        0,
        SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
    )


def monitor_bounds(hwnd: int) -> dict[str, int]:
    monitor = user32.MonitorFromWindow(wintypes.HWND(hwnd), MONITOR_DEFAULTTONEAREST)
    info = _MONITORINFO()
    info.cbSize = ctypes.sizeof(_MONITORINFO)
    if monitor and user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
        rect = info.rcMonitor
        return {
            "x": int(rect.left),
            "y": int(rect.top),
            "width": int(rect.right - rect.left),
            "height": int(rect.bottom - rect.top),
        }
    screen_w = user32.GetSystemMetrics(win32con.SM_CXSCREEN)
    screen_h = user32.GetSystemMetrics(win32con.SM_CYSCREEN)
    return {"x": 0, "y": 0, "width": int(screen_w), "height": int(screen_h)}


def apply_min_max_info(
    lparam: int,
    min_size: tuple[int, int] | None,
    max_size: tuple[int, int] | None,
) -> None:
    try:
        info = ctypes.cast(
            ctypes.c_void_p(int(lparam)), ctypes.POINTER(_MINMAXINFO)
        ).contents
    except (TypeError, ValueError):
        return
    if min_size is not None:
        info.ptMinTrackSize.x = max(1, int(min_size[0]))
        info.ptMinTrackSize.y = max(1, int(min_size[1]))
    if max_size is not None:
        info.ptMaxTrackSize.x = max(1, int(max_size[0]))
        info.ptMaxTrackSize.y = max(1, int(max_size[1]))


IMAGE_ICON = 1
LR_LOADFROMFILE = 0x0010
LR_DEFAULTSIZE = 0x0040
ICON_SMALL = 0
ICON_BIG = 1

def load_window_icon(path: str | Path) -> int:
    hinstance = win32api.GetModuleHandle(None)
    resolved = str(Path(path))
    handle = win32gui.LoadImage(
        hinstance,
        resolved,
        IMAGE_ICON,
        0,
        0,
        LR_LOADFROMFILE | LR_DEFAULTSIZE,
    )
    if not handle:
        raise ValueError(f"window icon could not be loaded: {resolved}")
    return int(handle)


def apply_window_icon(hwnd: int, hicon: int) -> None:
    win32gui.SendMessage(hwnd, win32con.WM_SETICON, ICON_SMALL, hicon)
    win32gui.SendMessage(hwnd, win32con.WM_SETICON, ICON_BIG, hicon)


def destroy_icon(hicon: int | None) -> None:
    if hicon:
        try:
            win32gui.DestroyIcon(hicon)
        except Exception:  # noqa: BLE001
            pass


def set_dark_mode(hwnd: int, dark: bool) -> None:
    try:
        value = ctypes.c_int(1 if dark else 0)
        for attribute in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE (20H1+ / old)
            result = ctypes.windll.dwmapi.DwmSetWindowAttribute(
                wintypes.HWND(hwnd),
                attribute,
                ctypes.byref(value),
                ctypes.sizeof(value),
            )
            if result == 0:
                return
    except Exception:  # noqa: BLE001
        pass


def system_prefers_dark() -> bool:
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        ) as key:
            value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            return int(value) == 0
    except Exception:  # noqa: BLE001
        return False
