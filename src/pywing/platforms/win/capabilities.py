"""Windows implementations of the platform capability services."""

from __future__ import annotations

import ctypes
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

from pywing.platforms.capabilities import (
    NotSupportedError,
    PlatformServices,
    SecondInstanceCallback,
)
from pywing.platforms.win.shortcuts import WindowsGlobalShortcutService

logger = logging.getLogger("pywing.win.capabilities")

# ---------------------------------------------------------------------------
# File dialogs (comdlg32 / shell32 via ctypes, no extra dependencies)
# ---------------------------------------------------------------------------

_comdlg32 = ctypes.WinDLL("comdlg32", use_last_error=True)
_shell32 = ctypes.WinDLL("shell32", use_last_error=True)
_ole32 = ctypes.WinDLL("ole32", use_last_error=True)


class _OPENFILENAMEW(ctypes.Structure):
    _fields_ = [
        ("lStructSize", wintypes.DWORD),
        ("hwndOwner", wintypes.HWND),
        ("hInstance", ctypes.c_void_p),
        ("lpstrFilter", ctypes.c_void_p),
        ("lpstrCustomFilter", ctypes.c_void_p),
        ("nMaxCustFilter", wintypes.DWORD),
        ("nFilterIndex", wintypes.DWORD),
        ("lpstrFile", ctypes.c_void_p),
        ("nMaxFile", wintypes.DWORD),
        ("lpstrFileTitle", ctypes.c_void_p),
        ("nMaxFileTitle", wintypes.DWORD),
        ("lpstrInitialDir", ctypes.c_void_p),
        ("lpstrTitle", ctypes.c_void_p),
        ("Flags", wintypes.DWORD),
        ("nFileOffset", wintypes.WORD),
        ("nFileExtension", wintypes.WORD),
        ("lpstrDefExt", ctypes.c_void_p),
        ("lCustData", wintypes.LPARAM),
        ("lpfnHook", ctypes.c_void_p),
        ("lpTemplateName", ctypes.c_void_p),
        ("pvReserved", ctypes.c_void_p),
        ("dwReserved", wintypes.DWORD),
        ("FlagsEx", wintypes.DWORD),
    ]


class _BROWSEINFOW(ctypes.Structure):
    _fields_ = [
        ("hwndOwner", wintypes.HWND),
        ("pidlRoot", ctypes.c_void_p),
        ("pszDisplayName", ctypes.c_void_p),
        ("lpszTitle", ctypes.c_void_p),
        ("ulFlags", wintypes.UINT),
        ("lpfn", ctypes.c_void_p),
        ("lParam", wintypes.LPARAM),
        ("iImage", ctypes.c_int),
    ]


_comdlg32.GetOpenFileNameW.argtypes = [ctypes.POINTER(_OPENFILENAMEW)]
_comdlg32.GetOpenFileNameW.restype = wintypes.BOOL
_comdlg32.GetSaveFileNameW.argtypes = [ctypes.POINTER(_OPENFILENAMEW)]
_comdlg32.GetSaveFileNameW.restype = wintypes.BOOL
_shell32.SHBrowseForFolderW.argtypes = [ctypes.POINTER(_BROWSEINFOW)]
_shell32.SHBrowseForFolderW.restype = ctypes.c_void_p
_shell32.SHGetPathFromIDListW.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
_shell32.SHGetPathFromIDListW.restype = wintypes.BOOL
_ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
_ole32.CoTaskMemFree.restype = None

OFN_ALLOWMULTISELECT = 0x00000200
OFN_EXPLORER = 0x00080000
OFN_FILEMUSTEXIST = 0x00001000
OFN_PATHMUSTEXIST = 0x00000800
OFN_OVERWRITEPROMPT = 0x00000002
OFN_NOCHANGEDIR = 0x00000008
OFN_HIDEREADONLY = 0x00000004
BIF_RETURNONLYFSDIRS = 0x00000001
BIF_EDITBOX = 0x00000010
BIF_NEWDIALOGSTYLE = 0x00000040


def _build_filter_text(filters: list[dict[str, Any]] | None) -> tuple[str, str | None]:
    if not filters:
        return "", None
    parts: list[str] = []
    defined_ext: str | None = None
    for item in filters:
        exts = [str(ext).strip().lstrip("*.") for ext in item.get("extensions", [])]
        exts = [ext for ext in exts if ext]
        patterns = ";".join(f"*.{ext}" for ext in exts) or "*.*"
        name = str(item.get("name") or "Files")
        parts.extend([f"{name} ({patterns})", patterns])
        if defined_ext is None and exts:
            defined_ext = exts[0]
    return "\0".join(parts) + "\0\0", defined_ext


def _fill_common(
    ofn: _OPENFILENAMEW,
    *,
    hwnd: int,
    title: str | None,
    default_path: str | None,
    filters: list[dict[str, Any]] | None,
) -> tuple[list[Any], Any]:
    keepalive: list[Any] = []
    file_buf = ctypes.create_unicode_buffer(32768)
    if default_path:
        file_buf.value = default_path
    keepalive.append(file_buf)
    ofn.lpstrFile = ctypes.cast(file_buf, ctypes.c_void_p)
    ofn.nMaxFile = len(file_buf)

    if title:
        title_buf = ctypes.create_unicode_buffer(title)
        keepalive.append(title_buf)
        ofn.lpstrTitle = ctypes.cast(title_buf, ctypes.c_void_p)

    initial_dir = None
    if default_path:
        if os.path.isdir(default_path):
            initial_dir = default_path
        else:
            parent = os.path.dirname(default_path)
            if parent and os.path.isdir(parent):
                initial_dir = parent
    if initial_dir:
        dir_buf = ctypes.create_unicode_buffer(initial_dir)
        keepalive.append(dir_buf)
        ofn.lpstrInitialDir = ctypes.cast(dir_buf, ctypes.c_void_p)

    filter_text, defined_ext = _build_filter_text(filters)
    if filter_text:
        filter_buf = ctypes.create_unicode_buffer(filter_text)
        keepalive.append(filter_buf)
        ofn.lpstrFilter = ctypes.cast(filter_buf, ctypes.c_void_p)
        ofn.nFilterIndex = 1
    if defined_ext:
        ext_buf = ctypes.create_unicode_buffer(defined_ext)
        keepalive.append(ext_buf)
        ofn.lpstrDefExt = ctypes.cast(ext_buf, ctypes.c_void_p)
    ofn.hwndOwner = hwnd or None
    return keepalive, file_buf


def open_file_dialog(
    hwnd: int,
    *,
    title: str | None = None,
    default_path: str | None = None,
    filters: list[dict[str, Any]] | None = None,
    multiple: bool = False,
) -> list[str]:
    ofn = _OPENFILENAMEW()
    ofn.lStructSize = ctypes.sizeof(_OPENFILENAMEW)
    keepalive, file_buf = _fill_common(
        ofn, hwnd=hwnd, title=title, default_path=default_path, filters=filters
    )
    ofn.Flags = (
        OFN_EXPLORER
        | OFN_FILEMUSTEXIST
        | OFN_PATHMUSTEXIST
        | OFN_NOCHANGEDIR
        | OFN_HIDEREADONLY
    )
    if multiple:
        ofn.Flags |= OFN_ALLOWMULTISELECT
    if not _comdlg32.GetOpenFileNameW(ctypes.byref(ofn)):
        return []
    raw = "".join(file_buf)
    tokens = [token for token in raw.split("\0") if token]
    if not tokens:
        return []
    if len(tokens) == 1:
        return [tokens[0]]
    directory = tokens[0]
    return [os.path.join(directory, name) for name in tokens[1:]]


def save_file_dialog(
    hwnd: int,
    *,
    title: str | None = None,
    default_path: str | None = None,
    filters: list[dict[str, Any]] | None = None,
) -> str | None:
    ofn = _OPENFILENAMEW()
    ofn.lStructSize = ctypes.sizeof(_OPENFILENAMEW)
    keepalive, file_buf = _fill_common(
        ofn, hwnd=hwnd, title=title, default_path=default_path, filters=filters
    )
    ofn.Flags = (
        OFN_EXPLORER
        | OFN_OVERWRITEPROMPT
        | OFN_PATHMUSTEXIST
        | OFN_NOCHANGEDIR
        | OFN_HIDEREADONLY
    )
    if not _comdlg32.GetSaveFileNameW(ctypes.byref(ofn)):
        return None
    value = file_buf.value
    return value or None


def pick_directory_dialog(
    hwnd: int,
    *,
    title: str | None = None,
    default_path: str | None = None,
) -> str | None:
    bi = _BROWSEINFOW()
    bi.hwndOwner = hwnd or None
    title_buf = ctypes.create_unicode_buffer(title or "Select folder")
    display_buf = ctypes.create_unicode_buffer(260)
    bi.pszDisplayName = ctypes.cast(display_buf, ctypes.c_void_p)
    bi.lpszTitle = ctypes.cast(title_buf, ctypes.c_void_p)
    bi.ulFlags = BIF_RETURNONLYFSDIRS | BIF_EDITBOX | BIF_NEWDIALOGSTYLE
    pidl = _shell32.SHBrowseForFolderW(ctypes.byref(bi))
    if not pidl:
        return None
    try:
        path_buf = ctypes.create_unicode_buffer(32768)
        if not _shell32.SHGetPathFromIDListW(pidl, ctypes.cast(path_buf, ctypes.c_void_p)):
            return None
        return path_buf.value or None
    finally:
        _ole32.CoTaskMemFree(pidl)


class WindowsDialogService:
    def __init__(
        self,
        call_on_ui: Callable[[Callable[[], Any]], Any],
        resolve_window: Callable[[Any], int],
    ) -> None:
        self._call_on_ui = call_on_ui
        self._resolve_window = resolve_window

    def open_file(
        self,
        *,
        window: Any = None,
        title: str | None = None,
        default_path: str | None = None,
        filters: list[dict[str, Any]] | None = None,
    ) -> str | None:
        def run() -> str | None:
            paths = open_file_dialog(
                self._resolve_window(window),
                title=title,
                default_path=default_path,
                filters=filters,
            )
            return paths[0] if paths else None

        return self._call_on_ui(run)

    def open_files(
        self,
        *,
        window: Any = None,
        title: str | None = None,
        default_path: str | None = None,
        filters: list[dict[str, Any]] | None = None,
    ) -> list[str]:
        return self._call_on_ui(
            lambda: open_file_dialog(
                self._resolve_window(window),
                title=title,
                default_path=default_path,
                filters=filters,
                multiple=True,
            )
        )

    def save_file(
        self,
        *,
        window: Any = None,
        title: str | None = None,
        default_path: str | None = None,
        filters: list[dict[str, Any]] | None = None,
    ) -> str | None:
        return self._call_on_ui(
            lambda: save_file_dialog(
                self._resolve_window(window),
                title=title,
                default_path=default_path,
                filters=filters,
            )
        )

    def pick_directory(
        self,
        *,
        window: Any = None,
        title: str | None = None,
        default_path: str | None = None,
    ) -> str | None:
        return self._call_on_ui(
            lambda: pick_directory_dialog(
                self._resolve_window(window),
                title=title,
                default_path=default_path,
            )
        )


# ---------------------------------------------------------------------------
# Clipboard
# ---------------------------------------------------------------------------

class WindowsClipboardService:
    def _open(self) -> None:
        import win32clipboard

        for attempt in range(10):
            try:
                win32clipboard.OpenClipboard()
                return
            except Exception:
                if attempt == 9:
                    raise
                time.sleep(0.02)

    def read_text(self) -> str:
        import win32clipboard
        import win32con

        self._open()
        try:
            if win32clipboard.IsClipboardFormatAvailable(win32con.CF_UNICODETEXT):
                value = win32clipboard.GetClipboardData(win32con.CF_UNICODETEXT)
                return str(value or "")
            return ""
        finally:
            win32clipboard.CloseClipboard()

    def write_text(self, text: str) -> None:
        import win32clipboard
        import win32con

        self._open()
        try:
            win32clipboard.EmptyClipboard()
            win32clipboard.SetClipboardText(text, win32con.CF_UNICODETEXT)
        finally:
            win32clipboard.CloseClipboard()


# ---------------------------------------------------------------------------
# Notifications (Shell_NotifyIcon balloon)
# ---------------------------------------------------------------------------

class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


class _NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("hWnd", wintypes.HWND),
        ("uID", wintypes.UINT),
        ("uFlags", wintypes.UINT),
        ("uCallbackMessage", wintypes.UINT),
        ("hIcon", ctypes.c_void_p),
        ("szTip", wintypes.WCHAR * 128),
        ("dwState", wintypes.DWORD),
        ("dwStateMask", wintypes.DWORD),
        ("szInfo", wintypes.WCHAR * 256),
        ("uTimeout", wintypes.UINT),
        ("szInfoTitle", wintypes.WCHAR * 64),
        ("dwInfoFlags", wintypes.DWORD),
        ("guidItem", _GUID),
        ("hBalloonIcon", ctypes.c_void_p),
    ]


_user32 = ctypes.WinDLL("user32", use_last_error=True)
_shell_notify = _shell32.Shell_NotifyIconW
_shell_notify.argtypes = [wintypes.DWORD, ctypes.POINTER(_NOTIFYICONDATAW)]
_shell_notify.restype = wintypes.BOOL
_user32.LoadIconW.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
_user32.LoadIconW.restype = ctypes.c_void_p

NIM_ADD = 0
NIM_MODIFY = 1
NIM_DELETE = 2
NIF_MESSAGE = 0x01
NIF_ICON = 0x02
NIF_TIP = 0x04
NIF_INFO = 0x10
NIIF_INFO = 0x01
NOTIFICATION_ICON_ID = 0x5057


def _show_balloon(hwnd: int, title: str, body: str) -> None:
    nid = _NOTIFYICONDATAW()
    nid.cbSize = ctypes.sizeof(_NOTIFYICONDATAW)
    nid.hWnd = hwnd
    nid.uID = NOTIFICATION_ICON_ID
    nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
    nid.uCallbackMessage = 0
    nid.hIcon = _user32.LoadIconW(None, ctypes.c_void_p(32512))
    nid.szTip = "pywing"
    _shell_notify(NIM_ADD, ctypes.byref(nid))

    nid.uFlags = NIF_INFO
    nid.szInfo = (body or "")[:255]
    nid.szInfoTitle = (title or "")[:63]
    nid.dwInfoFlags = NIIF_INFO
    nid.uTimeout = 10000
    if not _shell_notify(NIM_MODIFY, ctypes.byref(nid)):
        logger.debug("Shell_NotifyIcon NIM_MODIFY failed")

    cleanup = _NOTIFYICONDATAW()
    cleanup.cbSize = ctypes.sizeof(_NOTIFYICONDATAW)
    cleanup.hWnd = hwnd
    cleanup.uID = NOTIFICATION_ICON_ID

    def _remove() -> None:
        try:
            _shell_notify(NIM_DELETE, ctypes.byref(cleanup))
        except Exception:  # noqa: BLE001
            pass

    timer = threading.Timer(12.0, _remove)
    timer.daemon = True
    timer.start()


class WindowsNotificationService:
    def __init__(
        self,
        call_on_ui: Callable[[Callable[[], Any]], Any],
        resolve_window: Callable[[Any], int],
    ) -> None:
        self._call_on_ui = call_on_ui
        self._resolve_window = resolve_window

    def send(self, title: str, body: str = "") -> None:
        def run() -> None:
            _show_balloon(self._resolve_window(None), title, body)

        self._call_on_ui(run)


# ---------------------------------------------------------------------------
# Single instance (named mutex + named pipe via multiprocessing.connection)
# ---------------------------------------------------------------------------

_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
_kernel32.CreateMutexW.restype = ctypes.c_void_p
_kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
_kernel32.CloseHandle.restype = wintypes.BOOL
ERROR_ALREADY_EXISTS = 183


class WindowsSingleInstanceService:
    def __init__(self) -> None:
        self._mutex: int | None = None
        self._listener: Any = None
        self._address: str | None = None

    @staticmethod
    def _pipe_name(app_id: str) -> str:
        safe = re.sub(r"[^A-Za-z0-9._-]+", "-", app_id).strip("-") or "pywing"
        return rf"\\.\pipe\pywing-{safe}"

    def acquire(self, app_id: str, on_second_instance: SecondInstanceCallback) -> bool:
        from multiprocessing.connection import Listener

        mutex_name = f"Local\\pywing-{re.sub(r'[^A-Za-z0-9._-]+', '-', app_id).strip('-') or 'pywing'}"
        handle = _kernel32.CreateMutexW(None, False, mutex_name)
        last_error = ctypes.get_last_error()
        if not handle:
            raise OSError(f"CreateMutexW failed: {last_error}")
        if last_error == ERROR_ALREADY_EXISTS:
            _kernel32.CloseHandle(handle)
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

        address = self._pipe_name(app_id)
        payload = json.dumps({"args": sys.argv[1:], "cwd": os.getcwd()}).encode("utf-8")
        deadline = time.time() + 2.0
        last_error: Exception | None = None
        while time.time() < deadline:
            try:
                with Client(address, family="AF_PIPE") as conn:
                    conn.send_bytes(payload)
                return
            except Exception as exc:  # noqa: BLE001 — primary may still be starting
                last_error = exc
                time.sleep(0.05)
        logger.warning("could not contact the running instance: %s", last_error)

    def _serve(self, listener: Any, callback: SecondInstanceCallback) -> None:
        while True:
            try:
                conn = listener.accept()
            except Exception:  # noqa: BLE001 — listener closed on release
                return
            try:
                raw = conn.recv_bytes()
                payload = json.loads(raw.decode("utf-8"))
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
            try:
                _kernel32.CloseHandle(ctypes.c_void_p(mutex))
            except Exception:  # noqa: BLE001
                pass


def create_windows_services(
    *,
    call_on_ui: Callable[[Callable[[], Any]], Any],
    resolve_window: Callable[[Any], int],
) -> PlatformServices:
    return PlatformServices(
        dialogs=WindowsDialogService(call_on_ui, resolve_window),
        clipboard=WindowsClipboardService(),
        notifications=WindowsNotificationService(call_on_ui, resolve_window),
        single_instance=WindowsSingleInstanceService(),
        global_shortcut=WindowsGlobalShortcutService(call_on_ui),
    )


__all__ = [
    "NotSupportedError",
    "create_windows_services",
]
