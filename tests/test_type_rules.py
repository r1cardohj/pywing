from __future__ import annotations

import datetime as dt
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Literal, TypedDict

import pytest

from pywing import command, schema, typed_event
from pywing.commands import get_global_registry
from pywing.ipc_codegen import render_typescript
from pywing.typed_events import _EVENTS
from pywing.typed_ipc import (
    CommandValidationError,
    TypedIpcError,
    convert_arguments,
    convert_value,
    to_wire,
)


@schema
class Leaf:
    value: int


@schema
class TreeNode:
    name: str
    children: list["TreeNode"] = field(default_factory=list)


@schema
class Left:
    left: str


@schema
class Right:
    right: str


class Color(str, Enum):
    RED = "red"


class MixedEnum(Enum):
    A = 1
    B = "two"


class SimpleTD(TypedDict):
    name: str
    child: Leaf


def test_local_forward_refs_are_cached_outside_definition_scope() -> None:
    command_name = "test_local_forward_refs_cached"

    @schema
    class LocalLeaf:
        value: int

    class LocalPayload(TypedDict):
        main: LocalLeaf  # noqa: F821
        more: list[LocalLeaf]  # noqa: F821

    @command(name=command_name)
    def local_handler(payload: LocalPayload) -> LocalLeaf:  # noqa: F821
        return payload["main"]

    local_leaf_cls = LocalLeaf
    try:
        del LocalLeaf
        del LocalPayload
        out = convert_arguments(
            local_handler,
            {
                "payload": {
                    "main": {"value": 1},
                    "more": [{"value": 2}],
                    "extra": "ignored",
                }
            },
        )
        converted = out["payload"]
        assert set(converted) == {"main", "more"}
        assert isinstance(converted["main"], local_leaf_cls)
        assert isinstance(converted["more"][0], local_leaf_cls)

        ts, _, _ = render_typescript({"local_forward": local_handler})
        assert "export type LocalPayload" in ts
        assert "export type LocalLeaf" in ts
    finally:
        get_global_registry()._commands.pop(command_name, None)


def test_unresolved_local_annotation_fails_at_command_declaration() -> None:
    def missing_handler(value: Any) -> int:
        return value

    missing_handler.__annotations__ = {"value": "MissingFromScope", "return": int}
    with pytest.raises(TypedIpcError, match="MissingFromScope"):
        command(missing_handler)


def test_local_event_payload_fields_resolve_and_convert(monkeypatch) -> None:
    event_name = "test.local-event-payload"
    sent: list[dict[str, Any]] = []

    @schema
    class LocalItem:
        label: str

    @schema
    class LocalPayload:
        item: LocalItem  # noqa: F821
        items: list[LocalItem] = field(default_factory=list)  # noqa: F821

    monkeypatch.setattr(
        "pywing.typed_events._bridge_emit",
        lambda name, payload, *, window=None, hwnd=None: sent.append(payload) or True,
    )
    try:
        event = typed_event(event_name, LocalPayload)
        del LocalItem
        del LocalPayload
        assert event.emit({"item": {"label": "one"}}) is True
        assert sent == [{"item": {"label": "one"}, "items": []}]
    finally:
        _EVENTS.pop(event_name, None)


def test_union_priority_specificity_and_ambiguity() -> None:
    assert convert_value(Left | Right, {"left": "a"}) == Left("a")
    assert convert_value(Left | Right, {"right": "b"}) == Right("b")

    with pytest.raises(CommandValidationError, match="ambiguous union"):
        convert_value(Left | Right, {"left": "a", "right": "b"})

    with pytest.raises(CommandValidationError, match="does not match any type"):
        convert_value(Left | Right, [])

    int_value = convert_value(int | float, 1)
    float_value = convert_value(int | float, 1.5)
    assert int_value == 1 and type(int_value) is int
    assert float_value == 1.5 and type(float_value) is float

    string_in_union = convert_value(str | Color, "red")
    assert string_in_union == "red" and type(string_in_union) is str

    with pytest.raises(CommandValidationError, match="ambiguous union"):
        convert_value(int | str, 3.5)


def test_mutually_recursive_local_models_are_prepared_together() -> None:
    command_name = "test_mutually_recursive_local_models"

    @schema
    class LocalA:
        peer: LocalB | None = None  # noqa: F821

    @schema
    class LocalB:
        peer: LocalA | None = None  # noqa: F821

    @command(name=command_name)
    def identity(value: LocalA) -> LocalA:  # noqa: F821
        return value

    try:
        converted = convert_value(
            LocalA, {"peer": {"peer": {"peer": None}}}
        )
        assert converted.peer.peer.peer is None
    finally:
        get_global_registry()._commands.pop(command_name, None)


def test_local_stream_item_schema_is_prepared_for_codegen() -> None:
    command_name = "test_local_stream_item_schema"

    @schema
    class LocalChunk:
        text: str

    @command(name=command_name)
    async def stream_chunks(count: int = 1) -> AsyncIterator[LocalChunk]:  # noqa: F821
        for _ in range(count):
            yield LocalChunk("ok")

    try:
        ts, count, _ = render_typescript({"stream_chunks": stream_chunks})
        assert count == 1
        assert "export type LocalChunk" in ts
        assert "invokeStream<LocalChunk>" in ts
    finally:
        get_global_registry()._commands.pop(command_name, None)


def test_schema_options_inheritance_slots_kw_only_and_init_false() -> None:
    @schema
    class Plain:
        value: int

    @schema()
    class Called:
        value: int

    @schema(slots=True, kw_only=True, frozen=True)
    class OptionsModel:
        value: str
        tags: list[str] = field(default_factory=list)

    assert Plain(1).value == 1 and Called(2).value == 2
    frozen = convert_value(OptionsModel, {"value": "ok"})
    assert frozen.value == "ok" and frozen.tags == []
    params = OptionsModel.__dataclass_params__  # type: ignore[attr-defined]
    assert params.slots is True and params.kw_only is True

    @dataclass
    class BaseRecord:
        name: str

    @schema
    class DerivedRecord(BaseRecord):
        extra: int = 0
        derived: str = field(init=False)

        def __post_init__(self) -> None:
            self.derived = self.name.upper()

    converted = convert_value(
        DerivedRecord, {"name": "ada", "derived": "ignored", "unknown": True}
    )
    assert isinstance(converted, DerivedRecord)
    assert converted.extra == 0 and converted.derived == "ADA"
    assert to_wire(converted) == {"name": "ada", "extra": 0, "derived": "ADA"}

    command_name = "test_derived_schema_codegen"

    @command(name=command_name)
    def handler(record: DerivedRecord) -> DerivedRecord:
        return record

    try:
        ts, _, _ = render_typescript({"handler": handler})
        assert "name: string;" in ts
        assert "extra?: number;" in ts
        assert "derived?: string;" in ts
    finally:
        get_global_registry()._commands.pop(command_name, None)


def test_default_factory_isolation_and_recursive_schema() -> None:
    nested = convert_value(
        TreeNode,
        {
            "name": "root",
            "children": [{"name": "child", "children": [{"name": "leaf"}]}],
        },
    )
    assert isinstance(nested, TreeNode)
    assert isinstance(nested.children[0], TreeNode)
    assert to_wire(nested) == {
        "name": "root",
        "children": [
            {"name": "child", "children": [{"name": "leaf", "children": []}]}
        ],
    }

    first = TreeNode("first")
    first.children.append(TreeNode("child"))
    second = TreeNode("second")
    assert len(first.children) == 1 and second.children == []


def test_max_conversion_depth_returns_structured_error() -> None:
    value: dict[str, Any] = {"name": "leaf"}
    for index in range(80):
        value = {"name": f"node-{index}", "children": [value]}

    with pytest.raises(CommandValidationError) as excinfo:
        convert_value(TreeNode, value)
    assert "maximum conversion depth" in excinfo.value.issues[0]["message"]
    assert excinfo.value.issues[0]["path"]


def test_bare_dict_report_command_converts_and_generates_types() -> None:
    def e2e_finish(report: dict) -> bool:
        return isinstance(report, dict)

    def values(payload: list) -> list:
        return payload

    ts, count, _ = render_typescript({"e2e_finish": e2e_finish, "values": values})
    assert count == 2
    assert "report: Record<string, unknown>;" in ts
    assert "payload: Array<unknown>;" in ts
    assert convert_arguments(e2e_finish, {"report": {"checks": {"ok": True}}}) == {
        "report": {"checks": {"ok": True}}
    }


def test_typed_dict_extra_fields_are_ignored() -> None:
    converted = convert_value(
        SimpleTD, {"name": "n", "child": {"value": 1}, "extra": "drop"}
    )
    assert set(converted) == {"name", "child"}
    assert isinstance(converted["child"], Leaf)


@pytest.mark.parametrize(
    ("tp", "value"),
    [
        (str, "text"),
        (int, 1),
        (float, 1.5),
        (bool, True),
        (type(None), None),
        (list, ["a", {"nested": True}]),
        (list[int], [1, 2]),
        (dict, {"nested": {"values": [1, 2]}}),
        (dict[str, int], {"a": 1}),
        (tuple[int, str], [1, "a"]),
        (tuple[int, ...], [1, 2]),
        (Literal["a", 1, True], "a"),
        (Color, "red"),
        (Path, "a/b"),
        (dt.datetime, "2026-12-27T12:00:00"),
        (dt.date, "2026-12-27"),
        (uuid.UUID, str(uuid.uuid4())),
        (Leaf, {"value": 1}),
        (SimpleTD, {"name": "n", "child": {"value": 1}}),
        (Any, {"anything": True}),
    ],
)
def test_supported_annotations_work_in_codegen_and_runtime(tp: Any, value: Any) -> None:
    def handler(item: Any) -> Any:
        return item

    handler.__annotations__ = {"item": tp, "return": Any}
    ts, count, _ = render_typescript({"echo_value": handler})
    assert count == 1 and ts
    converted = convert_value(tp, value)
    assert converted is not None or value is None


@pytest.mark.parametrize(
    ("tp", "value"),
    [
        (set[str], ["a"]),
        (dict[int, int], {1: 2}),
        (Literal.__getitem__((1.5,)), 1.5),
        (MixedEnum, 1),
    ],
)
def test_unsupported_annotations_fail_in_codegen_and_runtime(
    tp: Any, value: Any
) -> None:
    def handler(item: Any) -> Any:
        return item

    handler.__annotations__ = {"item": tp, "return": Any}
    with pytest.raises(TypedIpcError):
        render_typescript({"unsupported": handler})
    with pytest.raises(CommandValidationError):
        convert_value(tp, value)
