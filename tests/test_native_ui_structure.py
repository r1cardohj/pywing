from __future__ import annotations

import struct
from dataclasses import dataclass

import pytest

from pywing import Button, Column, For, Show, Signal, Text
from pywing.ui import protocol as p
from pywing.ui.builder import UiBuilder
from pywing.ui.view import NativeView


class FakeNative:
    def __init__(self) -> None:
        self.batches: list[bytes] = []

    def apply(self, operations: bytes) -> None:
        self.batches.append(operations)


def opcodes(data: bytes) -> list[int]:
    result: list[int] = []
    offset = 0
    while offset < len(data):
        size, opcode, _flags = struct.unpack_from("<IHH", data, offset)
        result.append(opcode)
        offset += size
    return result


def make_builder() -> tuple[UiBuilder, FakeNative]:
    native = FakeNative()
    return UiBuilder(native, post=lambda fn: fn(), changed=lambda: None), native


def test_show_switches_branches_and_unsubscribes_removed_nodes() -> None:
    logged_in = Signal(False)
    count = Signal(0)
    builder, native = make_builder()
    builder.attach(
        NativeView(
            lambda: Column(
                Show(
                    logged_in,
                    lambda: Text(count.map(str)),
                    lambda: Button("Login"),
                )
            )
        )
    )
    show_node = next(node for node, element in builder._elements.items() if isinstance(element, Show))
    old_button = next(node for node, element in builder._elements.items() if isinstance(element, Button))

    logged_in.set(True)

    assert len(native.batches) == 2
    assert old_button not in builder._elements
    text_node = next(node for node, element in builder._elements.items() if isinstance(element, Text))
    assert text_node in builder._child_nodes[show_node]
    assert p.OpCode.DESTROY_NODE in opcodes(native.batches[-1])
    assert p.OpCode.CREATE_NODE in opcodes(native.batches[-1])

    count.set(1)
    assert len(native.batches) == 3
    logged_in.set(False)
    assert len(native.batches) == 4
    assert text_node not in builder._elements
    count.set(2)
    assert len(native.batches) == 4
    builder.close()


@dataclass(frozen=True)
class Item:
    id: int
    title: str


def item_list(items: Signal[list[Item]]) -> NativeView:
    return NativeView(
        lambda: Column(
            For(
                items,
                key=lambda item: item.id,
                child=lambda item: Column(
                    Text(item.title),
                    Button("Select", on_click=lambda: None),
                ),
            )
        )
    )


def test_for_reorders_by_key_and_updates_changed_item_in_place() -> None:
    first = Item(1, "First")
    second = Item(2, "Second")
    items = Signal([first, second])
    builder, native = make_builder()
    builder.attach(item_list(items))
    for_node = next(node for node, element in builder._elements.items() if isinstance(element, For))
    state = builder._structures[for_node]
    original_rows = dict(state.rows)
    original_texts = {
        key: builder._child_nodes[node][0] for key, node in original_rows.items()
    }

    items.set([second, first])

    reorder = native.batches[-1]
    assert opcodes(reorder) == [p.OpCode.SET_CHILDREN]
    assert state.rows == {1: original_rows[1], 2: original_rows[2]}
    assert builder._child_nodes[for_node] == [original_rows[2], original_rows[1]]

    items.set([Item(1, "Updated"), second])

    update = native.batches[-1]
    assert p.OpCode.CREATE_NODE not in opcodes(update)
    assert p.OpCode.DESTROY_NODE not in opcodes(update)
    assert p.OpCode.SET_PROPERTY in opcodes(update)
    assert state.rows[1] == original_rows[1]
    assert builder._child_nodes[state.rows[1]][0] == original_texts[1]
    assert b"Updated" in update

    items.set([second])
    assert p.OpCode.DESTROY_NODE in opcodes(native.batches[-1])
    assert original_rows[1] not in builder._elements
    builder.close()


def test_for_rejects_duplicate_keys_without_changing_rows() -> None:
    item = Item(1, "First")
    items = Signal([item])
    builder, _native = make_builder()
    builder.attach(item_list(items))
    for_node = next(node for node, element in builder._elements.items() if isinstance(element, For))
    rows = dict(builder._structures[for_node].rows)

    with pytest.raises(ValueError, match="duplicate For key"):
        items.set([item, item])
    assert builder._structures[for_node].rows == rows
    builder.close()


def test_static_show_and_for_build_without_subscriptions() -> None:
    builder, native = make_builder()
    builder.attach(
        NativeView(
            lambda: Column(
                Show(True, Text("Visible"), Text("Hidden")),
                For([1, 2], key=lambda item: item, child=lambda item: Text(str(item))),
            )
        )
    )
    assert not builder._structure_subscriptions
    assert len(native.batches) == 1
    builder.close()


def test_for_preserves_nested_dynamic_subtrees_for_unchanged_items() -> None:
    first = Item(1, "First")
    second = Item(2, "Second")
    items = Signal([first, second])
    builder, native = make_builder()
    builder.attach(
        NativeView(
            lambda: For(
                items,
                key=lambda item: item.id,
                child=lambda item: Show(True, Text(item.title)),
            )
        )
    )
    for_node = next(node for node, element in builder._elements.items() if isinstance(element, For))
    original = dict(builder._structures[for_node].rows)

    items.set([second, first])

    assert opcodes(native.batches[-1]) == [p.OpCode.SET_CHILDREN]
    assert builder._structures[for_node].rows == original
    builder.close()
