from __future__ import annotations

import struct
from typing import Any

import pywing.ui as ui
import pywing.ui.protocol as p
from pywing.ui.builder import UiBuilder
from pywing.ui.events import KeyEvent, UiEvent
from pywing.ui.signal import Signal
from pywing.ui.view import NativeView


class FakeNative:
    def __init__(self) -> None:
        self.batches: list[bytes] = []

    def apply(self, operations: bytes) -> Any:
        self.batches.append(operations)
        return None


def make_builder() -> tuple[UiBuilder, FakeNative]:
    native = FakeNative()
    builder = UiBuilder(native, post=lambda fn: fn(), changed=lambda: None)
    return builder, native


def parse_ops(data: bytes) -> list[tuple[int, int, int, bytes]]:
    result: list[tuple[int, int, int, bytes]] = []
    offset = 0
    while offset < len(data):
        assert offset + 8 <= len(data)
        size, opcode, _flags = struct.unpack_from("<IHH", data, offset)
        assert size >= 8
        assert offset + size <= len(data)
        node = struct.unpack_from("<Q", data, offset + 8)[0] if size >= 16 else 0
        result.append((opcode, size, node, data[offset + 8 : offset + size]))
        offset += size
    assert offset == len(data)
    return result


def created_kinds(data: bytes) -> list[int]:
    kinds: list[int] = []
    for opcode, _size, _node, payload in parse_ops(data):
        if opcode == p.OpCode.CREATE_NODE:
            kinds.append(struct.unpack_from("<I", payload, 8)[0])
    return kinds


def test_node_kind_and_property_abi_values() -> None:
    assert p.NodeKind.IMAGE == 8
    assert p.NodeKind.RICH_TEXT == 9
    assert p.NodeKind.PROGRESS == 10
    assert p.PROP_OPACITY == 0x011A
    assert p.PROP_SHADOW == 0x011B
    assert p.PROP_HOVER_FACTOR == 0x011C
    assert p.PROP_PRESSED_FACTOR == 0x011D
    assert p.PROP_DISABLED_OPACITY == 0x011E
    assert p.PROP_FOCUS_OUTLINE_OFFSET == 0x011F
    assert p.PROP_FONT_WEIGHT == 0x0308
    assert p.PROP_FONT_FAMILY == 0x0309
    assert p.PROP_TEXT_SPANS == 0x030A
    assert p.PROP_SELECTABLE == 0x030B
    assert p.PROP_IMAGE_SOURCE == 0x0402
    assert p.PROP_PROGRESS == 0x0700
    assert p.PROP_PROGRESS_TRACK == 0x0701
    assert p.PROP_PROGRESS_FILL == 0x0702


def test_encode_spans_format_and_sanitization() -> None:
    assert p.encode_spans([]) == ""
    plain = p.encode_spans([{"text": "Hello"}])
    assert plain == "Hello\x1f0\x1f0\x1f\x1f"
    fields = plain.split("\x1f")
    assert len(fields) == 5
    assert fields[1:] == ["0", "0", "", ""]

    raw_text = "bold\x1fand\x1eplain"
    encoded = p.encode_spans(
        [
            {"text": raw_text, "size": 14.5, "weight": 600, "family": "Consolas", "color": "#11223380"},
            {"text": " tail ", "size": 0, "weight": 0},
        ]
    )
    records = encoded.split("\x1e")
    assert len(records) == 2
    r0 = records[0].split("\x1f")
    assert r0 == ["boldandplain", "14.5", "600", "Consolas", "#11223380"]
    assert len(r0) == 5
    r1 = records[1].split("\x1f")
    assert r1 == [" tail ", "0", "0", "", ""]


def test_text_and_button_extended_props() -> None:
    assert ui.Text("a", font_weight="normal").properties[p.PROP_FONT_WEIGHT] == 400
    assert ui.Text("a", font_weight="semibold").properties[p.PROP_FONT_WEIGHT] == 600
    assert ui.Text("a", font_weight="demi_bold").properties[p.PROP_FONT_WEIGHT] == 600
    assert ui.Text("a", font_weight="bold").properties[p.PROP_FONT_WEIGHT] == 700
    assert ui.Text("a", font_weight=550).properties[p.PROP_FONT_WEIGHT] == 550
    t = ui.Text("select", font_family="Consolas", selectable=True)
    assert t.properties[p.PROP_FONT_FAMILY] == "Consolas"
    assert t.properties[p.PROP_SELECTABLE] is True

    opacity = Signal(0.75)
    b = ui.Button(
        "OK",
        font_weight="semibold",
        hover_factor=1.12,
        pressed_factor=0.85,
        disabled_opacity=0.5,
        opacity=opacity,
        shadow=True,
        focus_outline_offset=3.0,
    )
    assert b.properties[p.PROP_FONT_WEIGHT] == 600
    assert b.properties[p.PROP_HOVER_FACTOR] == 1.12
    assert b.properties[p.PROP_PRESSED_FACTOR] == 0.85
    assert b.properties[p.PROP_DISABLED_OPACITY] == 0.5
    assert b.properties[p.PROP_OPACITY] == 0.75
    assert b.bindings[p.PROP_OPACITY].value == 0.75
    opacity.set(0.25)
    assert b.bindings[p.PROP_OPACITY].value == 0.25
    assert b.properties[p.PROP_SHADOW] is True
    assert b.properties[p.PROP_FOCUS_OUTLINE_OFFSET] == 3.0

    col = ui.Column(opacity=0.4, shadow=True)
    row = ui.Row(opacity=opacity, shadow=True)
    assert col.properties[p.PROP_OPACITY] == 0.4
    assert col.properties[p.PROP_SHADOW] is True
    assert row.properties[p.PROP_DIRECTION] == p.DIRECTION_ROW
    assert row.properties[p.PROP_SHADOW] is True


def test_transition_duration_property() -> None:
    assert p.PROP_TRANSITION == 0x0120
    assert p.PROP_TRANSITION not in ui.Button("plain").properties
    for element in (
        ui.Column(transition=180),
        ui.Button("b", transition=120.5),
        ui.TextInput("x", transition=90),
        ui.Text("t", transition=200),
        ui.Image("a.png", transition=150),
        ui.ProgressBar(0.5, transition=160),
    ):
        assert p.PROP_TRANSITION in element.properties
        assert element.properties[p.PROP_TRANSITION] > 0


def test_image_rich_text_progress_serialization() -> None:
    src = Signal("a.png")
    img = ui.Image(src, width=96, height="50%", radius=8, margin=4, max_width=120)
    assert img.kind == p.NodeKind.IMAGE
    assert img.properties[p.PROP_IMAGE_SOURCE] == "a.png"
    assert img.properties[p.PROP_WIDTH] == p.Length(p.LengthKind.POINTS, 96.0)
    assert img.properties[p.PROP_HEIGHT] == p.Length(p.LengthKind.PERCENT, 0.5)
    assert img.properties[p.PROP_RADIUS] == 8.0
    assert img.properties[p.PROP_MARGIN] == p.insets(4)
    assert img.properties[p.PROP_MAX_WIDTH] == p.Length(p.LengthKind.POINTS, 120.0)
    src.set("b.png")
    assert img.bindings[p.PROP_IMAGE_SOURCE].value == "b.png"

    default_img = ui.Image("c.png")
    assert default_img.properties[p.PROP_WIDTH].value == 64.0
    assert default_img.properties[p.PROP_HEIGHT].value == 64.0

    spans = [{"text": "A", "weight": 700, "color": "#ff0000"}, {"text": "B"}]
    rt = ui.RichText(spans, font_size=13, line_height=20, wrap=False, color="#222222", selectable=True)
    assert rt.kind == p.NodeKind.RICH_TEXT
    assert rt.properties[p.PROP_TEXT_SPANS] == p.encode_spans(spans)
    assert rt.properties[p.PROP_FONT_SIZE] == 13.0
    assert rt.properties[p.PROP_LINE_HEIGHT] == 20.0
    assert rt.properties[p.PROP_TEXT_WRAP] is False
    assert rt.properties[p.PROP_SELECTABLE] is True
    assert rt.properties[p.PROP_WIDTH] == p.length("fill")
    assert rt.properties[p.PROP_HEIGHT] == p.length(None)
    assert p.PROP_LINE_HEIGHT not in ui.RichText([{"text": "x"}]).properties

    prog = ui.ProgressBar(0.4)
    assert prog.kind == p.NodeKind.PROGRESS
    assert prog.properties[p.PROP_PROGRESS] == 0.4
    assert prog.properties[p.PROP_RADIUS] == 4.0
    assert prog.properties[p.PROP_HEIGHT] == p.length(8.0)
    assert prog.properties[p.PROP_PROGRESS_TRACK] == p.color("#0000001a")
    assert prog.properties[p.PROP_PROGRESS_FILL] == p.color("#007aff")
    assert ui.ProgressBar().properties[p.PROP_PROGRESS] == -1.0
    assert ui.ProgressBar(0.2, height="fill").properties[p.PROP_RADIUS] == 999.0
    assert ui.ProgressBar(0.2, radius=1.5).properties[p.PROP_RADIUS] == 1.5

    value: Signal[float | None] = Signal(0.5)
    bound = ui.ProgressBar(value)  # type: ignore[arg-type]
    binding = bound.bindings[p.PROP_PROGRESS]
    assert binding.value == 0.5
    value.set(None)
    assert binding.value == -1.0
    value.set(0.8)
    assert binding.value == 0.8


def test_transaction_buffers_and_uibuilder_accept_new_primitives() -> None:
    builder, native = make_builder()
    progress_sig = Signal(0.25)
    spans_sig = Signal([{"text": "One"}])
    root = ui.Column(
        ui.Image("icon.png"),
        ui.RichText(spans_sig, selectable=True),
        ui.ProgressBar(progress_sig),
        ui.Button("Run", opacity=0.9, shadow=True, disabled_opacity=0.5),
        ui.Text("plain", font_weight="bold", font_family="Consolas", selectable=True),
    )
    builder.attach(NativeView(lambda: root))
    assert len(native.batches) == 1
    batch = native.batches[0]
    assert created_kinds(batch) == [
        p.NodeKind.COLUMN,
        p.NodeKind.IMAGE,
        p.NodeKind.RICH_TEXT,
        p.NodeKind.PROGRESS,
        p.NodeKind.BUTTON,
        p.NodeKind.TEXT,
    ]
    ops = parse_ops(batch)
    assert sum(1 for op in ops if op[0] == p.OpCode.SET_ROOT_CHILD) == 1

    rt_node = next(
        node
        for node, element in builder._elements.items()
        if isinstance(element, ui.RichText)
    )
    progress_node = next(
        node
        for node, element in builder._elements.items()
        if isinstance(element, ui.ProgressBar)
    )
    spans_sig.set([{"text": "One"}, {"text": "Two", "size": 15, "color": "#00ff00"}])
    progress_sig.set(0.75)
    assert builder._elements[rt_node].properties[p.PROP_TEXT_SPANS] == p.encode_spans(
        [{"text": "One"}, {"text": "Two", "size": 15, "color": "#00ff00"}]
    )
    assert builder._elements[progress_node].properties[p.PROP_PROGRESS] == 0.75

    # Direct transaction property round-trip for every new property id.
    tx = p.Transaction()
    tx.create_node(2, p.NodeKind.IMAGE)
    tx.create_node(3, p.NodeKind.RICH_TEXT)
    tx.create_node(4, p.NodeKind.PROGRESS)
    tx.set_property(2, p.PROP_IMAGE_SOURCE, "x.png")
    tx.set_property(2, p.PROP_OPACITY, 0.5)
    tx.set_property(2, p.PROP_SHADOW, True)
    tx.set_property(3, p.PROP_TEXT_SPANS, p.encode_spans([{"text": "hi", "size": 12}]))
    tx.set_property(3, p.PROP_FONT_WEIGHT, 600)
    tx.set_property(3, p.PROP_FONT_FAMILY, "Consolas")
    tx.set_property(3, p.PROP_SELECTABLE, True)
    tx.set_property(4, p.PROP_PROGRESS, 0.5)
    tx.set_property(4, p.PROP_PROGRESS_TRACK, p.color("#0000001a"))
    tx.set_property(4, p.PROP_PROGRESS_FILL, p.color("#007aff"))
    encoded = tx.finish()
    parsed = parse_ops(encoded)
    assert len(parsed) == 13
    for _op, _size, _node, payload in parsed[3:]:
        value_type = struct.unpack_from("<I", payload, 12)[0]
        assert value_type in {vt.value for vt in p.ValueType}


def test_checkbox_tree_role_bindings_and_single_toggle() -> None:
    changes: list[bool] = []
    cb = ui.Checkbox(True, label="Remember", on_change=changes.append, color="#007aff")
    assert isinstance(cb, ui.Element)
    assert cb.kind == p.NodeKind.COLUMN
    assert cb.properties[p.PROP_ROLE] == "checkbox"
    assert cb.properties[p.PROP_CHECKED] is True
    assert cb.properties[p.PROP_FOCUSABLE] is True
    assert "click" in cb.handlers and "key" in cb.handlers
    assert cb.event_mask & p.EVENT_CLICK
    assert cb.event_mask & p.EVENT_KEY

    box, label = cb.children
    assert box.properties[p.PROP_WIDTH] == p.length(14)
    assert box.properties[p.PROP_HEIGHT] == p.length(14)
    assert box.properties[p.PROP_RADIUS] == 3.0
    assert box.properties[p.PROP_BORDER_WIDTH] == 1.0
    check_icon = box.children[0]
    assert check_icon.kind == p.NodeKind.ICON
    assert check_icon.properties[p.PROP_ICON] == "check"
    assert check_icon.properties[p.PROP_VISIBLE] is True
    assert label.kind == p.NodeKind.TEXT
    assert label.properties[p.PROP_FONT_SIZE] == 13.0
    assert label.properties[p.PROP_TEXT] == "Remember"

    # Only outer row handles click/key, so bubbling never double-toggles.
    def no_click_handler(element: ui.Element) -> None:
        for child in element.children:
            assert "click" not in child.handlers
            no_click_handler(child)

    no_click_handler(cb)
    for child in cb.children:
        assert "key" not in child.handlers

    builder, native = make_builder()
    view_root = ui.Column(cb)
    builder.attach(NativeView(lambda: view_root))
    cb_node = builder.node_id(cb)
    before_count = len(builder._elements)
    native.batches.clear()

    consumed = cb.handlers["key"](KeyEvent(key=32, modifiers=0))
    assert consumed is True
    assert cb.checked_signal.value is False
    assert changes == [False]
    assert cb.properties[p.PROP_CHECKED] is False
    # Box background and check icon update via bindings without structural rebuild.
    icon_binding = check_icon.bindings[p.PROP_VISIBLE]
    assert icon_binding.value is False
    assert len(builder._elements) == before_count

    # Simulate dispatch path through UiBuilder like host event loop does.
    native_event = UiEvent(type=p.EventType.KEY, node=cb_node, sequence=10, detail=32, value=0)
    handled = builder.dispatch(native_event)
    assert handled is True
    assert cb.checked_signal.value is True
    assert changes == [False, True]

    non_space = builder.dispatch(
        UiEvent(type=p.EventType.KEY, node=cb_node, sequence=11, detail=13, value=0)
    )
    assert non_space is False
    assert cb.checked_signal.value is True

    builder.dispatch(UiEvent(type=p.EventType.CLICK, node=cb_node, sequence=12))
    assert cb.checked_signal.value is False
    assert changes == [False, True, False]

    # Programmatic external Signal changes update bindings but do not fire on_change.
    external = Signal(False)
    ext_changes: list[bool] = []
    cb2 = ui.Checkbox(external, label="Sync", on_change=ext_changes.append)
    b2, _ = make_builder()
    b2.attach(NativeView(lambda: cb2))
    external.set(True)
    assert cb2.properties[p.PROP_CHECKED] is True
    assert ext_changes == []
    cb2.handlers["click"]()
    assert external.value is False
    assert ext_changes == [False]
