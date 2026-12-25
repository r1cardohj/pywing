"""Typed IPC boundary conversion and validation for ``@command`` handlers.

Pydantic is a core dependency of pywing and is bundled by fastbuild into packaged
applications. Annotated command parameters are validated through cached
``TypeAdapter`` schemas using strict JSON semantics: scalar types are not
coerced from strings or booleans, while JSON string forms of ``Path``,
``datetime``, and string-valued ``Enum`` values deserialize to real Python
objects. Annotations without a Pydantic schema and ``Any`` pass through
unchanged for backward compatibility.
"""

from __future__ import annotations

import dataclasses
import datetime as _dt
import inspect
import json
import uuid as _uuid
from collections.abc import AsyncGenerator, AsyncIterable, AsyncIterator, Callable
from enum import Enum
from pathlib import Path
from typing import Annotated, Any, get_args, get_origin, get_type_hints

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


class ResponseValidationError(ValueError):
    """Raised when a handler's return value violates its return annotation."""

    def __init__(self, issues: list[dict[str, Any]]) -> None:
        self.issues = issues
        summary = "; ".join(
            f"{'.'.join(str(p) for p in issue['path']) or '<root>'}: {issue['message']}"
            for issue in issues[:4]
        )
        super().__init__(f"return value does not match return type annotation: {summary}")


def _base_model_cls() -> type | None:
    from pydantic import BaseModel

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


def _try_type_adapter(tp: Any) -> Any | None:
    try:
        return _type_adapter(tp)
    except Exception:
        return None


def _validate_with_adapter(ta: Any, value: Any, path: list[Any], issues: list[dict[str, Any]]) -> Any:
    from pydantic import ValidationError

    try:
        raw = json.dumps(value, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError):
        raw = None

    try:
        if raw is not None:
            return ta.validate_json(raw, strict=True)
        return ta.validate_python(value)
    except ValidationError as exc:
        issues.extend(_pydantic_issues(exc, path))
        return _INVALID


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


def _safe_type_hints(obj: Any) -> dict[str, Any]:
    try:
        return get_type_hints(obj, include_extras=True)
    except (NameError, TypeError):
        return dict(getattr(obj, "__annotations__", {}) or {})


def convert_arguments(handler: Callable[..., Any], kwargs: dict[str, Any]) -> dict[str, Any]:
    """Validate and convert keyword arguments via cached Pydantic adapters."""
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
        ta = _try_type_adapter(tp)
        if ta is None:
            continue
        result = _validate_with_adapter(ta, value, [name], issues)
        if result is not _INVALID:
            converted[name] = result
    if issues:
        raise CommandValidationError(issues)
    return converted


def serialize_return(handler: Callable[..., Any], result: Any) -> Any:
    """Validate and serialize a command's return value (FastAPI response_model style).

    - With a concrete return annotation (and a Pydantic schema for it): validate via
      cached ``TypeAdapter.validate_python`` (fills defaults, filters extra fields per
      model config, coerces dicts into models) and dump via ``dump_python(mode="json")``.
    - Without an annotation, with ``Any``, or for annotations without a Pydantic schema:
      encode JSON-safe output via :func:`to_wire` without imposing a schema.
    """
    hints = _safe_type_hints(handler)
    tp = hints.get("return", inspect.Parameter.empty)
    if tp is inspect.Parameter.empty or tp is Any:
        return to_wire(result)
    ta = _try_type_adapter(tp)
    if ta is None:
        return to_wire(result)
    from pydantic import ValidationError

    try:
        validated = ta.validate_python(result)
        return ta.dump_python(validated, mode="json")
    except ValidationError as exc:
        raise ResponseValidationError(_pydantic_issues(exc, [])) from exc
    except Exception as exc:  # noqa: BLE001 — serialization schema mismatch
        raise ResponseValidationError(
            [{"path": [], "message": f"{type(exc).__name__}: {exc}"}]
        ) from exc


def async_stream_item_type(handler: Callable[..., Any]) -> tuple[bool, Any]:
    """Return ``(is_stream, item_type)`` for an async iterator return annotation."""
    hints = _safe_type_hints(handler)
    tp = hints.get("return", inspect.Parameter.empty)
    if tp is inspect.Parameter.empty or tp is Any:
        return False, Any
    while get_origin(tp) is Annotated:
        tp = get_args(tp)[0]
    origin = get_origin(tp)
    if origin in (AsyncIterator, AsyncIterable, AsyncGenerator):
        args = get_args(tp)
        return True, (args[0] if args else Any)
    return False, Any


def serialize_stream_item(handler: Callable[..., Any], value: Any) -> Any:
    """Validate one stream item against the command's async iterator item type."""
    is_stream, item_tp = async_stream_item_type(handler)
    if not is_stream or item_tp is Any:
        return to_wire(value)
    ta = _try_type_adapter(item_tp)
    if ta is None:
        return to_wire(value)
    from pydantic import ValidationError

    try:
        validated = ta.validate_python(value)
        return ta.dump_python(validated, mode="json")
    except ValidationError as exc:
        raise ResponseValidationError(_pydantic_issues(exc, [])) from exc
    except Exception as exc:  # noqa: BLE001 — serialization schema mismatch
        raise ResponseValidationError(
            [{"path": [], "message": f"{type(exc).__name__}: {exc}"}]
        ) from exc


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
