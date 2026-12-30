from __future__ import annotations

from collections.abc import Callable, Hashable, Iterable
from typing import Any, Generic, TypeVar, cast

import pywing.ui.protocol as p
from pywing.ui.elements import Element, Scroll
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


class VirtualList(Scroll):
    """A Scroll backed by native fixed-extent windowing that materializes only visible rows."""

    def __init__(
        self,
        items: Iterable[T] | Signal[Iterable[T]] | Binding[Iterable[T]],
        *,
        item_height: float,
        child: Callable[[T], Element],
        item_gap: float = 0.0,
        overscan: int = 3,
        width: float | str | p.Length | None = "fill",
        height: float | str | p.Length | None = 240,
        scroll_y: float | Signal[float] = 0.0,
        on_scroll: Callable[[Any], Any] | None = None,
        padding: float | tuple[float, ...] | p.Insets = 0,
        background: str | p.Color | None = None,
        enabled: bool | Signal[bool] = True,
        visible: bool | Signal[bool] = True,
        role: str = "list",
        border_color: str | p.Color | None = None,
        border_width: float | None = None,
        radius: float | None = None,
        margin: float | tuple[float, ...] | p.Insets = 0,
        flex_grow: float | None = None,
        flex_shrink: float = 1,
    ) -> None:
        if float(item_height) <= 0:
            raise ValueError("VirtualList item_height must be positive")
        if int(overscan) < 0:
            raise ValueError("VirtualList overscan must be non-negative")
        if not callable(child):
            raise TypeError("VirtualList child must be callable")
        self.items = as_binding(items)
        self.static_items = tuple(cast(Iterable[T], items)) if self.items is None else ()
        self.child = child
        self.item_height = float(item_height)
        self.item_gap = float(item_gap)
        self.overscan = int(overscan)
        super().__init__(
            orientation="vertical",
            width=width,
            height=height,
            scroll_y=scroll_y,
            on_scroll=on_scroll,
            padding=padding,
            background=background,
            enabled=enabled,
            visible=visible,
            border_color=border_color,
            border_width=border_width,
            radius=radius,
            margin=margin,
            flex_grow=flex_grow,
            flex_shrink=flex_shrink,
        )
        self._property(
            p.PROP_ITEM_COUNT,
            self.items.map(len) if self.items is not None else len(self.static_items),
        )
        self._property(p.PROP_ITEM_EXTENT, self.item_height)
        self._property(p.PROP_ITEM_GAP, self.item_gap)
        self._property(p.PROP_OVERSCAN, self.overscan)
        if role is not None:
            self._property(p.PROP_ROLE, str(role))

    @property
    def values(self) -> tuple[T, ...]:
        values = self.items.value if self.items is not None else self.static_items
        return tuple(values)
