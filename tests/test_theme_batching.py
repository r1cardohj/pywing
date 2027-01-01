from __future__ import annotations

import struct
import threading
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import pytest

from pywing.ui import protocol as p
from pywing.ui.automation import MOD_CTRL, NativeAutomationDriver
from pywing.ui.builder import UiBuilder
from pywing.ui.elements import Column, Text, TextInput
from pywing.ui.events import UiEvent
from pywing.ui.signal import Signal
from pywing.ui.slider import Slider
from pywing.ui.table import Table, TableColumn
from pywing.ui.textarea import TextArea
from pywing.ui.theme import Theme, current_theme, set_current_theme, themed
from pywing.ui.tree import TreeNode, TreeView
from pywing.ui.view import NativeView


@pytest.fixture(autouse=True)
def _isolated_theme_and_dispatcher(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    from pywing.ui.dispatch import get_ui_dispatcher, set_ui_dispatcher

    prev_dispatcher = get_ui_dispatcher()
    prev_theme = current_theme.value
    set_ui_dispatcher(None)
    set_current_theme(Theme.light())
    try:
        yield
    finally:
        set_current_theme(prev_theme if isinstance(prev_theme, Theme) else Theme.light())
        set_ui_dispatcher(prev_dispatcher)


class FakeNative:
    def __init__(self, *, has_post_theme: bool = True) -> None:
        self.applied: list[bytes] = []
        self.posted_themes: list[Any] = []
        self.set_themes: list[Any] = []
        if not has_post_theme:
            self.post_theme = None  # type: ignore[attr-defined]

    def post_theme(self, theme: Any) -> bool:
        self.posted_themes.append(theme)
        return True

    def set_theme(self, theme: Any) -> bool:
        self.set_themes.append(theme)
        return True

    def apply(self, operations: bytes) -> SimpleNamespace:
        self.applied.append(operations)
        return SimpleNamespace(change_flags=2)


def _set_prop_ops(data: bytes) -> list[tuple[int, int, Any]]:
    result: list[tuple[int, int, Any]] = []
    offset = 0
    while offset < len(data):
        size, opcode, _flags = struct.unpack_from("<IHH", data, offset)
        if opcode == p.OpCode.SET_PROPERTY:
            node, prop = struct.unpack_from("<QI", data, offset + 8)
            vtype = struct.unpack_from("<I", data, offset + 20)[0]
            pos = offset + 24
            if vtype == p.ValueType.STRING:
                n = struct.unpack_from("<I", data, pos)[0]
                value: Any = data[pos + 4 : pos + 4 + n].decode("utf-8")
            elif vtype == p.ValueType.COLOR:
                value = p.Color(*struct.unpack_from("<4f", data, pos))
            elif vtype == p.ValueType.FLOAT64:
                value = struct.unpack_from("<d", data, pos)[0]
            elif vtype in (p.ValueType.INT32, p.ValueType.BOOL):
                value = struct.unpack_from("<i", data, pos)[0]
            else:
                value = ("vtype", vtype)
            result.append((node, prop, value))
        offset += size
    return result


def _color_eq(actual: Any, expected_hex: str) -> bool:
    assert isinstance(actual, p.Color)
    exp = p.color(expected_hex)
    return all(
        abs(a - b) < 1e-5
        for a, b in zip(
            (actual.r, actual.g, actual.b, actual.a),
            (exp.r, exp.g, exp.b, exp.a),
            strict=True,
        )
    )


def test_set_theme_batches_hundreds_of_themed_bindings_into_single_apply() -> None:
    native = FakeNative()
    rows = [
        Column(
            [Text(f"item {i}", color=themed("#0f172a", "#e2e8f0"))],
            background=themed("#ffffff", "#1e293b"),
            border_color=themed("#cbd5e1", "#475569"),
            border_width=1.0,
        )
        for i in range(300)
    ]
    root = Column(rows)
    builder = UiBuilder(native, post=lambda fn: fn(), changed=lambda: None)
    builder.attach(NativeView(lambda: root))
    native.applied.clear()

    builder.set_theme(Theme.dark())

    assert len(native.applied) == 1
    assert native.posted_themes == [native.posted_themes[0]]
    assert isinstance(native.posted_themes[0], Theme) and native.set_themes == []
    assert current_theme.value == Theme.dark()
    ops = _set_prop_ops(native.applied[0])
    assert len(ops) >= 900
    for child in root.children:
        col_el = child
        assert _color_eq(col_el.properties[p.PROP_BACKGROUND], "#1e293b")
        assert _color_eq(col_el.properties[p.PROP_BORDER_COLOR], "#475569")
        text_el = col_el.children[0]
        assert _color_eq(text_el.properties[p.PROP_COLOR], "#e2e8f0")

    native.applied.clear()
    builder.set_theme(Theme.light())
    assert len(native.applied) == 1
    assert len(_set_prop_ops(native.applied[0])) >= 900
    assert current_theme.value == Theme.light()


def test_set_theme_falls_back_to_setter_when_post_theme_missing() -> None:
    native = FakeNative(has_post_theme=False)
    root = Column([Text(themed("#111111", "#eeeeee"), border_color=themed("#222222", "#dddddd"))])
    builder = UiBuilder(native, post=lambda fn: fn(), changed=lambda: None)
    builder.attach(NativeView(lambda: root))
    native.applied.clear()

    builder.set_theme(Theme.dark())

    assert native.set_themes == [Theme.dark()]
    assert native.posted_themes == []
    assert len(native.applied) == 1


def test_non_batch_background_burst_coalesces_and_inline_post_flushes_sync() -> None:
    native = FakeNative()
    sig = Signal(0)
    queued: list[Any] = []
    builder = UiBuilder(native, post=queued.append, changed=lambda: None)
    root = Column([Text(sig.map(lambda v: f"v:{v}"))])
    builder.attach(NativeView(lambda: root))
    native.applied.clear()
    queued.clear()

    def burst() -> None:
        for i in range(50):
            sig.set(i)

    t = threading.Thread(target=burst)
    t.start()
    t.join()

    assert len(queued) == 1
    assert native.applied == []
    for fn in list(queued):
        fn()
    assert len(native.applied) == 1
    ops = _set_prop_ops(native.applied[0])
    assert len(ops) == 1 and ops[0][2] == "v:49"
    queued.clear()

    sync_native = FakeNative()
    sync_builder = UiBuilder(sync_native, post=lambda fn: fn(), changed=lambda: None)
    sync_root = Column([Text(sig.map(lambda v: f"s:{v}"))])
    sync_builder.attach(NativeView(lambda: sync_root))
    sync_native.applied.clear()
    sig.set(100)
    assert len(sync_native.applied) == 1
    assert _set_prop_ops(sync_native.applied[0])[0][2] == "s:100"


def test_nested_batch_noop_reverted_and_disposed_or_replaced_nodes() -> None:
    native = FakeNative()
    sig = Signal("a")
    other = Signal("x")
    root = Column([Text(sig), Text(other)])
    builder = UiBuilder(native, post=lambda fn: fn(), changed=lambda: None)
    builder.attach(NativeView(lambda: root))
    native.applied.clear()

    with builder.batch():
        sig.set("b")
        with builder.batch():
            other.set("y")
            assert native.applied == []
        assert native.applied == []
    assert len(native.applied) == 1
    assert len(_set_prop_ops(native.applied[0])) == 2

    native.applied.clear()
    sig.set("a")  # revert inside no batch -> sync apply
    assert len(native.applied) == 1
    native.applied.clear()
    sig.set("a")  # no-op signal set
    assert native.applied == []

    queued: list[Any] = []
    q_builder = UiBuilder(native, post=queued.append, changed=lambda: None)
    q_sig = Signal("0")
    q_root = Column([Text(q_sig)])
    q_builder.attach(NativeView(lambda: q_root))
    native.applied.clear()
    queued.clear()

    # Reverted back to original value before flush -> skipped by local property check
    q_sig.set("1")
    q_sig.set("0")
    for fn in queued:
        fn()
    assert native.applied == []
    queued.clear()

    # Node disposed before flush -> skipped safely
    q_sig.set("2")
    assert len(queued) == 1
    q_node = next(n for n, el in q_builder._elements.items() if el is q_root.children[0])
    q_builder._dispose_node(q_node)
    for fn in queued:
        fn()
    assert native.applied == []
    queued.clear()

    # Binding replaced before flush -> stale pending entry skipped
    assert q_builder._property_subscriptions.get((q_node, p.PROP_TEXT)) is None

    q2 = Signal("old")
    el2 = Text(q2)
    q_builder2 = UiBuilder(native, post=queued.append, changed=lambda: None)
    q_builder2.attach(NativeView(lambda: Column([el2])))
    native.applied.clear()
    queued.clear()
    q2.set("queued")
    q_builder2._replace_binding(q_builder2.node_id(el2), p.PROP_TEXT, q2.map(lambda s: f"new:{s}"))
    for fn in queued:
        fn()
    assert native.applied == []

    # Closed builder flush is a no-op
    q_builder2.close()
    for fn in list(queued):
        fn()
    assert native.applied == []


def test_sibling_labels_update_on_native_change_without_input_echo() -> None:
    native = FakeNative()
    text_sig = Signal("start")
    area_sig = Signal("line0")
    slider_sig = Signal(0.2)

    inp = TextInput(text_sig)
    inp_label = Text(text_sig.map(lambda v: f"echo:{v}"))
    area = TextArea(area_sig)
    area_label = Text(area_sig.map(lambda v: f"area:{v}"))
    slider = Slider(slider_sig)
    slider_label = Text(slider_sig.map(lambda v: f"pos:{v:.2f}"))
    root = Column([inp, inp_label, area, area_label, slider, slider_label])

    builder = UiBuilder(native, post=lambda fn: fn(), changed=lambda: None)
    builder.attach(NativeView(lambda: root))
    native.applied.clear()

    inp_node = builder.node_id(inp)
    inp_label_node = builder.node_id(inp_label)
    assert builder.dispatch(
        UiEvent(type=p.EventType.CHANGE, node=inp_node, sequence=1, value="typed")
    ) is False
    assert builder._in_engine_value_change is False
    assert builder._engine_change_node is None
    inp_text_ops = [
        op
        for batch in native.applied
        for op in _set_prop_ops(batch)
        if op[0] == inp_node and op[1] == p.PROP_TEXT
    ]
    label_text_ops = [
        op
        for batch in native.applied
        for op in _set_prop_ops(batch)
        if op[0] == inp_label_node and op[1] == p.PROP_TEXT
    ]
    assert inp_text_ops == []
    assert label_text_ops and label_text_ops[-1][2] == "echo:typed"
    assert inp.properties[p.PROP_TEXT] == "typed"

    native.applied.clear()
    area_node = builder.node_id(area)
    area_label_node = builder.node_id(area_label)
    builder.dispatch(
        UiEvent(type=p.EventType.CHANGE, node=area_node, sequence=2, value="a\nb")
    )
    area_text_ops = [
        op
        for batch in native.applied
        for op in _set_prop_ops(batch)
        if op[0] == area_node and op[1] == p.PROP_TEXT
    ]
    area_label_ops = [
        op
        for batch in native.applied
        for op in _set_prop_ops(batch)
        if op[0] == area_label_node and op[1] == p.PROP_TEXT
    ]
    assert area_text_ops == []
    assert area_label_ops and area_label_ops[-1][2] == "area:a\nb"

    native.applied.clear()
    slider_node = builder.node_id(slider)
    slider_label_node = builder.node_id(slider_label)
    builder.dispatch(
        UiEvent(type=p.EventType.CHANGE, node=slider_node, sequence=3, value=0.75)
    )
    slider_val_ops = [
        op
        for batch in native.applied
        for op in _set_prop_ops(batch)
        if op[0] == slider_node and op[1] in (p.PROP_SLIDER_VALUE, p.PROP_NUMERIC_VALUE)
    ]
    slider_label_ops = [
        op
        for batch in native.applied
        for op in _set_prop_ops(batch)
        if op[0] == slider_label_node and op[1] == p.PROP_TEXT
    ]
    assert slider_val_ops == []
    assert slider_label_ops and slider_label_ops[-1][2] == "pos:0.75"


def test_slider_color_props_convert_hex_and_bindings() -> None:
    s = Slider(0.5, track_color="#123456", fill_color="#abcdef")
    assert _color_eq(s.properties[p.PROP_PROGRESS_TRACK], "#123456")
    assert _color_eq(s.properties[p.PROP_PROGRESS_FILL], "#abcdef")

    track_sig = Signal("#222222")
    s2 = Slider(0.5, track_color=track_sig, fill_color="#abcdef")
    assert _color_eq(s2.properties[p.PROP_PROGRESS_TRACK], "#222222")
    assert _color_eq(s2.bindings[p.PROP_PROGRESS_TRACK].value, "#222222")
    track_sig.set("#333333")
    assert _color_eq(s2.bindings[p.PROP_PROGRESS_TRACK].value, "#333333")
    assert _color_eq(s2.properties[p.PROP_PROGRESS_FILL], "#abcdef")


def test_table_and_tree_rows_follow_theme_and_selection() -> None:
    set_current_theme(Theme.light())
    table = Table(
        [{"id": 1, "name": "one"}, {"id": 2, "name": "two"}],
        [TableColumn("name")],
    )
    row0_item = table._view_items_signal.value[0]
    row1_item = table._view_items_signal.value[1]
    row0 = table._render_row(row0_item)
    row1 = table._render_row(row1_item)

    def row_bg_color(row: Any) -> p.Color:
        bg = row.properties[p.PROP_BACKGROUND]
        if isinstance(bg, p.Color):
            return bg
        binding = row.bindings[p.PROP_BACKGROUND]
        return binding.value

    def row_bg_binding_value(row: Any) -> p.Color:
        return row.bindings[p.PROP_BACKGROUND].value

    assert _color_eq(row_bg_binding_value(row0), "#ffffff")
    assert _color_eq(row_bg_binding_value(row1), "#f8fafc")

    table.select_key(1)
    assert _color_eq(row_bg_binding_value(row0), "#dbeafe")
    set_current_theme(Theme.dark())
    assert _color_eq(row_bg_binding_value(row0), "#1e3a8a")
    assert _color_eq(row_bg_binding_value(row1), "#1e293b")
    table.clear_selection()
    assert _color_eq(row_bg_binding_value(row0), "#0f172a")

    cell_text = row0.children[0].children[0]
    assert _color_eq(cell_text.bindings[p.PROP_COLOR].value, "#e2e8f0")
    set_current_theme(Theme.light())
    assert _color_eq(row_bg_binding_value(row0), "#ffffff")
    assert _color_eq(cell_text.bindings[p.PROP_COLOR].value, "#0f172a")
    assert row_bg_color(row0) == row_bg_binding_value(row0)

    tree = TreeView(
        [TreeNode("root", key="r", children=[TreeNode("child", key="c")])],
        expand_all=True,
    )
    trow0 = tree._render_row(tree._flat_signal.value[0])
    assert _color_eq(trow0.bindings[p.PROP_BACKGROUND].value, "#ffffff")
    tree.set_selected("r")
    assert _color_eq(trow0.bindings[p.PROP_BACKGROUND].value, "#dbeafe")
    set_current_theme(Theme.dark())
    assert _color_eq(trow0.bindings[p.PROP_BACKGROUND].value, "#1e3a8a")
    tree.set_selected(None)
    assert _color_eq(trow0.bindings[p.PROP_BACKGROUND].value, "#0f172a")


class _RecordingContext:
    def __init__(self, role: str = "textbox") -> None:
        self.role = role
        self.calls: list[tuple[Any, ...]] = []

    def snapshot(self) -> list[dict[str, Any]]:
        return [
            {
                "id": 42,
                "role": self.role,
                "value": "old",
                "text": "old",
                "placeholder": "field",
                "bounds": {"x": 10, "y": 10, "width": 100, "height": 30},
            }
        ]

    def node_bounds(self, node_id: int) -> dict[str, float]:
        return {"x": 10.0, "y": 10.0, "width": 100.0, "height": 30.0}

    def pointer(self, event_type: int, x: float, y: float, button: int) -> None:
        self.calls.append(("pointer", event_type))

    def key(self, key: int, modifiers: int, *, down: bool = True) -> None:
        self.calls.append(("key", key, modifiers, down))

    def text(self, text: str) -> None:
        self.calls.append(("text", text))


class _FakeBackend:
    def __init__(self, context: _RecordingContext) -> None:
        self.context = context
        self.drains = 0

    def drain_events(self) -> int:
        self.drains += 1
        return 0

    def paint(self) -> None:
        pass


def test_automation_fill_empty_and_nonempty_uses_select_all_backspace() -> None:
    ctx = _RecordingContext()
    backend = _FakeBackend(ctx)
    driver = NativeAutomationDriver(backend, lambda fn: fn())

    driver._perform("fill", session="s", params={"selector": "field", "value": ""})
    keys = [c for c in ctx.calls if c[0] == "key"]
    texts = [c for c in ctx.calls if c[0] == "text"]
    assert ("key", ord("A"), MOD_CTRL, True) in keys
    assert ("key", 8, 0, True) in keys and ("key", 8, 0, False) in keys
    assert texts == []
    # Ctrl+A down must precede Backspace down
    ctrl_a_idx = next(i for i, c in enumerate(ctx.calls) if c == ("key", ord("A"), MOD_CTRL, True))
    bs_idx = next(i for i, c in enumerate(ctx.calls) if c == ("key", 8, 0, True))
    assert ctrl_a_idx < bs_idx

    ctx.calls.clear()
    driver._perform("fill", session="s", params={"selector": "field", "value": "hello"})
    texts = [c for c in ctx.calls if c[0] == "text"]
    assert texts == [("text", "hello")]
    bs_up_idx = next(i for i, c in enumerate(ctx.calls) if c == ("key", 8, 0, False))
    text_idx = next(i for i, c in enumerate(ctx.calls) if c[0] == "text")
    assert bs_up_idx < text_idx
