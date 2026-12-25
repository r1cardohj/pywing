from __future__ import annotations

import asyncio
import datetime as dt
import uuid
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Annotated, Any, Literal

import pytest
from pydantic import BaseModel, Field

from pywing.commands import CommandRegistry, prepare_command
from pywing.ipc import IpcRouter
from pywing.typed_ipc import CommandValidationError, convert_arguments, to_wire


class Color(str, Enum):
    RED = "red"
    BLUE = "blue"


class Priority(int, Enum):
    LOW = 1
    HIGH = 2


class SubModel(BaseModel):
    count: int = Field(gt=0, description="positive count")


class MoveRequest(BaseModel):
    path: str = Field(min_length=1)
    mode: Color = Color.RED
    sub: SubModel | None = None
    tags: list[str] = Field(default_factory=list)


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
    tag: Annotated[int, Field(ge=0, le=10)] = 0,
) -> list[Color]:
    return colors


async def handler_async(order: OrderRequest) -> OrderRequest:
    await asyncio.sleep(0)
    return order


def test_pydantic_model_input_conversion_and_output() -> None:
    out = convert_arguments(handler_model, {"req": {"path": "abc", "mode": "blue", "sub": {"count": 2}}})
    req = out["req"]
    assert isinstance(req, MoveRequest)
    assert req.mode is Color.BLUE and req.tags == []

    wire = to_wire(req)
    assert wire == {"path": "abc", "mode": "blue", "sub": {"count": 2}, "tags": []}
    assert isinstance(wire["mode"], str)


def test_pydantic_validation_error_has_field_issue_paths() -> None:
    with pytest.raises(CommandValidationError) as excinfo:
        convert_arguments(handler_model, {"req": {"path": "", "sub": {"count": 0}}})
    issues = excinfo.value.issues
    paths = {tuple(issue["path"]) for issue in issues}
    assert ("req", "path") in paths
    assert ("req", "sub", "count") in paths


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


@pytest.mark.parametrize(
    ("kwargs", "ok"),
    [
        ({"name": "a", "count": True}, False),
        ({"name": "a", "count": "3"}, False),
        ({"name": "a", "count": 3, "ratio": 2}, True),
        ({"name": "a", "flag": 1}, False),
        ({"name": "a", "extra_unknown": "ignored-by-handler-binding"}, True),
    ],
)
def test_strict_primitive_types(kwargs, ok) -> None:
    filtered = {k: v for k, v in kwargs.items() if k != "extra_unknown"}
    if ok:
        out = convert_arguments(handler_primitives, filtered)
        assert out.get("count", 1) == filtered.get("count", 1)
    else:
        with pytest.raises(CommandValidationError):
            convert_arguments(handler_primitives, filtered)


def test_literal_union_annotated_and_containers() -> None:
    out = convert_arguments(
        handler_complex,
        {"colors": ["red", "blue"], "mapping": {"a": 1}, "tag": 5, "maybe": None},
    )
    assert out["colors"] == [Color.RED, Color.BLUE]

    for bad in (
        {"colors": ["green"], "mapping": {"a": 1}},
        {"colors": [], "mapping": {"a": True}},
        {"colors": [], "mapping": {}, "tag": 99},
        {"colors": [], "mapping": {}, "mode": "medium"},
    ):
        with pytest.raises(CommandValidationError):
            convert_arguments(handler_complex, bad)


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

    bad = router.handle_message({"id": "2", "cmd": "model", "args": {"req": {"path": ""}}})
    assert bad["ok"] is False
    assert bad["code"] == "validation_error"
    assert bad["details"]["issues"][0]["path"] == ["req", "path"]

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
            {"id": "4", "cmd": "model", "args": {"req": {"path": ""}}},
            runtime=runtime,
            on_done=on_done,
        )
        assert done.wait(timeout=5)
        assert replies and replies[0]["code"] == "validation_error"
    finally:
        runtime.stop()


def test_strict_json_input_deserializes_path_datetime_and_enum() -> None:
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


class PublicUser(BaseModel):
    name: str
    tags: list[str] = Field(default_factory=lambda: ["default-tag"])


def get_user() -> PublicUser:
    # Plain dict with extra sensitive field + omitted default field:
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


def test_return_model_validation_filters_and_defaults() -> None:
    registry = CommandRegistry()
    registry.register("get_user", get_user)
    registry.register("get_user_ok", get_user_ok)
    registry.register("list_return", list_return)
    router = IpcRouter(registry)

    out = router.handle_message({"id": 1, "cmd": "get_user", "args": {}})
    assert out == {
        "id": 1,
        "ok": True,
        "result": {"name": "Ada", "tags": ["default-tag"]},
    }

    ok = router.handle_message({"id": 2, "cmd": "get_user_ok", "args": {}})
    assert ok["result"] == {"name": "Ada", "tags": ["x"]}

    lst = router.handle_message({"id": 3, "cmd": "list_return", "args": {}})
    assert lst["result"] == [{"name": "A", "tags": ["default-tag"]}]


def test_response_validation_error_safety_and_debug_details() -> None:
    registry = CommandRegistry()
    registry.register("bad_return", bad_return)
    registry.register("wrong_prim", wrong_primitive_return)

    prod = IpcRouter(registry, debug=False)
    for cid, cmd in (("1", "bad_return"), ("2", "wrong_prim")):
        res = prod.handle_message({"id": cid, "cmd": cmd, "args": {}})
        assert res["ok"] is False
        assert res["code"] == "response_validation_error"
        assert res["error"] == "command returned an invalid response"
        assert "details" not in res

    dev = IpcRouter(registry, debug=True)
    dbg = dev.handle_message({"id": "3", "cmd": "bad_return", "args": {}})
    assert dbg["code"] == "response_validation_error"
    assert "details" in dbg and dbg["details"]["issues"]


def test_unannotated_and_any_return_still_serialize_models_cleanly() -> None:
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
