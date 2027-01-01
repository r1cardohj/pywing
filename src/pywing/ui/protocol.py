from __future__ import annotations

import struct
from dataclasses import dataclass
from enum import IntEnum
from typing import Any

ABI_MAJOR = 1
# Must match PN_UI_PROTOCOL_VERSION in native/include/pn_ui.h.
PROTOCOL_VERSION = 2
ROOT_ID = 1


class NodeKind(IntEnum):
    COLUMN = 1
    TEXT = 2
    BUTTON = 3
    TEXT_INPUT = 4
    SCROLL = 5
    FRAGMENT = 6
    ICON = 7
    IMAGE = 8
    RICH_TEXT = 9
    PROGRESS = 10
    SLIDER = 11


class OpCode(IntEnum):
    CREATE_NODE = 1
    DESTROY_NODE = 2
    SET_ROOT_CHILD = 3
    SET_CHILDREN = 4
    SET_PROPERTY = 5
    CLEAR_PROPERTY = 6
    SET_EVENT_MASK = 7


class ValueType(IntEnum):
    NONE = 0
    BOOL = 1
    INT32 = 2
    FLOAT64 = 3
    ENUM = 4
    STRING = 5
    COLOR = 6
    LENGTH = 7
    INSETS = 8
    POINT = 9


class LengthKind(IntEnum):
    AUTO = 0
    POINTS = 1
    PERCENT = 2
    FILL = 3
    CONTENT = 4


class EventType(IntEnum):
    CLICK = 1
    CHANGE = 2
    SUBMIT = 3
    FOCUS_CHANGED = 4
    KEY = 5
    POINTER = 6
    CANVAS_DIRTY = 7
    ACCESSIBILITY_ACTION = 8
    SCROLL = 9
    VIRTUAL_RANGE = 10


EVENT_CLICK = 1 << 0
EVENT_CHANGE = 1 << 1
EVENT_SUBMIT = 1 << 2
EVENT_FOCUS_CHANGED = 1 << 3
EVENT_KEY = 1 << 4
EVENT_POINTER = 1 << 5
EVENT_SCROLL = 1 << 6

MOD_SHIFT = 1
MOD_CTRL = 2
MOD_ALT = 4
MOD_REPEAT = 1 << 20

PROP_VISIBLE = 0x0001
PROP_ENABLED = 0x0002
PROP_WIDTH = 0x0100
PROP_HEIGHT = 0x0101
PROP_GAP = 0x0102
PROP_PADDING = 0x0103
PROP_ALIGN = 0x0104
PROP_JUSTIFY = 0x0105
PROP_DIRECTION = 0x0106
PROP_MIN_WIDTH = 0x0107
PROP_MIN_HEIGHT = 0x0108
PROP_MAX_WIDTH = 0x0109
PROP_MAX_HEIGHT = 0x010A
PROP_MARGIN = 0x010B
PROP_FLEX_GROW = 0x010C
PROP_FLEX_SHRINK = 0x010D
PROP_FLEX_BASIS = 0x010E
PROP_ALIGN_SELF = 0x010F
PROP_WRAP = 0x0110
PROP_ALIGN_CONTENT = 0x0111
PROP_Z_INDEX = 0x0112
PROP_OVERLAY = 0x0113
PROP_X = 0x0114
PROP_Y = 0x0115
PROP_ANCHOR = 0x0116
PROP_PLACEMENT = 0x0117
PROP_PLACEMENT_ALIGN = 0x0118
PROP_PLACEMENT_OFFSET = 0x0119
PROP_OPACITY = 0x011A
PROP_SHADOW = 0x011B
PROP_HOVER_FACTOR = 0x011C
PROP_PRESSED_FACTOR = 0x011D
PROP_DISABLED_OPACITY = 0x011E
PROP_FOCUS_OUTLINE_OFFSET = 0x011F
PROP_TRANSITION = 0x0120
PROP_COLOR = 0x0200
PROP_BACKGROUND = 0x0201
PROP_RADIUS = 0x0202
PROP_BORDER_COLOR = 0x0203
PROP_BORDER_WIDTH = 0x0204
PROP_HOVER_BACKGROUND = 0x0205
PROP_HOVER_COLOR = 0x0206
PROP_TEXT = 0x0300
PROP_FONT_SIZE = 0x0301
PROP_PLACEHOLDER = 0x0302
PROP_TEXT_ALIGN = 0x0303
PROP_TEXT_WRAP = 0x0304
PROP_ELLIPSIS = 0x0305
PROP_LINE_HEIGHT = 0x0306
PROP_TEXT_VALIGN = 0x0307
PROP_FONT_WEIGHT = 0x0308
PROP_FONT_FAMILY = 0x0309
PROP_TEXT_SPANS = 0x030A
PROP_SELECTABLE = 0x030B
PROP_MULTILINE = 0x030C
PROP_TAB_INDENT = 0x030D
PROP_TAB_WIDTH = 0x030E
PROP_ICON = 0x0400
PROP_ICON_SIZE = 0x0401
PROP_IMAGE_SOURCE = 0x0402
PROP_EVENT_MASK = 0x0500
PROP_FOCUSABLE = 0x0501
PROP_READ_ONLY = 0x0502
PROP_FOCUS_SCOPE = 0x0503
PROP_CURSOR = 0x0504
PROP_ROLE = 0x0505
PROP_CHECKED = 0x0506
PROP_EXPANDED = 0x0507
PROP_SELECTED = 0x0508
PROP_NUMERIC_VALUE = 0x0509
PROP_ACTIVE = 0x050A
PROP_SCROLL_AXIS = 0x0600
PROP_SHOW_SCROLLBAR = 0x0601
PROP_SCROLL_X = 0x0602
PROP_SCROLL_Y = 0x0603
PROP_ITEM_COUNT = 0x0604
PROP_ITEM_EXTENT = 0x0605
PROP_OVERSCAN = 0x0606
PROP_ITEM_INDEX = 0x0607
PROP_ITEM_GAP = 0x0608
PROP_PROGRESS = 0x0700
PROP_PROGRESS_TRACK = 0x0701
PROP_PROGRESS_FILL = 0x0702
PROP_SLIDER_VALUE = 0x0703
PROP_SLIDER_MIN = 0x0704
PROP_SLIDER_MAX = 0x0705
PROP_SLIDER_STEP = 0x0706

SCROLL_VERTICAL = 0
SCROLL_HORIZONTAL = 1
SCROLL_BOTH = 2

ALIGN_START = 0
ALIGN_CENTER = 1
ALIGN_END = 2
ALIGN_STRETCH = 3
ALIGN_AUTO = 4

DIRECTION_COLUMN = 0
DIRECTION_ROW = 1
DIRECTION_COLUMN_REVERSE = 2
DIRECTION_ROW_REVERSE = 3

WRAP_NOWRAP = 0
WRAP_WRAP = 1
WRAP_WRAP_REVERSE = 2

SPACE_BETWEEN = 3
SPACE_AROUND = 4
SPACE_EVENLY = 5
ALIGN_CONTENT_STRETCH = 6


@dataclass(frozen=True)
class Point:
    x: float
    y: float


@dataclass(frozen=True)
class Length:
    kind: LengthKind
    value: float = 0.0


@dataclass(frozen=True)
class Insets:
    left: float
    top: float
    right: float
    bottom: float


@dataclass(frozen=True)
class Color:
    r: float
    g: float
    b: float
    a: float = 1.0


def length(value: float | str | Length | None) -> Length:
    if value is None:
        return Length(LengthKind.AUTO)
    if isinstance(value, Length):
        return value
    if isinstance(value, str):
        normalized = value.strip().lower()
        kinds = {
            "auto": LengthKind.AUTO,
            "fill": LengthKind.FILL,
            "content": LengthKind.CONTENT,
        }
        if normalized in kinds:
            return Length(kinds[normalized])
        if normalized.endswith("%"):
            return Length(LengthKind.PERCENT, float(normalized[:-1]) / 100.0)
        raise ValueError(f"unsupported length: {value!r}")
    return Length(LengthKind.POINTS, float(value))


def insets(value: float | tuple[float, ...] | Insets) -> Insets:
    if isinstance(value, Insets):
        return value
    if isinstance(value, (int, float)):
        amount = float(value)
        return Insets(amount, amount, amount, amount)
    if len(value) == 2:
        horizontal, vertical = (float(item) for item in value)
        return Insets(horizontal, vertical, horizontal, vertical)
    if len(value) == 4:
        left, top, right, bottom = (float(item) for item in value)
        return Insets(left, top, right, bottom)
    raise ValueError("padding must be a number, a 2-tuple or a 4-tuple")


def color(value: str | Color) -> Color:
    if isinstance(value, Color):
        return value
    text = value.strip().lstrip("#")
    if len(text) in (3, 4):
        text = "".join(char * 2 for char in text)
    if len(text) not in (6, 8):
        raise ValueError(f"expected a #rrggbb or #rrggbbaa color, got {value!r}")
    try:
        channels = [int(text[index : index + 2], 16) / 255.0 for index in range(0, len(text), 2)]
    except ValueError as exc:
        raise ValueError(f"invalid color: {value!r}") from exc
    if len(channels) == 3:
        channels.append(1.0)
    return Color(*channels)


def encode_spans(spans: list[dict[str, Any]]) -> str:
    records: list[str] = []
    for span in spans:
        raw_text = span["text"]
        if not isinstance(raw_text, str):
            raise TypeError("span 'text' must be a string")
        text = raw_text.replace("\x1e", "").replace("\x1f", "")
        size = span.get("size", 0)
        size_text = f"{float(size):g}" if size is not None else "0"
        weight = span.get("weight", 0)
        weight_text = str(int(weight)) if weight is not None else "0"
        family = str(span.get("family") or "").replace("\x1e", "").replace("\x1f", "")
        color_value = str(span.get("color") or "").replace("\x1e", "").replace("\x1f", "")
        records.append("\x1f".join((text, size_text, weight_text, family, color_value)))
    return "\x1e".join(records)


class Transaction:
    """Builds the little-endian operation buffer consumed by pn_ui_apply."""

    def __init__(self) -> None:
        self._buffer = bytearray()

    def _begin(self, opcode: OpCode, payload_size: int) -> None:
        self._buffer.extend(struct.pack("<IHH", 8 + payload_size, opcode, 0))

    def create_node(self, node: int, kind: NodeKind) -> None:
        self._begin(OpCode.CREATE_NODE, 12)
        self._buffer.extend(struct.pack("<QI", node, kind))

    def destroy_node(self, node: int) -> None:
        self._begin(OpCode.DESTROY_NODE, 8)
        self._buffer.extend(struct.pack("<Q", node))

    def set_root_child(self, node: int) -> None:
        self._begin(OpCode.SET_ROOT_CHILD, 8)
        self._buffer.extend(struct.pack("<Q", node))

    def set_children(self, parent: int, children: list[int]) -> None:
        self._begin(OpCode.SET_CHILDREN, 12 + 8 * len(children))
        self._buffer.extend(struct.pack("<QI", parent, len(children)))
        for child in children:
            self._buffer.extend(struct.pack("<Q", child))

    def set_event_mask(self, node: int, mask: int) -> None:
        self._begin(OpCode.SET_EVENT_MASK, 12)
        self._buffer.extend(struct.pack("<QI", node, mask))

    def clear_property(self, node: int, prop: int) -> None:
        self._begin(OpCode.CLEAR_PROPERTY, 12)
        self._buffer.extend(struct.pack("<QI", node, prop))

    def set_property(self, node: int, prop: int, value: Any) -> None:
        encoded = self._encode_value(value)
        self._begin(OpCode.SET_PROPERTY, 12 + len(encoded))
        self._buffer.extend(struct.pack("<QI", node, prop))
        self._buffer.extend(encoded)

    @staticmethod
    def _encode_value(value: Any) -> bytes:
        if value is None:
            return struct.pack("<I", ValueType.NONE)
        if isinstance(value, bool):
            return struct.pack("<Ii", ValueType.BOOL, int(value))
        if isinstance(value, str):
            data = value.encode("utf-8")
            return struct.pack("<II", ValueType.STRING, len(data)) + data
        if isinstance(value, Color):
            return struct.pack("<I4f", ValueType.COLOR, value.r, value.g, value.b, value.a)
        if isinstance(value, Length):
            return struct.pack("<IIf", ValueType.LENGTH, value.kind, value.value)
        if isinstance(value, Point):
            return struct.pack("<I2f", ValueType.POINT, value.x, value.y)
        if isinstance(value, Insets):
            return struct.pack(
                "<I4f",
                ValueType.INSETS,
                value.left,
                value.top,
                value.right,
                value.bottom,
            )
        if isinstance(value, IntEnum):
            return struct.pack("<II", ValueType.ENUM, value)
        if isinstance(value, int):
            return struct.pack("<Ii", ValueType.INT32, value)
        if isinstance(value, float):
            return struct.pack("<Id", ValueType.FLOAT64, value)
        raise TypeError(f"unsupported native UI property value: {type(value).__name__}")

    def finish(self) -> bytes:
        return bytes(self._buffer)
