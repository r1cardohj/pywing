"""macOS global shortcut service backed by Carbon RegisterEventHotKey."""

from __future__ import annotations

import ctypes
import logging
from collections.abc import Callable
from ctypes import c_int32, c_long, c_uint32, c_ulong, c_void_p
from typing import Any

from pywing.platforms.capabilities import (
    GlobalShortcutCallback,
    NotSupportedError,
)

logger = logging.getLogger("pywing.mac.shortcuts")


def _fourcc(text: str) -> int:
    if len(text) != 4:
        raise ValueError("fourcc requires exactly four characters")
    value = 0
    for ch in text:
        value = (value << 8) | ord(ch)
    return value


K_EVENT_CLASS_KEYBOARD = _fourcc("keyb")
K_EVENT_HOTKEY_PRESSED = 5
K_EVENT_HOTKEY_RELEASED = 6
K_EVENT_PARAM_DIRECT_OBJECT = _fourcc("----")
TYPE_EVENT_HOTKEY_ID = _fourcc("hkid")
PYWING_HOTKEY_SIGNATURE = _fourcc("PYWG")

CMD_KEY = 0x0100
SHIFT_KEY = 0x0200
OPTION_KEY = 0x0800
CONTROL_KEY = 0x1000

_MODIFIERS = {
    "CMD": CMD_KEY,
    "COMMAND": CMD_KEY,
    "SUPER": CMD_KEY,
    "META": CMD_KEY,
    "WIN": CMD_KEY,
    "CMDORCTRL": CMD_KEY,
    "COMMANDORCONTROL": CMD_KEY,
    "COMMANDORCTRL": CMD_KEY,
    "CTRL": CONTROL_KEY,
    "CONTROL": CONTROL_KEY,
    "ALT": OPTION_KEY,
    "OPTION": OPTION_KEY,
    "SHIFT": SHIFT_KEY,
}

# Virtual key codes for the US layout (Carbon key codes).
_NAMED_KEYS = {
    "A": 0,
    "S": 1,
    "D": 2,
    "F": 3,
    "H": 4,
    "G": 5,
    "Z": 6,
    "X": 7,
    "C": 8,
    "V": 9,
    "B": 11,
    "Q": 12,
    "W": 13,
    "E": 14,
    "R": 15,
    "Y": 16,
    "T": 17,
    "1": 18,
    "2": 19,
    "3": 20,
    "4": 21,
    "6": 22,
    "5": 23,
    "=": 24,
    "9": 25,
    "7": 26,
    "-": 27,
    "8": 28,
    "0": 29,
    "]": 30,
    "O": 31,
    "U": 32,
    "[": 33,
    "I": 34,
    "P": 35,
    "RETURN": 36,
    "ENTER": 36,
    "L": 37,
    "J": 38,
    "'": 39,
    "K": 40,
    ";": 41,
    "\\": 42,
    ",": 43,
    "/": 44,
    "N": 45,
    "M": 46,
    ".": 47,
    "TAB": 48,
    "SPACE": 49,
    "`": 50,
    "BACKSPACE": 51,
    "BACK": 51,
    "ESC": 53,
    "ESCAPE": 53,
    "F1": 122,
    "F2": 120,
    "F3": 99,
    "F4": 118,
    "F5": 96,
    "F6": 97,
    "F7": 98,
    "F8": 100,
    "F9": 101,
    "F10": 109,
    "F11": 103,
    "F12": 111,
    "HOME": 115,
    "PAGEUP": 116,
    "PGUP": 116,
    "DELETE": 117,
    "DEL": 117,
    "END": 119,
    "PAGEDOWN": 121,
    "PGDN": 121,
    "LEFT": 123,
    "RIGHT": 124,
    "DOWN": 125,
    "UP": 126,
}


def parse_accelerator(accelerator: str) -> tuple[int, int]:
    """Parse an accelerator into (Carbon modifiers, virtual key code)."""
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
    keycode = _NAMED_KEYS.get(upper)
    if keycode is None:
        raise ValueError(f"unknown key in accelerator: {key_token!r}")
    return modifiers, keycode


class _EventTypeSpec(ctypes.Structure):
    _fields_ = [("eventClass", c_uint32), ("eventKind", c_uint32)]


class _EventHotKeyID(ctypes.Structure):
    _fields_ = [("signature", c_uint32), ("id", c_uint32)]


_EventHandlerProc = ctypes.CFUNCTYPE(c_int32, c_void_p, c_void_p, c_void_p)


class _Carbon:
    """Lazy ctypes bindings for Carbon's hotkey Event Manager API."""

    def __init__(self) -> None:
        path = "/System/Library/Frameworks/Carbon.framework/Carbon"
        try:
            self.lib = ctypes.CDLL(path)
        except OSError as exc:
            raise NotSupportedError(
                "Carbon framework is unavailable for global shortcuts"
            ) from exc

        lib = self.lib
        lib.GetApplicationEventTarget.argtypes = []
        lib.GetApplicationEventTarget.restype = c_void_p
        lib.InstallEventHandler.argtypes = [
            c_void_p,
            _EventHandlerProc,
            c_ulong,
            ctypes.POINTER(_EventTypeSpec),
            c_void_p,
            ctypes.POINTER(c_void_p),
        ]
        lib.InstallEventHandler.restype = c_int32
        lib.RegisterEventHotKey.argtypes = [
            c_uint32,
            c_uint32,
            _EventHotKeyID,
            c_void_p,
            c_uint32,
            ctypes.POINTER(c_void_p),
        ]
        lib.RegisterEventHotKey.restype = c_int32
        lib.UnregisterEventHotKey.argtypes = [c_void_p]
        lib.UnregisterEventHotKey.restype = c_int32
        lib.GetEventParameter.argtypes = [
            c_void_p,
            c_uint32,
            c_uint32,
            c_void_p,
            c_ulong,
            c_void_p,
            c_void_p,
        ]
        lib.GetEventParameter.restype = c_int32


class MacGlobalShortcutService:
    def __init__(
        self,
        call_on_main: Callable[[Callable[[], Any]], Any],
    ) -> None:
        self._call_on_main = call_on_main
        self._carbon: _Carbon | None = None
        self._target: int | None = None
        self._handler_refs: list[c_void_p] = []
        self._handler_procs: list[_EventHandlerProc] = []
        self._event_types: list[_EventTypeSpec] = []
        self._next_id = 1
        self._refs: dict[str, tuple[c_void_p, int, str]] = {}
        self._callbacks: dict[int, GlobalShortcutCallback] = {}

    def _ensure_handler(self) -> _Carbon:
        if self._carbon is not None:
            return self._carbon
        carbon = _Carbon()
        target = carbon.lib.GetApplicationEventTarget()
        if not target:
            raise NotSupportedError("macOS application event target unavailable")
        for kind, state in (
            (K_EVENT_HOTKEY_PRESSED, "Pressed"),
            (K_EVENT_HOTKEY_RELEASED, "Released"),
        ):
            proc = _EventHandlerProc(
                lambda _call_ref, event, _user_data, st=state: self._dispatch_hotkey(
                    event, st
                )
            )
            event_type = _EventTypeSpec(K_EVENT_CLASS_KEYBOARD, kind)
            handler_ref = c_void_p()
            status = carbon.lib.InstallEventHandler(
                target,
                proc,
                1,
                ctypes.byref(event_type),
                None,
                ctypes.byref(handler_ref),
            )
            if status != 0:
                raise OSError(f"InstallEventHandler failed (OSStatus {status})")
            self._handler_procs.append(proc)
            self._event_types.append(event_type)
            self._handler_refs.append(handler_ref)
        self._target = int(target)
        self._carbon = carbon
        return carbon

    def _dispatch_hotkey(self, event: int, state: str) -> int:
        carbon = self._carbon
        if carbon is None:
            return 0
        hotkey_id = _EventHotKeyID()
        status = carbon.lib.GetEventParameter(
            event,
            K_EVENT_PARAM_DIRECT_OBJECT,
            TYPE_EVENT_HOTKEY_ID,
            None,
            ctypes.sizeof(hotkey_id),
            None,
            ctypes.byref(hotkey_id),
        )
        if status == 0 and hotkey_id.signature == PYWING_HOTKEY_SIGNATURE:
            callback = self._callbacks.get(int(hotkey_id.id))
            if callback is not None:
                try:
                    callback(state)
                except Exception:  # noqa: BLE001
                    logger.exception("global shortcut callback failed")
        return 0

    def _allocate_id(self) -> int:
        for _ in range(0xFFFFFFFE):
            candidate = self._next_id
            self._next_id = candidate + 1 if candidate < 0xFFFFFFFF else 1
            if candidate not in self._callbacks:
                return candidate
        raise RuntimeError("too many global shortcuts registered")

    def register(
        self,
        shortcut_id: str,
        accelerator: str,
        callback: GlobalShortcutCallback,
    ) -> None:
        modifiers, keycode = parse_accelerator(accelerator)

        def run() -> None:
            carbon = self._ensure_handler()
            if shortcut_id in self._refs:
                raise ValueError(f"shortcut already registered: {shortcut_id!r}")
            hotkey_number = self._allocate_id()
            hotkey_id = _EventHotKeyID(
                PYWING_HOTKEY_SIGNATURE, hotkey_number
            )
            ref = c_void_p()
            status = carbon.lib.RegisterEventHotKey(
                keycode,
                modifiers,
                hotkey_id,
                ctypes.c_void_p(self._target),
                0,
                ctypes.byref(ref),
            )
            if status != 0:
                raise OSError(
                    f"RegisterEventHotKey failed for {accelerator!r} "
                    f"(OSStatus {status})"
                )
            self._refs[shortcut_id] = (ref, hotkey_number, accelerator)
            self._callbacks[hotkey_number] = callback

        self._call_on_main(run)

    def unregister(self, shortcut_id: str) -> bool:
        def run() -> bool:
            entry = self._refs.pop(shortcut_id, None)
            if entry is None:
                return False
            ref, hotkey_number, _accelerator = entry
            self._callbacks.pop(hotkey_number, None)
            carbon = self._carbon
            if carbon is not None:
                carbon.lib.UnregisterEventHotKey(ref)
            return True

        return bool(self._call_on_main(run))

    def unregister_all(self) -> None:
        if not self._refs:
            return

        def run() -> None:
            carbon = self._carbon
            for ref, hotkey_number, _accelerator in self._refs.values():
                self._callbacks.pop(hotkey_number, None)
                if carbon is not None:
                    carbon.lib.UnregisterEventHotKey(ref)
            self._refs.clear()

        try:
            self._call_on_main(run)
        except RuntimeError:
            self._refs.clear()
            self._callbacks.clear()


__all__ = ["MacGlobalShortcutService", "parse_accelerator"]
