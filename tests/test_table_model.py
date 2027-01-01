from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

import pytest

import pywing.ui.protocol as p
from pywing.ui import (
    Button,
    Column,
    Signal,
    Table,
    TableColumn,
    TableModel,
    Text,
    TextInput,
)
from pywing.ui.builder import UiBuilder
from pywing.ui.events import UiEvent
from pywing.ui.view import NativeView


@dataclass
class Person:
    id: int
    name: str
    age: int | None = None


@dataclass(frozen=True)
class FrozenRow:
    id: int
    name: str


class _Unhashable:
    __hash__ = None

    def __init__(self, value: int) -> None:
        self.value = value


class _FakeNative:
    def __init__(self) -> None:
        self.batches: list[bytes] = []
        self.bounds: dict[int, dict[str, float]] = {}

    def apply(self, operations: bytes) -> None:
        self.batches.append(operations)

    def node_bounds(self, node: int) -> dict[str, float]:
        return self.bounds.get(node, {"x": 0.0, "y": 0.0, "width": 600.0, "height": 36.0})


def _make_builder() -> tuple[UiBuilder, _FakeNative]:
    native = _FakeNative()
    return UiBuilder(native, post=lambda fn: fn(), changed=lambda: None), native


def test_column_validation_and_defaults() -> None:
    col = TableColumn("name")
    assert col.label == "name"
    assert col.width == 1.0
    assert col.min_width == 48.0
    assert col.parser is not None and col.parser("7") == "7"
    for kwargs in (
        {"key": ""},
        {"key": "x", "width": 0},
        {"key": "x", "width": -1},
        {"key": "x", "min_width": 15},
        {"key": "x", "align": "left"},
    ):
        with pytest.raises((ValueError, TypeError)):
            TableColumn(**kwargs)
    with pytest.raises(ValueError):
        Table([], [])
    with pytest.raises(ValueError):
        Table([], [TableColumn("x")], row_height=0)
    with pytest.raises(ValueError):
        Table([], [TableColumn("x")], header_height=-1)


def test_model_mapping_and_object_rows_keys_and_fields() -> None:
    rows = [{"id": 10, "name": "A"}, Person(20, "B", 30)]
    model = TableModel(rows)
    assert model.field_value(rows[0], "name") == "A"
    assert model.field_value(rows[1], "name") == "B"
    assert model.field_value(rows[1], "missing") is None
    assert model.row_key(rows[0], 0) == 10
    # Default dataclass instances are unhashable and have no "id" mapping key -> fallback index.
    assert model.row_key(rows[1], 7) == 7
    # Hashable non-mapping object uses itself as key.
    frozen = FrozenRow(3, "F")
    assert TableModel([frozen]).row_key(frozen, 0) == frozen
    assert model.row_key(_Unhashable(1), 5) == 5

    m2 = TableModel([Person(1, "X"), Person(2, "Y")], key="id")
    assert [k for k, _ in m2.visible_items()] == [1, 2]
    m3 = TableModel(["a", "b"], key=lambda item: f"k-{item}")
    assert [k for k, _ in m3.visible_items()] == ["k-a", "k-b"]
    assert TableModel(["x"]).row_key("x", 0) == "x"


def test_model_sort_cycle_stability_and_mixed_values() -> None:
    rows = [
        {"id": 1, "v": 3},
        {"id": 2, "v": 1},
        {"id": 3, "v": 1},
        {"id": 4, "v": None},
        {"id": 5, "v": "a"},
        {"id": 6, "v": "B"},
    ]
    model = TableModel(rows, key="id")
    model.set_sort("v", True)
    asc = model.visible_items()
    assert asc[-1][0] == 4  # None always last

    model.set_sort(None)
    assert [k for k, _ in model.visible_items()] == [1, 2, 3, 4, 5, 6]

    model.toggle_sort("v")
    assert model.sort_key == "v" and model.sort_ascending is True
    model.toggle_sort("v")
    assert model.sort_key == "v" and model.sort_ascending is False
    model.toggle_sort("v")
    assert model.sort_key is None

    stable = TableModel(
        [{"id": 1, "g": "x"}, {"id": 2, "g": "x"}, {"id": 3, "g": "a"}], key="id"
    )
    stable.set_sort("g", True)
    assert [k for k, _ in stable.visible_items()] == [3, 1, 2]
    stable.set_sort("g", False)
    assert [k for k, _ in stable.visible_items()] == [1, 2, 3]

    counter: list[int] = []
    unsub2 = stable.subscribe(lambda: counter.append(1))
    stable.set_sort("g", False)
    assert counter == []  # unchanged sort state does not notify
    stable.set_sort("g", True)
    assert counter == [1]
    unsub2()
    stable.set_sort("g", False)
    assert counter == [1]


def test_model_filter_update_and_notifications() -> None:
    rows = [
        {"id": 1, "name": "Alpha", "role": "Dev"},
        {"id": 2, "name": "Beta", "role": "Ops"},
        {"id": 3, "name": "Gamma", "role": "dev"},
    ]
    model = TableModel(rows, key="id", search_fields=["name"])
    calls: list[int] = []
    unsub = model.subscribe(lambda: calls.append(1))
    model.set_filter("ALP")
    assert model.visible_count == 1 and model.total_count == 3
    model.set_filter("")
    assert model.visible_count == 3
    model.search_fields = None
    model.set_filter("ops")
    assert [k for k, _ in model.visible_items()] == [2]
    model.set_filter_predicate(lambda r: r["id"] >= 2)
    assert [k for k, _ in model.visible_items()] == [2, 3]
    model.set_filter_predicate(None)
    assert model.visible_count == 3
    assert len(calls) == 5
    unsub()
    model.set_filter("Beta")
    assert len(calls) == 5
    model.set_filter("")

    model.set_rows([{"id": 9, "name": "Beta 2", "role": "Ops"}])
    assert model.total_count == 1
    assert model.row_by_key(9) == {"id": 9, "name": "Beta 2", "role": "Ops"}
    assert model.update_cell(9, "name", "Changed") is True
    assert model.row_by_key(9)["name"] == "Changed"
    assert model.update_cell(999, "name", "Nope") is False

    person_model = TableModel([Person(1, "Pat", 20)], key="id")
    assert person_model.update_cell(1, "age", 33) is True
    assert person_model.row_by_key(1).age == 33

    immutable = TableModel([FrozenRow(1, "Frozen")], key="id")
    assert immutable.update_cell(1, "name", "New") is False


def test_model_sort_filter_set_rows_preserves_settings_and_perf() -> None:
    rows = [{"id": i, "name": f"Row {i}", "size": (i * 37) % 100} for i in range(10_000)]
    model = TableModel(rows, key="id", search_fields=["name"])
    start = time.perf_counter()
    model.set_rows(rows)
    model.set_sort("size", False)
    model.set_filter("row 1")
    visible = model.visible_items()
    elapsed = time.perf_counter() - start
    assert elapsed < 3.0
    assert visible
    sizes = [row["size"] for _k, row in visible]
    assert sizes == sorted(sizes, reverse=True)
    model.set_rows(rows)
    assert model.sort_key == "size" and model.filter_query == "row 1"


def test_table_selection_weights_and_model_refresh() -> None:
    selected: list[list[Any]] = []
    rows = [
        {"id": 1, "name": "One", "qty": 2},
        {"id": 2, "name": "Two", "qty": 5},
        {"id": 3, "name": "Three", "qty": 7},
    ]
    table = Table(
        TableModel(rows, key="id", search_fields=["name"]),
        [
            {"key": "name", "label": "Name", "width": 2.0},
            TableColumn("qty", width=1.0),
        ],
        on_select=lambda keys: selected.append(list(keys)),
        zebra=True,
    )
    table.select_key(1)
    assert table.selected_keys.value == [1]
    table.select_key(3, toggle=True)
    assert table.selected_keys.value == [1, 3]
    table.select_key(3, toggle=True)
    assert table.selected_keys.value == [1]
    table.select_key(1)
    table.select_key(3, extend=True)
    assert table.selected_keys.value == [1, 2, 3]
    assert [r["id"] for r in table.selected_rows] == [1, 2, 3]
    table.select_all()
    assert table.selected_keys.value == [1, 2, 3]
    table.clear_selection()
    assert table.selected_keys.value == []
    assert selected[-1] == []

    # Header and rendered body cells resolve equal flex_grow from shared weights.
    for index in range(2):
        h_prop = table.header_tracks[index].properties[p.PROP_FLEX_GROW]
        row_el = table.list.child(table._view_items_signal.value[0])
        c_prop = row_el.children[index].properties[p.PROP_FLEX_GROW]
        assert h_prop == c_prop == float(table.columns[index].width)
        assert table.header_tracks[index].bindings[p.PROP_FLEX_GROW].value == (
            row_el.children[index].bindings[p.PROP_FLEX_GROW].value
        )
    table.weights_signal.set([3.0, 5.0])
    assert table.header_tracks[0].bindings[p.PROP_FLEX_GROW].value == 3.0
    row_el = table.list.child(table._view_items_signal.value[0])
    assert row_el.children[1].bindings[p.PROP_FLEX_GROW].value == 5.0

    # External model filter/sort/set_rows updates VirtualList items Signal.
    table.set_filter("One")
    assert len(table._view_items_signal.value) == 1
    assert table.visible_count == 1 and table.visible_rows[0]["id"] == 1
    table.set_filter("")
    table.model.set_rows(rows[:2])
    assert len(table._view_items_signal.value) == 2
    table.refresh()
    assert len(table._view_items_signal.value) == 2

    # Pure label header Text stays exact column label; separate arrow Text.
    header_texts = [
        el.properties[p.PROP_TEXT]
        for el in table.header_tracks[0].children[0].children[0].children
        if isinstance(el, Text)
    ]
    assert header_texts[0] == "Name"


def test_table_editing_and_callbacks() -> None:
    rows = [{"id": 1, "name": "Alpha", "qty": 4}]
    edits: list[tuple[Any, str, Any]] = []
    table = Table(
        rows,
        [
            TableColumn("name", editable=True, formatter=lambda v: f"*{v}*"),
            TableColumn("qty", editable=True, parser=int),
            TableColumn("locked"),
        ],
        on_edit=lambda rk, ck, val: edits.append((rk, ck, val)),
    )
    assert table.start_edit(1, "locked") is False
    assert table.start_edit(999, "name") is False

    assert table.start_edit(1, "name") is True
    assert table.editing_cell == (1, "name")
    rendered = table._render_row(table._view_items_signal.value[0])
    assert isinstance(rendered.children[0].children[0], TextInput)
    table._edit_draft = "Beta"
    assert table.commit_edit() is True
    assert table.editing_cell is None and edits[-1] == (1, "name", "Beta")
    assert table.model.row_by_key(1)["name"] == "Alpha"  # custom on_edit intercepted

    # Default model write-back + parser validation.
    default_table = Table(rows, [TableColumn("qty", editable=True, parser=int)])
    assert default_table.start_edit(1, "qty") is True
    default_table._edit_draft = "not-an-int"
    assert default_table.commit_edit() is False
    assert default_table.editing_cell == (1, "qty")
    assert default_table.model.row_by_key(1)["qty"] == 4
    default_table._edit_draft = "42"
    assert default_table.commit_edit() is True
    assert default_table.model.row_by_key(1)["qty"] == 42

    assert default_table.start_edit(1, "qty") is True
    default_table._edit_draft = "999"
    default_table.cancel_edit()
    assert default_table.editing_cell is None
    assert default_table.model.row_by_key(1)["qty"] == 42
    label_row = default_table._render_row(default_table._view_items_signal.value[0])
    assert isinstance(label_row.children[0].children[0], Text)
    assert label_row.children[0].children[0].properties[p.PROP_TEXT] == "42"

    custom = Table(
        rows,
        [TableColumn("name", cell=lambda row: Button(str(row["name"])))],
    )
    custom_row = custom.list.child(custom._view_items_signal.value[0])
    assert isinstance(custom_row.children[0].children[0], Button)

    # Resize handler pair math and header label exactness.
    resize_table = Table(
        rows,
        [TableColumn("name", label="Name"), TableColumn("qty", label="Qty")],
        _size_provider=lambda: 400.0,
    )
    handler = resize_table.handles[0].handlers["pointer"]
    from pywing.ui.events import PointerEvent

    assert handler(PointerEvent(100.0, 10.0, 1, 0, "down")) is True
    assert handler(PointerEvent(150.0, 10.0, 0, 0, "move")) is True
    assert handler(PointerEvent(150.0, 10.0, 0, 0, "up")) is True
    weights = resize_table.weights_signal.value
    assert weights[0] > weights[1]


def test_uibuilder_virtualization_and_edit_reconcile_no_leak() -> None:
    big_rows = [{"id": i, "name": f"Item {i}", "qty": i} for i in range(10_000)]
    table = Table(
        big_rows,
        [
            TableColumn("name", editable=True),
            TableColumn("qty", editable=True, parser=int),
        ],
        height=360.0,
    )
    builder, _native = _make_builder()
    builder.attach(NativeView(lambda: Column(table, height=400.0)))

    list_node = builder.node_id(table.list)
    state = builder._virtuals[list_node]
    assert len(state.rows) < 100
    row_nodes = [
        el for el in builder._elements.values() if el.properties.get(p.PROP_ROLE) == "row"
    ]
    assert len(row_nodes) < 100

    # Materialize through a few visible indices so row 0 is present.
    assert 0 in state.rows
    baseline_elements = len(builder._elements)
    row0_node = state.rows[0]
    original_qty = big_rows[0]["qty"]

    for cycle in range(10):
        assert table.start_edit(0, "qty") is True
        editors = [
            nid for nid, el in builder._elements.items() if isinstance(el, TextInput)
        ]
        assert len(editors) == 1
        editor_node = editors[0]
        builder.dispatch(
            UiEvent(p.EventType.CHANGE, editor_node, cycle * 10 + 1, value=f"{100 + cycle}")
        )
        if cycle == 0:
            # Invalid parse keeps editor open and does not write model.
            assert table.commit_edit("abc") is False
            assert table.editing_cell == (0, "qty")
        assert table.commit_edit() is True
        assert table.editing_cell is None
        assert len(builder._elements) == baseline_elements
        assert all(not isinstance(el, TextInput) for el in builder._elements.values())
        # Row root node is reused, not recreated.
        assert builder._virtuals[list_node].rows[0] == row0_node

        # Cancel path via Escape key event on editor.
        assert table.start_edit(0, "qty") is True
        editors = [
            nid for nid, el in builder._elements.items() if isinstance(el, TextInput)
        ]
        assert len(editors) == 1
        builder.dispatch(
            UiEvent(p.EventType.KEY, editors[0], cycle * 10 + 2, detail=27, value=0)
        )
        assert table.editing_cell is None
        assert len(builder._elements) == baseline_elements

    assert big_rows[0]["qty"] != original_qty
    # Committed text exists in a reconciled native Text element's properties.
    expected_text = str(big_rows[0]["qty"])
    text_values = {
        el.properties.get(p.PROP_TEXT)
        for el in builder._elements.values()
        if isinstance(el, Text)
    }
    assert expected_text in text_values

    # Custom cell factory switching root types across refreshes reconciles cleanly.
    toggle_flag = Signal(False)
    custom_table = Table(
        big_rows[:5],
        [
            TableColumn(
                "name",
                cell=lambda row: Button(row["name"])
                if toggle_flag.value
                else Text(row["name"]),
            )
        ],
        height=200.0,
    )
    builder2, _ = _make_builder()
    builder2.attach(NativeView(lambda: custom_table))
    for _ in range(4):
        toggle_flag.set(not toggle_flag.value)
        custom_table.refresh()
    assert len(builder2._elements) > 0
    builder.close()
    builder2.close()
