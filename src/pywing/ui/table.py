"""Model/view data table with native virtualized rows and proportional columns."""

from __future__ import annotations

import logging
import math
import time
from collections.abc import (
    Callable,
    Hashable,
    Iterable,
    Mapping,
    MutableMapping,
    Sequence,
)
from dataclasses import dataclass
from typing import Any

import pywing.ui.protocol as p
from pywing.ui.elements import Column, Element, Row, Text, TextInput
from pywing.ui.signal import Signal, combine
from pywing.ui.structure import VirtualList
from pywing.ui.theme import current_theme, is_dark_theme, themed

logger = logging.getLogger(__name__)

_ALIGN_VALUES = {"start", "center", "end"}
_TEXT_ALIGN = {"start": "left", "center": "center", "end": "right"}
_DOUBLE_CLICK_SECONDS = 0.45
_KEY_ESC = 27


def _positive_number(value: Any, name: str, *, minimum: float | None = None) -> float:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise ValueError(f"{name} must be a positive number")
    number = float(value)
    if not math.isfinite(number) or number <= 0:
        raise ValueError(f"{name} must be a positive finite number")
    if minimum is not None and number < minimum:
        raise ValueError(f"{name} must be >= {minimum}")
    return number


def field_value(row: Any, key: str) -> Any:
    if isinstance(row, Mapping):
        return row.get(key)
    return getattr(row, key, None)


def _default_parser(text: str) -> Any:
    return text


def _default_format(value: Any) -> str:
    return "" if value is None else str(value)


def _sort_bucket(value: Any) -> tuple[int, Any]:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return (0, value)
    if isinstance(value, str):
        return (1, value.casefold())
    if isinstance(value, bool):
        return (2, int(value))
    return (3, str(value))


@dataclass
class TableColumn:
    """Column descriptor for :class:`Table`.

    ``width`` is a relative flex track weight (fitted proportionally to the
    available table width), not a fixed point width. ``min_width`` is a point
    minimum (>= 16). ``parser`` converts edited text back to a field value.
    """

    key: str
    label: str | None = None
    width: float = 1.0
    min_width: float = 48.0
    sortable: bool = True
    editable: bool = False
    align: str = "start"
    formatter: Callable[[Any], str] | None = None
    parser: Callable[[str], Any] | None = None
    cell: Callable[[Any], Element] | None = None
    resizable: bool = True

    def __post_init__(self) -> None:
        if not isinstance(self.key, str) or not self.key:
            raise ValueError("TableColumn key must be a non-empty string")
        if self.label is None:
            self.label = self.key
        elif not isinstance(self.label, str):
            raise ValueError("TableColumn label must be a string or None")
        self.width = _positive_number(self.width, "TableColumn width")
        self.min_width = _positive_number(
            self.min_width, "TableColumn min_width", minimum=16.0
        )
        if self.align not in _ALIGN_VALUES:
            raise ValueError("TableColumn align must be 'start', 'center', or 'end'")
        if self.formatter is not None and not callable(self.formatter):
            raise TypeError("TableColumn formatter must be callable or None")
        if self.parser is None:
            self.parser = _default_parser
        elif not callable(self.parser):
            raise TypeError("TableColumn parser must be callable or None")
        if self.cell is not None and not callable(self.cell):
            raise TypeError("TableColumn cell must be callable or None")


class TableModel:
    """Qt-like table model with stable sort, text/predicate filter, and listeners."""

    def __init__(
        self,
        rows: Iterable[Any] = (),
        *,
        key: str | Callable[[Any], Any] | None = None,
        search_fields: Sequence[str] | None = None,
    ) -> None:
        if key is not None and not isinstance(key, str) and not callable(key):
            raise TypeError("key must be a field name, callable, or None")
        self._rows: list[Any] = list(rows)
        self._key_spec = key
        self.search_fields: list[str] | None = (
            None if search_fields is None else list(search_fields)
        )
        self._filter_query: str | Callable[[Any], bool] = ""
        self._sort_key: str | None = None
        self._sort_ascending = True
        self._listeners: dict[int, Callable[[], None]] = {}
        self._next_listener_id = 1

    field_value = staticmethod(field_value)

    @property
    def sort_key(self) -> str | None:
        return self._sort_key

    @property
    def sort_ascending(self) -> bool:
        return self._sort_ascending

    @property
    def filter_query(self) -> str | Callable[[Any], bool]:
        return self._filter_query

    @property
    def rows(self) -> list[Any]:
        return list(self._rows)

    @property
    def total_count(self) -> int:
        return len(self._rows)

    @property
    def visible_count(self) -> int:
        return len(self.visible_items())

    def subscribe(self, listener: Callable[[], None]) -> Callable[[], None]:
        if not callable(listener):
            raise TypeError("listener must be callable")
        listener_id = self._next_listener_id
        self._next_listener_id += 1
        self._listeners[listener_id] = listener

        def unsubscribe() -> None:
            self._listeners.pop(listener_id, None)

        return unsubscribe

    def notify(self) -> None:
        for listener in list(self._listeners.values()):
            try:
                listener()
            except Exception:  # noqa: BLE001
                logger.exception("TableModel listener failed")

    def refresh(self) -> None:
        self.notify()

    def row_key(self, row: Any, fallback_index: Any = None) -> Any:
        spec = self._key_spec
        value: Any
        if callable(spec):
            value = spec(row)
        elif isinstance(spec, str):
            value = field_value(row, spec)
        else:
            if isinstance(row, Mapping) and row.get("id") is not None:
                return row["id"]
            try:
                hash(row)
            except TypeError:
                return fallback_index
            return row
        if value is None and fallback_index is not None:
            return fallback_index
        return value

    def set_sort(self, key: str | None, ascending: bool | None = None) -> None:
        resolved_asc = True if ascending is None else bool(ascending)
        new_key = None if key is None else str(key)
        if new_key == self._sort_key and resolved_asc == self._sort_ascending:
            return
        self._sort_key = new_key
        self._sort_ascending = resolved_asc
        self.notify()

    def toggle_sort(self, key: str) -> None:
        if self._sort_key != key:
            self.set_sort(key, True)
        elif self._sort_ascending:
            self.set_sort(key, False)
        else:
            self.set_sort(None, True)

    def set_filter(self, query: str | Callable[[Any], bool]) -> None:
        if not isinstance(query, str) and not callable(query):
            raise TypeError("filter query must be a string or callable predicate")
        if query == self._filter_query:
            return
        self._filter_query = query
        self.notify()

    def set_filter_predicate(self, fn: Callable[[Any], bool] | None) -> None:
        self.set_filter(fn if fn is not None else "")

    def _matches_filter(self, row: Any, query: str | Callable[[Any], bool]) -> bool:
        if callable(query):
            return bool(query(row))
        if not query:
            return True
        needle = query.casefold()
        if self.search_fields:
            parts = []
            for field in self.search_fields:
                value = field_value(row, field)
                parts.append("" if value is None else str(value))
            haystack = " ".join(parts).casefold()
        elif isinstance(row, Mapping):
            haystack = " ".join(str(v) for v in row.values() if v is not None).casefold()
        else:
            haystack = str(row).casefold()
        return needle in haystack

    def visible_items(self) -> list[tuple[Any, Any]]:
        query = self._filter_query
        indexed = [
            (index, row)
            for index, row in enumerate(self._rows)
            if self._matches_filter(row, query)
        ]
        sort_key = self._sort_key
        if sort_key is not None:
            present = [
                pair for pair in indexed if field_value(pair[1], sort_key) is not None
            ]
            missing = [
                pair for pair in indexed if field_value(pair[1], sort_key) is None
            ]
            present.sort(
                key=lambda pair: _sort_bucket(field_value(pair[1], sort_key)),
                reverse=not self._sort_ascending,
            )
            indexed = present + missing
        return [
            (self.row_key(row, index), row) for index, row in indexed
        ]

    def set_rows(self, rows: Iterable[Any]) -> None:
        self._rows = list(rows)
        self.notify()

    def row_by_key(self, key: Any) -> Any | None:
        for index, row in enumerate(self._rows):
            if self.row_key(row, index) == key:
                return row
        return None

    def update_cell(self, row_key: Any, column_key: str, value: Any) -> bool:
        found: Any = None
        matched = False
        for index, row in enumerate(self._rows):
            if self.row_key(row, index) == row_key:
                found = row
                matched = True
                break
        if not matched:
            return False
        try:
            if isinstance(found, MutableMapping):
                found[column_key] = value
            else:
                setattr(found, column_key, value)
        except Exception:  # noqa: BLE001
            logger.warning("TableModel.update_cell failed for %r.%s", row_key, column_key)
            return False
        self.refresh()
        return True


@dataclass(frozen=True)
class _RowItem:
    row_key: Hashable
    row: Any
    revision: int
    position: int


class Table(Column):
    """Virtualized data grid sharing proportional flex tracks between header and rows."""

    def __init__(
        self,
        model: TableModel | Iterable[Any],
        columns: Sequence[TableColumn | Mapping[str, Any]],
        *,
        row_height: float = 36.0,
        header_height: float = 38.0,
        height: Any = 320.0,
        width: Any = "fill",
        on_select: Callable[[list[Any]], Any] | None = None,
        on_edit: Callable[[Any, str, Any], Any] | None = None,
        zebra: bool = True,
        sortable: bool = True,
        overscan: int = 4,
        enabled: Any = True,
        visible: Any = True,
        padding: Any = 0,
        border_color: Any = None,
        border_width: float = 1.0,
        radius: float = 8.0,
        _size_provider: Callable[[], float] | None = None,
    ) -> None:
        self._row_height = _positive_number(row_height, "row_height")
        self._header_height = _positive_number(header_height, "header_height")
        if isinstance(columns, (str, bytes)) or not isinstance(columns, Sequence) or not columns:
            raise ValueError("Table requires a non-empty sequence of columns")
        resolved_cols: list[TableColumn] = []
        for spec in columns:
            col = spec if isinstance(spec, TableColumn) else TableColumn(**dict(spec))
            if not isinstance(col, TableColumn):
                raise TypeError("columns entries must be TableColumn or Mapping")
            resolved_cols.append(col)
        self.columns: tuple[TableColumn, ...] = tuple(resolved_cols)
        self.row_height = self._row_height
        self.header_height = self._header_height
        self.zebra = bool(zebra)
        self.sortable = bool(sortable)
        self.overscan = int(overscan)
        self._on_select = on_select
        self._on_edit = on_edit
        self._size_provider = _size_provider

        if isinstance(model, TableModel):
            self.model = model
        else:
            self.model = TableModel(
                model, search_fields=[c.key for c in self.columns]
            )

        self.selected_keys: Signal[list[Any]] = Signal([])
        self.anchor_key: Any = None
        self._editing: tuple[Any, str] | None = None
        self._editing_signal: Signal[tuple[Any, str] | None] = Signal(None)
        self._edit_draft = ""
        self.editor_input: TextInput | None = None
        self._last_cell_click: dict[tuple[Any, str], float] = {}
        self._revision = 0
        self._drag: dict[str, Any] | None = None
        self.weights_signal = Signal([float(c.width) for c in self.columns])
        self._weight_bindings = [
            self.weights_signal.map(lambda ws, i=i: float(ws[i]))
            for i in range(len(self.columns))
        ]
        self._sort_signal: Signal[tuple[str | None, bool]] = Signal(
            (self.model.sort_key, self.model.sort_ascending)
        )

        self.header_tracks: list[Column] = []
        self.handles: list[Column] = []
        header_children: list[Element] = []
        for index, col in enumerate(self.columns):
            track, handles = self._build_header_column(index, col)
            self.header_tracks.append(track)
            self.handles.extend(handles)
            header_children.append(track)

        self.header_row = Row(
            header_children,
            height=self._header_height,
            width="fill",
            gap=0,
            padding=0,
            align="stretch",
            flex_shrink=0.0,
            background=themed("#f8fafc", "#1e293b"),
        )
        initial_items = self._build_items()
        self._view_items_signal: Signal[list[_RowItem]] = Signal(initial_items)
        self.list = VirtualList(
            items=self._view_items_signal,
            item_height=self._row_height,
            child=self._render_row,
            item_gap=0.0,
            overscan=self.overscan,
            width="fill",
            height="fill",
            flex_grow=1.0,
            role="list",
        )
        super().__init__(
            [self.header_row, self.list],
            gap=0,
            padding=padding,
            width=width,
            height=height,
            align="stretch",
            background=themed("#ffffff", "#0f172a"),
            border_color=border_color if border_color is not None else themed("#e2e8f0", "#334155"),
            border_width=float(border_width),
            radius=float(radius),
            enabled=enabled,
            visible=visible,
        )
        self._selected_unsub = self.selected_keys._subscribe(
            lambda keys: self._on_select(list(keys)) if self._on_select is not None else None
        )
        self._model_unsub = self.model.subscribe(self._on_model_changed)

    @property
    def editing_cell(self) -> tuple[Any, str] | None:
        return self._editing

    @property
    def visible_rows(self) -> list[Any]:
        return [row for _key, row in self.model.visible_items()]

    @property
    def visible_count(self) -> int:
        return len(self._view_items_signal.value)

    @property
    def selected_rows(self) -> list[Any]:
        rows: list[Any] = []
        for key in self.selected_keys.value:
            row = self.model.row_by_key(key)
            if row is not None:
                rows.append(row)
        return rows

    def _column_by_key(self, column_key: str) -> TableColumn | None:
        for col in self.columns:
            if col.key == column_key:
                return col
        return None

    def _build_items(self) -> list[_RowItem]:
        self._revision += 1
        return [
            _RowItem(row_key=key, row=row, revision=self._revision, position=position)
            for position, (key, row) in enumerate(self.model.visible_items())
        ]

    def _refresh_rows(self) -> None:
        self._view_items_signal.set(self._build_items())

    def refresh(self) -> None:
        self._sort_signal.set((self.model.sort_key, self.model.sort_ascending))
        self._refresh_rows()

    def _on_model_changed(self) -> None:
        self.refresh()

    def set_sort(self, key: str | None, ascending: bool | None = None) -> None:
        self.model.set_sort(key, ascending)

    def set_filter(self, query: str | Callable[[Any], bool]) -> None:
        self.model.set_filter(query)

    def _sort_indicator(self, column_key: str) -> str:
        sort_key, ascending = self._sort_signal.value
        if sort_key != column_key:
            return ""
        return "↑" if ascending else "↓"

    def _build_header_column(
        self, index: int, col: TableColumn
    ) -> tuple[Column, list[Column]]:
        label_text = Text(
            col.label or col.key,
            font_size=13,
            font_weight=600,
            color=themed("#334155", "#cbd5e1"),
            width="fill",
            align=_TEXT_ALIGN[col.align],
            wrap=False,
            valign="center",
        )
        arrow_text = Text(
            self._sort_signal.map(lambda _state, k=col.key: self._sort_indicator(k)),
            font_size=12,
            color=themed("#64748b", "#94a3b8"),
            width=18.0,
            flex_shrink=0.0,
            align="left",
            valign="center",
        )
        can_sort = self.sortable and col.sortable
        label_area = Row(
            [label_text, arrow_text],
            width="fill",
            height="fill",
            align="center",
            gap=2,
            padding=(0, 8, 0, 4),
            flex_grow=1.0,
            flex_shrink=1.0,
            on_click=(lambda k=col.key: self.model.toggle_sort(k)) if can_sort else None,
            cursor="pointer" if can_sort else None,
        )
        inner_children: list[Element] = [label_area]
        handles: list[Column] = []
        if col.resizable and index < len(self.columns) - 1:
            handle = Column(
                width=6.0,
                height="fill",
                flex_grow=0.0,
                flex_shrink=0.0,
                cursor="resize-h",
                role="separator",
                on_pointer=self._make_resize_handler(index),
            )
            self.handles.append(handle)
            handles.append(handle)
            inner_children.append(handle)
        content_row = Row(
            inner_children,
            width="fill",
            height="fill",
            align="stretch",
            gap=0,
            padding=0,
        )
        track = Column(
            content_row,
            flex_grow=self._weight_bindings[index],
            flex_shrink=1.0,
            flex_basis=0.0,
            min_width=col.min_width,
            padding=0,
            role="columnheader",
        )
        return track, handles

    def _is_enabled(self) -> bool:
        value = self.properties.get(p.PROP_ENABLED, True)
        if isinstance(value, (Signal,)) or hasattr(value, "value"):
            value = value.value
        return bool(value)

    def _table_extent(self) -> float:
        if self._size_provider is not None:
            try:
                extent = float(self._size_provider())
                if math.isfinite(extent) and extent > 0:
                    return extent
            except Exception:  # noqa: BLE001
                pass
        lookup = self._bounds_lookup
        if callable(lookup):
            for element in (self.header_row, self):
                node = element._node_id
                if node is not None:
                    try:
                        bounds = lookup(node)
                        width = float(bounds["width"])
                        if math.isfinite(width) and width > 0:
                            return width
                    except Exception:  # noqa: BLE001
                        pass
        try:
            from pywing.window_api import get_window

            extent = float(get_window().get_size()["width"])
            if math.isfinite(extent) and extent > 0:
                return extent
        except Exception:  # noqa: BLE001
            pass
        return 600.0

    def _pair_weights(
        self, base: Sequence[float], index: int, delta_px: float, extent: float
    ) -> list[float]:
        span = max(1.0, float(extent))
        total_weight = max(1e-6, sum(base))
        weight_per_px = total_weight / span
        pair_sum = base[index] + base[index + 1]
        min_left = max(1e-4, self.columns[index].min_width * weight_per_px)
        min_right = max(1e-4, self.columns[index + 1].min_width * weight_per_px)
        low = min_left
        high = pair_sum - min_right
        if low > high:
            mid = min(max(1e-4, low), max(1e-4, pair_sum * 0.5))
            low = high = max(1e-4, mid)
        left = min(max(base[index] + delta_px * weight_per_px, low), high)
        right = max(1e-4, pair_sum - left)
        updated = list(base)
        updated[index] = left
        updated[index + 1] = right
        return updated

    def _make_resize_handler(self, index: int) -> Callable[[Any], bool]:
        def handle_pointer(event: Any) -> bool:
            if not self._is_enabled():
                return False
            phase = getattr(event, "phase", None)
            if phase == "down":
                if getattr(event, "button", 1) not in (0, 1):
                    return False
                self._drag = {
                    "index": index,
                    "start_x": float(event.x),
                    "start_weights": list(self.weights_signal.value),
                    "extent": self._table_extent(),
                }
                return True
            drag = self._drag
            if phase == "move":
                if drag is None or drag["index"] != index:
                    return False
                delta = float(event.x) - drag["start_x"]
                self.weights_signal.set(
                    self._pair_weights(
                        drag["start_weights"], index, delta, drag["extent"]
                    )
                )
                return True
            if phase in ("up", "cancel"):
                if drag is not None and drag["index"] == index:
                    self._drag = None
                return True
            return False

        return handle_pointer

    def select_key(self, key: Any, *, toggle: bool = False, extend: bool = False) -> None:
        visible_keys = [item_key for item_key, _row in self.model.visible_items()]
        current = list(self.selected_keys.value)
        if extend and self.anchor_key is not None and self.anchor_key in visible_keys and key in visible_keys:
            anchor_pos = visible_keys.index(self.anchor_key)
            target_pos = visible_keys.index(key)
            start, end = min(anchor_pos, target_pos), max(anchor_pos, target_pos)
            self.selected_keys.set(list(visible_keys[start : end + 1]))
            return
        if toggle:
            if key in current:
                next_keys = [item for item in current if item != key]
            else:
                next_keys = [*current, key]
            self.selected_keys.set(next_keys)
            self.anchor_key = key
            return
        self.selected_keys.set([key])
        self.anchor_key = key

    def clear_selection(self) -> None:
        self.anchor_key = None
        self.selected_keys.set([])

    def select_all(self, *, visible_only: bool = True) -> None:
        if visible_only:
            keys = [item_key for item_key, _row in self.model.visible_items()]
        else:
            keys = [
                self.model.row_key(row, index)
                for index, row in enumerate(self.model.rows)
            ]
        self.selected_keys.set(keys)

    def _on_row_pointer(self, key: Any, event: Any) -> bool:
        if getattr(event, "phase", None) != "down":
            return False
        if getattr(event, "button", 1) not in (0, 1):
            return False
        modifiers = int(getattr(event, "modifiers", 0) or 0)
        self.select_key(
            key,
            toggle=bool(modifiers & p.MOD_CTRL),
            extend=bool(modifiers & p.MOD_SHIFT),
        )
        return False

    def _on_cell_pointer(self, key: Any, column_key: str, event: Any) -> bool:
        if getattr(event, "phase", None) != "down":
            return False
        now = time.monotonic()
        pair = (key, column_key)
        last = self._last_cell_click.get(pair)
        self._last_cell_click[pair] = now
        if last is not None and now - last <= _DOUBLE_CLICK_SECONDS:
            self._last_cell_click.pop(pair, None)
            self.start_edit(key, column_key)
        return False

    def start_edit(self, row_key: Any, column_key: str) -> bool:
        col = self._column_by_key(column_key)
        if col is None or not col.editable:
            return False
        row = self.model.row_by_key(row_key)
        if row is None:
            return False
        raw_value = field_value(row, column_key)
        self._editing = (row_key, column_key)
        self._editing_signal.set(self._editing)
        self._edit_draft = "" if raw_value is None else str(raw_value)
        self._refresh_rows()
        return True

    def commit_edit(self, value: Any | None = None) -> bool:
        editing = self._editing
        if editing is None:
            return False
        row_key, column_key = editing
        col = self._column_by_key(column_key)
        if col is None:
            self.cancel_edit()
            return False
        draft = self._edit_draft if value is None else value
        try:
            parsed = col.parser(draft) if col.parser is not None else draft
        except Exception as exc:  # noqa: BLE001
            logger.warning("Table edit parse failed for %r.%s: %s", row_key, column_key, exc)
            return False

        self._editing = None
        self._editing_signal.set(None)
        if self._on_edit is not None:
            try:
                result = self._on_edit(row_key, column_key, parsed)
            except Exception:  # noqa: BLE001
                logger.exception("Table on_edit callback failed")
                self._refresh_rows()
                return False
            self._refresh_rows()
            return result is not False
        ok = self.model.update_cell(row_key, column_key, parsed)
        if not ok:
            self._refresh_rows()
        return ok

    def cancel_edit(self) -> None:
        if self._editing is None:
            return
        self._editing = None
        self._editing_signal.set(None)
        self._refresh_rows()

    def _on_editor_key(self, cell_id: tuple[Any, str], event: Any) -> bool:
        key = getattr(event, "key", event if isinstance(event, int) else 0)
        if int(key) == _KEY_ESC:
            if self._editing == cell_id:
                self.cancel_edit()
            return True
        return False

    def _render_cell(self, item: _RowItem, col: TableColumn, index: int) -> Element:
        row_key, row = item.row_key, item.row
        if col.cell is not None:
            custom = col.cell(row)
            if not isinstance(custom, Element):
                raise TypeError("TableColumn.cell must return an Element")
            return custom

        cell_id = (row_key, col.key)
        if self._editing == cell_id:
            input_box = TextInput(
                self._edit_draft,
                placeholder="Cell editor",
                font_size=13,
                width="fill",
                height=max(20.0, self._row_height - 8.0),
                align_self="center",
                on_change=self._make_draft_handler(cell_id),
                on_submit=self._make_submit_handler(cell_id),
                on_blur=self._make_blur_handler(cell_id),
                on_key=lambda event, cid=cell_id: self._on_editor_key(cid, event),
            )
            self.editor_input = input_box
            return input_box

        value = field_value(row, col.key)
        text_value = col.formatter(value) if col.formatter is not None else _default_format(value)
        pointer_handler = (
            (lambda event, k=row_key, ck=col.key: self._on_cell_pointer(k, ck, event))
            if col.editable
            else None
        )
        return Text(
            str(text_value),
            font_size=13,
            color=themed("#0f172a", "#e2e8f0"),
            width="fill",
            align=_TEXT_ALIGN[col.align],
            wrap=False,
            valign="center",
            on_pointer=pointer_handler,
            cursor="pointer" if col.editable else None,
        )

    def _make_draft_handler(self, cell_id: tuple[Any, str]) -> Callable[[str], None]:
        def handle_change(text: str) -> None:
            if self._editing == cell_id:
                self._edit_draft = text

        return handle_change

    def _make_submit_handler(self, cell_id: tuple[Any, str]) -> Callable[[], bool]:
        def handle_submit() -> bool:
            if self._editing != cell_id:
                return False
            return self.commit_edit()

        return handle_submit

    def _make_blur_handler(self, cell_id: tuple[Any, str]) -> Callable[[], bool]:
        def handle_blur() -> bool:
            if self._editing == cell_id:
                self.commit_edit()
            return False

        return handle_blur

    def _render_row(self, item: _RowItem) -> Row:
        key = item.row_key
        zebra_row = self.zebra and item.position % 2 == 1
        base_light = "#f8fafc" if zebra_row else "#ffffff"
        base_dark = "#1e293b" if zebra_row else "#0f172a"

        def row_bg(
            keys: list[Any],
            theme: Any,
            k: Any = key,
            light_bg: str = base_light,
            dark_bg: str = base_dark,
        ) -> str:
            dark = is_dark_theme(theme)
            if k in keys:
                return "#1e3a8a" if dark else "#dbeafe"
            return dark_bg if dark else light_bg

        bg_binding = combine(self.selected_keys, current_theme, row_bg)
        cells: list[Element] = []
        for index, col in enumerate(self.columns):
            content = self._render_cell(item, col, index)
            track = Column(
                content,
                flex_grow=self._weight_bindings[index],
                flex_shrink=1.0,
                flex_basis=0.0,
                min_width=col.min_width,
                padding=0,
                align="stretch",
                justify="center",
                role="gridcell",
            )
            cells.append(track)
        return Row(
            cells,
            width="fill",
            height=self._row_height,
            align="center",
            gap=0,
            padding=0,
            background=bg_binding,
            role="row",
            on_pointer=lambda event, k=key: self._on_row_pointer(k, event),
        )
