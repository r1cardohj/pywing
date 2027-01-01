from __future__ import annotations

import json
import math
from typing import Any

import pytest

import pywing.ui.protocol as p
from pywing import ui
from pywing.ui import Grid, Signal, Splitter, Stack
from pywing.ui.elements import Column, Element, Row, _set_item_constraints
from pywing.ui.events import KeyEvent, PointerEvent


def _box(label: str = "") -> Column:
    return Column(label, width="fill")


def _ptr(
    phase: str, x: float = 0.0, y: float = 0.0, button: int = 1
) -> PointerEvent:
    return PointerEvent(x=x, y=y, button=button, modifiers=0, phase=phase)


def test_layout_primitives_are_ui_only_exports() -> None:
    import pywing

    for name in ("Grid", "Stack", "Splitter"):
        assert name in ui.__all__
        assert getattr(ui, name) is not None
        assert name not in pywing.__all__
        assert getattr(pywing, name, None) is None


def test_flex_grow_accepts_signal_and_binding_in_column_and_constraints() -> None:
    sig = Signal(2.0)
    col = Column(flex_grow=sig)
    assert p.PROP_FLEX_GROW in col.bindings
    assert col.properties[p.PROP_FLEX_GROW] == 2.0
    seen: list[float] = []
    col.bindings[p.PROP_FLEX_GROW].subscribe(seen.append)
    sig.set(3.5)
    assert col.bindings[p.PROP_FLEX_GROW].value == 3.5
    assert seen == [3.5]

    target = Element()
    other = Signal(1.25)
    _set_item_constraints(target, flex_grow=other)
    assert target.properties[p.PROP_FLEX_GROW] == 1.25
    other.set(4.0)
    assert target.bindings[p.PROP_FLEX_GROW].value == 4.0

    plain = Column(flex_grow=0.75)
    assert plain.properties[p.PROP_FLEX_GROW] == 0.75
    assert p.PROP_FLEX_GROW not in plain.bindings


def test_grid_validates_inputs() -> None:
    for bad in (0, -1, True, 2.5, "3"):
        with pytest.raises(ValueError):
            Grid(ui.Text("x"), columns=bad)
    with pytest.raises(ValueError):
        Grid(ui.Text("a"), "not-element", columns=2)
    with pytest.raises(ValueError):
        Grid(ui.Text("a"), columns=2, column_weights=[1.0])
    for bad_weights in ([0.0, 1.0], [-1.0, 1.0], [float("nan"), 1.0]):
        with pytest.raises(ValueError):
            Grid(ui.Text("a"), columns=2, column_weights=bad_weights)
    with pytest.raises(ValueError):
        Grid(ui.Text("a"), columns=2, row_weights=[1.0, 1.0])
    with pytest.raises(ValueError):
        Grid(ui.Text("a"), columns=2, row_weights=[0.0])
    with pytest.raises(ValueError):
        Grid(ui.Text("a"), columns=2, column_gap=-1)
    with pytest.raises(ValueError):
        Grid(ui.Text("a"), columns=2, align_items="invalid")
    with pytest.raises(ValueError):
        Grid(ui.Text("a"), columns=2, justify_items="space-between")


def test_grid_row_major_chunking_and_placeholders() -> None:
    items = [ui.Text(f"c{i}") for i in range(7)]
    grid = Grid(items, columns=3)
    assert grid.columns == 3
    assert grid.column_count == 3
    assert grid.row_count == 3
    assert len(grid.grid_rows) == 3
    assert all(isinstance(row, Row) for row in grid.grid_rows)
    for row in grid.grid_rows:
        assert len(row.children) == 3
        assert all(isinstance(cell, Column) for cell in row.children)
    assert grid.cell_wrappers[0][0].children == (items[0],)
    assert grid.cell_wrappers[1][2].children == (items[5],)
    assert grid.cell_wrappers[2][0].children == (items[6],)
    assert grid.cell_wrappers[2][1].children == ()
    assert grid.cell_wrappers[2][2].children == ()

    with_hole = Grid(items[0], None, items[1], columns=2)
    assert with_hole.row_count == 2
    assert with_hole.cell_wrappers[0][0].children == (items[0],)
    assert with_hole.cell_wrappers[0][1].children == ()
    assert with_hole.cell_wrappers[1][0].children == (items[1],)
    assert with_hole.cell_wrappers[1][1].children == ()

    empty = Grid(columns=3)
    assert empty.row_count == 0
    assert empty.grid_rows == ()
    assert empty.children == ()


def test_grid_weights_gaps_and_alignment_properties() -> None:
    cells = [ui.Text(str(i)) for i in range(6)]
    grid = Grid(
        cells,
        columns=3,
        column_weights=[1.0, 2.0, 1.0],
        row_weights=[2.0, 1.0],
        gap=12.0,
        align_items="center",
        justify_items="end",
    )
    assert grid.row_count == 2
    assert grid.properties[p.PROP_GAP] == 12.0
    for r, row in enumerate(grid.grid_rows):
        assert row.properties[p.PROP_GAP] == 12.0
        assert row.properties[p.PROP_FLEX_GROW] == (2.0, 1.0)[r]
        assert row.properties[p.PROP_FLEX_BASIS].value == 0.0
        for c, cell in enumerate(grid.cell_wrappers[r]):
            assert cell.properties[p.PROP_FLEX_GROW] == (1.0, 2.0, 1.0)[c]
            assert cell.properties[p.PROP_FLEX_BASIS].value == 0.0
            assert cell.properties[p.PROP_FLEX_SHRINK] == 1.0
            assert cell.properties[p.PROP_MIN_WIDTH].value == 0.0
            assert cell.properties[p.PROP_ALIGN] == p.ALIGN_CENTER
            assert cell.properties[p.PROP_JUSTIFY] == p.ALIGN_END

    auto_rows = Grid(cells[:3], columns=3, row_gap=5.0, column_gap=2.0)
    assert auto_rows.properties[p.PROP_GAP] == 5.0
    assert auto_rows.grid_rows[0].properties[p.PROP_GAP] == 2.0
    assert p.PROP_FLEX_GROW not in auto_rows.grid_rows[0].properties


def test_stack_single_mode_visibility_and_index_control() -> None:
    p0, p1, p2 = ui.Text("one"), ui.Text("two"), ui.Text("three")
    stack = Stack(p0, p1, p2, mode="single")
    assert stack.count == 3
    assert stack.index == 0
    vis = [w.bindings[p.PROP_VISIBLE] for w in stack.page_wrappers]
    assert [b.value for b in vis] == [True, False, False]

    stack.index_signal.set(1)
    assert stack.index == 1
    assert [b.value for b in vis] == [False, True, False]

    stack.next()
    assert stack.index == 2
    stack.next()
    assert stack.index == 2
    stack.previous()
    assert stack.index == 1

    assert stack.set_index(0) == 0
    assert stack.previous() == 0
    assert stack.set_index(99) == 2
    assert stack.set_index(-5) == 0

    stack.index_signal.set(99)
    assert stack.index == 2
    assert [b.value for b in vis] == [False, False, True]
    stack.index_signal.set(-10)
    assert stack.index == 0
    assert [b.value for b in vis] == [True, False, False]


def test_stack_external_signal_sync_and_validation() -> None:
    external = Signal(0)
    stack = Stack(ui.Text("a"), ui.Text("b"), index=external)
    external.set(1)
    assert stack.index == 1
    assert stack.page_wrappers[1].bindings[p.PROP_VISIBLE].value is True
    stack.set_index(0)
    assert external.value == 0

    with pytest.raises(ValueError):
        Stack(ui.Text("a"), index=1)
    with pytest.raises(ValueError):
        Stack(ui.Text("a"), index=-1)
    with pytest.raises(ValueError):
        Stack(ui.Text("a"), mode="bad")
    with pytest.raises(ValueError):
        Stack(ui.Text("a"), 123)

    empty = Stack()
    assert empty.count == 0
    assert empty.index == 0
    assert empty.children == ()

    all_stack = Stack(ui.Text("l0"), ui.Text("l1"), ui.Text("l2"), mode="all", height=100)
    assert all_stack.count == 3
    assert [w.properties[p.PROP_Z_INDEX] for w in all_stack.page_wrappers] == [0, 1, 2]
    assert all(w.properties[p.PROP_OVERLAY] is True for w in all_stack.page_wrappers)
    assert all(w.properties[p.PROP_VISIBLE] is True for w in all_stack.page_wrappers)


def test_splitter_validation_and_structure() -> None:
    with pytest.raises(ValueError):
        Splitter(ui.Text("only"))
    with pytest.raises(ValueError):
        Splitter(ui.Text("a"), None)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        Splitter(_box(), _box(), orientation="diagonal")
    with pytest.raises(ValueError):
        Splitter(_box(), _box(), min_sizes=[10.0])
    with pytest.raises(ValueError):
        Splitter(_box(), _box(), min_sizes=[10.0, -1.0])
    with pytest.raises(ValueError):
        Splitter(_box(), _box(), handle_size=0)
    with pytest.raises(ValueError):
        Splitter(_box(), _box(), ratios=[0.5])
    with pytest.raises(ValueError):
        Splitter(_box(), _box(), ratios=[1.0, 0.0])
    with pytest.raises(ValueError):
        Splitter(_box(), _box(), ratios=[-1.0, 2.0])

    split = Splitter(_box("a"), _box("b"), _box("c"), ratios=[1, 1, 2])
    assert math.isclose(sum(split.ratios), 1.0)
    assert split.ratios == pytest.approx([0.25, 0.25, 0.5])
    assert split.ratios_signal.value == split.ratios
    assert split.ratios is not split.ratios_signal.value
    assert split.count == 3
    assert split.handle_count == 2
    assert len(split.children) == 5
    assert split.properties[p.PROP_DIRECTION] == p.DIRECTION_ROW

    for handle in split.handles:
        assert handle.properties[p.PROP_ROLE] == "separator"
        assert handle.properties[p.PROP_CURSOR] == 4
        assert handle.properties[p.PROP_FOCUSABLE] is True
        assert "pointer" in handle.handlers
        assert "key" in handle.handlers
        assert handle.properties[p.PROP_FLEX_GROW] == 0.0

    for wrapper in split.pane_wrappers:
        assert wrapper.properties[p.PROP_FLEX_BASIS].value == 0.0
        assert wrapper.properties[p.PROP_MIN_WIDTH].value == 40.0

    vertical = Splitter([_box("a"), _box("b")], orientation="vertical", handle_size=8)
    assert vertical.properties[p.PROP_DIRECTION] == p.DIRECTION_COLUMN
    assert vertical.handles[0].properties[p.PROP_CURSOR] == 5
    assert vertical.handles[0].properties[p.PROP_HEIGHT].value == 8.0
    assert vertical.pane_wrappers[0].properties[p.PROP_MIN_HEIGHT].value == 40.0


def test_splitter_ratio_bindings_track_signal() -> None:
    split = Splitter(_box(), _box(), ratios=[1, 3])
    bindings = [w.bindings[p.PROP_FLEX_GROW] for w in split.pane_wrappers]
    assert [b.value for b in bindings] == pytest.approx([0.25, 0.75])
    split.ratios_signal.set([0.6, 0.4])
    assert [b.value for b in bindings] == pytest.approx([0.6, 0.4])
    split.set_ratios([2, 2])
    assert split.ratios == pytest.approx([0.5, 0.5])


def test_splitter_pointer_drag_redistributes_adjacent_pair() -> None:
    changes: list[list[float]] = []
    split = Splitter(
        _box(),
        _box(),
        _box(),
        ratios=[0.4, 0.4, 0.2],
        min_sizes=[20.0, 20.0, 20.0],
        on_change=changes.append,
        _size_provider=lambda: 400.0,
    )
    handle0 = split.handles[0]
    on_pointer = handle0.handlers["pointer"]

    assert on_pointer(_ptr("down", x=100.0, y=50.0)) is True
    assert on_pointer(_ptr("move", x=140.0, y=80.0)) is True
    assert split.ratios == pytest.approx([0.5, 0.3, 0.2])
    assert math.isclose(sum(split.ratios), 1.0)
    assert len(changes) == 1
    # Moving on a non-dragged handle does not hijack the active drag.
    assert split.handles[1].handlers["pointer"](_ptr("move", x=999.0)) is False
    assert on_pointer(_ptr("up", x=140.0)) is True
    assert on_pointer(_ptr("move", x=300.0)) is False
    assert split.ratios == pytest.approx([0.5, 0.3, 0.2])

    # Clamp to min_sizes at both extremes without negative ratios.
    on_pointer(_ptr("down", x=100.0))
    on_pointer(_ptr("move", x=10000.0))
    assert split.ratios[0] >= 20.0 / 400.0 - 1e-9
    assert split.ratios[1] >= 20.0 / 400.0 - 1e-9
    assert math.isclose(sum(split.ratios), 1.0)
    on_pointer(_ptr("move", x=-10000.0))
    assert split.ratios[0] == pytest.approx(20.0 / 400.0)
    assert all(r >= 0 for r in split.ratios)
    on_pointer(_ptr("cancel", x=-10000.0))

    # Non-primary button press is ignored.
    assert on_pointer(_ptr("down", x=10.0, button=3)) is False
    assert on_pointer(_ptr("move", x=500.0)) is False


def test_splitter_vertical_drag_and_keyboard_and_enabled() -> None:
    split = Splitter(
        _box(),
        _box(),
        orientation="vertical",
        min_sizes=[40.0, 40.0],
        _size_provider=lambda: 500.0,
    )
    handler = split.handles[0].handlers["pointer"]
    handler(_ptr("down", x=0.0, y=200.0))
    handler(_ptr("move", x=999.0, y=250.0))
    assert split.ratios == pytest.approx([0.6, 0.4])
    handler(_ptr("up", y=250.0))

    key_handler = split.handles[0].handlers["key"]
    assert key_handler(KeyEvent(key=40, modifiers=0)) is True
    assert split.ratios[0] == pytest.approx(0.62)
    assert key_handler(KeyEvent(key=38, modifiers=0)) is True
    assert split.ratios[0] == pytest.approx(0.6)
    assert key_handler(KeyEvent(key=39, modifiers=0)) is False

    horiz = Splitter(_box(), _box(), _size_provider=lambda: 1000.0)
    hk = horiz.handles[0].handlers["key"]
    assert hk(KeyEvent(key=39, modifiers=0)) is True
    assert horiz.ratios[0] == pytest.approx(0.52)
    assert hk(KeyEvent(key=37, modifiers=0)) is True
    assert horiz.ratios[0] == pytest.approx(0.5)
    assert hk(KeyEvent(key=40, modifiers=0)) is False

    disabled = Splitter(_box(), _box(), enabled=False, _size_provider=lambda: 400.0)
    assert disabled.handles[0].handlers["pointer"](_ptr("down", x=1.0)) is False
    assert disabled.handles[0].handlers["key"](KeyEvent(key=39, modifiers=0)) is False


def test_splitter_save_and_restore_state() -> None:
    saved_split = Splitter(
        _box(), _box(), _box(), orientation="vertical", ratios=[0.2, 0.3, 0.5]
    )
    state = saved_split.save_state()
    assert state["version"] == 1
    assert state["orientation"] == "vertical"
    assert state["ratios"] == pytest.approx([0.2, 0.3, 0.5])
    encoded = json.dumps(state)
    assert json.loads(encoded) == state

    changes: list[list[float]] = []
    restored = Splitter(
        _box(), _box(), _box(), orientation="vertical", on_change=changes.append
    )
    assert restored.restore_state(state) is True
    assert restored.ratios == pytest.approx([0.2, 0.3, 0.5])
    assert len(changes) == 1

    before = restored.ratios
    invalid_states: list[Any] = [
        None,
        {"version": 2, "ratios": [0.2, 0.3, 0.5]},
        {"version": True, "ratios": [0.2, 0.3, 0.5]},
        {"version": 1, "ratios": [0.5, 0.5]},
        {"version": 1, "ratios": [0.5, 0.0, 0.5]},
        {"version": 1, "ratios": [0.5, -0.1, 0.6]},
        {"version": 1, "ratios": [float("nan"), 0.5, 0.5]},
        {"version": 1, "ratios": "bad"},
        {"version": 1, "orientation": "horizontal", "ratios": [0.2, 0.3, 0.5]},
    ]
    for bad in invalid_states:
        assert restored.restore_state(bad) is False
        assert restored.ratios == before

    assert saved_split.set_ratios([1, 1, 1]) is None
    assert saved_split.restore_state(state) is True
    assert saved_split.ratios == pytest.approx([0.2, 0.3, 0.5])
