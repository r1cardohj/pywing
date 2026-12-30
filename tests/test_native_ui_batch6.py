from __future__ import annotations

import time

import pytest
from native_ui_support import NATIVE_UI_AVAILABLE, native_window_context

from pywing import (
    Button,
    Column,
    For,
    NativeView,
    Row,
    Scroll,
    Signal,
    Text,
    VirtualList,
)
from pywing.ui import protocol as p
from pywing.ui.automation import NativeAutomationDriver
from pywing.ui.builder import UiBuilder


class _FakeNative:
    def __init__(self) -> None:
        self.batches: list[bytes] = []

    def apply(self, data: bytes):
        self.batches.append(data)
        return None


def _drain_context(context, builder: UiBuilder) -> None:
    while (event := context.next_event()) is not None:
        builder.dispatch(event)


class _MiniBackend:
    def __init__(self, context, builder: UiBuilder) -> None:
        self.context = context
        self.builder = builder

    def drain_events(self) -> None:
        _drain_context(self.context, self.builder)

    def paint(self) -> None:
        self.context.frame()


def test_virtual_list_slot_reuse_only_reconciles_changed_items() -> None:
    items = Signal([f"r{i}" for i in range(10)])
    child_calls: list[str] = []

    def make_row(label: str) -> Text:
        child_calls.append(label)
        return Text(label)

    vl = VirtualList(items, item_height=24, overscan=1, height=48, child=make_row)
    native = _FakeNative()
    builder = UiBuilder(native, post=lambda fn: fn(), changed=lambda: None)
    builder.attach(NativeView(lambda: Column(vl)))

    vl_node = builder.node_id(vl)
    nodes_before = dict(builder._virtuals[vl_node].rows)
    calls_after_initial = len(child_calls)

    # Pure window shift: only newly entering indices 5,6,7 run child(); staying 3,4 untouched.
    builder._update_virtual_range(vl_node, 3, 8)
    assert len(child_calls) == calls_after_initial + 3
    assert set(builder._virtuals[vl_node].rows) == {3, 4, 5, 6, 7}
    assert builder._virtuals[vl_node].rows[3] == nodes_before[3]
    assert builder._virtuals[vl_node].rows[4] == nodes_before[4]

    # Items update with only index 3 changed -> only slot 3's child() runs again.
    calls_before_items = len(child_calls)
    new_items = [f"r{i}" for i in range(10)]
    new_items[3] = "R3"
    items.set(new_items)
    builder._refresh_virtual_items(vl_node)
    assert len(child_calls) == calls_before_items + 1
    row3_node = builder._virtuals[vl_node].rows[3]
    assert builder._elements[row3_node].properties[p.PROP_TEXT] == "R3"


@pytest.mark.skipif(not NATIVE_UI_AVAILABLE, reason="requires native UI library")
def test_virtual_list_materializes_only_window_and_scrolls_10k_items() -> None:
    items = Signal([f"Item {i}" for i in range(10000)])
    scroll_y = Signal(0.0)
    vlist = VirtualList(
        items,
        item_height=24,
        item_gap=0,
        overscan=2,
        height=120,
        width=320,
        scroll_y=scroll_y,
        child=lambda label: Row(Text(label, font_size=13), height=24, flex_shrink=0),
    )
    with native_window_context(400, 240) as (context, _win):
        builder = UiBuilder(context, post=lambda fn: fn(), changed=lambda: None)
        builder.attach(NativeView(lambda: Column(vlist, padding=8)))
        context.frame()
        _drain_context(context, builder)
        context.frame()

        vl_node = builder.node_id(vlist)
        materialized = builder._child_nodes[vl_node]
        assert 0 < len(materialized) < 30  # window only, NOT 10,000 nodes
        texts = [
            builder._elements[n].properties.get(p.PROP_TEXT)
            for row in materialized
            for n in builder._child_nodes.get(row, [])
            if isinstance(builder._elements.get(n), Text)
        ]
        assert "Item 0" in texts

        # Controlled offset jump near bottom: native clamps, emits range, builder materializes bottom window.
        start_t = time.monotonic()
        scroll_y.set(9_999_999.0)
        context.frame()
        for _ in range(4):
            _drain_context(context, builder)
            context.frame()
        elapsed = time.monotonic() - start_t
        assert elapsed < 2.0

        materialized = builder._child_nodes[vl_node]
        assert len(materialized) < 30
        indices = {builder._elements[n].properties.get(p.PROP_ITEM_INDEX) for n in materialized}
        assert 9999 in indices

        bottom_rows = [
            n for n in materialized
            if builder._elements[n].properties.get(p.PROP_ITEM_INDEX) == 9999
        ]
        row_id = bottom_rows[0]
        b = context.node_bounds(row_id)
        vb = context.node_bounds(vl_node)
        assert b["y"] >= vb["y"] - 1.0 and b["y"] < vb["y"] + vb["height"] - 1.0

        # Replacing items Signal updates rows in place and item_count prop via binding.
        items.set([f"New {i}" for i in range(50)])
        _drain_context(context, builder)
        context.frame()
        _drain_context(context, builder)
        context.frame()
        assert items.value[0] == "New 0"
        materialized_after = builder._child_nodes[vl_node]
        assert len(materialized_after) < 20


@pytest.mark.skipif(not NATIVE_UI_AVAILABLE, reason="requires native UI library")
def test_anchor_position_follows_anchor_and_auto_flips() -> None:
    open_sig = Signal(True)
    anchor = Button("Anchor", width=100, height=30)
    spacer = Column(height=20, flex_shrink=0)
    popup = Column(
        Text("Menu content"),
        anchor=anchor,
        placement="bottom",
        placement_align="start",
        placement_offset=6,
        width=160,
        height=80,
        overlay=True,
        visible=open_sig,
        background="#111827",
    )
    with native_window_context(500, 360) as (context, _win):
        builder = UiBuilder(context, post=lambda fn: fn(), changed=lambda: None)
        builder.attach(
            NativeView(lambda: Column(Column(spacer, anchor, gap=8, padding=20), popup))
        )
        context.frame()
        anchor_id = builder.node_id(anchor)
        popup_id = builder.node_id(popup)

        ab = context.node_bounds(anchor_id)
        pb = context.node_bounds(popup_id)
        assert abs(pb["x"] - ab["x"]) < 0.01
        assert abs(pb["y"] - (ab["y"] + ab["height"] + 6)) < 0.01

        # Move anchor downward via layout change above it -> anchored overlay follows.
        tx = p.Transaction()
        tx.set_property(builder.node_id(spacer), p.PROP_HEIGHT, p.Length(p.LengthKind.POINTS, 250))
        context.apply(tx.finish())
        context.frame()
        ab2 = context.node_bounds(anchor_id)
        pb2 = context.node_bounds(popup_id)
        assert ab2["y"] > ab["y"] + 150
        # Near bottom of 360px window, bottom placement flipped above anchor.
        assert abs((pb2["y"] + pb2["height"]) - (ab2["y"] - 6)) < 0.01


@pytest.mark.skipif(not NATIVE_UI_AVAILABLE, reason="requires native UI library")
def test_automation_stable_refs_semantics_and_hover_wheel_drag_actions() -> None:
    items = Signal([10, 20])
    toggled = Signal(False)
    drag_phases: list[str] = []

    for_el = For(
        items,
        key=lambda x: x,
        child=lambda item: Button(f"B{item}", width=90, height=32),
    )
    switch = Column(
        Text("Toggle"),
        role="switch",
        checked=toggled,
        numeric_value=toggled.map(lambda v: 1.0 if v else 0.0),
        width=100,
        height=30,
        focusable=True,
        on_click=lambda: toggled.update(lambda v: not v),
    )
    drag_target = Column(
        Text("Drag me"),
        width=100,
        height=30,
        on_pointer=lambda e: drag_phases.append(e.phase) or False,
    )
    first_line = Text("line 0", height=20, flex_shrink=0)
    scroll_view = Scroll(
        Column(
            first_line,
            *[Text(f"line {i}", height=20, flex_shrink=0) for i in range(1, 40)],
            flex_shrink=0,
        ),
        width=160,
        height=60,
    )

    with native_window_context(400, 320) as (context, _win):
        builder = UiBuilder(context, post=lambda fn: fn(), changed=lambda: None)
        backend = _MiniBackend(context, builder)
        builder.attach(NativeView(lambda: Column(for_el, switch, drag_target, scroll_view)))
        context.frame()
        driver = NativeAutomationDriver(backend, post=lambda fn: fn())

        entries = driver.snapshot("s", interactive=True)["entries"]
        b20_ref = next(e["ref"] for e in entries if e.get("text") == "B20")
        # Insert new leading item -> persistent ref of B20 unchanged and still resolves to B20.
        items.set([5, 10, 20])
        context.frame()
        entries2 = driver.snapshot("s", interactive=True)["entries"]
        b20_entry = next(e for e in entries2 if e.get("text") == "B20")
        assert b20_entry["ref"] == b20_ref
        assert driver._find_node("s", b20_ref).get("text") == "B20"

        # Semantic role/checked/numeric_value visible in entries & dict selector click toggles signal.
        sw_entries = driver.snapshot("s")["entries"]
        sw_entry = next(e for e in sw_entries if e.get("role") == "switch")
        assert sw_entry["checked"] is False
        assert sw_entry["numeric_value"] == 0.0
        driver.action(
            "click",
            session="s",
            params={"selector": {"role": "switch", "checked": False}, "settle": False},
        )
        assert toggled.value is True
        sw_after = next(
            e for e in driver.snapshot("s")["entries"] if e.get("role") == "switch"
        )
        assert sw_after["checked"] is True and sw_after["numeric_value"] == 1.0

        # hover / drag / wheel actions via driver
        driver.action(
            "hover",
            session="s",
            params={"selector": b20_ref, "settle": False},
        )
        drag_phases.clear()
        dt_node = builder.node_id(drag_target)
        dt_ref = f"@e{dt_node}"
        driver.snapshot("s")  # refresh refs cache
        driver.action(
            "drag",
            session="s",
            params={"selector": dt_ref, "dx": 60, "dy": 0, "settle": False},
        )
        assert drag_phases[0] == "down" and drag_phases[-1] == "up"
        assert drag_phases.count("move") >= 5

        scroll_node = builder.node_id(scroll_view)
        y_before = context.node_bounds(builder.node_id(first_line))["y"]
        driver.action(
            "wheel",
            session="s",
            params={"selector": f"@e{scroll_node}", "dy": 120, "settle": False},
        )
        y_after = context.node_bounds(builder.node_id(first_line))["y"]
        assert y_after < y_before - 50
