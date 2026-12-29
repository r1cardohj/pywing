from __future__ import annotations

from collections.abc import Callable, Hashable, Iterable
from typing import Generic, TypeVar, cast

import pywing.ui.protocol as p
from pywing.ui.elements import Element
from pywing.ui.signal import Binding, Signal, as_binding

T = TypeVar("T")
Branch = Element | Callable[[], Element | None] | None


class Show(Element):
    """A transparent container that switches its child when a condition changes."""

    kind = p.NodeKind.FRAGMENT

    def __init__(
        self,
        condition: bool | Signal[bool] | Binding[bool],
        when_true: Branch,
        when_false: Branch = None,
    ) -> None:
        super().__init__()
        self.condition = cast(Binding[bool] | None, as_binding(condition))
        self.static_condition = bool(cast(bool, condition)) if self.condition is None else False
        self.when_true = when_true
        self.when_false = when_false

    @property
    def visible(self) -> bool:
        return self.condition.value if self.condition is not None else self.static_condition


class For(Element, Generic[T]):
    """A transparent container that reconciles keyed children from a collection."""

    kind = p.NodeKind.FRAGMENT

    def __init__(
        self,
        items: Iterable[T] | Signal[Iterable[T]] | Binding[Iterable[T]],
        *,
        key: Callable[[T], Hashable],
        child: Callable[[T], Element],
    ) -> None:
        super().__init__()
        self.items = cast(Binding[Iterable[T]] | None, as_binding(items))
        self.static_items = tuple(cast(Iterable[T], items)) if self.items is None else ()
        self.key = key
        self.child = child

    @property
    def values(self) -> tuple[T, ...]:
        values = self.items.value if self.items is not None else self.static_items
        return tuple(values)
