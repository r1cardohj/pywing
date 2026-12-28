from __future__ import annotations

import ctypes
import json
import time
from typing import Any

from pywing.platforms.win.native import NativeError
from pywing.ui.events import UiEvent
from pywing.ui.protocol import ABI_MAJOR, EventType

c = ctypes


class PnUiString(c.Structure):
    _fields_ = [("data", c.c_void_p), ("size", c.c_size_t)]


class PnUiError(c.Structure):
    _fields_ = [
        ("struct_size", c.c_uint32),
        ("code", c.c_int32),
        ("operation_index", c.c_uint32),
        ("message", c.c_char * 256),
    ]


class PnUiRect(c.Structure):
    _fields_ = [
        ("x", c.c_float),
        ("y", c.c_float),
        ("width", c.c_float),
        ("height", c.c_float),
    ]


class PnUiContextDesc(c.Structure):
    _fields_ = [
        ("struct_size", c.c_uint32),
        ("abi_major", c.c_uint32),
        ("native_window", c.c_void_p),
        ("renderer", c.c_int),
        ("width_px", c.c_uint32),
        ("height_px", c.c_uint32),
        ("scale", c.c_float),
    ]


class PnUiUpdateResult(c.Structure):
    _fields_ = [
        ("struct_size", c.c_uint32),
        ("change_flags", c.c_uint32),
        ("next_frame_ns", c.c_uint64),
    ]


class PnUiInputEvent(c.Structure):
    _fields_ = [
        ("struct_size", c.c_uint32),
        ("type", c.c_int),
        ("timestamp_ns", c.c_uint64),
        ("reserved", c.c_uint64),
        ("x", c.c_float),
        ("y", c.c_float),
        ("delta_x", c.c_float),
        ("delta_y", c.c_float),
        ("pointer_id", c.c_uint32),
        ("button", c.c_uint32),
        ("key", c.c_uint32),
        ("modifiers", c.c_uint32),
        ("text", PnUiString),
    ]


class PnUiFeedback(c.Structure):
    _fields_ = [
        ("struct_size", c.c_uint32),
        ("flags", c.c_uint32),
        ("next_frame_ns", c.c_uint64),
        ("cursor", c.c_uint32),
    ]


class PnUiLength(c.Structure):
    _fields_ = [("kind", c.c_uint32), ("value", c.c_float)]


class PnUiInsets(c.Structure):
    _fields_ = [
        ("left", c.c_float),
        ("top", c.c_float),
        ("right", c.c_float),
        ("bottom", c.c_float),
    ]


class PnUiColor(c.Structure):
    _fields_ = [
        ("r", c.c_float),
        ("g", c.c_float),
        ("b", c.c_float),
        ("a", c.c_float),
    ]


class PnUiValueData(c.Union):
    _fields_ = [
        ("boolean", c.c_int32),
        ("int32_value", c.c_int32),
        ("float64_value", c.c_double),
        ("enum_value", c.c_uint32),
        ("string", PnUiString),
        ("color", PnUiColor),
        ("length", PnUiLength),
        ("insets", PnUiInsets),
    ]


class PnUiValue(c.Structure):
    _fields_ = [("type", c.c_int), ("data", PnUiValueData)]


class PnUiEvent(c.Structure):
    _fields_ = [
        ("struct_size", c.c_uint32),
        ("type", c.c_int),
        ("node", c.c_uint64),
        ("sequence", c.c_uint64),
        ("detail", c.c_uint32),
        ("value", PnUiValue),
    ]


class PnUiFrameResult(c.Structure):
    _fields_ = [
        ("struct_size", c.c_uint32),
        ("flags", c.c_uint32),
        ("next_frame_ns", c.c_uint64),
    ]


class NativeUiContext:
    def __init__(self, dll: Any, handle: int) -> None:
        self._dll = dll
        self._handle = c.c_void_p(handle)

    @staticmethod
    def _error() -> PnUiError:
        return PnUiError(struct_size=c.sizeof(PnUiError))

    @staticmethod
    def _check(status: int, error: PnUiError, operation: str) -> None:
        if status >= 0:
            return
        message = error.message.decode("utf-8", errors="replace")
        detail = message or f"status {status}"
        if error.operation_index:
            detail = f"{detail} (operation {error.operation_index})"
        raise NativeError(f"{operation} failed: {detail}")

    def apply(self, operations: bytes) -> PnUiUpdateResult:
        buffer = c.create_string_buffer(operations)
        result = PnUiUpdateResult(struct_size=c.sizeof(PnUiUpdateResult))
        error = self._error()
        status = self._dll.pn_ui_apply(
            self._handle, buffer, len(operations), c.byref(result), c.byref(error)
        )
        self._check(status, error, "UI transaction")
        return result

    def resize(self, width: int, height: int, scale: float) -> None:
        error = self._error()
        status = self._dll.pn_ui_resize(
            self._handle, width, height, scale, c.byref(error)
        )
        self._check(status, error, "UI resize")

    def pointer(self, event_type: int, x: float, y: float, button: int = 0) -> PnUiFeedback:
        event = PnUiInputEvent(
            struct_size=c.sizeof(PnUiInputEvent),
            type=event_type,
            timestamp_ns=time.monotonic_ns(),
            x=x,
            y=y,
            button=button,
        )
        feedback = PnUiFeedback(struct_size=c.sizeof(PnUiFeedback))
        error = self._error()
        status = self._dll.pn_ui_input(
            self._handle, c.byref(event), c.byref(feedback), c.byref(error)
        )
        self._check(status, error, "UI input")
        return feedback

    def key(self, key: int, modifiers: int = 0, *, down: bool = True) -> PnUiFeedback:
        event = PnUiInputEvent(
            struct_size=c.sizeof(PnUiInputEvent),
            type=6 if down else 7,
            timestamp_ns=time.monotonic_ns(),
            key=key,
            modifiers=modifiers,
        )
        return self._send_input(event, "UI key input")

    def text(self, text: str) -> PnUiFeedback:
        encoded = text.encode("utf-8")
        buffer = c.create_string_buffer(encoded)
        event = PnUiInputEvent(
            struct_size=c.sizeof(PnUiInputEvent),
            type=8,
            timestamp_ns=time.monotonic_ns(),
            text=PnUiString(c.addressof(buffer), len(encoded)),
        )
        return self._send_input(event, "UI text input")

    def composition(self, text: str, cursor: int) -> PnUiFeedback:
        encoded = text.encode("utf-8")
        buffer = c.create_string_buffer(encoded)
        event = PnUiInputEvent(
            struct_size=c.sizeof(PnUiInputEvent),
            type=9,
            timestamp_ns=time.monotonic_ns(),
            key=cursor,
            text=PnUiString(c.addressof(buffer), len(encoded)),
        )
        return self._send_input(event, "UI composition input")

    def _send_input(self, event: PnUiInputEvent, operation: str) -> PnUiFeedback:
        feedback = PnUiFeedback(struct_size=c.sizeof(PnUiFeedback))
        error = self._error()
        status = self._dll.pn_ui_input(
            self._handle, c.byref(event), c.byref(feedback), c.byref(error)
        )
        self._check(status, error, operation)
        return feedback

    def focused_node(self) -> int:
        return int(self._dll.pn_ui_get_focused_node(self._handle))

    def next_event(self) -> UiEvent | None:
        pointer = c.POINTER(PnUiEvent)()
        status = self._dll.pn_ui_next_event(self._handle, c.byref(pointer))
        if status == 1:
            return None
        if status < 0:
            raise NativeError(f"UI event dequeue failed: status {status}")
        try:
            event = pointer.contents
            value = None
            if event.value.type == 5 and event.value.data.string.data:
                value = c.string_at(
                    event.value.data.string.data, event.value.data.string.size
                ).decode("utf-8")
            elif event.value.type in (2, 4):
                value = event.value.data.int32_value
            return UiEvent(
                type=EventType(event.type),
                node=event.node,
                sequence=event.sequence,
                detail=event.detail,
                value=value,
            )
        finally:
            self._dll.pn_ui_event_release(self._handle, pointer)

    def frame(self) -> PnUiFrameResult:
        result = PnUiFrameResult(struct_size=c.sizeof(PnUiFrameResult))
        error = self._error()
        status = self._dll.pn_ui_frame(
            self._handle, time.monotonic_ns(), c.byref(result), c.byref(error)
        )
        self._check(status, error, "UI frame")
        return result

    def node_bounds(self, node: int) -> dict[str, float]:
        bounds = PnUiRect()
        error = self._error()
        status = self._dll.pn_ui_get_node_bounds(
            self._handle, node, c.byref(bounds), c.byref(error)
        )
        self._check(status, error, "UI node bounds")
        return {
            "x": bounds.x,
            "y": bounds.y,
            "width": bounds.width,
            "height": bounds.height,
        }

    def caret_rect(self, node: int) -> dict[str, float]:
        rect = PnUiRect()
        error = self._error()
        status = self._dll.pn_ui_get_caret_rect(
            self._handle, node, c.byref(rect), c.byref(error)
        )
        self._check(status, error, "UI caret rect")
        return {
            "x": rect.x,
            "y": rect.y,
            "width": rect.width,
            "height": rect.height,
        }

    def snapshot(self) -> list[dict[str, Any]]:
        pointer = self._dll.pn_ui_snapshot_json(self._handle, 1)
        if not pointer:
            raise NativeError("UI snapshot failed")
        try:
            raw = c.string_at(pointer).decode("utf-8")
        finally:
            self._dll.pn_ui_free_buffer(pointer)
        data = json.loads(raw)
        return data if isinstance(data, list) else []

    def capture_png(self, path: str) -> None:
        error = self._error()
        status = self._dll.pn_ui_capture_png(self._handle, str(path), c.byref(error))
        self._check(status, error, "UI screenshot")

    def destroy(self) -> None:
        if self._handle:
            self._dll.pn_ui_destroy(self._handle)
            self._handle = c.c_void_p()


class NativeUi:
    def __init__(self, dll: Any) -> None:
        self.dll = dll
        self._declare()
        if dll.pn_ui_get_abi_major() != ABI_MAJOR:
            raise NativeError("pywing_native.dll native UI ABI version mismatch")

    def _declare(self) -> None:
        d = self.dll
        d.pn_ui_get_abi_major.argtypes = []
        d.pn_ui_get_abi_major.restype = c.c_uint32
        d.pn_ui_create.argtypes = [
            c.POINTER(PnUiContextDesc),
            c.POINTER(c.c_void_p),
            c.POINTER(PnUiError),
        ]
        d.pn_ui_create.restype = c.c_int32
        d.pn_ui_destroy.argtypes = [c.c_void_p]
        d.pn_ui_destroy.restype = None
        d.pn_ui_resize.argtypes = [
            c.c_void_p,
            c.c_uint32,
            c.c_uint32,
            c.c_float,
            c.POINTER(PnUiError),
        ]
        d.pn_ui_resize.restype = c.c_int32
        d.pn_ui_apply.argtypes = [
            c.c_void_p,
            c.c_void_p,
            c.c_size_t,
            c.POINTER(PnUiUpdateResult),
            c.POINTER(PnUiError),
        ]
        d.pn_ui_apply.restype = c.c_int32
        d.pn_ui_input.argtypes = [
            c.c_void_p,
            c.POINTER(PnUiInputEvent),
            c.POINTER(PnUiFeedback),
            c.POINTER(PnUiError),
        ]
        d.pn_ui_input.restype = c.c_int32
        d.pn_ui_next_event.argtypes = [
            c.c_void_p,
            c.POINTER(c.POINTER(PnUiEvent)),
        ]
        d.pn_ui_next_event.restype = c.c_int32
        d.pn_ui_event_release.argtypes = [c.c_void_p, c.POINTER(PnUiEvent)]
        d.pn_ui_event_release.restype = None
        d.pn_ui_frame.argtypes = [
            c.c_void_p,
            c.c_uint64,
            c.POINTER(PnUiFrameResult),
            c.POINTER(PnUiError),
        ]
        d.pn_ui_frame.restype = c.c_int32
        d.pn_ui_get_node_bounds.argtypes = [
            c.c_void_p,
            c.c_uint64,
            c.POINTER(PnUiRect),
            c.POINTER(PnUiError),
        ]
        d.pn_ui_get_node_bounds.restype = c.c_int32
        d.pn_ui_get_focused_node.argtypes = [c.c_void_p]
        d.pn_ui_get_focused_node.restype = c.c_uint64
        d.pn_ui_get_caret_rect.argtypes = [
            c.c_void_p,
            c.c_uint64,
            c.POINTER(PnUiRect),
            c.POINTER(PnUiError),
        ]
        d.pn_ui_get_caret_rect.restype = c.c_int32
        d.pn_ui_snapshot_json.argtypes = [c.c_void_p, c.c_int]
        d.pn_ui_snapshot_json.restype = c.c_void_p
        d.pn_ui_free_buffer.argtypes = [c.c_void_p]
        d.pn_ui_free_buffer.restype = None
        d.pn_ui_capture_png.argtypes = [
            c.c_void_p,
            c.c_wchar_p,
            c.POINTER(PnUiError),
        ]
        d.pn_ui_capture_png.restype = c.c_int32

    def create(self, hwnd: int, width: int, height: int, scale: float) -> NativeUiContext:
        desc = PnUiContextDesc(
            struct_size=c.sizeof(PnUiContextDesc),
            abi_major=ABI_MAJOR,
            native_window=hwnd,
            renderer=0,
            width_px=max(1, width),
            height_px=max(1, height),
            scale=scale,
        )
        handle = c.c_void_p()
        error = NativeUiContext._error()
        status = self.dll.pn_ui_create(c.byref(desc), c.byref(handle), c.byref(error))
        NativeUiContext._check(status, error, "UI context creation")
        return NativeUiContext(self.dll, handle.value or 0)
