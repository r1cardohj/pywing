"""Linux X11 global shortcut service using XGrabKey on a worker thread."""

from __future__ import annotations

import ctypes
import fcntl
import logging
import os
import queue
import select
import threading
from collections.abc import Callable
from ctypes import c_char_p, c_int, c_long, c_uint, c_ubyte, c_ulong, c_void_p
from typing import Any

from pywing.platforms.capabilities import (
    GlobalShortcutCallback,
    NotSupportedError,
)

logger = logging.getLogger("pywing.linux.shortcuts")

_X_KEY_PRESS = 2
_X_KEY_RELEASE = 3
_SHIFT_MASK = 1 << 0
_LOCK_MASK = 1 << 1
_CONTROL_MASK = 1 << 2
_MOD1_MASK = 1 << 3
_MOD2_MASK = 1 << 4
_MOD4_MASK = 1 << 6
_LOCK_COMBOS = (0, _LOCK_MASK, _MOD2_MASK, _LOCK_MASK | _MOD2_MASK)

_MODIFIERS = {
    "SHIFT": _SHIFT_MASK,
    "CTRL": _CONTROL_MASK,
    "CONTROL": _CONTROL_MASK,
    "CONTROLKEY": _CONTROL_MASK,
    "CMDORCTRL": _CONTROL_MASK,
    "COMMANDORCONTROL": _CONTROL_MASK,
    "COMMANDORCTRL": _CONTROL_MASK,
    "ALT": _MOD1_MASK,
    "OPTION": _MOD1_MASK,
    "SUPER": _MOD4_MASK,
    "META": _MOD4_MASK,
    "WIN": _MOD4_MASK,
    "WINDOWS": _MOD4_MASK,
}

_NAMED_KEYSYMS = {
    "SPACE": "space",
    "ENTER": "Return",
    "RETURN": "Return",
    "TAB": "Tab",
    "ESC": "Escape",
    "ESCAPE": "Escape",
    "BACKSPACE": "BackSpace",
    "BACK": "BackSpace",
    "DELETE": "Delete",
    "DEL": "Delete",
    "INSERT": "Insert",
    "INS": "Insert",
    "HOME": "Home",
    "END": "End",
    "PAGEUP": "Prior",
    "PGUP": "Prior",
    "PAGEDOWN": "Next",
    "PGDN": "Next",
    "LEFT": "Left",
    "RIGHT": "Right",
    "UP": "Up",
    "DOWN": "Down",
    "PRINTSCREEN": "Print",
    "PAUSE": "Pause",
    "CAPSLOCK": "Caps_Lock",
    ";": "semicolon",
    "=": "equal",
    ",": "comma",
    "-": "minus",
    ".": "period",
    "/": "slash",
    "`": "grave",
    "[": "bracketleft",
    "\\": "backslash",
    "]": "bracketright",
    "'": "apostrophe",
}


def parse_accelerator(accelerator: str) -> tuple[int, str]:
    """Parse an accelerator into (X11 modifier mask, keysym name)."""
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
    if upper in _NAMED_KEYSYMS:
        keysym = _NAMED_KEYSYMS[upper]
    elif len(key_token) == 1 and key_token.isalnum():
        keysym = key_token.lower()
    elif upper.startswith("F") and upper[1:].isdigit() and 1 <= int(upper[1:]) <= 24:
        keysym = upper
    else:
        raise ValueError(f"unknown key in accelerator: {key_token!r}")
    return modifiers, keysym


class _XKeyEvent(ctypes.Structure):
    _fields_ = [
        ("type", c_int),
        ("serial", c_ulong),
        ("send_event", c_int),
        ("display", c_void_p),
        ("window", c_ulong),
        ("root", c_ulong),
        ("subwindow", c_ulong),
        ("time", c_ulong),
        ("x", c_int),
        ("y", c_int),
        ("x_root", c_int),
        ("y_root", c_int),
        ("state", c_uint),
        ("keycode", c_uint),
        ("same_screen", c_int),
    ]


class _XEvent(ctypes.Union):
    _fields_ = [("type", c_int), ("xkey", _XKeyEvent), ("pad", c_long * 24)]


class _XErrorEvent(ctypes.Structure):
    _fields_ = [
        ("type", c_int),
        ("display", c_void_p),
        ("resourceid", c_ulong),
        ("serial", c_ulong),
        ("error_code", c_ubyte),
        ("request_code", c_ubyte),
        ("minor_code", c_ubyte),
    ]


_XErrorHandler = ctypes.CFUNCTYPE(c_int, c_void_p, c_void_p)
_x_error_code = 0
_x_error_handler = _XErrorHandler(lambda display, event: 0)


def _handle_x_error(display: int, event: int) -> int:
    global _x_error_code
    if event:
        error = ctypes.cast(event, ctypes.POINTER(_XErrorEvent)).contents
        _x_error_code = int(error.error_code)
    return 0


_x_error_handler = _XErrorHandler(_handle_x_error)
_libx11: Any | None = None


def _load_x11() -> Any:
    global _libx11
    if _libx11 is not None:
        return _libx11
    try:
        lib = ctypes.CDLL("libX11.so.6")
    except OSError as exc:
        raise NotSupportedError(
            "global shortcuts require X11 (libX11.so.6 not found)"
        ) from exc
    lib.XOpenDisplay.argtypes = [c_char_p]
    lib.XOpenDisplay.restype = c_void_p
    lib.XCloseDisplay.argtypes = [c_void_p]
    lib.XCloseDisplay.restype = c_int
    lib.XDefaultScreen.argtypes = [c_void_p]
    lib.XDefaultScreen.restype = c_int
    lib.XRootWindow.argtypes = [c_void_p, c_int]
    lib.XRootWindow.restype = c_ulong
    lib.XConnectionNumber.argtypes = [c_void_p]
    lib.XConnectionNumber.restype = c_int
    lib.XSelectInput.argtypes = [c_void_p, c_ulong, c_long]
    lib.XSelectInput.restype = c_int
    lib.XGrabKey.argtypes = [
        c_void_p,
        c_int,
        c_uint,
        c_ulong,
        c_int,
        c_int,
        c_int,
    ]
    lib.XGrabKey.restype = c_int
    lib.XUngrabKey.argtypes = [c_void_p, c_int, c_uint, c_ulong]
    lib.XUngrabKey.restype = c_int
    lib.XSync.argtypes = [c_void_p, c_int]
    lib.XSync.restype = c_int
    lib.XPending.argtypes = [c_void_p]
    lib.XPending.restype = c_int
    lib.XNextEvent.argtypes = [c_void_p, c_void_p]
    lib.XNextEvent.restype = c_int
    lib.XStringToKeysym.argtypes = [c_char_p]
    lib.XStringToKeysym.restype = c_ulong
    lib.XKeysymToKeycode.argtypes = [c_void_p, c_ulong]
    lib.XKeysymToKeycode.restype = c_ubyte
    lib.XSetErrorHandler.argtypes = [c_void_p]
    lib.XSetErrorHandler.restype = c_void_p
    _libx11 = lib
    return lib


class _Request:
    def __init__(self, action: str, *args: Any) -> None:
        self.action = action
        self.args = args
        self.done = threading.Event()
        self.result: Any = None
        self.error: BaseException | None = None


class LinuxGlobalShortcutService:
    def __init__(self) -> None:
        self._start_lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._queue: queue.Queue[_Request] | None = None
        self._wake_r = -1
        self._wake_w = -1
        self._ready = threading.Event()
        self._startup_error: BaseException | None = None
        self._display: Any = None
        self._root = 0
        self._by_shortcut: dict[str, tuple[int, int, str, list[int]]] = {}
        self._by_key: dict[tuple[int, int], str] = {}
        self._callbacks: dict[str, GlobalShortcutCallback] = {}

    def _ensure_worker(self) -> None:
        with self._start_lock:
            if self._thread is not None and self._thread.is_alive():
                return
            if os.environ.get("WAYLAND_DISPLAY") and not os.environ.get("DISPLAY"):
                raise NotSupportedError(
                    "global shortcuts are not supported on Wayland without X11"
                )
            request_queue: queue.Queue[_Request] = queue.Queue()
            wake_r, wake_w = os.pipe()
            # Drain loop uses a non-blocking read; a blocking pipe would hang
            # forever after the first wake byte and never process grabs.
            flags = fcntl.fcntl(wake_r, fcntl.F_GETFL)
            fcntl.fcntl(wake_r, fcntl.F_SETFL, flags | os.O_NONBLOCK)
            self._queue = request_queue
            self._wake_r = wake_r
            self._wake_w = wake_w
            self._ready.clear()
            self._startup_error = None
            thread = threading.Thread(
                target=self._worker,
                args=(request_queue, wake_r, wake_w),
                name="pywing-global-shortcuts",
                daemon=True,
            )
            self._thread = thread
            thread.start()
            if not self._ready.wait(5.0):
                raise NotSupportedError("global shortcut worker failed to start")
            if self._startup_error is not None:
                raise self._startup_error

    def _submit(self, action: str, *args: Any) -> Any:
        self._ensure_worker()
        request_queue = self._queue
        wake_w = self._wake_w
        if request_queue is None:
            raise RuntimeError("global shortcut service is not running")
        request = _Request(action, *args)
        request_queue.put(request)
        try:
            os.write(wake_w, b"x")
        except OSError:
            pass
        if not request.done.wait(5.0):
            raise RuntimeError("global shortcut request timed out")
        if request.error is not None:
            raise request.error
        return request.result

    def _trap_x_errors(self, lib: Any, display: Any, action: Callable[[], None]) -> int:
        global _x_error_code
        _x_error_code = 0
        previous = lib.XSetErrorHandler(
            ctypes.cast(_x_error_handler, c_void_p)
        )
        try:
            action()
            lib.XSync(display, 0)
            return _x_error_code
        finally:
            lib.XSetErrorHandler(previous)

    def _do_grab(
        self,
        lib: Any,
        display: Any,
        root: int,
        shortcut_id: str,
        accelerator: str,
        modifiers: int,
        keysym_name: str,
        callback: GlobalShortcutCallback,
    ) -> None:
        if shortcut_id in self._by_shortcut:
            raise ValueError(f"shortcut already registered: {shortcut_id!r}")
        keysym = lib.XStringToKeysym(keysym_name.encode("utf-8"))
        if not keysym:
            raise ValueError(f"unknown keysym for accelerator: {accelerator!r}")
        keycode = int(lib.XKeysymToKeycode(display, keysym))
        if not keycode:
            raise ValueError(f"unable to map accelerator to keycode: {accelerator!r}")
        if (keycode, modifiers) in self._by_key:
            raise ValueError(f"accelerator already registered: {accelerator!r}")
        grabs = [modifiers | extra for extra in _LOCK_COMBOS]

        def grab_all() -> None:
            for grab_modifiers in grabs:
                lib.XGrabKey(
                    display,
                    keycode,
                    grab_modifiers,
                    root,
                    1,  # owner_events
                    1,  # GrabModeAsync
                    1,  # GrabModeAsync
                )

        error = self._trap_x_errors(lib, display, grab_all)
        if error:
            for grab_modifiers in grabs:
                lib.XUngrabKey(display, keycode, grab_modifiers, root)
            lib.XSync(display, 0)
            raise OSError(
                f"XGrabKey failed for {accelerator!r} (X error {error})"
            )
        self._by_shortcut[shortcut_id] = (keycode, modifiers, accelerator, grabs)
        self._by_key[(keycode, modifiers)] = shortcut_id
        self._callbacks[shortcut_id] = callback

    def _do_ungrab(
        self, lib: Any, display: Any, root: int, shortcut_id: str
    ) -> bool:
        entry = self._by_shortcut.pop(shortcut_id, None)
        if entry is None:
            return False
        keycode, modifiers, _accelerator, grabs = entry
        self._by_key.pop((keycode, modifiers), None)
        self._callbacks.pop(shortcut_id, None)
        for grab_modifiers in grabs:
            lib.XUngrabKey(display, keycode, grab_modifiers, root)
        lib.XSync(display, 0)
        return True

    def _do_ungrab_all(self, lib: Any, display: Any, root: int) -> None:
        for keycode, _modifiers, _accelerator, grabs in self._by_shortcut.values():
            for grab_modifiers in grabs:
                lib.XUngrabKey(display, keycode, grab_modifiers, root)
        self._by_shortcut.clear()
        self._by_key.clear()
        self._callbacks.clear()
        lib.XSync(display, 0)

    def _dispatch_key_event(self, lib: Any, display: Any) -> None:
        while lib.XPending(display):
            event = _XEvent()
            lib.XNextEvent(display, ctypes.byref(event))
            if event.type == _X_KEY_PRESS:
                key_state = "Pressed"
            elif event.type == _X_KEY_RELEASE:
                key_state = "Released"
            else:
                continue
            keycode = int(event.xkey.keycode)
            modifiers = int(event.xkey.state) & ~(_LOCK_MASK | _MOD2_MASK)
            shortcut_id = self._by_key.get((keycode, modifiers))
            if shortcut_id is None:
                continue
            callback = self._callbacks.get(shortcut_id)
            if callback is None:
                continue
            try:
                callback(key_state)
            except Exception:  # noqa: BLE001
                logger.exception("global shortcut callback failed")

    def _worker(
        self,
        request_queue: queue.Queue[_Request],
        wake_r: int,
        wake_w: int,
    ) -> None:
        lib: Any | None = None
        display: Any | None = None
        try:
            lib = _load_x11()
            display = lib.XOpenDisplay(None)
            if not display:
                raise NotSupportedError(
                    "unable to open an X11 display for global shortcuts"
                )
            screen = int(lib.XDefaultScreen(display))
            root = int(lib.XRootWindow(display, screen))
            lib.XSelectInput(display, root, 1 | 2)  # KeyPressMask | KeyReleaseMask
            xfd = int(lib.XConnectionNumber(display))
            self._display = display
            self._root = root
        except BaseException as exc:  # noqa: BLE001
            self._startup_error = exc
            self._ready.set()
            if lib is not None and display:
                try:
                    lib.XCloseDisplay(display)
                except Exception:  # noqa: BLE001
                    pass
            return
        self._ready.set()
        try:
            while True:
                while True:
                    try:
                        request = request_queue.get_nowait()
                    except queue.Empty:
                        break
                    try:
                        if request.action == "grab":
                            self._do_grab(lib, display, root, *request.args)
                        elif request.action == "ungrab":
                            request.result = self._do_ungrab(
                                lib, display, root, *request.args
                            )
                        elif request.action == "ungrab_all":
                            self._do_ungrab_all(lib, display, root)
                    except BaseException as exc:  # noqa: BLE001
                        request.error = exc
                    finally:
                        request.done.set()
                try:
                    readable, _, _ = select.select([xfd, wake_r], [], [], 0.25)
                except (OSError, ValueError):
                    readable = []
                if xfd in readable:
                    try:
                        self._dispatch_key_event(lib, display)
                    except Exception:  # noqa: BLE001
                        logger.exception("failed to read X11 key events")
                if wake_r in readable:
                    try:
                        while os.read(wake_r, 1024):
                            pass
                    except (BlockingIOError, OSError):
                        pass
        finally:
            try:
                lib.XCloseDisplay(display)
            except Exception:  # noqa: BLE001
                pass
            self._display = None

    def register(
        self,
        shortcut_id: str,
        accelerator: str,
        callback: GlobalShortcutCallback,
    ) -> None:
        modifiers, keysym_name = parse_accelerator(accelerator)
        self._submit(
            "grab",
            shortcut_id,
            accelerator,
            modifiers,
            keysym_name,
            callback,
        )

    def unregister(self, shortcut_id: str) -> bool:
        if self._thread is None or not self._thread.is_alive():
            return False
        return bool(self._submit("ungrab", shortcut_id))

    def unregister_all(self) -> None:
        if self._thread is None or not self._thread.is_alive():
            return
        try:
            self._submit("ungrab_all")
        except RuntimeError:
            pass


__all__ = ["LinuxGlobalShortcutService", "parse_accelerator"]
