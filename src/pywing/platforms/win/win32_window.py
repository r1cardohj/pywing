from __future__ import annotations

import ctypes
import sys
import uuid
from ctypes import wintypes
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

user32 = ctypes.WinDLL("user32", use_last_error=True) if sys.platform == "win32" else None
kernel32 = (
    ctypes.WinDLL("kernel32", use_last_error=True)
    if sys.platform == "win32"
    else None
)
if kernel32 is not None:
    kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    kernel32.GetModuleHandleW.restype = wintypes.HMODULE

WndProc = Callable[[int, int, int, int], int]
WNDPROC_TYPE = (
    ctypes.WINFUNCTYPE(
        ctypes.c_ssize_t,
        wintypes.HWND,
        wintypes.UINT,
        wintypes.WPARAM,
        wintypes.LPARAM,
    )
    if sys.platform == "win32"
    else None
)

WS_VISIBLE = 0x10000000
WS_POPUP = 0x80000000
WS_CAPTION = 0x00C00000
WS_THICKFRAME = 0x00040000
WS_SYSMENU = 0x00080000
WS_MINIMIZEBOX = 0x00020000
WS_MAXIMIZEBOX = 0x00010000
WS_OVERLAPPEDWINDOW = 0x00CF0000
CS_HREDRAW = 0x0002
CS_VREDRAW = 0x0001
SW_SHOW = 5
SW_HIDE = 0
WM_CLOSE = 0x0010
WM_SETICON = 0x0080
GWL_STYLE = -16
CW_USEDEFAULT = -2147483648
ERROR_CLASS_ALREADY_EXISTS = 1410
STYLE_FRAME = (
    WS_CAPTION | WS_THICKFRAME | WS_SYSMENU | WS_MINIMIZEBOX | WS_MAXIMIZEBOX
)
STYLE_POPUP = WS_POPUP
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
HWND_TOP = 0
HWND_TOPMOST = -1
HWND_NOTOPMOST = -2
MONITOR_DEFAULTTONEAREST = 2
IDC_ARROW = 32512
COLOR_WINDOW = 5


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


class _WNDCLASSEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.UINT),
        ("style", wintypes.UINT),
        ("lpfnWndProc", ctypes.c_void_p),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wintypes.HINSTANCE),
        ("hIcon", ctypes.c_void_p),
        ("hCursor", ctypes.c_void_p),
        ("hbrBackground", ctypes.c_void_p),
        ("lpszMenuName", wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR),
        ("hIconSm", ctypes.c_void_p),
    ]


if user32 is not None:
    user32.DefWindowProcW.argtypes = [
        wintypes.HWND,
        wintypes.UINT,
        wintypes.WPARAM,
        wintypes.LPARAM,
    ]
    user32.DefWindowProcW.restype = ctypes.c_ssize_t

    user32.LoadCursorW.argtypes = [wintypes.HINSTANCE, ctypes.c_void_p]
    user32.LoadCursorW.restype = ctypes.c_void_p
    user32.RegisterClassExW.argtypes = [ctypes.POINTER(_WNDCLASSEXW)]
    user32.RegisterClassExW.restype = wintypes.ATOM
    user32.CreateWindowExW.argtypes = [
        wintypes.DWORD,
        wintypes.LPCWSTR,
        wintypes.LPCWSTR,
        wintypes.DWORD,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.HWND,
        wintypes.HMENU,
        wintypes.HINSTANCE,
        ctypes.c_void_p,
    ]
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.DestroyWindow.argtypes = [wintypes.HWND]
    user32.DestroyWindow.restype = wintypes.BOOL
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.ShowWindow.restype = wintypes.BOOL
    user32.UpdateWindow.argtypes = [wintypes.HWND]
    user32.UpdateWindow.restype = wintypes.BOOL
    user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(_RECT)]
    user32.GetClientRect.restype = wintypes.BOOL
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(_RECT)]
    user32.GetWindowRect.restype = wintypes.BOOL
    user32.SetWindowPos.argtypes = [
        wintypes.HWND,
        wintypes.HWND,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.UINT,
    ]
    user32.SetWindowPos.restype = wintypes.BOOL
    user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.GetWindowLongW.restype = ctypes.c_long
    user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
    user32.SetWindowLongW.restype = ctypes.c_long
    user32.PostMessageW.argtypes = [
        wintypes.HWND,
        wintypes.UINT,
        wintypes.WPARAM,
        wintypes.LPARAM,
    ]
    user32.PostMessageW.restype = wintypes.BOOL
    user32.SendMessageW.argtypes = [
        wintypes.HWND,
        wintypes.UINT,
        wintypes.WPARAM,
        wintypes.LPARAM,
    ]
    user32.SendMessageW.restype = ctypes.c_ssize_t
    user32.MessageBoxW.argtypes = [
        wintypes.HWND,
        wintypes.LPCWSTR,
        wintypes.LPCWSTR,
        wintypes.UINT,
    ]
    user32.MessageBoxW.restype = ctypes.c_int
    user32.AdjustWindowRect.argtypes = [
        ctypes.POINTER(_RECT),
        wintypes.DWORD,
        wintypes.BOOL,
    ]
    user32.AdjustWindowRect.restype = wintypes.BOOL
    user32.IsZoomed.argtypes = [wintypes.HWND]
    user32.IsZoomed.restype = wintypes.BOOL
    user32.GetSystemMetrics.argtypes = [ctypes.c_int]
    user32.GetSystemMetrics.restype = ctypes.c_int
    user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    user32.MonitorFromWindow.restype = wintypes.HANDLE
    user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_MONITORINFO)]
    user32.GetMonitorInfoW.restype = wintypes.BOOL
    user32.LoadImageW.argtypes = [
        wintypes.HINSTANCE,
        wintypes.LPCWSTR,
        wintypes.UINT,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.UINT,
    ]
    user32.LoadImageW.restype = ctypes.c_void_p
    user32.DestroyIcon.argtypes = [ctypes.c_void_p]
    user32.DestroyIcon.restype = wintypes.BOOL


@dataclass
class NativeWindow:
    hwnd: int
    class_name: str
    _wndproc_ref: object = field(default=None, repr=False)


_WNDPROCS: dict[int, object] = {}


def create_main_window(
    *,
    title: str,
    width: int,
    height: int,
    wndproc: WndProc | None = None,
    class_name: str | None = None,
) -> NativeWindow:
    """Create a top-level Win32 window centered on the primary screen (ctypes)."""
    if user32 is None:
        raise RuntimeError("Win32 windows are only available on Windows")
    from pywing.platforms.win.dpi import ensure_dpi_awareness

    ensure_dpi_awareness()
    hinstance = kernel32.GetModuleHandleW(None)
    resolved_class = class_name or f"pywing_host_{uuid.uuid4().hex}"

    def dispatch(hwnd, msg, wparam, lparam) -> int:
        if wndproc is not None:
            return int(wndproc(int(hwnd), int(msg), int(wparam), int(lparam)))
        return int(user32.DefWindowProcW(hwnd, msg, wparam, lparam))

    cb = WNDPROC_TYPE(dispatch)
    wc = _WNDCLASSEXW()
    wc.cbSize = ctypes.sizeof(_WNDCLASSEXW)
    wc.style = CS_HREDRAW | CS_VREDRAW
    wc.lpfnWndProc = ctypes.cast(cb, ctypes.c_void_p).value
    wc.hInstance = hinstance
    wc.hCursor = user32.LoadCursorW(None, ctypes.c_void_p(IDC_ARROW))
    wc.hbrBackground = ctypes.c_void_p(COLOR_WINDOW + 1)
    wc.lpszClassName = resolved_class
    atom = user32.RegisterClassExW(ctypes.byref(wc))
    if not atom and ctypes.get_last_error() != ERROR_CLASS_ALREADY_EXISTS:
        raise OSError(f"RegisterClassExW failed: {ctypes.get_last_error()}")

    screen_w = user32.GetSystemMetrics(0)
    screen_h = user32.GetSystemMetrics(1)
    style = WS_OVERLAPPEDWINDOW
    rect = _RECT(0, 0, int(width), int(height))
    user32.AdjustWindowRect(ctypes.byref(rect), style, False)
    win_w = rect.right - rect.left
    win_h = rect.bottom - rect.top
    x = max(0, (screen_w - win_w) // 2)
    y = max(0, (screen_h - win_h) // 2)

    hwnd = user32.CreateWindowExW(
        0,
        resolved_class,
        str(title),
        style,
        x,
        y,
        win_w,
        win_h,
        None,
        None,
        hinstance,
        None,
    )
    if not hwnd:
        raise OSError("CreateWindow failed")
    _WNDPROCS[int(hwnd)] = cb
    return NativeWindow(hwnd=int(hwnd), class_name=resolved_class, _wndproc_ref=cb)


def show_window(hwnd: int) -> None:
    from pywing.startup_trace import trace

    trace("show-window-command-begin")
    user32.ShowWindow(hwnd, SW_SHOW)
    trace("show-window-command-end")
    trace("update-window-begin")
    user32.UpdateWindow(hwnd)
    trace("update-window-end")


def get_client_size(hwnd: int) -> tuple[int, int]:
    rect = _RECT()
    user32.GetClientRect(hwnd, ctypes.byref(rect))
    return max(0, int(rect.right - rect.left)), max(0, int(rect.bottom - rect.top))


def is_zoomed(hwnd: int) -> bool:
    return bool(user32.IsZoomed(hwnd))


def message_box_error(title: str, text: str) -> None:
    user32.MessageBoxW(None, str(text), str(title), 0x00000010 | 0x00000000)


def close_window(hwnd: int) -> None:
    user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)


def destroy_window(hwnd: int) -> None:
    try:
        user32.DestroyWindow(hwnd)
    finally:
        _WNDPROCS.pop(int(hwnd), None)


def get_bounds(hwnd: int) -> dict[str, int]:
    rect = _RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    return {
        "x": int(rect.left),
        "y": int(rect.top),
        "width": int(max(0, rect.right - rect.left)),
        "height": int(max(0, rect.bottom - rect.top)),
    }


def set_bounds(hwnd: int, x: int, y: int, width: int, height: int) -> None:
    user32.SetWindowPos(
        hwnd,
        None,
        int(x),
        int(y),
        max(1, int(width)),
        max(1, int(height)),
        SWP_NOZORDER | SWP_NOACTIVATE,
    )


def center_window(hwnd: int) -> None:
    bounds = get_bounds(hwnd)
    screen_w = user32.GetSystemMetrics(0)
    screen_h = user32.GetSystemMetrics(1)
    x = max(0, (screen_w - bounds["width"]) // 2)
    y = max(0, (screen_h - bounds["height"]) // 2)
    set_bounds(hwnd, x, y, bounds["width"], bounds["height"])


def get_style(hwnd: int) -> int:
    return int(user32.GetWindowLongW(hwnd, GWL_STYLE)) & 0xFFFFFFFF


def set_style(hwnd: int, style: int) -> None:
    style = (int(style) & ~WS_VISIBLE) | (get_style(hwnd) & WS_VISIBLE)
    user32.SetWindowLongW(hwnd, GWL_STYLE, style)
    user32.SetWindowPos(
        hwnd,
        None,
        0,
        0,
        0,
        0,
        SWP_NOZORDER | SWP_NOACTIVATE | SWP_NOMOVE | SWP_NOSIZE | SWP_FRAMECHANGED,
    )


def desired_style(decorations: bool, resizable: bool, fullscreen: bool = False) -> int:
    if fullscreen:
        return int(WS_POPUP | 0x04000000 | 0x02000000)
    if decorations:
        style = WS_OVERLAPPEDWINDOW
        if not resizable:
            style &= ~(WS_THICKFRAME | WS_MAXIMIZEBOX)
        return int(style)
    style = WS_POPUP
    if resizable:
        style |= WS_THICKFRAME
    return int(style)


def set_always_on_top(hwnd: int, always_on_top: bool) -> None:
    user32.SetWindowPos(
        hwnd,
        HWND_TOPMOST if always_on_top else HWND_NOTOPMOST,
        0,
        0,
        0,
        0,
        SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
    )


def monitor_bounds(hwnd: int) -> dict[str, int]:
    monitor = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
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
    screen_w = user32.GetSystemMetrics(0)
    screen_h = user32.GetSystemMetrics(1)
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

def default_window_icon() -> Path:
    return Path(__file__).resolve().parents[2] / "assets" / "icon.ico"


def load_window_icon(path: str | Path) -> int:
    handle = user32.LoadImageW(
        None,
        str(Path(path)),
        IMAGE_ICON,
        0,
        0,
        LR_LOADFROMFILE | LR_DEFAULTSIZE,
    )
    if not handle:
        raise ValueError(f"window icon could not be loaded: {path}")
    return int(handle)


def apply_window_icon(hwnd: int, hicon: int) -> None:
    user32.SendMessageW(hwnd, WM_SETICON, ICON_SMALL, int(hicon))
    user32.SendMessageW(hwnd, WM_SETICON, ICON_BIG, int(hicon))


def destroy_icon(hicon: int | None) -> None:
    if hicon:
        try:
            user32.DestroyIcon(hicon)
        except Exception:  # noqa: BLE001
            pass


def set_dark_mode(hwnd: int, dark: bool) -> None:
    try:
        value = ctypes.c_int(1 if dark else 0)
        for attribute in (20, 19):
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
