from __future__ import annotations

import sys
from types import SimpleNamespace

import pytest
from native_ui_support import NATIVE_UI_AVAILABLE, native_window_context

from pywing import Column, For, Row, Scroll, Show, Signal, Text, TextInput
from pywing.ui import protocol as p
from pywing.ui.builder import UiBuilder
from pywing.ui.events import ScrollEvent, UiEvent
from pywing.ui.native import POINTER_DOWN, POINTER_UP, NativeUiContext
from pywing.ui.protocol import Point, Transaction
from pywing.ui.view import NativeView

native_only = pytest.mark.skipif(
    not NATIVE_UI_AVAILABLE,
    reason="native UI integration requires Windows or macOS native library",
)


def _node_id(builder: UiBuilder, element: object) -> int:
    return next(node for node, item in builder._elements.items() if item is element)


def _drain(context: NativeUiContext, builder: UiBuilder) -> None:
    while (event := context.next_event()) is not None:
        builder.dispatch(event)


def test_protocol_encodes_fragment_kind_and_point_value() -> None:
    assert Show(True, Text("a")).kind == p.NodeKind.FRAGMENT
    assert For([1], key=lambda x: x, child=lambda x: Text(str(x))).kind == p.NodeKind.FRAGMENT
    assert Point(1.0, 2.0) == p.Point(1.0, 2.0)
    tx = Transaction()
    tx.set_property(2, p.PROP_SCROLL_Y, 3.5)
    assert p.PROP_SCROLL_X != p.PROP_SCROLL_Y

    scroll = Scroll(
        Text("a"),
        scroll_x=1.0,
        scroll_y=2.5,
        on_scroll=lambda event: None,
    )
    assert scroll.properties[p.PROP_SCROLL_X] == 1.0
    assert scroll.properties[p.PROP_SCROLL_Y] == 2.5
    assert scroll.event_mask & p.EVENT_SCROLL


def test_decode_point_and_scroll_dispatch() -> None:
    from pywing.ui.native import PnUiValue

    pv = PnUiValue(type=int(p.ValueType.POINT))
    pv.data.point.x = 12.5
    pv.data.point.y = 48.0
    assert NativeUiContext._decode_value(pv) == Point(12.5, 48.0)

    class FakeNative:
        def apply(self, data: bytes) -> None:
            pass

    offset = Signal(0.0)
    events: list[ScrollEvent] = []
    scroll = Scroll(Text("x"), scroll_y=offset, on_scroll=events.append)
    builder = UiBuilder(FakeNative(), post=lambda fn: fn(), changed=lambda: None)
    builder.attach(NativeView(lambda: scroll))
    node = _node_id(builder, scroll)
    builder.dispatch(UiEvent(p.EventType.SCROLL, node, 1, value=Point(3.0, 45.0)))
    assert offset.value == 45.0
    assert events == [ScrollEvent(3.0, 45.0)]
    builder.close()


@native_only
def test_show_and_for_are_layout_transparent_in_row() -> None:
    items = Signal([1, 2])
    show_flag = Signal(True)
    a = Text("A", width=50, height=20)
    b = Text("B", width=40, height=20)
    tail = Text("C", width=30, height=20)
    row = Row(
        a,
        For(items, key=lambda item: item, child=lambda i: Text(f"item-{i}", width=30, height=20)),
        b,
        Show(show_flag, tail),
        gap=4,
        width=400,
        height=80,
    )
    with native_window_context(460, 140) as (context, _window):
        builder = UiBuilder(context, post=lambda fn: fn(), changed=lambda: None)
        try:
            builder.attach(NativeView(lambda: row))
            context.frame()

            def bounds(el: object) -> dict:
                return context.node_bounds(_node_id(builder, el))

            assert bounds(a)["x"] == pytest.approx(0, abs=0.1)
            assert bounds(a)["y"] == pytest.approx(bounds(b)["y"], abs=0.1)
            assert bounds(b)["x"] == pytest.approx(50 + 4 + 30 + 4 + 30 + 4, abs=0.1)
            assert bounds(tail)["x"] == pytest.approx(bounds(b)["x"] + 40 + 4, abs=0.1)
        finally:
            builder.close()


@native_only
def test_controlled_scroll_offset_and_on_scroll_round_trip() -> None:
    offset = Signal(0.0)
    received: list[ScrollEvent] = []
    rows = [Text(f"Row {i}", height=30) for i in range(20)]
    view = NativeView(
        lambda: Scroll(
            Column(*rows),
            width=200,
            height=120,
            scroll_y=offset,
            on_scroll=received.append,
        )
    )
    with native_window_context(300, 180) as (context, _window):
        builder = UiBuilder(context, post=lambda fn: fn(), changed=lambda: None)
        try:
            builder.attach(view)
            context.frame()
            scroll_node = next(n["id"] for n in context.snapshot() if n["role"] == "scroll")
            box = context.node_bounds(scroll_node)
            cx, cy = box["x"] + 30, box["y"] + 40

            offset.set(90.0)
            context.frame()
            assert next(n for n in context.snapshot() if n["id"] == scroll_node)["scroll_y"] == pytest.approx(90.0)
            assert not received  # external property write is not echoed as user scroll

            context.wheel(cx, cy, 0, 60)
            context.frame()
            _drain(context, builder)
            assert offset.value == pytest.approx(150.0)
            assert received[-1].y == pytest.approx(150.0)

            context.wheel(cx, cy, 0, 5000)
            context.frame()
            _drain(context, builder)
            assert offset.value == pytest.approx(480.0)  # clamped max offset synced back to Signal
        finally:
            builder.close()


@native_only
def test_text_input_signal_write_keeps_caret_position() -> None:
    value = Signal("hello")
    editor = TextInput(value, width=220, height=40)
    with native_window_context(300, 120) as (context, _window):
        builder = UiBuilder(context, post=lambda fn: fn(), changed=lambda: None)
        try:
            builder.attach(NativeView(lambda: editor))
            context.frame()
            node = _node_id(builder, editor)
            box = context.node_bounds(node)
            context.pointer(POINTER_DOWN, box["x"] + 20, box["y"] + 20, 1)
            context.pointer(POINTER_UP, box["x"] + 20, box["y"] + 20, 1)
            context.key(36)  # Home
            context.key(39)  # Right
            context.key(39)  # Right -> caret 2
            _drain(context, builder)

            value.set("XXhello")
            context.frame()
            context.text("!")
            _drain(context, builder)
            assert value.value == "XXhe!llo"
        finally:
            builder.close()


@native_only
def test_horizontal_multi_child_and_two_axis_scroll() -> None:
    horizontal = Scroll(
        Text("A", width=90, height=40),
        Text("B", width=90, height=40),
        orientation="horizontal",
        width=120,
        height=60,
    )
    both = Scroll(
        Row(*(Text(f"{i}", width=60, height=30) for i in range(8))),
        orientation="both",
        width=120,
        height=50,
    )
    with native_window_context(320, 200) as (context, _window):
        builder = UiBuilder(context, post=lambda fn: fn(), changed=lambda: None)
        try:
            builder.attach(NativeView(lambda: Column(horizontal, both, gap=10)))
            context.frame()
            scrolls = [n for n in context.snapshot() if n["role"] == "scroll"]
            assert len(scrolls) == 2

            hb, bb = scrolls[0]["bounds"], scrolls[1]["bounds"]
            context.wheel(hb["x"] + 20, hb["y"] + 20, 0, 50)
            context.frame()
            assert next(n for n in context.snapshot() if n["id"] == scrolls[0]["id"])["scroll_x"] > 0

            context.wheel(bb["x"] + 20, bb["y"] + 20, 40, 0)
            context.frame()
            both_after = next(n for n in context.snapshot() if n["id"] == scrolls[1]["id"])
            assert both_after["scroll_x"] > 0
        finally:
            builder.close()


def test_ime_position_cache_skips_duplicate_imm_writes(monkeypatch: pytest.MonkeyPatch) -> None:
    if sys.platform != "win32":
        pytest.skip("Windows IME only")

    from pywing.platforms.win import ime as ime_module
    from pywing.platforms.win.ime import WindowsIme
    from pywing.ui.native import NativeUiError

    calls: list[str] = []
    fake_imm = SimpleNamespace(
        ImmGetContext=lambda hwnd: 123,
        ImmSetCompositionWindow=lambda himc, form: calls.append("comp") or 1,
        ImmSetCandidateWindow=lambda himc, form: calls.append("cand") or 1,
    )
    monkeypatch.setattr(ime_module, "_imm32", fake_imm)
    ctx = SimpleNamespace(
        focused_node=lambda: 5,
        caret_rect=lambda node: {"x": 10, "y": 20, "width": 2, "height": 20},
    )
    controller = WindowsIme(1, ctx, 1.0)
    assert controller.position()
    assert controller.position()
    assert calls == ["comp", "cand"]

    ctx2 = SimpleNamespace(
        focused_node=lambda: 6,
        caret_rect=lambda node: (_ for _ in ()).throw(NativeUiError("not text")),
    )
    controller.context = ctx2
    assert not controller.position()
    assert calls == ["comp", "cand"]
