"""Minimal ctypes Win32 helpers for Windows GUI smoke scripts (no pywin32)."""

from __future__ import annotations

import ctypes
from collections.abc import Callable
from ctypes import wintypes

WM_CLOSE = 0x0010
WM_COMMAND = 0x0111
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
MF_GRAYED = 0x0001
MF_CHECKED = 0x0008
MF_BYPOSITION = 0x0400
GW_OWNER = 4
SW_RESTORE = 9

_USER32 = ctypes.WinDLL("user32", use_last_error=True)

_WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)


class _Point(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class _Rect(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long), ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


def _sig(fn_name, restype, argtypes):
    fn = getattr(_USER32, fn_name)
    fn.restype = restype
    fn.argtypes = argtypes
    return fn


_IsWindow = _sig("IsWindow", wintypes.BOOL, [wintypes.HWND])
_IsWindowVisible = _sig("IsWindowVisible", wintypes.BOOL, [wintypes.HWND])
_GetWindowTextW = _sig("GetWindowTextW", ctypes.c_int, [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int])
_GetClassNameW = _sig("GetClassNameW", ctypes.c_int, [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int])
_EnumWindows = _sig("EnumWindows", wintypes.BOOL, [_WNDENUMPROC, wintypes.LPARAM])
_EnumChildWindows = _sig("EnumChildWindows", wintypes.BOOL, [wintypes.HWND, _WNDENUMPROC, wintypes.LPARAM])
_GetWindow = _sig("GetWindow", wintypes.HWND, [wintypes.HWND, wintypes.UINT])
_PostMessageW = _sig("PostMessageW", wintypes.BOOL, [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM])
_SendMessageW = _sig("SendMessageW", wintypes.LPARAM, [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM])
_ShowWindow = _sig("ShowWindow", wintypes.BOOL, [wintypes.HWND, ctypes.c_int])
_BringWindowToTop = _sig("BringWindowToTop", wintypes.BOOL, [wintypes.HWND])
_SetForegroundWindow = _sig("SetForegroundWindow", wintypes.BOOL, [wintypes.HWND])
_ClientToScreen = _sig("ClientToScreen", wintypes.BOOL, [wintypes.HWND, ctypes.POINTER(_Point)])
_GetWindowRect = _sig("GetWindowRect", wintypes.BOOL, [wintypes.HWND, ctypes.POINTER(_Rect)])
_GetMenu = _sig("GetMenu", wintypes.HMENU, [wintypes.HWND])
_GetSubMenu = _sig("GetSubMenu", wintypes.HMENU, [wintypes.HMENU, ctypes.c_int])
_GetMenuState = _sig("GetMenuState", wintypes.UINT, [wintypes.HMENU, wintypes.UINT, wintypes.UINT])
_GetMenuItemID = _sig("GetMenuItemID", wintypes.UINT, [wintypes.HMENU, ctypes.c_int])
_GetWindowThreadProcessId = _sig("GetWindowThreadProcessId", wintypes.DWORD, [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)])


def IsWindow(hwnd: int) -> bool:
    return bool(_IsWindow(int(hwnd)))


def IsWindowVisible(hwnd: int) -> bool:
    return bool(_IsWindowVisible(int(hwnd)))


def GetWindowText(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(512)
    _GetWindowTextW(int(hwnd), buf, len(buf))
    return buf.value


def GetClassName(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(256)
    _GetClassNameW(int(hwnd), buf, len(buf))
    return buf.value


def _enum(fn, parent, cb, lparam) -> None:
    def _wrap(hwnd, lp):
        return bool(cb(int(hwnd or 0), lp))

    proc = _WNDENUMPROC(_wrap)
    if parent is None:
        fn(proc, int(lparam or 0))
    else:
        fn(int(parent), proc, int(lparam or 0))


def EnumWindows(cb: Callable, lparam) -> None:
    _enum(_EnumWindows, None, cb, lparam)


def EnumChildWindows(hwnd: int, cb: Callable, lparam) -> None:
    _enum(_EnumChildWindows, hwnd, cb, lparam)


def GetWindow(hwnd: int, cmd: int) -> int:
    return int(_GetWindow(int(hwnd), int(cmd)) or 0)


def PostMessage(hwnd: int, msg: int, wparam: int, lparam: int) -> None:
    if not _PostMessageW(int(hwnd), int(msg), int(wparam), int(lparam)):
        raise OSError(ctypes.get_last_error(), "PostMessageW failed")


def SendMessage(hwnd: int, msg: int, wparam: int, lparam: int) -> int:
    return int(_SendMessageW(int(hwnd), int(msg), int(wparam), int(lparam)))


def ShowWindow(hwnd: int, cmd: int) -> None:
    _ShowWindow(int(hwnd), int(cmd))


def BringWindowToTop(hwnd: int) -> None:
    _BringWindowToTop(int(hwnd))


def SetForegroundWindow(hwnd: int) -> None:
    if not _SetForegroundWindow(int(hwnd)):
        raise OSError(ctypes.get_last_error(), "SetForegroundWindow failed")


def ClientToScreen(hwnd: int, pt: tuple[int, int]) -> tuple[int, int]:
    point = _Point(int(pt[0]), int(pt[1]))
    _ClientToScreen(int(hwnd), ctypes.byref(point))
    return (int(point.x), int(point.y))


def GetWindowRect(hwnd: int) -> tuple[int, int, int, int]:
    rect = _Rect()
    _GetWindowRect(int(hwnd), ctypes.byref(rect))
    return (int(rect.left), int(rect.top), int(rect.right), int(rect.bottom))


def GetMenu(hwnd: int) -> int:
    return int(_GetMenu(int(hwnd)) or 0)


def GetSubMenu(menu: int, pos: int) -> int:
    return int(_GetSubMenu(int(menu), int(pos)) or 0)


def GetMenuState(menu: int, item: int, flags: int) -> int:
    return int(_GetMenuState(int(menu), int(item), int(flags)))


def GetMenuItemID(menu: int, pos: int) -> int:
    return int(_GetMenuItemID(int(menu), int(pos)))


def GetWindowThreadProcessId(hwnd: int) -> tuple[int, int]:
    pid = wintypes.DWORD(0)
    tid = _GetWindowThreadProcessId(int(hwnd), ctypes.byref(pid))
    return (int(tid), int(pid.value))
