"""Pywin32-free platform services for the C++ native host."""

from __future__ import annotations

import ctypes as c
import json
import logging
import os
import re
import sys
import threading
import time
from collections.abc import Callable
from ctypes import wintypes
from typing import Any

from pywing.host.context import bind_webview_host_abi, load_host_library
from pywing.platforms.capabilities import (
    GlobalShortcutCallback,
    PlatformServices,
    SecondInstanceCallback,
)
from pywing.window import colorref

logger = logging.getLogger("pywing.host.services")

CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002

_user32 = c.WinDLL("user32", use_last_error=True)
_kernel32 = c.WinDLL("kernel32", use_last_error=True)
_comdlg32 = c.WinDLL("comdlg32", use_last_error=True)
_shell32 = c.WinDLL("shell32", use_last_error=True)


def _bind(dll: Any, name: str, argtypes: list[Any], restype: Any) -> Any:
    fn = getattr(dll, name)
    fn.argtypes = argtypes
    fn.restype = restype
    return fn


_OpenClipboard = _bind(_user32, "OpenClipboard", [wintypes.HWND], wintypes.BOOL)
_CloseClipboard = _bind(_user32, "CloseClipboard", [], wintypes.BOOL)


def _open_clipboard_retry(attempts: int = 10, delay_s: float = 0.02) -> bool:
    for index in range(attempts):
        if _OpenClipboard(None):
            return True
        if index + 1 < attempts:
            time.sleep(delay_s)
    return False
_EmptyClipboard = _bind(_user32, "EmptyClipboard", [], wintypes.BOOL)
_IsClipboardFormatAvailable = _bind(
    _user32, "IsClipboardFormatAvailable", [wintypes.UINT], wintypes.BOOL
)
_GetClipboardData = _bind(_user32, "GetClipboardData", [wintypes.UINT], c.c_void_p)
_SetClipboardData = _bind(
    _user32, "SetClipboardData", [wintypes.UINT, c.c_void_p], c.c_void_p
)
_GlobalAlloc = _bind(_kernel32, "GlobalAlloc", [wintypes.UINT, c.c_size_t], c.c_void_p)
_GlobalLock = _bind(_kernel32, "GlobalLock", [c.c_void_p], c.c_void_p)
_GlobalUnlock = _bind(_kernel32, "GlobalUnlock", [c.c_void_p], wintypes.BOOL)
_GlobalFree = _bind(_kernel32, "GlobalFree", [c.c_void_p], c.c_void_p)


class HostClipboardService:
    def __init__(self, *, host_ptr: int = 0, dll: Any = None) -> None:
        self._host_ptr = int(host_ptr or 0)
        self._dll = (
            bind_webview_host_abi(load_host_library(dll))
            if self._host_ptr
            else None
        )

    def read_text(self) -> str:
        if self._dll is not None:
            ptr = self._dll.pn_host_clipboard_text(self._host_ptr)
            if not ptr:
                return ""
            try:
                return c.string_at(ptr).decode("utf-8", errors="replace")
            finally:
                self._dll.pn_host_free_string(self._host_ptr, ptr)
        if not _open_clipboard_retry():
            return ""
        try:
            if not _IsClipboardFormatAvailable(CF_UNICODETEXT):
                return ""
            handle = _GetClipboardData(CF_UNICODETEXT)
            if not handle:
                return ""
            ptr = _GlobalLock(handle)
            if not ptr:
                return ""
            try:
                return c.wstring_at(ptr)
            finally:
                _GlobalUnlock(handle)
        finally:
            _CloseClipboard()

    def write_text(self, text: str) -> None:
        if self._dll is not None:
            status = self._dll.pn_host_set_clipboard_text(
                self._host_ptr, str(text).encode("utf-8")
            )
            if status < 0:
                raise RuntimeError(f"set clipboard failed: status {status}")
            return
        data = str(text).encode("utf-16-le") + b"\x00\x00"
        handle = _GlobalAlloc(GMEM_MOVEABLE, len(data))
        if not handle:
            raise RuntimeError("GlobalAlloc failed for clipboard text")
        ptr = _GlobalLock(handle)
        if not ptr:
            _GlobalFree(handle)
            raise RuntimeError("GlobalLock failed for clipboard text")
        c.memmove(ptr, data, len(data))
        _GlobalUnlock(handle)
        if not _open_clipboard_retry():
            _GlobalFree(handle)
            raise RuntimeError("OpenClipboard failed")
        try:
            _EmptyClipboard()
            if not _SetClipboardData(CF_UNICODETEXT, handle):
                raise RuntimeError("SetClipboardData failed")
            handle = None
        finally:
            _CloseClipboard()
            if handle:
                _GlobalFree(handle)


class _OPENFILENAMEW(c.Structure):
    _fields_ = [
        ("lStructSize", wintypes.DWORD),
        ("hwndOwner", wintypes.HWND),
        ("hInstance", wintypes.HINSTANCE),
        ("lpstrFilter", wintypes.LPCWSTR),
        ("lpstrCustomFilter", wintypes.LPWSTR),
        ("nMaxCustFilter", wintypes.DWORD),
        ("nFilterIndex", wintypes.DWORD),
        ("lpstrFile", wintypes.LPWSTR),
        ("nMaxFile", wintypes.DWORD),
        ("lpstrFileTitle", wintypes.LPWSTR),
        ("nMaxFileTitle", wintypes.DWORD),
        ("lpstrInitialDir", wintypes.LPCWSTR),
        ("lpstrTitle", wintypes.LPCWSTR),
        ("Flags", wintypes.DWORD),
        ("nFileOffset", wintypes.WORD),
        ("nFileExtension", wintypes.WORD),
        ("lpstrDefExt", wintypes.LPCWSTR),
        ("lCustData", wintypes.LPARAM),
        ("lpfnHook", c.c_void_p),
        ("lpTemplateName", wintypes.LPCWSTR),
        ("pvReserved", c.c_void_p),
        ("dwReserved", wintypes.DWORD),
        ("FlagsEx", wintypes.DWORD),
    ]


_GetOpenFileNameW = _bind(
    _comdlg32, "GetOpenFileNameW", [c.POINTER(_OPENFILENAMEW)], wintypes.BOOL
)
_GetSaveFileNameW = _bind(
    _comdlg32, "GetSaveFileNameW", [c.POINTER(_OPENFILENAMEW)], wintypes.BOOL
)

_OFN_FILEMUSTEXIST = 0x00001000
_OFN_HIDEREADONLY = 0x00000004
_OFN_OVERWRITEPROMPT = 0x00000002
_OFN_EXPLORER = 0x00080000


def _filter_string(filters: list[dict[str, Any]] | None) -> str:
    if not filters:
        return "All Files (*.*)\0*.*\0\0"
    parts: list[str] = []
    for item in filters:
        name = str(item.get("name") or "Files")
        patterns = item.get("patterns") or item.get("extensions") or ["*.*"]
        if isinstance(patterns, (list, tuple)):
            glob = ";".join(
                str(p) if str(p).startswith("*") else f"*{p}" for p in patterns
            )
        else:
            glob = str(patterns)
        parts.extend((name, glob))
    parts.append("All Files (*.*)\0*.*\0")
    return "\0".join(parts)


class _BROWSEINFOW(c.Structure):
    _fields_ = [
        ("hwndOwner", wintypes.HWND),
        ("pidlRoot", c.c_void_p),
        ("pszDisplayName", wintypes.LPWSTR),
        ("lpszTitle", wintypes.LPCWSTR),
        ("ulFlags", wintypes.UINT),
        ("lpfn", c.c_void_p),
        ("lParam", wintypes.LPARAM),
        ("iImage", c.c_int),
    ]


_SHBrowseForFolderW = _bind(
    _shell32, "SHBrowseForFolderW", [c.POINTER(_BROWSEINFOW)], c.c_void_p
)
_SHGetPathFromIDListW = _bind(
    _shell32, "SHGetPathFromIDListW", [c.c_void_p, wintypes.LPWSTR], wintypes.BOOL
)
_ILFree = _bind(_shell32, "ILFree", [c.c_void_p], None)


class HostDialogService:
    def __init__(
        self,
        call_on_ui: Callable[[Callable[[], Any]], Any],
        resolve_window: Callable[[Any], int],
    ) -> None:
        self._call_on_ui = call_on_ui
        self._resolve_window = resolve_window

    def _make_ofn(
        self,
        window: Any,
        title: str | None,
        default_path: str | None,
        filters: list[dict[str, Any]] | None,
    ) -> tuple[_OPENFILENAMEW, Any, Any]:
        filt_bytes = _filter_string(filters).encode("utf-16-le")
        filt = (c.c_char * (len(filt_bytes) + 2))()
        filt[: len(filt_bytes)] = filt_bytes
        buf = c.create_unicode_buffer(8192)
        if default_path:
            text = str(default_path)
            buf[: len(text)] = text
        ofn = _OPENFILENAMEW(
            lStructSize=c.sizeof(_OPENFILENAMEW),
            hwndOwner=self._resolve_window(window)
            if window is not None
            else None,
            lpstrFilter=c.cast(filt, wintypes.LPCWSTR),
            lpstrFile=c.cast(buf, wintypes.LPWSTR),
            nMaxFile=len(buf),
            lpstrTitle=title,
            Flags=_OFN_EXPLORER | _OFN_HIDEREADONLY,
        )
        return ofn, buf, filt

    def open_file(
        self,
        *,
        window: Any = None,
        title: str | None = None,
        default_path: str | None = None,
        filters: list[dict[str, Any]] | None = None,
    ) -> str | None:
        def run() -> str | None:
            ofn, buf, filt = self._make_ofn(
                window, title, default_path, filters
            )
            ofn.Flags |= _OFN_FILEMUSTEXIST
            found = _GetOpenFileNameW(c.byref(ofn))
            return (buf.value or None) if found else None

        return self._call_on_ui(run)

    def open_files(
        self,
        *,
        window: Any = None,
        title: str | None = None,
        default_path: str | None = None,
        filters: list[dict[str, Any]] | None = None,
    ) -> list[str]:
        single = self.open_file(
            window=window,
            title=title,
            default_path=default_path,
            filters=filters,
        )
        return [single] if single else []

    def save_file(
        self,
        *,
        window: Any = None,
        title: str | None = None,
        default_path: str | None = None,
        filters: list[dict[str, Any]] | None = None,
    ) -> str | None:
        def run() -> str | None:
            ofn, buf, filt = self._make_ofn(
                window, title, default_path, filters
            )
            ofn.Flags |= _OFN_OVERWRITEPROMPT
            found = _GetSaveFileNameW(c.byref(ofn))
            return (buf.value or None) if found else None

        return self._call_on_ui(run)

    def pick_directory(
        self,
        *,
        window: Any = None,
        title: str | None = None,
        default_path: str | None = None,
    ) -> str | None:
        del default_path

        def run() -> str | None:
            display = c.create_unicode_buffer(260)
            info = _BROWSEINFOW(
                hwndOwner=self._resolve_window(window)
                if window is not None
                else None,
                pszDisplayName=c.cast(display, wintypes.LPWSTR),
                lpszTitle=title,
                ulFlags=0x0001,
            )
            pidl = _SHBrowseForFolderW(c.byref(info))
            if not pidl:
                return None
            try:
                path_buf = c.create_unicode_buffer(1024)
                ok = _SHGetPathFromIDListW(
                    pidl, c.cast(path_buf, wintypes.LPWSTR)
                )
                return (path_buf.value or None) if ok else None
            finally:
                _ILFree(pidl)

        return self._call_on_ui(run)


def _build_filter_text(
    filters: list[dict[str, Any]] | None,
) -> tuple[str, str | None]:
    if not filters:
        return "", None
    parts: list[str] = []
    defined_ext: str | None = None
    for item in filters:
        exts = [
            str(ext).strip().lstrip("*.")
            for ext in item.get("extensions", [])
        ]
        exts = [ext for ext in exts if ext]
        patterns = ";".join(f"*.{ext}" for ext in exts) or "*.*"
        name = str(item.get("name") or "Files")
        parts.extend([f"{name} ({patterns})", patterns])
        if defined_ext is None and exts:
            defined_ext = exts[0]
    return "\0".join(parts) + "\0\0", defined_ext


MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

_MODIFIERS = {
    "CTRL": MOD_CONTROL,
    "CONTROL": MOD_CONTROL,
    "CONTROLKEY": MOD_CONTROL,
    "ALT": MOD_ALT,
    "OPTION": MOD_ALT,
    "SHIFT": MOD_SHIFT,
    "WIN": MOD_WIN,
    "WINDOWS": MOD_WIN,
    "SUPER": MOD_WIN,
    "META": MOD_WIN,
    "CMD": MOD_WIN,
    "COMMAND": MOD_WIN,
    "CMDORCTRL": MOD_CONTROL,
    "COMMANDORCONTROL": MOD_CONTROL,
    "COMMANDORCTRL": MOD_CONTROL,
}

_NAMED_KEYS = {
    "SPACE": 0x20,
    "ENTER": 0x0D,
    "RETURN": 0x0D,
    "TAB": 0x09,
    "ESC": 0x1B,
    "ESCAPE": 0x1B,
    "BACKSPACE": 0x08,
    "BACK": 0x08,
    "DELETE": 0x2E,
    "DEL": 0x2E,
    "INSERT": 0x2D,
    "INS": 0x2D,
    "HOME": 0x24,
    "END": 0x23,
    "PAGEUP": 0x21,
    "PGUP": 0x21,
    "PAGEDOWN": 0x22,
    "PGDN": 0x22,
    "LEFT": 0x25,
    "UP": 0x26,
    "RIGHT": 0x27,
    "DOWN": 0x28,
    "PRINTSCREEN": 0x2C,
    "PAUSE": 0x13,
    "CAPSLOCK": 0x14,
    ";": 0xBA,
    "=": 0xBB,
    ",": 0xBC,
    "-": 0xBD,
    ".": 0xBE,
    "/": 0xBF,
    "`": 0xC0,
    "[": 0xDB,
    "\\": 0xDC,
    "]": 0xDD,
    "'": 0xDE,
}


def parse_accelerator(accelerator: str) -> tuple[int, int]:
    tokens = [
        part.strip()
        for part in str(accelerator or "").split("+")
        if part.strip()
    ]
    if not tokens:
        raise ValueError("accelerator must be a non-empty string")
    key_token = tokens[-1]
    modifiers = 0
    for token in tokens[:-1]:
        normalized = token.upper().replace(" ", "").replace("-", "")
        modifier = _MODIFIERS.get(normalized)
        if modifier is None:
            raise ValueError(f"unknown modifier in accelerator: {token!r}")
        modifiers |= modifier

    upper = key_token.upper()
    if upper in _NAMED_KEYS:
        vk = _NAMED_KEYS[upper]
    elif len(key_token) == 1 and key_token.isalpha():
        vk = ord(upper)
    elif len(key_token) == 1 and key_token.isdigit():
        vk = ord(key_token)
    elif (
        upper.startswith("F")
        and upper[1:].isdigit()
        and 1 <= int(upper[1:]) <= 24
    ):
        vk = 0x70 + int(upper[1:]) - 1
    else:
        raise ValueError(f"unknown key in accelerator: {key_token!r}")
    return modifiers, vk


_GetAsyncKeyState = _bind(_user32, "GetAsyncKeyState", [c.c_int], c.c_short)


class HostGlobalShortcutService:
    """RegisterHotKey through the C++ host; hotkey events arrive on the worker."""

    def __init__(self, host_ptr: int, dll: Any = None) -> None:
        self._host_ptr = int(host_ptr)
        self._dll = bind_webview_host_abi(load_host_library(dll))
        self._by_shortcut: dict[str, int] = {}
        self._callbacks: dict[int, GlobalShortcutCallback] = {}
        self._vks: dict[int, int] = {}
        self._pressed: set[int] = set()
        self._next_id = 1
        self._lock = threading.RLock()

    @property
    def _hwnd(self) -> int:
        return int(self._dll.pn_host_hwnd(self._host_ptr) or 0)

    @property
    def has_pressed(self) -> bool:
        with self._lock:
            return bool(self._pressed)

    def _allocate_id(self) -> int:
        for _ in range(0xBFFE):
            candidate = self._next_id
            self._next_id = (
                candidate + 1 if candidate < 0xBFFF else 1
            )
            if candidate not in self._callbacks:
                return candidate
        raise RuntimeError("too many global shortcuts registered")

    def register(
        self,
        shortcut_id: str,
        accelerator: str,
        callback: GlobalShortcutCallback,
    ) -> None:
        modifiers, vk = parse_accelerator(accelerator)
        with self._lock:
            if shortcut_id in self._by_shortcut:
                raise ValueError(f"shortcut already registered: {shortcut_id!r}")
            hotkey_id = self._allocate_id()
            status = int(
                self._dll.pn_host_register_hotkey(
                    self._host_ptr,
                    hotkey_id,
                    modifiers | MOD_NOREPEAT,
                    vk,
                )
            )
            if status < 0:
                raise OSError(
                    f"RegisterHotKey failed for {accelerator!r} (status {status})"
                )
            self._by_shortcut[shortcut_id] = hotkey_id
            self._callbacks[hotkey_id] = callback
            self._vks[hotkey_id] = vk

    def handle_hotkey_event(self, hotkey_id: int) -> None:
        with self._lock:
            callback = self._callbacks.get(int(hotkey_id))
            if callback is None or hotkey_id in self._pressed:
                return
            self._pressed.add(int(hotkey_id))
        try:
            callback("Pressed")
        except Exception:  # noqa: BLE001
            logger.exception("global shortcut callback failed")

    def poll_released(self) -> None:
        with self._lock:
            pressed = list(self._pressed)
        released: list[int] = []
        for hotkey_id in pressed:
            vk = self._vks.get(hotkey_id)
            if vk is not None and (_GetAsyncKeyState(vk) & 0x8000):
                continue
            released.append(hotkey_id)
        for hotkey_id in released:
            with self._lock:
                if hotkey_id not in self._pressed:
                    continue
                self._pressed.discard(hotkey_id)
                callback = self._callbacks.get(hotkey_id)
            if callback is not None:
                try:
                    callback("Released")
                except Exception:  # noqa: BLE001
                    logger.exception("global shortcut release callback failed")

    def unregister(self, shortcut_id: str) -> bool:
        with self._lock:
            hotkey_id = self._by_shortcut.pop(shortcut_id, None)
            if hotkey_id is None:
                return False
            self._callbacks.pop(hotkey_id, None)
            self._vks.pop(hotkey_id, None)
            self._pressed.discard(hotkey_id)
        try:
            self._dll.pn_host_unregister_hotkey(self._host_ptr, hotkey_id)
        except Exception:  # noqa: BLE001
            pass
        return True

    def unregister_all(self) -> None:
        with self._lock:
            ids = list(self._by_shortcut.values())
            self._by_shortcut.clear()
            self._callbacks.clear()
            self._vks.clear()
            self._pressed.clear()
        for hotkey_id in ids:
            try:
                self._dll.pn_host_unregister_hotkey(self._host_ptr, hotkey_id)
            except Exception:  # noqa: BLE001
                pass


class _GUID(c.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", c.c_ubyte * 8),
    ]


class _NOTIFYICONDATAW(c.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("hWnd", wintypes.HWND),
        ("uID", wintypes.UINT),
        ("uFlags", wintypes.UINT),
        ("uCallbackMessage", wintypes.UINT),
        ("hIcon", c.c_void_p),
        ("szTip", wintypes.WCHAR * 128),
        ("dwState", wintypes.DWORD),
        ("dwStateMask", wintypes.DWORD),
        ("szInfo", wintypes.WCHAR * 256),
        ("uTimeout", wintypes.UINT),
        ("szInfoTitle", wintypes.WCHAR * 64),
        ("dwInfoFlags", wintypes.DWORD),
        ("guidItem", _GUID),
        ("hBalloonIcon", c.c_void_p),
    ]


_Shell_NotifyIconW = _bind(
    _shell32,
    "Shell_NotifyIconW",
    [wintypes.DWORD, c.POINTER(_NOTIFYICONDATAW)],
    wintypes.BOOL,
)
_LoadIconW = _bind(_user32, "LoadIconW", [c.c_void_p, c.c_void_p], c.c_void_p)
_NOTIFICATION_ICON_ID = 0x5057


class HostNotificationService:
    def __init__(
        self,
        call_on_ui: Callable[[Callable[[], Any]], Any],
        resolve_window: Callable[[Any], int],
    ) -> None:
        self._call_on_ui = call_on_ui
        self._resolve_window = resolve_window

    def send(self, title: str, body: str = "") -> None:
        def run() -> None:
            hwnd = self._resolve_window(None)
            nid = _NOTIFYICONDATAW()
            nid.cbSize = c.sizeof(_NOTIFYICONDATAW)
            nid.hWnd = hwnd
            nid.uID = _NOTIFICATION_ICON_ID
            nid.uFlags = 0x01 | 0x02 | 0x04
            nid.hIcon = _LoadIconW(None, c.c_void_p(32512))
            nid.szTip = "pywing"
            _Shell_NotifyIconW(0, c.byref(nid))
            nid.uFlags = 0x10
            nid.szInfo = (body or "")[:255]
            nid.szInfoTitle = (title or "")[:63]
            nid.dwInfoFlags = 0x01
            nid.uTimeout = 10000
            _Shell_NotifyIconW(1, c.byref(nid))

            def cleanup() -> None:
                _Shell_NotifyIconW(2, c.byref(nid))

            timer = threading.Timer(12.0, cleanup)
            timer.daemon = True
            timer.start()

        self._call_on_ui(run)


_kernel32_si = _kernel32
_kernel32_si.CreateMutexW.argtypes = [
    c.c_void_p,
    wintypes.BOOL,
    wintypes.LPCWSTR,
]
_kernel32_si.CreateMutexW.restype = c.c_void_p
_kernel32_si.CloseHandle.argtypes = [c.c_void_p]
_kernel32_si.CloseHandle.restype = wintypes.BOOL


class HostSingleInstanceService:
    def __init__(self) -> None:
        self._mutex: int | None = None
        self._listener: Any = None
        self._address: str | None = None

    @staticmethod
    def _pipe_name(app_id: str) -> str:
        safe = re.sub(r"[^A-Za-z0-9._-]+", "-", app_id).strip("-") or "pywing"
        return rf"\\.\pipe\pywing-{safe}"

    def acquire(
        self, app_id: str, on_second_instance: SecondInstanceCallback
    ) -> bool:
        from multiprocessing.connection import Listener

        mutex_name = (
            "Local\\pywing-"
            + (re.sub(r"[^A-Za-z0-9._-]+", "-", app_id).strip("-") or "pywing")
        )
        handle = _kernel32_si.CreateMutexW(None, False, mutex_name)
        last_error = c.get_last_error()
        if not handle:
            raise OSError(f"CreateMutexW failed: {last_error}")
        if last_error == 183:
            _kernel32_si.CloseHandle(handle)
            self._forward(app_id)
            return False
        self._mutex = int(handle)
        self._address = self._pipe_name(app_id)
        try:
            self._listener = Listener(self._address, family="AF_PIPE")
        except Exception:
            self.release()
            raise
        thread = threading.Thread(
            target=self._serve,
            args=(self._listener, on_second_instance),
            name="pywing-single-instance",
            daemon=True,
        )
        thread.start()
        return True

    def _forward(self, app_id: str) -> None:
        from multiprocessing.connection import Client

        payload = json.dumps(
            {"args": sys.argv[1:], "cwd": os.getcwd()}
        ).encode("utf-8")
        deadline = time.time() + 2.0
        while time.time() < deadline:
            try:
                with Client(
                    self._pipe_name(app_id), family="AF_PIPE"
                ) as conn:
                    conn.send_bytes(payload)
                return
            except Exception:  # noqa: BLE001
                time.sleep(0.05)

    def _serve(self, listener: Any, callback: SecondInstanceCallback) -> None:
        while True:
            try:
                conn = listener.accept()
            except Exception:  # noqa: BLE001
                return
            try:
                payload = json.loads(conn.recv_bytes().decode("utf-8"))
                if isinstance(payload, dict):
                    callback(payload)
            except Exception:  # noqa: BLE001
                logger.exception("single-instance message failed")
            finally:
                try:
                    conn.close()
                except Exception:  # noqa: BLE001
                    pass

    def release(self) -> None:
        listener = self._listener
        self._listener = None
        if listener is not None:
            try:
                listener.close()
            except Exception:  # noqa: BLE001
                pass
        mutex = self._mutex
        self._mutex = None
        if mutex:
            _kernel32_si.CloseHandle(mutex)


def splash_colors(rgb: tuple[int, int, int] | None) -> tuple[int, int]:
    if rgb is None:
        return colorref((240, 244, 248)), colorref((24, 32, 42))
    bg = colorref(rgb)
    luminance = (0.2126 * rgb[0]) + (0.7152 * rgb[1]) + (0.0722 * rgb[2])
    fg = 0x00FFFFFF if luminance < 128 else colorref((24, 32, 42))
    return bg, fg


def create_host_services(
    *,
    call_on_ui: Callable[[Callable[[], Any]], Any],
    resolve_window: Callable[[Any], int],
    host_ptr: int = 0,
    dll: Any = None,
) -> PlatformServices:
    return PlatformServices(
        dialogs=HostDialogService(call_on_ui, resolve_window),
        clipboard=HostClipboardService(host_ptr=host_ptr, dll=dll)
        if host_ptr
        else HostClipboardService(),
        notifications=HostNotificationService(call_on_ui, resolve_window),
        single_instance=HostSingleInstanceService(),
        global_shortcut=(
            HostGlobalShortcutService(host_ptr, dll=dll) if host_ptr else None
        ),
    )


__all__ = [
    "HostClipboardService",
    "HostGlobalShortcutService",
    "HostNotificationService",
    "HostSingleInstanceService",
    "_build_filter_text",
    "create_host_services",
    "parse_accelerator",
    "splash_colors",
]
