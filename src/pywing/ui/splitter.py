"""Resizable split pane container with draggable, focusable separators."""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any

import pywing.ui.protocol as p
from pywing.ui.elements import Column, Element, _color_value
from pywing.ui.signal import Binding, Signal

_KEY_LEFT = 37
_KEY_UP = 38
_KEY_RIGHT = 39
_KEY_DOWN = 40
_ORIENTATIONS = ("horizontal", "vertical")


def _is_finite_number(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def _normalize_ratios(
    values: Sequence[float], count: int, *, allow_zero: bool = False
) -> list[float]:
    if isinstance(values, (str, bytes)) or not isinstance(values, Sequence):
        raise ValueError("ratios must be a sequence of numbers")
    if len(values) != count:
        raise ValueError(f"ratios length must equal pane count ({count})")
    if not all(_is_finite_number(v) for v in values):
        raise ValueError("ratios must contain finite numbers")
    numbers = [float(v) for v in values]
    if allow_zero:
        if any(v < 0 for v in numbers):
            raise ValueError("ratios must be non-negative")
    elif any(v <= 0 for v in numbers):
        raise ValueError("ratios must be positive")
    total = sum(numbers)
    if total <= 0:
        raise ValueError("ratios must sum to a positive value")
    return [v / total for v in numbers]


class Splitter(Column):
    """Qt-like resizable panes separated by draggable handles.

    ``orientation="horizontal"`` places panes left-to-right with vertical handles;
    ``orientation="vertical"`` stacks panes top-to-bottom with horizontal handles.
    Pane flex-grow bindings track ``ratios_signal`` without rebuilding children.
    """

    def __init__(
        self,
        *children: Element | Iterable[Element],
        orientation: str = "horizontal",
        ratios: Sequence[float] | Signal[Sequence[float]] | None = None,
        min_sizes: Sequence[float] | None = None,
        handle_size: float = 6.0,
        handle_color: str | Signal | Binding = "#d1d5db",
        handle_hover_color: str | Signal | Binding = "#007aff",
        on_change: Callable[[list[float]], Any] | None = None,
        gap: float = 0,
        padding: Any = 0,
        width: Any = "fill",
        height: Any = "fill",
        enabled: Any = True,
        visible: Any = True,
        _size_provider: Callable[[], float] | None = None,
    ) -> None:
        if orientation not in _ORIENTATIONS:
            raise ValueError("orientation must be 'horizontal' or 'vertical'")
        if len(children) == 1 and not isinstance(children[0], Element) and isinstance(
            children[0], Iterable
        ):
            pane_items = list(children[0])
        else:
            pane_items = list(children)
        if len(pane_items) < 2 or any(not isinstance(c, Element) for c in pane_items):
            raise ValueError("Splitter requires at least 2 non-None Element children")
        if not _is_finite_number(handle_size) or float(handle_size) <= 0:
            raise ValueError("handle_size must be positive")
        count = len(pane_items)
        if min_sizes is None:
            resolved_min = [40.0] * count
        else:
            if isinstance(min_sizes, (str, bytes)) or len(min_sizes) != count:
                raise ValueError(f"min_sizes length must equal pane count ({count})")
            if not all(_is_finite_number(v) and float(v) >= 0 for v in min_sizes):
                raise ValueError("min_sizes values must be finite numbers >= 0")
            resolved_min = [float(v) for v in min_sizes]

        external_ratios: Signal[Sequence[float]] | None = None
        if ratios is None:
            initial_ratios = [1.0 / count] * count
        elif isinstance(ratios, Signal):
            external_ratios = ratios
            initial_ratios = _normalize_ratios(list(ratios.value), count)
        else:
            initial_ratios = _normalize_ratios(ratios, count)

        self.orientation = orientation
        self.min_sizes = list(resolved_min)
        self.handle_size = float(handle_size)
        self._handle_size = self.handle_size
        self._gap = float(gap)
        self._on_change = on_change
        self._size_provider = _size_provider
        self._external_ratios = external_ratios
        self.ratios_signal: Signal[list[float]] = Signal(list(initial_ratios))
        self._drag: dict[str, Any] | None = None
        self._syncing_ratios = False

        horizontal = orientation == "horizontal"
        self.pane_wrappers: list[Column] = []
        self.handles: list[Column] = []
        composed: list[Element] = []
        cursor = "resize-h" if horizontal else "resize-v"
        for index, pane in enumerate(pane_items):
            if index > 0:
                handle = Column(
                    width=self.handle_size if horizontal else None,
                    height="fill" if horizontal else self.handle_size,
                    flex_grow=0.0,
                    flex_shrink=0.0,
                    cursor=cursor,
                    role="separator",
                    focusable=True,
                    on_pointer=self._make_pointer_handler(index - 1),
                    on_key=self._make_key_handler(index - 1),
                    enabled=enabled,
                )
                handle._property(p.PROP_BACKGROUND, _color_value(handle_color))
                handle._property(
                    p.PROP_HOVER_BACKGROUND, _color_value(handle_hover_color)
                )
                self.handles.append(handle)
                composed.append(handle)
            wrapper = Column(
                pane,
                flex_grow=self.ratios_signal.map(
                    lambda values, i=index: float(values[i])
                ),
                flex_shrink=1.0,
                flex_basis=0.0,
                min_width=self.min_sizes[index] if horizontal else None,
                min_height=None if horizontal else self.min_sizes[index],
                width=None if horizontal else "fill",
                height="fill" if horizontal else None,
                gap=0,
                padding=0,
            )
            self.pane_wrappers.append(wrapper)
            composed.append(wrapper)

        super().__init__(
            composed,
            direction="row" if horizontal else "column",
            gap=self._gap,
            padding=padding,
            width=width,
            height=height,
            enabled=enabled,
            visible=visible,
        )
        self._ratios_unsub = (
            external_ratios._subscribe(self._on_external_ratios)
            if external_ratios is not None
            else None
        )

    @property
    def count(self) -> int:
        return len(self.pane_wrappers)

    @property
    def handle_count(self) -> int:
        return len(self.handles)

    @property
    def ratios(self) -> list[float]:
        return list(self.ratios_signal.value)

    def set_ratios(self, values: Sequence[float]) -> None:
        normalized = _normalize_ratios(values, self.count)
        self._apply_ratios(normalized)

    def save_state(self) -> dict[str, Any]:
        return {
            "version": 1,
            "orientation": self.orientation,
            "ratios": [round(r, 6) for r in self.ratios_signal.value],
        }

    def restore_state(self, state: Mapping[str, Any]) -> bool:
        if not isinstance(state, Mapping):
            return False
        version = state.get("version")
        if not isinstance(version, int) or isinstance(version, bool) or version != 1:
            return False
        if "orientation" in state and state["orientation"] != self.orientation:
            return False
        raw = state.get("ratios")
        if isinstance(raw, (str, bytes)) or not isinstance(raw, Sequence):
            return False
        if len(raw) != self.count:
            return False
        if not all(_is_finite_number(v) and float(v) > 0 for v in raw):
            return False
        try:
            normalized = _normalize_ratios(raw, self.count)
        except ValueError:
            return False
        self._apply_ratios(normalized)
        return True

    def _apply_ratios(self, values: list[float]) -> None:
        current = self.ratios_signal.value
        changed = len(current) != len(values) or any(
            abs(a - b) > 1e-12 for a, b in zip(current, values, strict=False)
        )
        self.ratios_signal.set(list(values))
        if changed and self._on_change is not None:
            self._on_change(list(values))

    def _on_external_ratios(self, values: Sequence[float]) -> None:
        if self._syncing_ratios:
            return
        try:
            normalized = _normalize_ratios(list(values), self.count)
        except ValueError:
            return
        self._apply_ratios(normalized)

    def _is_enabled(self) -> bool:
        value = self.properties.get(p.PROP_ENABLED, True)
        if isinstance(value, (Signal, Binding)):
            value = value.value
        return bool(value)

    def _main_extent(self) -> float:
        if self._size_provider is not None:
            try:
                value = float(self._size_provider())
                if math.isfinite(value) and value > 0:
                    return value
            except Exception:  # noqa: BLE001
                pass
        lookup = self._bounds_lookup
        if callable(lookup):
            total = 0.0
            complete = True
            for pane in self.pane_wrappers:
                if pane._node_id is None:
                    complete = False
                    break
                try:
                    bounds = lookup(pane._node_id)
                    total += float(
                        bounds["width"]
                        if self.orientation == "horizontal"
                        else bounds["height"]
                    )
                except Exception:  # noqa: BLE001
                    complete = False
                    break
            if complete and total > 0:
                return total
        try:
            from pywing.window_api import get_window

            size = get_window().get_size()
            main = size["width"] if self.orientation == "horizontal" else size["height"]
            extent = float(main) - self.handle_count * self.handle_size
            if extent > 0:
                return extent
        except Exception:  # noqa: BLE001
            pass
        return 600.0

    def _pair_ratios(
        self,
        base: list[float],
        index: int,
        delta_px: float,
        extent: float,
    ) -> list[float]:
        span = max(1.0, float(extent))
        pair_ratio = base[index] + base[index + 1]
        low = max(0.0, self.min_sizes[index] / span)
        high = pair_ratio - max(0.0, self.min_sizes[index + 1] / span)
        if low > high:
            mid = min(pair_ratio, max(0.0, low))
            low = high = mid
        ri = min(max(base[index] + delta_px / span, low), high)
        rj = max(0.0, pair_ratio - ri)
        updated = list(base)
        updated[index] = ri
        updated[index + 1] = rj
        return _normalize_ratios(updated, self.count, allow_zero=True)

    def _pointer_pos(self, event: Any) -> float:
        return float(event.x if self.orientation == "horizontal" else event.y)

    def _make_pointer_handler(self, index: int) -> Callable[[Any], bool]:
        def handle_pointer(event: Any) -> bool:
            if not self._is_enabled():
                return False
            phase = getattr(event, "phase", None)
            if phase == "down":
                button = getattr(event, "button", 1)
                if button not in (0, 1):
                    return False
                self._drag = {
                    "index": index,
                    "start_pos": self._pointer_pos(event),
                    "start_ratios": self.ratios,
                    "extent": self._main_extent(),
                }
                return True
            drag = self._drag
            if phase == "move":
                if drag is None or drag["index"] != index:
                    return False
                delta = self._pointer_pos(event) - drag["start_pos"]
                updated = self._pair_ratios(
                    drag["start_ratios"], index, delta, drag["extent"]
                )
                self._apply_ratios(updated)
                return True
            if phase in ("up", "cancel"):
                if drag is not None and drag["index"] == index:
                    self._drag = None
                return True
            return False

        return handle_pointer

    def _make_key_handler(self, index: int) -> Callable[[Any], bool]:
        def handle_key(event: Any) -> bool:
            if not self._is_enabled():
                return False
            key = getattr(event, "key", event if isinstance(event, int) else 0)
            try:
                key_code = int(key)
            except (TypeError, ValueError):
                return False
            if self.orientation == "horizontal":
                direction = (
                    -1.0 if key_code == _KEY_LEFT else (1.0 if key_code == _KEY_RIGHT else 0.0)
                )
            else:
                direction = (
                    -1.0 if key_code == _KEY_UP else (1.0 if key_code == _KEY_DOWN else 0.0)
                )
            if direction == 0.0:
                return False
            extent = max(1.0, self._main_extent())
            current = self.ratios_signal.value
            updated = self._pair_ratios(
                current, index, direction * 0.02 * extent, extent
            )
            self._apply_ratios(updated)
            return True

        return handle_key
