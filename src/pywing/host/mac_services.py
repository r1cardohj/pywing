"""Platform services for the macOS C++ host via ``pn_host_*`` functions."""

from __future__ import annotations

import ctypes as c
import json
import logging
import threading
from collections.abc import Callable
from typing import Any

from pywing.host.context import load_host_library
from pywing.platforms.capabilities import (
    GlobalShortcutCallback,
    PlatformServices,
)
from pywing.platforms.mac.capabilities import MacSingleInstanceService
from pywing.platforms.mac.shortcuts import parse_accelerator

logger = logging.getLogger("pywing.host.mac_services")

DIALOG_OPEN_FILE = 1
DIALOG_OPEN_FILES = 2
DIALOG_SAVE_FILE = 3
DIALOG_PICK_DIRECTORY = 4

# Win32 virtual-key codes expected by the C++ host's win_vk_to_carbon helper.
_WIN32_VK = {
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
    ";": 0xBA,
}


def _win32_vk(accelerator: str) -> int:
    key_token = str(accelerator or "").split("+")[-1].strip().upper()
    if len(key_token) == 1 and key_token.isalnum():
        return ord(key_token)
    if key_token in _WIN32_VK:
        return _WIN32_VK[key_token]
    if (
        key_token.startswith("F")
        and key_token[1:].isdigit()
        and 1 <= int(key_token[1:]) <= 12
    ):
        return 0x70 + int(key_token[1:]) - 1
    raise ValueError(f"unknown key in accelerator: {key_token!r}")


def _bind_fn(dll: Any, name: str, argtypes: list[Any], restype: Any) -> Any:
    fn = getattr(dll, name, None)
    if fn is not None:
        try:
            fn.argtypes = argtypes
            fn.restype = restype
        except (AttributeError, TypeError):
            pass
    return fn


def _ensure_service_abi(dll: Any) -> Any:
    lib = dll if dll is not None else load_host_library()
    h = c.c_void_p
    _bind_fn(lib, "pn_host_clipboard_text", [h], c.c_void_p)
    _bind_fn(lib, "pn_host_set_clipboard_text", [h, c.c_char_p], c.c_int32)
    _bind_fn(lib, "pn_host_free_string", [h, c.c_void_p], None)
    _bind_fn(
        lib,
        "pn_host_dialog",
        [h, c.c_int, c.c_char_p, c.c_char_p, c.c_char_p, c.POINTER(c.c_void_p)],
        c.c_int32,
    )
    _bind_fn(lib, "pn_host_notification", [h, c.c_char_p, c.c_char_p], c.c_int32)
    _bind_fn(lib, "pn_host_register_hotkey", [h, c.c_int, c.c_int, c.c_int], c.c_int32)
    _bind_fn(lib, "pn_host_unregister_hotkey", [h, c.c_int], c.c_int32)
    return lib


def _read_and_free(lib: Any, host_ptr: int, out: c.c_void_p) -> str:
    try:
        if not out.value:
            return ""
        return c.string_at(out.value).decode("utf-8", errors="replace")
    finally:
        free_fn = getattr(lib, "pn_host_free_string", None)
        if free_fn is not None and out.value:
            free_fn(int(host_ptr), out)


class MacClipboardService:
    def __init__(self, host_ptr: int, dll: Any = None) -> None:
        self._host_ptr = int(host_ptr)
        self._dll = _ensure_service_abi(dll)

    def read_text(self) -> str:
        ptr = self._dll.pn_host_clipboard_text(self._host_ptr)
        if not ptr:
            return ""
        if isinstance(ptr, bytes):
            return ptr.decode("utf-8", errors="replace")
        try:
            return c.string_at(ptr).decode("utf-8", errors="replace")
        finally:
            self._dll.pn_host_free_string(self._host_ptr, ptr)

    def write_text(self, text: str) -> None:
        status = int(
            self._dll.pn_host_set_clipboard_text(
                self._host_ptr, str(text).encode("utf-8")
            )
        )
        if status < 0:
            raise RuntimeError(f"macOS set clipboard failed: status {status}")


class MacDialogService:
    def __init__(
        self,
        call_on_ui: Callable[[Callable[[], Any]], Any],
        resolve_window: Callable[[Any], int],
        host_ptr: int,
        dll: Any = None,
        resolve_host_ptr: Callable[[Any], int] | None = None,
    ) -> None:
        self._call_on_ui = call_on_ui
        self._resolve_window = resolve_window
        self._host_ptr = int(host_ptr)
        self._dll = _ensure_service_abi(dll)
        self._resolve_host_ptr = resolve_host_ptr

    def _dialog_host_ptr(self, window: Any) -> int:
        if window is None:
            return self._host_ptr
        hwnd = self._resolve_window(window)
        if self._resolve_host_ptr is not None:
            try:
                resolved = int(self._resolve_host_ptr(hwnd) or 0)
                if resolved:
                    return resolved
            except Exception:  # noqa: BLE001
                pass
        return self._host_ptr

    def _run(
        self,
        kind: int,
        window: Any,
        title: str | None,
        default_path: str | None,
        filters: list[dict[str, Any]] | None,
    ) -> Any:
        def run() -> Any:
            host_ptr = self._dialog_host_ptr(window)
            out = c.c_void_p()
            status = int(
                self._dll.pn_host_dialog(
                    int(host_ptr),
                    int(kind),
                    str(title or "").encode("utf-8"),
                    str(default_path or "").encode("utf-8"),
                    json.dumps(filters or [], ensure_ascii=False).encode("utf-8"),
                    c.byref(out),
                )
                or 0
            )
            raw = _read_and_free(self._dll, host_ptr, out)
            if status < 0 or not raw.strip():
                if status < 0:
                    logger.debug("macOS dialog kind %s returned status %s", kind, status)
                return None
            try:
                return json.loads(raw)
            except json.JSONDecodeError:
                return raw

        return self._call_on_ui(run)

    @staticmethod
    def _as_path(value: Any) -> str | None:
        if value is None:
            return None
        if isinstance(value, str):
            return value or None
        return None

    def open_file(
        self,
        *,
        window: Any = None,
        title: str | None = None,
        default_path: str | None = None,
        filters: list[dict[str, Any]] | None = None,
    ) -> str | None:
        value = self._run(
            DIALOG_OPEN_FILE, window, title, default_path, filters
        )
        if isinstance(value, list):
            return self._as_path(value[0]) if value else None
        return self._as_path(value)

    def open_files(
        self,
        *,
        window: Any = None,
        title: str | None = None,
        default_path: str | None = None,
        filters: list[dict[str, Any]] | None = None,
    ) -> list[str]:
        value = self._run(
            DIALOG_OPEN_FILES, window, title, default_path, filters
        )
        if isinstance(value, list):
            return [str(item) for item in value if item]
        path = self._as_path(value)
        return [path] if path else []

    def save_file(
        self,
        *,
        window: Any = None,
        title: str | None = None,
        default_path: str | None = None,
        filters: list[dict[str, Any]] | None = None,
    ) -> str | None:
        value = self._run(
            DIALOG_SAVE_FILE, window, title, default_path, filters
        )
        if isinstance(value, list):
            return self._as_path(value[0]) if value else None
        return self._as_path(value)

    def pick_directory(
        self,
        *,
        window: Any = None,
        title: str | None = None,
        default_path: str | None = None,
    ) -> str | None:
        value = self._run(
            DIALOG_PICK_DIRECTORY, window, title, default_path, None
        )
        return self._as_path(value)


class MacNotificationService:
    def __init__(self, host_ptr: int, dll: Any = None) -> None:
        self._host_ptr = int(host_ptr)
        self._dll = _ensure_service_abi(dll)

    def send(self, title: str, body: str = "") -> None:
        status = int(
            self._dll.pn_host_notification(
                self._host_ptr,
                str(title or "").encode("utf-8"),
                str(body or "").encode("utf-8"),
            )
        )
        if status < 0:
            raise RuntimeError(f"macOS notification failed: status {status}")


class MacGlobalShortcutService:
    """Global shortcuts registered through ``pn_host_register_hotkey``.

    Modifiers use Carbon flags from ``platforms.mac.shortcuts.parse_accelerator``
    and key codes use Win32 VK values converted by the C++ ``win_vk_to_carbon``
    helper. Hotkey events carry positive id for Pressed and negative for Released.
    """

    def __init__(self, host_ptr: int, dll: Any = None) -> None:
        self._host_ptr = int(host_ptr)
        self._dll = _ensure_service_abi(dll)
        self._by_shortcut: dict[str, int] = {}
        self._callbacks: dict[int, GlobalShortcutCallback] = {}
        self._pressed: set[int] = set()
        self._next_id = 1
        self._lock = threading.RLock()

    @property
    def has_pressed(self) -> bool:
        with self._lock:
            return bool(self._pressed)

    def _allocate_id(self) -> int:
        for _ in range(0x7FFFFFFE):
            candidate = self._next_id
            self._next_id = (
                candidate + 1 if candidate < 0x7FFFFFFF else 1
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
        modifiers, _ = parse_accelerator(accelerator)
        vk = _win32_vk(accelerator)
        with self._lock:
            if shortcut_id in self._by_shortcut:
                raise ValueError(f"shortcut already registered: {shortcut_id!r}")
            hotkey_id = self._allocate_id()
            status = int(
                self._dll.pn_host_register_hotkey(
                    self._host_ptr, hotkey_id, modifiers, vk
                )
                or 0
            )
            if status < 0:
                raise OSError(
                    f"macOS RegisterEventHotKey failed for {accelerator!r} "
                    f"(status {status})"
                )
            self._by_shortcut[shortcut_id] = hotkey_id
            self._callbacks[hotkey_id] = callback

    def handle_hotkey_event(self, hotkey_id: int) -> None:
        raw_id = int(hotkey_id)
        numeric_id = abs(raw_id)
        if not numeric_id:
            return
        with self._lock:
            callback = self._callbacks.get(numeric_id)
            if callback is None:
                return
            if raw_id > 0:
                if numeric_id in self._pressed:
                    return
                self._pressed.add(numeric_id)
                state = "Pressed"
            else:
                self._pressed.discard(numeric_id)
                state = "Released"
        try:
            callback(state)
        except Exception:  # noqa: BLE001
            logger.exception("global shortcut callback failed")

    def poll_released(self) -> None:
        # Release events are delivered explicitly by the C++ Carbon hotkey handler.
        return None

    def unregister(self, shortcut_id: str) -> bool:
        with self._lock:
            hotkey_id = self._by_shortcut.pop(shortcut_id, None)
            if hotkey_id is None:
                return False
            self._callbacks.pop(hotkey_id, None)
            self._pressed.discard(hotkey_id)
        self._dll.pn_host_unregister_hotkey(self._host_ptr, hotkey_id)
        return True

    def unregister_all(self) -> None:
        with self._lock:
            ids = list(self._by_shortcut.values())
            self._by_shortcut.clear()
            self._callbacks.clear()
            self._pressed.clear()
        for hotkey_id in ids:
            try:
                self._dll.pn_host_unregister_hotkey(self._host_ptr, hotkey_id)
            except Exception:  # noqa: BLE001
                pass


MacHostSingleInstanceService = MacSingleInstanceService


def create_mac_host_services(
    *,
    call_on_ui: Callable[[Callable[[], Any]], Any],
    resolve_window: Callable[[Any], int],
    host_ptr: int = 0,
    dll: Any = None,
    resolve_host_ptr: Callable[[Any], int] | None = None,
) -> PlatformServices:
    return PlatformServices(
        dialogs=MacDialogService(
            call_on_ui,
            resolve_window,
            host_ptr,
            dll=dll,
            resolve_host_ptr=resolve_host_ptr,
        ),
        clipboard=MacClipboardService(host_ptr, dll=dll),
        notifications=MacNotificationService(host_ptr, dll=dll),
        single_instance=MacSingleInstanceService(),
        global_shortcut=(
            MacGlobalShortcutService(host_ptr, dll=dll) if host_ptr else None
        ),
    )


create_host_services = create_mac_host_services

__all__ = [
    "MacClipboardService",
    "MacDialogService",
    "MacGlobalShortcutService",
    "MacHostSingleInstanceService",
    "MacNotificationService",
    "create_host_services",
    "create_mac_host_services",
]
