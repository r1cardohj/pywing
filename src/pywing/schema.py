"""Dataclass-based schema declarations for typed IPC."""

from __future__ import annotations

import dataclasses
from collections.abc import Callable
from typing import Any, TypeVar, dataclass_transform, overload

T = TypeVar("T")


@overload
@dataclass_transform()
def schema(cls: type[T], /) -> type[T]: ...


@overload
@dataclass_transform()
def schema(cls: None = None, /, **kwargs: Any) -> Callable[[type[T]], type[T]]: ...


def schema(cls: type[T] | None = None, /, **kwargs: Any) -> Any:
    """Declare a dataclass schema, optionally forwarding dataclass parameters."""

    def decorate(target: type[T]) -> type[T]:
        if not isinstance(target, type):
            raise TypeError("@schema must decorate a class")
        if "__dataclass_params__" in target.__dict__:
            raise TypeError("@schema cannot be applied to an existing dataclass")
        result = dataclasses.dataclass(target, **kwargs)
        result.__pywing_schema__ = True  # type: ignore[attr-defined]
        return result

    return decorate(cls) if cls is not None else decorate
