"""Dataclass-based typed IPC conversion and JSON serialization."""

from __future__ import annotations

import dataclasses
import datetime as _dt
import inspect
import types
import uuid as _uuid
from collections.abc import Callable
from enum import Enum
from pathlib import Path
from typing import (
    Annotated,
    Any,
    Literal,
    Union,
    get_args,
    get_origin,
    get_type_hints,
    is_typeddict,
)

_TYPE_HINTS_CACHE: dict[Any, dict[str, Any]] = {}


class TypedIpcError(ValueError):
    """Raised when a command annotation cannot be represented safely."""


class CommandValidationError(ValueError):
    """Raised when frontend arguments fail typed IPC conversion."""

    def __init__(self, issues: list[dict[str, Any]]) -> None:
        self.issues = issues
        summary = "; ".join(
            f"{'.'.join(str(p) for p in issue['path']) or 'args'}: {issue['message']}"
            for issue in issues[:4]
        )
        if len(issues) > 4:
            summary += f" (+{len(issues) - 4} more)"
        super().__init__(f"invalid command arguments: {summary}")


class _ConversionFailure(Exception):
    def __init__(self, issues: list[dict[str, Any]]) -> None:
        self.issues = issues


def _fail(path: list[Any], message: str) -> _ConversionFailure:
    return _ConversionFailure([{"path": list(path), "message": message}])


def _type_hints(obj: Any) -> dict[str, Any]:
    try:
        return _TYPE_HINTS_CACHE[obj]
    except (KeyError, TypeError):
        pass
    globalns = getattr(obj, "__globals__", None)
    hints = get_type_hints(obj, globalns=globalns, include_extras=True)
    try:
        _TYPE_HINTS_CACHE[obj] = hints
    except TypeError:
        pass
    return hints


def _safe_type_hints(obj: Any) -> dict[str, Any]:
    try:
        return _type_hints(obj)
    except (NameError, TypeError):
        return dict(getattr(obj, "__annotations__", {}) or {})


def _convert_dataclass(cls: type, value: Any, path: list[Any]) -> Any:
    if isinstance(value, cls):
        return value
    if not isinstance(value, dict):
        raise _fail(path, f"expected an object for {cls.__name__}")

    hints = _safe_type_hints(cls)
    fields = [field for field in dataclasses.fields(cls) if field.init]
    issues: list[dict[str, Any]] = []
    for field in fields:
        if (
            field.name not in value
            and field.default is dataclasses.MISSING
            and field.default_factory is dataclasses.MISSING
        ):
            issues.append(
                {
                    "path": [*path, field.name],
                    "message": "missing required field",
                }
            )

    converted: dict[str, Any] = {}
    for field in fields:
        if field.name not in value:
            continue
        field_path = [*path, field.name]
        try:
            converted[field.name] = _convert_value(
                hints.get(field.name, field.type), value[field.name], field_path
            )
        except _ConversionFailure as exc:
            issues.extend(exc.issues)
    if issues:
        raise _ConversionFailure(issues)

    try:
        return cls(**converted)
    except (TypeError, ValueError) as exc:
        raise _fail(path, str(exc)) from exc


def _convert_typed_dict(tp: Any, value: Any, path: list[Any]) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise _fail(path, "expected an object")
    hints = _safe_type_hints(tp)
    required = set(getattr(tp, "__required_keys__", set()))
    issues: list[dict[str, Any]] = [
        {"path": [*path, key], "message": "missing required field"}
        for key in required
        if key not in value
    ]
    converted = dict(value)
    for key, field_tp in hints.items():
        if key not in value:
            continue
        try:
            converted[key] = _convert_value(field_tp, value[key], [*path, key])
        except _ConversionFailure as exc:
            issues.extend(exc.issues)
    if issues:
        raise _ConversionFailure(issues)
    return converted


def _convert_list(item_tp: Any, value: Any, path: list[Any]) -> list[Any]:
    if not isinstance(value, list):
        raise _fail(path, "expected an array")
    result: list[Any] = []
    issues: list[dict[str, Any]] = []
    for index, item in enumerate(value):
        try:
            result.append(_convert_value(item_tp, item, [*path, index]))
        except _ConversionFailure as exc:
            issues.extend(exc.issues)
    if issues:
        raise _ConversionFailure(issues)
    return result


def _convert_tuple(args: tuple[Any, ...], value: Any, path: list[Any]) -> tuple[Any, ...]:
    if not isinstance(value, (list, tuple)):
        raise _fail(path, "expected an array")
    if not args:
        return tuple(value)
    if len(args) == 2 and args[1] is Ellipsis:
        return tuple(_convert_list(args[0], list(value), path))
    if len(value) != len(args):
        raise _fail(path, f"expected a tuple of length {len(args)}")
    result: list[Any] = []
    issues: list[dict[str, Any]] = []
    for index, (item_tp, item) in enumerate(zip(args, value, strict=True)):
        try:
            result.append(_convert_value(item_tp, item, [*path, index]))
        except _ConversionFailure as exc:
            issues.extend(exc.issues)
    if issues:
        raise _ConversionFailure(issues)
    return tuple(result)


def _convert_dict(value_tp: Any, value: Any, path: list[Any]) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise _fail(path, "expected an object")
    result: dict[str, Any] = {}
    issues: list[dict[str, Any]] = []
    for key, item in value.items():
        try:
            result[str(key)] = _convert_value(value_tp, item, [*path, str(key)])
        except _ConversionFailure as exc:
            issues.extend(exc.issues)
    if issues:
        raise _ConversionFailure(issues)
    return result


def _convert_value(tp: Any, value: Any, path: list[Any]) -> Any:
    if tp is inspect.Parameter.empty or tp is Any:
        return value
    if isinstance(tp, str):
        return value

    origin = get_origin(tp)
    if origin is Annotated:
        return _convert_value(get_args(tp)[0], value, path)
    if origin in (Union, types.UnionType):
        for arg in get_args(tp):
            try:
                return _convert_value(arg, value, path)
            except _ConversionFailure:
                continue
        raise _fail(path, "value does not match any type in union")
    if origin is Literal:
        for literal in get_args(tp):
            if type(value) is type(literal) and value == literal:
                return value
        raise _fail(path, "value does not match literal")
    if tp is type(None):
        if value is None:
            return None
        raise _fail(path, "expected null")

    if tp in (str, int, float, bool):
        return value
    if isinstance(tp, type) and issubclass(tp, Path):
        if isinstance(value, Path):
            return value
        if isinstance(value, str):
            return tp(value)
        raise _fail(path, "expected a path string")
    if tp is _dt.datetime:
        if isinstance(value, _dt.datetime):
            return value
        if isinstance(value, str):
            try:
                return _dt.datetime.fromisoformat(value)
            except ValueError as exc:
                raise _fail(path, "expected an ISO 8601 datetime") from exc
        raise _fail(path, "expected an ISO 8601 datetime string")
    if tp is _dt.date:
        if isinstance(value, _dt.date):
            return value
        if isinstance(value, str):
            try:
                return _dt.date.fromisoformat(value)
            except ValueError as exc:
                raise _fail(path, "expected an ISO 8601 date") from exc
        raise _fail(path, "expected an ISO 8601 date string")
    if tp is _uuid.UUID:
        if isinstance(value, _uuid.UUID):
            return value
        if isinstance(value, str):
            try:
                return _uuid.UUID(value)
            except ValueError as exc:
                raise _fail(path, "expected a UUID string") from exc
        raise _fail(path, "expected a UUID string")
    if isinstance(tp, type) and issubclass(tp, Enum):
        if isinstance(value, tp):
            return value
        try:
            return tp(value)
        except (TypeError, ValueError) as exc:
            raise _fail(path, f"invalid {tp.__name__} value") from exc

    if origin is list:
        (item_tp,) = get_args(tp) or (Any,)
        return _convert_list(item_tp, value, path)
    if origin is tuple:
        return _convert_tuple(get_args(tp), value, path)
    if origin is dict:
        args = get_args(tp) or (str, Any)
        return _convert_dict(args[1], value, path)
    if is_typeddict(tp):
        return _convert_typed_dict(tp, value, path)
    if isinstance(tp, type) and dataclasses.is_dataclass(tp):
        return _convert_dataclass(tp, value, path)
    return value


def convert_value(tp: Any, value: Any) -> Any:
    """Convert a typed value, raising ``CommandValidationError`` on failure."""
    try:
        return _convert_value(tp, value, [])
    except _ConversionFailure as exc:
        raise CommandValidationError(exc.issues) from exc


def convert_arguments(handler: Callable[..., Any], kwargs: dict[str, Any]) -> dict[str, Any]:
    """Convert keyword arguments using their type annotations."""
    if not kwargs:
        return kwargs
    hints = _safe_type_hints(handler)
    if not hints:
        return kwargs
    try:
        sig = inspect.signature(handler)
    except (TypeError, ValueError):
        return kwargs

    issues: list[dict[str, Any]] = []
    converted = dict(kwargs)
    for name, value in list(kwargs.items()):
        param = sig.parameters.get(name)
        if param is None or param.kind in (
            inspect.Parameter.VAR_POSITIONAL,
            inspect.Parameter.VAR_KEYWORD,
        ):
            continue
        tp = hints.get(name, inspect.Parameter.empty)
        if tp is inspect.Parameter.empty or tp is Any:
            continue
        try:
            converted[name] = _convert_value(tp, value, [name])
        except _ConversionFailure as exc:
            issues.extend(exc.issues)
    if issues:
        raise CommandValidationError(issues)
    return converted


def serialize_return(handler: Callable[..., Any], result: Any) -> Any:
    """Serialize a command return value without return-schema validation."""
    return to_wire(result)


def to_wire(value: Any) -> Any:
    """Convert handler return values into JSON-serializable structures."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Enum):
        return to_wire(value.value)
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {
            field.name: to_wire(getattr(value, field.name))
            for field in dataclasses.fields(value)
        }
    if isinstance(value, dict):
        return {str(k): to_wire(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [to_wire(item) for item in value]
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, (_dt.datetime, _dt.date)):
        return value.isoformat()
    if isinstance(value, _uuid.UUID):
        return str(value)
    return value
