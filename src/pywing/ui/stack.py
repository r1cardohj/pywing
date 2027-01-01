"""Stacked page and layered overlap container."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from pywing.ui.elements import Column, Element
from pywing.ui.signal import Binding, Signal

_MODES = ("single", "all")


class Stack(Column):
    """Stack children as exclusive pages (``mode="single"``) or layers (``mode="all"``).

    In ``"single"`` mode (QStackedLayout) only the page selected by ``index`` is
    visible and participates in layout; hidden pages reserve no space.
    In ``"all"`` mode every child is placed in an overlay layer with increasing
    ``z_index``. Native non-anchored overlays use window client coordinates, so
    pass explicit numeric ``width``/``height`` and ``x``/``y`` to position layers
    precisely inside a larger window.
    """

    def __init__(
        self,
        *children: Element | Iterable[Element],
        index: int | Signal[int] | Binding[int] = 0,
        mode: str = "single",
        spacing: float = 0,
        padding: Any = 0,
        width: Any = "fill",
        height: Any = None,
        enabled: Any = True,
        visible: Any = True,
        x: float = 0.0,
        y: float = 0.0,
    ) -> None:
        if mode not in _MODES:
            raise ValueError("mode must be 'single' or 'all'")
        if len(children) == 1 and not isinstance(children[0], Element) and isinstance(
            children[0], Iterable
        ):
            items = list(children[0])
        else:
            items = list(children)
        if any(not isinstance(item, Element) for item in items):
            raise ValueError("Stack children must be Element instances")

        external_signal: Signal[Any] | None = index if isinstance(index, Signal) else None
        if isinstance(index, (Signal, Binding)):
            initial_raw = index.value
        else:
            initial_raw = index
        if isinstance(initial_raw, bool):
            raise ValueError("index must be an integer")
        try:
            initial_index = int(initial_raw)
        except (TypeError, ValueError) as exc:
            raise ValueError("index must be an integer") from exc
        count = len(items)
        if count > 0 and not 0 <= initial_index < count:
            raise ValueError(f"index {initial_index} out of range for {count} children")
        if count == 0 and initial_index != 0:
            raise ValueError("index must be 0 for an empty Stack")

        self.mode = mode
        self._items = tuple(items)
        self.index_signal: Signal[int] = Signal(initial_index)
        self._external_index_signal = external_signal
        self._index_unsub: Any = None

        if mode == "single":
            wrappers = [
                Column(
                    item,
                    visible=self.index_signal.map(
                        lambda value, i=i: self._clamped_index(value) == i
                    ),
                    width="fill",
                    gap=0,
                    padding=0,
                )
                for i, item in enumerate(items)
            ]
            super().__init__(
                *wrappers,
                gap=float(spacing),
                padding=padding,
                width=width,
                height=height,
                enabled=enabled,
                visible=visible,
                x=x,
                y=y,
            )
        else:
            wrappers = [
                Column(
                    item,
                    overlay=True,
                    z_index=i,
                    x=float(x),
                    y=float(y),
                    width=width,
                    height=height if height is not None else "fill",
                    enabled=enabled,
                    visible=True,
                )
                for i, item in enumerate(items)
            ]
            super().__init__(
                *wrappers,
                gap=0,
                padding=padding,
                width=width,
                height=height if height is not None else "fill",
                enabled=enabled,
                visible=visible,
                x=x,
                y=y,
            )
        self.page_wrappers = tuple(wrappers)
        self.layer_wrappers = tuple(wrappers) if mode == "all" else ()

        if isinstance(index, Signal):
            self._index_unsub = index._subscribe(self._on_external_index)
        elif isinstance(index, Binding):
            self._index_unsub = index.subscribe(self._on_external_index)

    def _clamped_index(self, value: Any) -> int:
        count = len(self._items)
        if count == 0:
            return 0
        try:
            idx = int(value)
        except (TypeError, ValueError):
            idx = 0
        return max(0, min(count - 1, idx))

    def _on_external_index(self, value: Any) -> None:
        self.index_signal.set(self._clamped_index(value))

    @property
    def count(self) -> int:
        return len(self._items)

    @property
    def index(self) -> int:
        return self._clamped_index(self.index_signal.value)

    def set_index(self, value: int) -> int:
        if isinstance(value, bool):
            raise ValueError("index must be an integer")
        try:
            idx = self._clamped_index(int(value))
        except (TypeError, ValueError) as exc:
            raise ValueError("index must be an integer") from exc
        self.index_signal.set(idx)
        if self._external_index_signal is not None:
            self._external_index_signal.set(idx)
        return idx

    def next(self) -> int:
        return self.set_index(self.index + 1)

    def previous(self) -> int:
        return self.set_index(self.index - 1)
