"""Dataclass-based typed IPC conversion and JSON serialization."""

from __future__ import annotations

import dataclasses
import datetime as _dt
import inspect
import types
import uuid as _uuid
from collections.abc import AsyncGenerator, AsyncIterable, AsyncIterator, Callable
from enum import Enum
from pathlib import Path
from typing import (
    Annotated,
    Any,
    Literal,
    Union,
    get_args,
    get_origin,
    is_typeddict,
)

from pywing.type_rules import (
    TypedIpcError,
    literal_values,
    type_hints_for,
    unwrap_annotated,
    validate_supported_annotation,
)

_MAX_DEPTH = 64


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


def _validate_conversion_type(tp: Any, path: list[Any]) -> None:
    try:
        validate_supported_annotation(tp)
    except TypedIpcError as exc:
        raise _fail(path, str(exc)) from exc


def _literal_match(tp: Any, value: Any) -> bool:
    return any(
        type(value) is type(literal) and value == literal
        for literal in literal_values(tp)
    )


def _is_special_type(tp: Any) -> bool:
    return (
        (isinstance(tp, type) and issubclass(tp, Path))
        or tp in (_dt.datetime, _dt.date, _uuid.UUID)
        or (isinstance(tp, type) and issubclass(tp, Enum))
    )


def _branch_priority(tp: Any, value: Any) -> int:
    tp = unwrap_annotated(tp)
    origin = get_origin(tp)
    if origin is Literal and _literal_match(tp, value):
        return 0
    if tp is type(None) and value is None:
        return 0
    if isinstance(tp, type) and dataclasses.is_dataclass(tp) and isinstance(value, tp):
        return 0
    if tp in (str, int, float, bool) and type(value) is tp:
        return 1
    if isinstance(tp, type) and dataclasses.is_dataclass(tp):
        return 2
    if is_typeddict(tp):
        return 3
    if _is_special_type(tp):
        return 3
    if origin in (list, tuple, dict):
        return 3
    if tp in (str, int, float, bool):
        return 4
    if tp is Any:
        return 5
    return 3


def _type_label(tp: Any) -> str:
    tp = unwrap_annotated(tp)
    return getattr(tp, "__name__", str(tp))


def _convert_union(args: tuple[Any, ...], value: Any, path: list[Any], depth: int) -> Any:
    attempts: list[tuple[int, Any, Any]] = []
    for branch in args:
        try:
            converted = _convert_value(branch, value, path, depth)
        except _ConversionFailure:
            continue
        attempts.append((_branch_priority(branch, value), branch, converted))
    if not attempts:
        names = ", ".join(_type_label(arg) for arg in args)
        raise _fail(path, f"value does not match any type in union ({names})")

    best_priority = min(priority for priority, _, _ in attempts)
    best = [item for item in attempts if item[0] == best_priority]
    if len(best) > 1:
        names = ", ".join(_type_label(item[1]) for item in best)
        raise _fail(path, f"ambiguous union value: matches {names}")
    return best[0][2]


def _convert_dataclass(cls: Any, value: Any, path: list[Any], depth: int) -> Any:
    if isinstance(value, cls):
        return value
    if not isinstance(value, dict):
        raise _fail(path, f"expected an object for {cls.__name__}")

    hints = type_hints_for(cls)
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
        try:
            converted[field.name] = _convert_value(
                hints[field.name], value[field.name], [*path, field.name], depth + 1
            )
        except _ConversionFailure as exc:
            issues.extend(exc.issues)
    if issues:
        raise _ConversionFailure(issues)

    try:
        return cls(**converted)
    except (TypeError, ValueError) as exc:
        raise _fail(path, str(exc)) from exc


def _convert_typed_dict(tp: Any, value: Any, path: list[Any], depth: int) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise _fail(path, "expected an object")
    hints = type_hints_for(tp)
    required = set(getattr(tp, "__required_keys__", set()))
    issues: list[dict[str, Any]] = [
        {"path": [*path, key], "message": "missing required field"}
        for key in sorted(required)
        if key not in value
    ]
    converted: dict[str, Any] = {}
    for key, field_tp in hints.items():
        if key not in value:
            continue
        try:
            converted[key] = _convert_value(
                field_tp, value[key], [*path, key], depth + 1
            )
        except _ConversionFailure as exc:
            issues.extend(exc.issues)
    if issues:
        raise _ConversionFailure(issues)
    return converted


def _convert_list(item_tp: Any, value: Any, path: list[Any], depth: int) -> list[Any]:
    if not isinstance(value, list):
        raise _fail(path, "expected an array")
    result: list[Any] = []
    issues: list[dict[str, Any]] = []
    for index, item in enumerate(value):
        try:
            result.append(_convert_value(item_tp, item, [*path, index], depth + 1))
        except _ConversionFailure as exc:
            issues.extend(exc.issues)
    if issues:
        raise _ConversionFailure(issues)
    return result


def _convert_tuple(
    args: tuple[Any, ...], value: Any, path: list[Any], depth: int
) -> tuple[Any, ...]:
    if not isinstance(value, (list, tuple)):
        raise _fail(path, "expected an array")
    if not args:
        return tuple(value)
    if len(args) == 2 and args[1] is Ellipsis:
        return tuple(_convert_list(args[0], list(value), path, depth))
    if len(value) != len(args):
        raise _fail(path, f"expected a tuple of length {len(args)}")
    result: list[Any] = []
    issues: list[dict[str, Any]] = []
    for index, (item_tp, item) in enumerate(zip(args, value, strict=True)):
        try:
            result.append(_convert_value(item_tp, item, [*path, index], depth + 1))
        except _ConversionFailure as exc:
            issues.extend(exc.issues)
    if issues:
        raise _ConversionFailure(issues)
    return tuple(result)


def _convert_dict(value_tp: Any, value: Any, path: list[Any], depth: int) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise _fail(path, "expected an object")
    result: dict[str, Any] = {}
    issues: list[dict[str, Any]] = []
    for key, item in value.items():
        try:
            result[key] = _convert_value(value_tp, item, [*path, key], depth + 1)
        except _ConversionFailure as exc:
            issues.extend(exc.issues)
    if issues:
        raise _ConversionFailure(issues)
    return result


def _convert_value(tp: Any, value: Any, path: list[Any], depth: int) -> Any:
    if depth > _MAX_DEPTH:
        raise _fail(path, f"maximum conversion depth ({_MAX_DEPTH}) exceeded")
    if tp is inspect.Parameter.empty or tp is Any:
        return value

    origin = get_origin(tp)
    if origin is Annotated:
        return _convert_value(get_args(tp)[0], value, path, depth)
    if origin in (Union, types.UnionType):
        return _convert_union(get_args(tp), value, path, depth)
    if origin is Literal:
        if _literal_match(tp, value):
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

    if tp is list or origin is list:
        (item_tp,) = get_args(tp) or (Any,)
        return _convert_list(item_tp, value, path, depth)
    if origin is tuple:
        return _convert_tuple(get_args(tp), value, path, depth)
    if tp is dict or origin is dict:
        args = get_args(tp) or (str, Any)
        return _convert_dict(args[1], value, path, depth)
    if is_typeddict(tp):
        return _convert_typed_dict(tp, value, path, depth)
    if isinstance(tp, type) and dataclasses.is_dataclass(tp):
        return _convert_dataclass(tp, value, path, depth)
    raise _fail(path, f"unsupported typed IPC annotation: {tp!r}")


def convert_value(tp: Any, value: Any) -> Any:
    """Convert a typed value, raising ``CommandValidationError`` on failure."""
    try:
        _validate_conversion_type(tp, [])
        return _convert_value(tp, value, [], 0)
    except _ConversionFailure as exc:
        raise CommandValidationError(exc.issues) from exc


def convert_arguments(handler: Callable[..., Any], kwargs: dict[str, Any]) -> dict[str, Any]:
    """Convert keyword arguments using their type annotations."""
    if not kwargs:
        return kwargs
    hints = type_hints_for(handler)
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
            _validate_conversion_type(tp, [name])
            converted[name] = _convert_value(tp, value, [name], 0)
        except _ConversionFailure as exc:
            issues.extend(exc.issues)
    if issues:
        raise CommandValidationError(issues)
    return converted


def serialize_return(handler: Callable[..., Any], result: Any) -> Any:
    """Serialize a command return value without return-schema validation."""
    return to_wire(result)


def async_stream_item_type(handler: Callable[..., Any]) -> tuple[bool, Any]:
    """Return ``(is_stream, item_type)`` for an async iterator return annotation."""
    hints = type_hints_for(handler)
    tp = hints.get("return", inspect.Parameter.empty)
    if tp is inspect.Parameter.empty or tp is Any:
        return False, Any
    tp = unwrap_annotated(tp)
    origin = get_origin(tp)
    if origin in (AsyncIterator, AsyncIterable, AsyncGenerator):
        args = get_args(tp)
        return True, (args[0] if args else Any)
    return False, Any


def serialize_stream_item(handler: Callable[..., Any], value: Any) -> Any:
    """Serialize one stream item without runtime item-schema validation."""
    return to_wire(value)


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
