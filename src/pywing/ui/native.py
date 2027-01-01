"""Cross-platform ctypes bindings for the native UI engine (pn_ui C ABI).

Windows passes an ``HWND``; macOS passes an ``NSWindow*`` obtained with
``objc.pyobjc_id(window)``. The engine, transaction protocol and automation
semantics are identical on both platforms.
"""

from __future__ import annotations

import ctypes
import json
import time
from typing import Any

from pywing.ui.events import UiEvent
from pywing.ui.protocol import (
    ABI_MAJOR,
    Color,
    EventType,
    Insets,
    Length,
    LengthKind,
    Point,
    ValueType,
)
from pywing.ui.protocol import color as p_color

c = ctypes

POINTER_DOWN = 1
POINTER_MOVE = 2
POINTER_UP = 3
POINTER_CANCEL = 4
POINTER_LEAVE = 12
FOCUS_IN = 10
FOCUS_OUT = 11

FEEDBACK_HANDLED = 1 << 0
FEEDBACK_NEEDS_FRAME = 1 << 1
FEEDBACK_HAS_EVENTS = 1 << 2
FEEDBACK_CAPTURE_POINTER = 1 << 3
FEEDBACK_RELEASE_POINTER = 1 << 4

CURSOR_AUTO = 0
CURSOR_DEFAULT = 1
CURSOR_POINTER = 2
CURSOR_TEXT = 3
CURSOR_RESIZE_H = 4
CURSOR_RESIZE_V = 5

FEATURE_CLIPBOARD = 1 << 0
FEATURE_UNDO = 1 << 1
FEATURE_SCROLL = 1 << 2
FEATURE_SCROLL_DRAG = 1 << 3

VIEW_DRAW = 1
VIEW_RESIZE = 2
VIEW_POINTER_DOWN = 3
VIEW_POINTER_MOVE = 4
VIEW_POINTER_UP = 5
VIEW_POINTER_CANCEL = 6
VIEW_KEY_DOWN = 7
VIEW_KEY_UP = 8
VIEW_TEXT = 9
VIEW_COMPOSITION = 10
VIEW_WHEEL = 11

VIEW_CALLBACK = c.CFUNCTYPE(
    None,
    c.c_void_p,
    c.c_int32,
    c.c_float,
    c.c_float,
    c.c_float,
    c.c_float,
    c.c_uint32,
    c.c_uint32,
    c.c_void_p,
    c.c_size_t,
)


class NativeUiError(RuntimeError):
    """Raised when the native UI library is missing or a call fails."""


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


class PnUiPoint(c.Structure):
    _fields_ = [("x", c.c_float), ("y", c.c_float)]


class PnUiColor(c.Structure):
    _fields_ = [
        ("r", c.c_float),
        ("g", c.c_float),
        ("b", c.c_float),
        ("a", c.c_float),
    ]


class PnUiTheme(c.Structure):
    _fields_ = [
        ("struct_size", c.c_uint32),
        ("window_background", PnUiColor),
        ("surface_background", PnUiColor),
        ("input_background", PnUiColor),
        ("text_primary", PnUiColor),
        ("text_secondary", PnUiColor),
        ("accent", PnUiColor),
        ("border", PnUiColor),
        ("disabled_border", PnUiColor),
        ("selection_background", PnUiColor),
        ("scrollbar_thumb", PnUiColor),
        ("scrollbar_thumb_active", PnUiColor),
        ("focus_ring_width", c.c_float),
        ("border_width", c.c_float),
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
        ("point", PnUiPoint),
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
        if error.operation_index or status in (-2, -3):
            detail = f"{detail} (operation {error.operation_index})"
        raise NativeUiError(f"{operation} failed: {detail}")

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

    def focus(self, focused: bool) -> PnUiFeedback:
        event = PnUiInputEvent(
            struct_size=c.sizeof(PnUiInputEvent),
            type=FOCUS_IN if focused else FOCUS_OUT,
            timestamp_ns=time.monotonic_ns(),
        )
        return self._send_input(event, "UI focus input")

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

    def wheel(
        self, x: float, y: float, delta_x: float, delta_y: float, modifiers: int = 0
    ) -> PnUiFeedback:
        event = PnUiInputEvent(
            struct_size=c.sizeof(PnUiInputEvent),
            type=5,  # PN_INPUT_WHEEL
            timestamp_ns=time.monotonic_ns(),
            x=x,
            y=y,
            delta_x=delta_x,
            delta_y=delta_y,
            modifiers=modifiers,
        )
        return self._send_input(event, "UI wheel input")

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

    def features(self) -> int:
        fn = self._dll.pn_ui_get_features
        return int(fn()) if fn is not None else 0

    def focused_node(self) -> int:
        return int(self._dll.pn_ui_get_focused_node(self._handle))

    def focus_node(self, node: int) -> None:
        fn = getattr(self._dll, "pn_ui_focus_node", None)
        if fn is None:
            raise NativeUiError("native UI library does not support pn_ui_focus_node")
        error = self._error()
        status = fn(self._handle, node, c.byref(error))
        self._check(status, error, "UI focus node")
        self.request_redraw()

    def next_event(self) -> UiEvent | None:
        pointer = c.POINTER(PnUiEvent)()
        status = self._dll.pn_ui_next_event(self._handle, c.byref(pointer))
        if status == 1:
            return None
        if status < 0:
            raise NativeUiError(f"UI event dequeue failed: status {status}")
        try:
            event = pointer.contents
            return UiEvent(
                type=EventType(event.type),
                node=event.node,
                sequence=event.sequence,
                detail=event.detail,
                value=self._decode_value(event.value),
            )
        finally:
            self._dll.pn_ui_event_release(self._handle, pointer)

    @staticmethod
    def _decode_value(value: PnUiValue) -> Any:
        kind = value.type
        if kind == ValueType.NONE:
            return None
        if kind == ValueType.BOOL:
            return bool(value.data.boolean)
        if kind == ValueType.INT32:
            return value.data.int32_value
        if kind == ValueType.FLOAT64:
            return value.data.float64_value
        if kind == ValueType.ENUM:
            return value.data.enum_value
        if kind == ValueType.STRING:
            if not value.data.string.size:
                return ""
            if not value.data.string.data:
                return ""
            return c.string_at(value.data.string.data, value.data.string.size).decode(
                "utf-8", errors="replace"
            )
        if kind == ValueType.COLOR:
            raw = value.data.color
            return Color(raw.r, raw.g, raw.b, raw.a)
        if kind == ValueType.LENGTH:
            raw = value.data.length
            return Length(LengthKind(raw.kind), raw.value)
        if kind == ValueType.INSETS:
            raw = value.data.insets
            return Insets(raw.left, raw.top, raw.right, raw.bottom)
        if kind == ValueType.POINT:
            raw = value.data.point
            return Point(raw.x, raw.y)
        raise NativeUiError(f"unsupported native UI event value type: {kind}")

    def set_theme(self, theme: Any) -> bool:
        fn = getattr(self._dll, "pn_ui_set_theme", None)
        if fn is None:
            return False
        from pywing.ui.theme import set_current_theme

        set_current_theme(theme)

        def to_color(value: Any) -> PnUiColor:
            resolved = value if isinstance(value, Color) else p_color(value)
            return PnUiColor(resolved.r, resolved.g, resolved.b, resolved.a)

        native = PnUiTheme(
            struct_size=c.sizeof(PnUiTheme),
            window_background=to_color(theme.window_background),
            surface_background=to_color(theme.surface_background),
            input_background=to_color(theme.input_background),
            text_primary=to_color(theme.text_primary),
            text_secondary=to_color(theme.text_secondary),
            accent=to_color(theme.accent),
            border=to_color(theme.border),
            disabled_border=to_color(theme.disabled_border),
            selection_background=to_color(theme.selection_background),
            scrollbar_thumb=to_color(theme.scrollbar_thumb),
            scrollbar_thumb_active=to_color(theme.scrollbar_thumb_active),
            focus_ring_width=float(theme.focus_ring_width),
            border_width=float(theme.border_width),
        )
        status = fn(self._handle, c.byref(native))
        if status < 0:
            raise NativeUiError(f"UI set_theme failed: status {status}")
        return True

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
            raise NativeUiError("UI snapshot failed")
        try:
            raw = c.string_at(pointer).decode("utf-8")
        finally:
            self._dll.pn_ui_free_buffer(pointer)
        data = json.loads(raw)
        return data if isinstance(data, list) else []

    def capture_png(self, path: str) -> None:
        error = self._error()
        if self._dll.pn_ui_capture_png_utf8 is not None:
            status = self._dll.pn_ui_capture_png_utf8(
                self._handle, str(path).encode("utf-8"), c.byref(error)
            )
        else:
            status = self._dll.pn_ui_capture_png(
                self._handle, str(path), c.byref(error)
            )
        self._check(status, error, "UI screenshot")

    def set_view_callback(self, callback: Any, user_data: Any = None) -> None:
        if self._dll.pn_ui_set_view_callback is None:
            return
        fn = VIEW_CALLBACK() if callback is None else callback
        status = self._dll.pn_ui_set_view_callback(self._handle, fn, user_data)
        if status < 0:
            raise NativeUiError(f"UI view callback registration failed: status {status}")

    def request_redraw(self) -> None:
        if self._dll.pn_ui_request_redraw is None:
            return
        status = self._dll.pn_ui_request_redraw(self._handle)
        if status < 0:
            raise NativeUiError(f"UI redraw request failed: status {status}")

    def destroy(self) -> None:
        if self._handle:
            self._dll.pn_ui_destroy(self._handle)
            self._handle = c.c_void_p()


class _OptionalExports:
    """Return None instead of raising AttributeError for optional DLL exports."""

    _OPTIONAL = (
        "pn_ui_capture_png_utf8",
        "pn_ui_set_view_callback",
        "pn_ui_request_redraw",
        "pn_ui_get_features",
        "pn_ui_set_theme",
    )

    def __init__(self, dll: Any) -> None:
        self._dll = dll

    def __getattr__(self, name: str) -> Any:
        if name in self._OPTIONAL:
            return getattr(self._dll, name, None)
        return getattr(self._dll, name)


class NativeUi:
    def __init__(self, dll: Any) -> None:
        self.dll = _OptionalExports(dll)
        self._declare()
        if dll.pn_ui_get_abi_major() != ABI_MAJOR:
            raise NativeUiError("native UI ABI version mismatch")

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
        for name, argtypes in (
            ("pn_ui_capture_png_utf8", [c.c_void_p, c.c_char_p, c.POINTER(PnUiError)]),
            ("pn_ui_set_view_callback", [c.c_void_p, VIEW_CALLBACK, c.c_void_p]),
            ("pn_ui_request_redraw", [c.c_void_p]),
            ("pn_ui_get_features", []),
            ("pn_ui_set_theme", [c.c_void_p, c.POINTER(PnUiTheme)]),
            ("pn_ui_focus_node", [c.c_void_p, c.c_uint64, c.POINTER(PnUiError)]),
        ):
            fn = getattr(d, name, None)
            if fn is not None:
                fn.argtypes = argtypes
                fn.restype = c.c_int32

    def create(self, window: int, width: int, height: int, scale: float) -> NativeUiContext:
        desc = PnUiContextDesc(
            struct_size=c.sizeof(PnUiContextDesc),
            abi_major=ABI_MAJOR,
            native_window=window,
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


__all__ = [
    "CURSOR_AUTO",
    "CURSOR_DEFAULT",
    "CURSOR_POINTER",
    "CURSOR_TEXT",
    "CURSOR_RESIZE_H",
    "CURSOR_RESIZE_V",
    "FEATURE_CLIPBOARD",
    "FEATURE_SCROLL",
    "FEATURE_SCROLL_DRAG",
    "FEATURE_UNDO",
    "FEEDBACK_CAPTURE_POINTER",
    "FEEDBACK_HANDLED",
    "FEEDBACK_HAS_EVENTS",
    "FEEDBACK_NEEDS_FRAME",
    "FEEDBACK_RELEASE_POINTER",
    "NativeUi",
    "NativeUiContext",
    "NativeUiError",
    "POINTER_CANCEL",
    "POINTER_DOWN",
    "POINTER_MOVE",
    "POINTER_UP",
    "VIEW_CALLBACK",
    "VIEW_COMPOSITION",
    "VIEW_DRAW",
    "VIEW_KEY_DOWN",
    "VIEW_KEY_UP",
    "VIEW_POINTER_CANCEL",
    "VIEW_POINTER_DOWN",
    "VIEW_POINTER_MOVE",
    "VIEW_POINTER_UP",
    "VIEW_RESIZE",
    "VIEW_TEXT",
    "VIEW_WHEEL",
]
