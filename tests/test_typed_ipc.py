from __future__ import annotations

import asyncio
import datetime as dt
import uuid
from dataclasses import dataclass, field, is_dataclass
from enum import Enum
from pathlib import Path
from typing import Annotated, Any, Literal, TypedDict

import pytest

from pywing import schema
from pywing.commands import CommandRegistry, prepare_command
from pywing.ipc import IpcRouter
from pywing.typed_ipc import CommandValidationError, convert_arguments, to_wire


class Color(str, Enum):
    RED = "red"
    BLUE = "blue"


class Priority(int, Enum):
    LOW = 1
    HIGH = 2


@schema
class SubModel:
    count: int


@schema
class MoveRequest:
    path: str
    mode: Color = Color.RED
    sub: SubModel | None = None
    tags: list[str] = field(default_factory=list)


@dataclass
class Address:
    city: str
    zip_code: str = "000000"


@dataclass
class OrderRequest:
    address: Address
    priority: Priority = Priority.LOW
    labels: list[str] = field(default_factory=list)


def handler_model(req: MoveRequest) -> MoveRequest:
    assert isinstance(req, MoveRequest)
    return req


def handler_dc(order: OrderRequest) -> OrderRequest:
    assert isinstance(order, OrderRequest)
    assert isinstance(order.address, Address)
    return order


def handler_primitives(name: str, count: int = 1, ratio: float = 1.0, flag: bool = False) -> dict[str, Any]:
    return {"name": name, "count": count, "ratio": ratio, "flag": flag}


def handler_complex(
    colors: list[Color],
    mapping: dict[str, int],
    mode: Literal["fast", "slow"] = "fast",
    maybe: int | None = None,
    tag: Annotated[int, "non-runtime metadata"] = 0,
) -> list[Color]:
    return colors


async def handler_async(order: OrderRequest) -> OrderRequest:
    await asyncio.sleep(0)
    return order


def test_schema_decorator_and_top_level_export() -> None:
    import pywing

    assert pywing.schema is schema and "schema" in pywing.__all__
    assert is_dataclass(MoveRequest) and MoveRequest.__pywing_schema__ is True
    first = MoveRequest("a")
    second = MoveRequest("b")
    first.tags.append("x")
    assert second.tags == []


def test_schema_input_conversion_and_output() -> None:
    out = convert_arguments(
        handler_model,
        {"req": {"path": "abc", "mode": "blue", "sub": {"count": 2}, "extra": True}},
    )
    req = out["req"]
    assert isinstance(req, MoveRequest)
    assert req.mode is Color.BLUE and req.tags == []
    assert not hasattr(req, "extra")

    wire = to_wire(req)
    assert wire == {"path": "abc", "mode": "blue", "sub": {"count": 2}, "tags": []}
    assert isinstance(wire["mode"], str)


def test_schema_conversion_error_has_field_issue_paths() -> None:
    with pytest.raises(CommandValidationError) as excinfo:
        convert_arguments(handler_model, {"req": {"path": "ok", "sub": [], "tags": "bad"}})
    issues = excinfo.value.issues
    paths = {tuple(issue["path"]) for issue in issues}
    assert ("req", "sub") in paths
    assert ("req", "tags") in paths


def test_dataclass_nested_and_enum_input_conversion() -> None:
    out = convert_arguments(handler_dc, {"order": {"address": {"city": "X"}, "priority": 2}})
    order = out["order"]
    assert isinstance(order, OrderRequest)
    assert order.address.zip_code == "000000"
    assert order.priority is Priority.HIGH

    wire = to_wire(order)
    assert wire["priority"] == 2
    assert wire["address"] == {"city": "X", "zip_code": "000000"}


def test_missing_required_field_in_dataclass_rejected() -> None:
    with pytest.raises(CommandValidationError) as excinfo:
        convert_arguments(handler_dc, {"order": {}})
    assert any(issue["path"] == ["order", "address"] for issue in excinfo.value.issues)


def test_scalar_values_pass_through_without_strict_validation() -> None:
    for values in (
        {"name": "a", "count": True},
        {"name": "a", "count": "3"},
        {"name": "a", "count": 3, "ratio": 2},
        {"name": "a", "flag": 1},
    ):
        out = convert_arguments(handler_primitives, values)
        assert out == values


def test_literal_union_annotated_and_containers() -> None:
    out = convert_arguments(
        handler_complex,
        {"colors": ["red", "blue"], "mapping": {"a": 1}, "tag": 99, "maybe": None},
    )
    assert out["colors"] == [Color.RED, Color.BLUE]

    for bad in (
        {"colors": ["green"], "mapping": {"a": 1}},
        {"colors": "red", "mapping": {"a": 1}},
        {"colors": [], "mapping": []},
        {"colors": [], "mapping": {}, "mode": "medium"},
    ):
        with pytest.raises(CommandValidationError):
            convert_arguments(handler_complex, bad)


class Payload(TypedDict):
    pair: tuple[int, ...]
    sub: SubModel


def test_tuple_and_typed_dict_conversion() -> None:
    def handler(payload: Payload, fixed: tuple[int, str]) -> Payload:
        return payload

    out = convert_arguments(
        handler,
        {
            "payload": {"pair": [1, 2], "sub": {"count": 1}, "extra": "kept"},
            "fixed": [3, "four"],
        },
    )
    assert out["payload"]["sub"] == SubModel(1)
    assert out["payload"]["pair"] == (1, 2)
    assert out["fixed"] == (3, "four")

    with pytest.raises(CommandValidationError) as excinfo:
        convert_arguments(handler, {"payload": {"sub": {"count": 1}}, "fixed": [1]})
    assert any(issue["path"] == ["payload", "pair"] for issue in excinfo.value.issues)


def test_path_datetime_uuid_serialization() -> None:
    u = uuid.uuid4()
    now = dt.datetime(2026, 12, 25, 10, 30, 0)
    val = to_wire({"p": Path("a/b"), "t": now, "u": u, "d": dt.date(2026, 1, 2)})
    assert val == {
        "p": str(Path("a/b")),
        "t": now.isoformat(),
        "u": str(u),
        "d": "2026-01-02",
    }


def test_prepare_command_and_router_wire_protocol() -> None:
    registry = CommandRegistry()
    registry.register("model", handler_model)
    registry.register("async_dc", handler_async)
    router = IpcRouter(registry)

    ok = router.handle_message({"id": "1", "cmd": "model", "args": {"req": {"path": "ok"}}})
    assert ok == {
        "id": "1",
        "ok": True,
        "result": {"path": "ok", "mode": "red", "sub": None, "tags": []},
    }

    bad = router.handle_message({"id": "2", "cmd": "model", "args": {"req": {"sub": []}}})
    assert bad["ok"] is False
    assert bad["code"] == "validation_error"
    assert any(issue["path"] == ["req", "path"] for issue in bad["details"]["issues"])

    async_ok = router.handle_message(
        {"id": "3", "cmd": "async_dc", "args": {"order": {"address": {"city": "Y"}}}}
    )
    assert async_ok["ok"] is True
    assert async_ok["result"]["address"] == {"city": "Y", "zip_code": "000000"}

    import threading

    from pywing.async_runtime import AsyncRuntime

    replies: list[dict] = []
    done = threading.Event()
    runtime = AsyncRuntime()
    runtime.start()
    try:
        def on_done(msg: dict) -> None:
            replies.append(msg)
            done.set()

        router.dispatch(
            {"id": "4", "cmd": "model", "args": {"req": {"sub": []}}},
            runtime=runtime,
            on_done=on_done,
        )
        assert done.wait(timeout=5)
        assert replies and replies[0]["code"] == "validation_error"
    finally:
        runtime.stop()


def test_strict_structural_input_deserializes_path_datetime_and_enum() -> None:
    def special(p: Path, at: dt.datetime, color: Color) -> dict:
        return {"p": str(p), "at": at.year, "color": color}

    out = convert_arguments(
        special,
        {"p": "a/b", "at": "2026-12-25T10:00:00", "color": "red"},
    )
    assert isinstance(out["p"], Path)
    assert isinstance(out["at"], dt.datetime)
    assert out["color"] is Color.RED


def test_unannotated_and_any_params_passthrough() -> None:
    def legacy(payload, data: Any) -> dict:
        return {"payload": payload, "data": data}

    out = convert_arguments(legacy, {"payload": 123, "data": {"x": True}})
    assert out == {"payload": 123, "data": {"x": True}}

    registry = CommandRegistry()
    registry.register("legacy", legacy)
    handler, args, kwargs = prepare_command(registry, "legacy", {"payload": 1, "data": 2})
    assert handler(*args, **kwargs) == {"payload": 1, "data": 2}


@schema
class PublicUser:
    name: str
    tags: list[str] = field(default_factory=lambda: ["default-tag"])


def get_user() -> PublicUser:
    return {"name": "Ada", "password_hash": "secret-hash"}


def get_user_ok() -> PublicUser:
    return PublicUser(name="Ada", tags=["x"])


def bad_return() -> PublicUser:
    return {"tags": "not-a-list"}


def wrong_primitive_return() -> str:
    return {"not": "a string"}


def list_return() -> list[PublicUser]:
    return [{"name": "A", "extra": 1}]


def unannotated_model_return():
    return PublicUser(name="NoAnnotation")


def any_return() -> Any:
    return PublicUser(name="AnyAnnotated")


def test_return_values_are_serialized_without_schema_validation() -> None:
    registry = CommandRegistry()
    registry.register("get_user", get_user)
    registry.register("get_user_ok", get_user_ok)
    registry.register("list_return", list_return)
    router = IpcRouter(registry)

    out = router.handle_message({"id": 1, "cmd": "get_user", "args": {}})
    assert out == {
        "id": 1,
        "ok": True,
        "result": {"name": "Ada", "password_hash": "secret-hash"},
    }

    ok = router.handle_message({"id": 2, "cmd": "get_user_ok", "args": {}})
    assert ok["result"] == {"name": "Ada", "tags": ["x"]}

    lst = router.handle_message({"id": 3, "cmd": "list_return", "args": {}})
    assert lst["result"] == [{"name": "A", "extra": 1}]


def test_return_annotations_do_not_enable_runtime_validation() -> None:
    registry = CommandRegistry()
    registry.register("bad_return", bad_return)
    registry.register("wrong_prim", wrong_primitive_return)
    router = IpcRouter(registry, debug=False)

    bad = router.handle_message({"id": "1", "cmd": "bad_return", "args": {}})
    wrong = router.handle_message({"id": "2", "cmd": "wrong_prim", "args": {}})
    assert bad == {"id": "1", "ok": True, "result": {"tags": "not-a-list"}}
    assert wrong == {"id": "2", "ok": True, "result": {"not": "a string"}}


def test_unannotated_and_any_return_still_serialize_dataclasses_cleanly() -> None:
    registry = CommandRegistry()
    registry.register("unann", unannotated_model_return)
    registry.register("anyret", any_return)
    router = IpcRouter(registry)
    assert router.handle_message({"id": 1, "cmd": "unann", "args": {}})["result"] == {
        "name": "NoAnnotation",
        "tags": ["default-tag"],
    }
    assert router.handle_message({"id": 2, "cmd": "anyret", "args": {}})["result"] == {
        "name": "AnyAnnotated",
        "tags": ["default-tag"],
    }


def test_core_schema_runtime_does_not_import_pydantic() -> None:
    import os
    import subprocess
    import sys

    script = r'''
import sys
class BlockPydantic:
    def find_spec(self, fullname, path=None, target=None):
        if fullname == "pydantic" or fullname.startswith("pydantic."):
            raise ModuleNotFoundError("pydantic disabled")
        return None
sys.meta_path.insert(0, BlockPydantic())
from pywing import command, schema
from pywing.ipc import IpcRouter
from pywing.commands import get_global_registry
@schema
class Item:
    name: str
@command
def make(item: Item) -> Item:
    assert isinstance(item, Item)
    return item
result = IpcRouter(get_global_registry()).handle_message({"id": 1, "cmd": "make", "args": {"item": {"name": "ok"}}})
assert result == {"id": 1, "ok": True, "result": {"name": "ok"}}, result
'''
    env = dict(os.environ)
    env["PYTHONPATH"] = str(Path(__file__).parents[1] / "src")
    proc = subprocess.run([sys.executable, "-c", script], env=env, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
