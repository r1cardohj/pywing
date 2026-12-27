"""Shared annotation resolution and supported-type rules for typed IPC."""

from __future__ import annotations

import dataclasses
import datetime as _dt
import inspect
import sys
import types
import uuid as _uuid
from enum import Enum
from pathlib import Path
from typing import (
    Annotated,
    Any,
    ForwardRef,
    Literal,
    Union,
    get_args,
    get_origin,
    get_type_hints,
    is_typeddict,
)

_TYPE_HINTS_CACHE: dict[Any, dict[str, Any]] = {}
_SUPPORTED_CACHE: set[Any] = set()


class TypedIpcError(ValueError):
    """Raised when a command annotation cannot be represented safely."""


def _cache_get(cache: dict[Any, Any] | set[Any], key: Any) -> tuple[bool, Any]:
    try:
        if isinstance(cache, set):
            return key in cache, None
        return (key in cache), cache.get(key)
    except TypeError:
        return False, None


def _cache_put(cache: dict[Any, Any] | set[Any], key: Any, value: Any = None) -> None:
    try:
        if isinstance(cache, set):
            cache.add(key)
        else:
            cache[key] = value
    except TypeError:
        pass


def _module_globals(obj: Any) -> dict[str, Any]:
    fn_globals = getattr(obj, "__globals__", None)
    if isinstance(fn_globals, dict):
        return fn_globals
    module = sys.modules.get(getattr(obj, "__module__", ""))
    return vars(module) if module is not None else {}


def _has_unresolved(tp: Any, seen: set[int] | None = None) -> bool:
    if isinstance(tp, (str, ForwardRef)):
        return True
    origin = get_origin(tp)
    if origin is Literal or tp in (Any, inspect.Parameter.empty):
        return False
    if origin is Annotated:
        return _has_unresolved(get_args(tp)[0], seen)
    seen = seen if seen is not None else set()
    marker = id(tp)
    if marker in seen:
        return False
    seen.add(marker)
    return any(_has_unresolved(arg, seen) for arg in get_args(tp))


def type_hints_for(obj: Any, localns: dict[str, Any] | None = None) -> dict[str, Any]:
    cached, value = _cache_get(_TYPE_HINTS_CACHE, obj)
    if cached:
        return value

    namespace = dict(_module_globals(obj))
    if localns:
        namespace.update(localns)
    if isinstance(obj, type):
        namespace[obj.__name__] = obj
    try:
        hints = get_type_hints(
            obj, globalns=namespace, localns=namespace, include_extras=True
        )
    except (NameError, TypeError) as exc:
        raise TypedIpcError(
            f"could not resolve type annotations for {obj!r}: {exc}"
        ) from exc
    unresolved = [name for name, tp in hints.items() if _has_unresolved(tp)]
    if unresolved:
        names = ", ".join(unresolved)
        raise TypedIpcError(
            f"unresolved type annotations for {obj!r} field(s): {names}; "
            "declare them where the annotation types are in scope"
        )
    _cache_put(_TYPE_HINTS_CACHE, obj, hints)
    return hints


def prepare_type_hints(
    target: Any, *, localns: dict[str, Any] | None = None
) -> None:
    """Resolve target and nested model field hints while caller locals are available."""
    hints = type_hints_for(target, localns)
    for tp in hints.values():
        _prepare_annotation(tp, localns, set())


def _prepare_annotation(
    tp: Any, localns: dict[str, Any] | None, seen: set[int]
) -> None:
    origin = get_origin(tp)
    if origin is Annotated:
        _prepare_annotation(get_args(tp)[0], localns, seen)
        return
    if origin in (Union, types.UnionType):
        for arg in get_args(tp):
            _prepare_annotation(arg, localns, seen)
        return
    if origin is Literal:
        return
    if origin in (list, tuple, dict):
        for arg in get_args(tp):
            if arg is not Ellipsis:
                _prepare_annotation(arg, localns, seen)
        return
    if isinstance(tp, type) and (is_typeddict(tp) or dataclasses.is_dataclass(tp)):
        marker = id(tp)
        if marker in seen:
            return
        seen.add(marker)
        hints = type_hints_for(tp, localns)
        for field_tp in hints.values():
            _prepare_annotation(field_tp, localns, seen)


def unwrap_annotated(tp: Any) -> Any:
    while get_origin(tp) is Annotated:
        tp = get_args(tp)[0]
    return tp


def literal_values(tp: Any) -> tuple[Any, ...]:
    values = get_args(tp)
    for value in values:
        if type(value) not in (str, int, bool):
            raise TypedIpcError(
                f"Literal value {value!r} is unsupported; use str/int/bool values"
            )
    return values


def enum_values(tp: Any) -> list[Any]:
    values = [member.value for member in tp]
    if values and all(type(v) is str for v in values):
        return values
    if values and all(type(v) is int for v in values):
        return values
    raise TypedIpcError(
        f"enum {tp.__name__} must use only string or only int values (booleans excluded)"
    )


def validate_supported_annotation(tp: Any) -> None:
    cached, _ = _cache_get(_SUPPORTED_CACHE, tp)
    if cached:
        return
    _validate_annotation(tp, set())
    _cache_put(_SUPPORTED_CACHE, tp)


def _validate_annotation(tp: Any, seen: set[int]) -> None:
    if tp is inspect.Parameter.empty or tp is Any:
        return
    tp = unwrap_annotated(tp)
    origin = get_origin(tp)
    if origin in (Union, types.UnionType):
        for arg in get_args(tp):
            _validate_annotation(arg, seen)
        return
    if origin is Literal:
        literal_values(tp)
        return
    if tp is type(None) or tp is None or tp in (str, int, float, bool):
        return
    if isinstance(tp, type) and issubclass(tp, Path):
        return
    if tp in (_dt.datetime, _dt.date, _uuid.UUID):
        return
    if isinstance(tp, type) and issubclass(tp, Enum):
        enum_values(tp)
        return
    if tp is list or origin is list:
        (item,) = get_args(tp) or (Any,)
        _validate_annotation(item, seen)
        return
    if origin is tuple:
        for arg in get_args(tp):
            if arg is not Ellipsis:
                _validate_annotation(arg, seen)
        return
    if tp is dict or origin is dict:
        args = get_args(tp) or (str, Any)
        if args[0] is not str:
            raise TypedIpcError(
                f"dict key type {args[0]!r} is not str (JSON object keys are strings)"
            )
        _validate_annotation(args[1], seen)
        return
    if is_typeddict(tp) or (isinstance(tp, type) and dataclasses.is_dataclass(tp)):
        marker = id(tp)
        if marker in seen:
            return
        seen.add(marker)
        hints = type_hints_for(tp)
        if is_typeddict(tp):
            fields = hints.items()
        else:
            fields = ((field.name, hints.get(field.name, field.type)) for field in dataclasses.fields(tp))
        for _, field_tp in fields:
            _validate_annotation(field_tp, seen)
        return
    raise TypedIpcError(f"unsupported typed IPC annotation: {tp!r}")
