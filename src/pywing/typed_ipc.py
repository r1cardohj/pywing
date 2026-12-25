"""Typed IPC boundary conversion and validation for ``@command`` handlers.

Plain JSON types, ``@dataclass``, ``Enum`` and ``Literal`` annotations are handled
with stdlib logic so packaged apps that never import Pydantic do not need it in
their bundle. ``BaseModel`` (and ``Annotated`` constraints) lazily delegate to
Pydantic ``TypeAdapter`` (cached per type).
"""

from __future__ import annotations

import dataclasses
import datetime as _dt
import inspect
import json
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

_INVALID = object()
_TYPE_ADAPTER_CACHE: dict[Any, Any] = {}


class TypedIpcError(ValueError):
    """Raised when a command annotation cannot be represented safely."""


class CommandValidationError(ValueError):
    """Raised when frontend arguments fail typed IPC validation."""

    def __init__(self, issues: list[dict[str, Any]]) -> None:
        self.issues = issues
        summary = "; ".join(
            f"{'.'.join(str(p) for p in issue['path']) or 'args'}: {issue['message']}"
            for issue in issues[:4]
        )
        if len(issues) > 4:
            summary += f" (+{len(issues) - 4} more)"
        super().__init__(f"invalid command arguments: {summary}")


def _base_model_cls() -> type | None:
    try:
        from pydantic import BaseModel
    except ImportError:
        return None
    return BaseModel


def _is_base_model_class(tp: Any) -> bool:
    bm = _base_model_cls()
    return bm is not None and isinstance(tp, type) and issubclass(tp, bm)


def _type_adapter(tp: Any):
    from pydantic import TypeAdapter

    try:
        ta = _TYPE_ADAPTER_CACHE.get(tp)
    except TypeError:
        ta = None
    if ta is not None:
        return ta
    ta = TypeAdapter(tp)
    try:
        _TYPE_ADAPTER_CACHE[tp] = ta
    except TypeError:
        pass
    return ta


def _pydantic_issues(exc: Exception, path: list[Any]) -> list[dict[str, Any]]:
    errors_fn = getattr(exc, "errors", None)
    errors = errors_fn(include_url=False) if callable(errors_fn) else []
    result: list[dict[str, Any]] = []
    for err in errors:
        loc = list(err.get("loc", ()))
        issue_path: list[Any] = list(path) + [
            item if isinstance(item, (str, int)) else str(item) for item in loc
        ]
        result.append(
            {
                "path": issue_path,
                "message": str(err.get("msg") or "invalid value"),
            }
        )
    if not result:
        result.append({"path": list(path), "message": str(exc)})
    return result


def _type_label(tp: Any) -> str:
    if tp is type(None) or tp is None:
        return "None"
    if isinstance(tp, type):
        return tp.__name__
    return str(tp)


def _is_float_like(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _strict_literal_match(value: Any, literal: Any) -> bool:
    if isinstance(literal, bool) or isinstance(value, bool):
        return type(value) is type(literal) and value == literal
    if isinstance(literal, int) and isinstance(value, int):
        return not isinstance(value, float) and value == literal
    return type(value) is type(literal) and value == literal


def _convert(tp: Any, value: Any, path: list[Any], issues: list[dict[str, Any]]) -> Any:
    if tp is inspect.Parameter.empty or tp is Any:
        return value

    origin = get_origin(tp)
    if origin is Annotated:
        base = get_args(tp)[0]
        if origin_meta_needs_pydantic(tp):
            try:
                return _type_adapter(tp).validate_python(value)
            except Exception as exc:  # pydantic ValidationError
                issues.extend(_pydantic_issues(exc, path))
                return _INVALID
        return _convert(base, value, path, issues)

    if tp is type(None) or tp is None:
        if value is None:
            return None
        issues.append({"path": list(path), "message": "expected null"})
        return _INVALID

    if tp is bool:
        if isinstance(value, bool):
            return value
        issues.append({"path": list(path), "message": "expected a boolean"})
        return _INVALID

    if tp is int:
        if isinstance(value, int) and not isinstance(value, bool):
            return value
        issues.append({"path": list(path), "message": "expected an integer"})
        return _INVALID

    if tp is float:
        if _is_float_like(value):
            return float(value)
        issues.append({"path": list(path), "message": "expected a number"})
        return _INVALID

    if tp is str:
        if isinstance(value, str):
            return value
        issues.append({"path": list(path), "message": "expected a string"})
        return _INVALID

    if isinstance(tp, type) and issubclass(tp, Path):
        if isinstance(value, str):
            return tp(value)
        issues.append({"path": list(path), "message": "expected a path string"})
        return _INVALID

    if tp is _dt.datetime:
        if isinstance(value, _dt.datetime):
            return value
        if isinstance(value, str):
            try:
                return _dt.datetime.fromisoformat(value)
            except ValueError:
                pass
        issues.append({"path": list(path), "message": "expected an ISO datetime string"})
        return _INVALID

    if tp is _dt.date:
        if isinstance(value, _dt.date) and not isinstance(value, _dt.datetime):
            return value
        if isinstance(value, str):
            try:
                return _dt.date.fromisoformat(value)
            except ValueError:
                pass
        issues.append({"path": list(path), "message": "expected an ISO date string"})
        return _INVALID

    if tp is _uuid.UUID:
        if isinstance(value, _uuid.UUID):
            return value
        if isinstance(value, str):
            try:
                return _uuid.UUID(value)
            except ValueError:
                pass
        issues.append({"path": list(path), "message": "expected a UUID string"})
        return _INVALID

    if origin is Union or origin is types.UnionType:
        args = get_args(tp)
        if value is None and type(None) in args:
            return None
        for arg in args:
            if arg is type(None):
                continue
            trial_issues: list[dict[str, Any]] = []
            result = _convert(arg, value, path, trial_issues)
            if not trial_issues:
                return result
        labels = " | ".join(_type_label(a) for a in args if a is not type(None))
        issues.append({"path": list(path), "message": f"expected {labels}"})
        return _INVALID

    if origin is Literal:
        literals = get_args(tp)
        for lit in literals:
            if _strict_literal_match(value, lit):
                return value
        issues.append(
            {
                "path": list(path),
                "message": "expected one of "
                + ", ".join(json.dumps(lit, ensure_ascii=False) for lit in literals),
            }
        )
        return _INVALID

    if isinstance(tp, type) and issubclass(tp, Enum):
        if isinstance(value, tp):
            return value
        try:
            return tp(value)
        except (ValueError, TypeError):
            issues.append(
                {
                    "path": list(path),
                    "message": f"expected a valid {_type_label(tp)} value",
                }
            )
            return _INVALID

    if origin is list:
        if not isinstance(value, list):
            issues.append({"path": list(path), "message": "expected an array"})
            return _INVALID
        (item_type,) = get_args(tp) or (Any,)
        out: list[Any] = []
        for index, item in enumerate(value):
            converted = _convert(item_type, item, path + [index], issues)
            if converted is not _INVALID:
                out.append(converted)
        return out

    if origin is tuple:
        if not isinstance(value, (list, tuple)):
            issues.append({"path": list(path), "message": "expected an array"})
            return _INVALID
        args = get_args(tp)
        if len(args) == 2 and args[1] is Ellipsis:
            return tuple(
                _convert(args[0], item, path + [i], issues)
                for i, item in enumerate(value)
            )
        if args and len(value) != len(args):
            issues.append(
                {"path": list(path), "message": f"expected {len(args)} elements"}
            )
            return _INVALID
        return tuple(
            _convert(arg, item, path + [i], issues)
            for i, (arg, item) in enumerate(zip(args, value, strict=True))
        )

    if origin is dict:
        if not isinstance(value, dict):
            issues.append({"path": list(path), "message": "expected an object"})
            return _INVALID
        key_type, val_type = get_args(tp) or (str, Any)
        if key_type not in (str, Any):
            issues.append({"path": list(path), "message": "dict keys must be strings"})
            return _INVALID
        out_dict: dict[str, Any] = {}
        for k, v in value.items():
            cv = _convert(val_type, v, path + [str(k)], issues)
            if cv is not _INVALID:
                out_dict[str(k)] = cv
        return out_dict

    if is_typeddict(tp):
        if not isinstance(value, dict):
            issues.append({"path": list(path), "message": "expected an object"})
            return _INVALID
        hints = _safe_type_hints(tp)
        required = set(getattr(tp, "__required_keys__", set()))
        out_td: dict[str, Any] = {}
        for key, field_tp in hints.items():
            if key not in value:
                if key in required:
                    issues.append({"path": path + [key], "message": "missing required field"})
                continue
            cv = _convert(field_tp, value[key], path + [key], issues)
            if cv is not _INVALID:
                out_td[key] = cv
        return out_td

    if isinstance(tp, type) and dataclasses.is_dataclass(tp):
        if isinstance(value, tp):
            return value
        if not isinstance(value, dict):
            issues.append({"path": list(path), "message": f"expected {_type_label(tp)} object"})
            return _INVALID
        hints = _safe_type_hints(tp)
        kwargs: dict[str, Any] = {}
        before = len(issues)
        for field in dataclasses.fields(tp):
            name = field.name
            field_tp = hints.get(name, field.type)
            if name in value:
                cv = _convert(field_tp, value[name], path + [name], issues)
                if cv is not _INVALID:
                    kwargs[name] = cv
            elif field.default is not dataclasses.MISSING:
                kwargs[name] = field.default
            elif field.default_factory is not dataclasses.MISSING:
                kwargs[name] = field.default_factory()
            else:
                issues.append({"path": path + [name], "message": "missing required field"})
        if len(issues) > before:
            return _INVALID
        return tp(**kwargs)

    if _is_base_model_class(tp):
        if isinstance(value, tp):
            return value
        try:
            return _type_adapter(tp).validate_python(value)
        except Exception as exc:  # pydantic ValidationError
            issues.extend(_pydantic_issues(exc, path))
            return _INVALID

    return value


def origin_meta_needs_pydantic(tp: Any) -> bool:
    args = get_args(tp)
    if not args:
        return False
    for meta in args[1:]:
        if type(meta).__module__.startswith("pydantic") or callable(meta):
            return True
    return False


def _safe_type_hints(obj: Any) -> dict[str, Any]:
    try:
        return get_type_hints(obj, include_extras=True)
    except (NameError, TypeError):
        return dict(getattr(obj, "__annotations__", {}) or {})


def convert_arguments(handler: Callable[..., Any], kwargs: dict[str, Any]) -> dict[str, Any]:
    """Validate and convert keyword arguments according to handler annotations."""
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
        result = _convert(tp, value, [name], issues)
        if result is not _INVALID:
            converted[name] = result
    if issues:
        raise CommandValidationError(issues)
    return converted


def to_wire(value: Any) -> Any:
    """Convert handler return values into JSON-serializable structures."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Enum):
        return to_wire(value.value)
    model_dump = getattr(value, "model_dump", None)
    if callable(model_dump):
        return to_wire(model_dump(mode="json"))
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
