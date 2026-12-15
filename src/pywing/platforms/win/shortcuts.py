"""Windows global shortcut service backed by RegisterHotKey."""

from __future__ import annotations

import ctypes
import logging
import uuid
from collections.abc import Callable
from ctypes import wintypes
from typing import Any

import win32api
import win32con
import win32gui

from pywing.platforms.capabilities import GlobalShortcutCallback

logger = logging.getLogger("pywing.win.shortcuts")

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_register_hotkey = _user32.RegisterHotKey
_register_hotkey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
_register_hotkey.restype = wintypes.BOOL
_unregister_hotkey = _user32.UnregisterHotKey
_unregister_hotkey.argtypes = [wintypes.HWND, ctypes.c_int]
_unregister_hotkey.restype = wintypes.BOOL
_get_async_key_state = _user32.GetAsyncKeyState
_get_async_key_state.argtypes = [ctypes.c_int]
_get_async_key_state.restype = ctypes.c_short
_set_timer = _user32.SetTimer
_set_timer.argtypes = [wintypes.HWND, ctypes.c_size_t, wintypes.UINT, ctypes.c_void_p]
_set_timer.restype = ctypes.c_size_t
_kill_timer = _user32.KillTimer
_kill_timer.argtypes = [wintypes.HWND, ctypes.c_size_t]
_kill_timer.restype = wintypes.BOOL

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000
_RELEASE_POLL_MS = 50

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
    """Parse ``Ctrl+Shift+Space`` style strings into (modifiers, virtual key)."""
    tokens = [part.strip() for part in str(accelerator or "").split("+") if part.strip()]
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
    elif upper.startswith("F") and upper[1:].isdigit() and 1 <= int(upper[1:]) <= 24:
        vk = 0x70 + int(upper[1:]) - 1
    else:
        raise ValueError(f"unknown key in accelerator: {key_token!r}")
    return modifiers, vk


class WindowsGlobalShortcutService:
    def __init__(self, call_on_ui: Callable[[Callable[[], Any]], Any]) -> None:
        self._call_on_ui = call_on_ui
        self._class_name = f"pywing_hotkeys_{uuid.uuid4().hex}"
        self._hwnd = 0
        self._next_id = 1
        self._timer_id = 1
        self._timer_active = False
        self._wndproc = self._handle_message
        self._by_shortcut: dict[str, tuple[int, str]] = {}
        self._callbacks: dict[int, GlobalShortcutCallback] = {}
        self._vks: dict[int, int] = {}
        self._pressed: set[int] = set()

    def _handle_message(self, hwnd: int, msg: int, wparam: int, lparam: int) -> int:
        if msg == win32con.WM_HOTKEY:
            hotkey_id = int(wparam)
            callback = self._callbacks.get(hotkey_id)
            if callback is not None and hotkey_id not in self._pressed:
                self._pressed.add(hotkey_id)
                self._ensure_timer(hwnd)
                try:
                    callback("Pressed")
                except Exception:  # noqa: BLE001 — one listener must not kill the loop
                    logger.exception("global shortcut callback failed")
            return 0
        if msg == win32con.WM_TIMER and int(wparam) == self._timer_id:
            self._poll_released(hwnd)
            return 0
        return win32gui.DefWindowProc(hwnd, msg, wparam, lparam)

    def _ensure_timer(self, hwnd: int) -> None:
        if self._timer_active:
            return
        timer = _set_timer(hwnd, self._timer_id, _RELEASE_POLL_MS, None)
        if not timer:
            error = ctypes.get_last_error()
            logger.warning("could not start global shortcut release timer: %s", error)
            return
        self._timer_active = True

    def _stop_timer(self, hwnd: int) -> None:
        if not self._timer_active:
            return
        if hwnd and win32gui.IsWindow(hwnd):
            _kill_timer(hwnd, self._timer_id)
        self._timer_active = False

    def _poll_released(self, hwnd: int) -> None:
        for hotkey_id in list(self._pressed):
            vk = self._vks.get(hotkey_id)
            if vk is not None and (_get_async_key_state(vk) & 0x8000):
                continue
            self._pressed.discard(hotkey_id)
            callback = self._callbacks.get(hotkey_id)
            if callback is not None:
                try:
                    callback("Released")
                except Exception:  # noqa: BLE001
                    logger.exception("global shortcut callback failed")
        if not self._pressed:
            self._stop_timer(hwnd)

    def _ensure_window(self) -> int:
        if self._hwnd and win32gui.IsWindow(self._hwnd):
            return self._hwnd
        hinstance = win32api.GetModuleHandle(None)
        wc = win32gui.WNDCLASS()
        wc.hInstance = hinstance
        wc.lpszClassName = self._class_name
        wc.lpfnWndProc = self._wndproc
        try:
            win32gui.RegisterClass(wc)
        except win32gui.error:
            pass
        hwnd = win32gui.CreateWindowEx(
            0,
            self._class_name,
            "pywing global shortcuts",
            0,
            0,
            0,
            0,
            0,
            win32con.HWND_MESSAGE,
            0,
            hinstance,
            None,
        )
        if not hwnd:
            raise OSError("failed to create hidden hotkey window")
        self._hwnd = int(hwnd)
        return self._hwnd

    def _allocate_id(self) -> int:
        for _ in range(0xBFFE):
            candidate = self._next_id
            self._next_id = candidate + 1 if candidate < 0xBFFF else 1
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

        def run() -> None:
            hwnd = self._ensure_window()
            if shortcut_id in self._by_shortcut:
                raise ValueError(f"shortcut already registered: {shortcut_id!r}")
            hotkey_id = self._allocate_id()
            if not _register_hotkey(
                hwnd, hotkey_id, modifiers | MOD_NOREPEAT, vk
            ):
                error = ctypes.get_last_error()
                raise OSError(
                    f"RegisterHotKey failed for {accelerator!r} (error {error})"
                )
            self._by_shortcut[shortcut_id] = (hotkey_id, accelerator)
            self._callbacks[hotkey_id] = callback
            self._vks[hotkey_id] = vk

        self._call_on_ui(run)

    def _discard_hotkey(self, hotkey_id: int) -> None:
        self._callbacks.pop(hotkey_id, None)
        self._vks.pop(hotkey_id, None)
        self._pressed.discard(hotkey_id)
        if not self._pressed and self._hwnd:
            self._stop_timer(self._hwnd)

    def unregister(self, shortcut_id: str) -> bool:
        def run() -> bool:
            entry = self._by_shortcut.pop(shortcut_id, None)
            if entry is None:
                return False
            hotkey_id, _accelerator = entry
            if self._hwnd and win32gui.IsWindow(self._hwnd):
                _unregister_hotkey(self._hwnd, hotkey_id)
            self._discard_hotkey(hotkey_id)
            return True

        return bool(self._call_on_ui(run))

    def unregister_all(self) -> None:
        if not self._by_shortcut:
            return

        def run() -> None:
            hwnd = self._hwnd
            for hotkey_id, _accelerator in self._by_shortcut.values():
                if hwnd and win32gui.IsWindow(hwnd):
                    _unregister_hotkey(hwnd, hotkey_id)
            self._by_shortcut.clear()
            self._callbacks.clear()
            self._vks.clear()
            self._pressed.clear()
            self._stop_timer(hwnd)

        try:
            self._call_on_ui(run)
        except RuntimeError:
            # The host window is already gone during shutdown; hotkeys are
            # released when the UI thread/process exits.
            self._by_shortcut.clear()
            self._callbacks.clear()
            self._vks.clear()
            self._pressed.clear()
            self._timer_active = False


__all__ = ["WindowsGlobalShortcutService", "parse_accelerator"]
