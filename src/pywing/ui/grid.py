"""Row-major proportional grid composed from native flex rows and columns."""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from typing import Any

from pywing.ui.elements import _ALIGN, Column, Element, Row


def _validate_weights(
    weights: Sequence[float] | None, count: int, label: str
) -> list[float] | None:
    if weights is None:
        return None
    if isinstance(weights, (str, bytes)) or len(weights) != count:
        raise ValueError(f"{label} length must equal {count}")
    if any(
        not isinstance(w, (int, float))
        or isinstance(w, bool)
        or not math.isfinite(float(w))
        or float(w) <= 0
        for w in weights
    ):
        raise ValueError(f"{label} values must be positive finite numbers")
    return [float(w) for w in weights]


class Grid(Column):
    """Row-major grid with proportional flex tracks and explicit empty cells.

    ``None`` entries act as empty placeholder cells that keep their track space.
    The final row is padded with empty cells so column tracks stay aligned.
    """

    def __init__(
        self,
        *children: Element | Iterable[Element] | None,
        columns: int,
        column_weights: Sequence[float] | None = None,
        row_weights: Sequence[float] | None = None,
        column_gap: float = 8.0,
        row_gap: float = 8.0,
        gap: float | None = None,
        align_items: str = "stretch",
        justify_items: str = "start",
        padding: Any = 0,
        width: Any = "fill",
        height: Any = None,
        enabled: Any = True,
        visible: Any = True,
    ) -> None:
        if (
            not isinstance(columns, int)
            or isinstance(columns, bool)
            or columns < 1
        ):
            raise ValueError("columns must be an integer >= 1")
        if len(children) == 1 and not isinstance(children[0], Element) and isinstance(
            children[0], Iterable
        ):
            slots = list(children[0])
        else:
            slots = list(children)
        if any(item is not None and not isinstance(item, Element) for item in slots):
            raise ValueError("Grid children must be Element instances or None")

        if gap is not None:
            column_gap = row_gap = float(gap)
        if float(column_gap) < 0 or float(row_gap) < 0:
            raise ValueError("grid gaps must be non-negative")
        if align_items not in _ALIGN:
            raise ValueError("align_items must be start, center, end or stretch")
        if justify_items not in _ALIGN:
            raise ValueError("justify_items must be start, center, end or stretch")

        column_count = int(columns)
        col_weights = _validate_weights(column_weights, column_count, "column_weights")
        track_weights = col_weights if col_weights is not None else [1.0] * column_count
        n_rows = math.ceil(len(slots) / column_count) if slots else 0
        row_tracks = _validate_weights(row_weights, n_rows, "row_weights")

        justify_value = "start" if justify_items == "stretch" else justify_items
        rows: list[Row] = []
        cell_rows: list[list[Column]] = []
        for r in range(n_rows):
            row_cells: list[Column] = []
            for c in range(column_count):
                pos = r * column_count + c
                item = slots[pos] if pos < len(slots) else None
                cell_children = [item] if item is not None else []
                cell = Column(
                    *cell_children,
                    flex_grow=track_weights[c],
                    flex_shrink=1.0,
                    flex_basis=0.0,
                    min_width=0.0,
                    min_height=0.0,
                    gap=0,
                    padding=0,
                    align=align_items,
                    justify=justify_value,
                )
                row_cells.append(cell)
            row_kwargs: dict[str, Any] = {}
            if row_tracks is not None:
                row_kwargs["flex_grow"] = row_tracks[r]
                row_kwargs["flex_basis"] = 0.0
            row = Row(
                *row_cells,
                width="fill",
                gap=float(column_gap),
                **row_kwargs,
            )
            rows.append(row)
            cell_rows.append(row_cells)

        self.columns = column_count
        self.row_count = n_rows
        self.grid_rows = tuple(rows)
        self.cell_wrappers = tuple(tuple(cells) for cells in cell_rows)
        super().__init__(
            *rows,
            gap=float(row_gap),
            padding=padding,
            width=width,
            height=height,
            enabled=enabled,
            visible=visible,
        )

    @property
    def column_count(self) -> int:
        return self.columns
