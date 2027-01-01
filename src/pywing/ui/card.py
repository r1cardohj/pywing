"""Rounded group containers and settings rows styled after native macOS groups."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pywing.ui.protocol as p
from pywing.ui.elements import Column, Element, Icon, Row, Text
from pywing.ui.theme import themed


class Card(Column):
    """Rounded surface container; background defaults to the current theme surface."""

    def __init__(
        self,
        *children: Element | list[Element] | tuple[Element, ...],
        padding: float | tuple[float, ...] | p.Insets = 16.0,
        radius: float = 12.0,
        gap: float = 0.0,
        background: str | p.Color | Any | None = None,
        border_color: str | p.Color | None = None,
        border_width: float = 0.0,
        shadow: bool = False,
        width: Any = "fill",
        height: Any = None,
        margin: Any = 0,
        flex_grow: float | None = None,
        flex_shrink: float = 1,
        align: str = "stretch",
        justify: str = "start",
        on_click: Callable[[], Any] | None = None,
        role: str | None = None,
        enabled: Any = True,
        visible: Any = True,
    ) -> None:
        bg = background if background is not None else themed("#ffffff", "#1e293b")
        super().__init__(
            *children,
            padding=padding,
            radius=radius,
            gap=gap,
            background=bg,
            border_color=border_color,
            border_width=border_width,
            shadow=shadow,
            width=width,
            height=height,
            margin=margin,
            flex_grow=flex_grow,
            flex_shrink=flex_shrink,
            align=align,
            justify=justify,
            on_click=on_click,
            cursor="pointer" if on_click is not None else None,
            role=role,
            enabled=enabled,
            visible=visible,
        )


def Divider(
    *,
    color: str | p.Color | None = None,
    thickness: float = 1.0,
    inset: float = 0.0,
    end_inset: float = 0.0,
    margin: Any = None,
    width: Any = "fill",
) -> Column:
    """Horizontal hairline separator; ``inset`` indents its leading edge in points."""
    resolved_color = color if color is not None else themed("#ebebeb", "#2e2e33")
    resolved_margin = (
        p.Insets(float(inset), 0.0, float(end_inset), 0.0) if margin is None else margin
    )
    line = Column(
        width=width,
        height=float(thickness),
        background=resolved_color,
        margin=resolved_margin,
        flex_shrink=0,
    )
    line._property(p.PROP_ROLE, "separator")
    return line


class SettingRow(Row):
    """Label (+ optional hint and leading icon) on the left, trailing control on the right."""

    def __init__(
        self,
        label: str | Element,
        control: Element | None = None,
        *,
        hint: str | None = None,
        leading: Element | None = None,
        icon: str | None = None,
        icon_color: str = "#8e8e93",
        icon_size: float = 22.0,
        trailing: Element | None = None,
        chevron: bool = False,
        on_click: Callable[[], Any] | None = None,
        padding: float | tuple[float, ...] | p.Insets = (12, 11),
        min_height: float = 44.0,
        gap: float = 12.0,
        font_size: float = 13.0,
        font_weight: Any = 400,
        label_color: Any = None,
        hint_color: Any = None,
        background: Any = None,
        hover_background: Any = None,
        radius: float = 0.0,
        width: Any = "fill",
        enabled: Any = True,
    ) -> None:
        lead = leading
        if lead is None and icon is not None:
            lead = Column(
                Icon(icon, size=icon_size * 0.62, color="#ffffff", flex_shrink=0),
                width=icon_size,
                height=icon_size,
                radius=5.0,
                background=icon_color,
                align="center",
                justify="center",
                flex_shrink=0,
            )

        label_color_resolved = (
            label_color if label_color is not None else themed("#1d1d1f", "#f5f5f7")
        )
        label_element = (
            label
            if isinstance(label, Element)
            else Text(
                label,
                font_size=font_size,
                font_weight=font_weight,
                color=label_color_resolved,
                wrap=False,
                ellipsis=True,
            )
        )
        text_children: list[Element] = [label_element]
        if hint:
            text_children.append(
                Text(
                    hint,
                    font_size=max(11.0, font_size - 2.0),
                    line_height=max(14.0, (font_size - 2.0) * 1.3),
                    color=(
                        hint_color
                        if hint_color is not None
                        else themed("#6e6e73", "#9a9aa2")
                    ),
                    wrap=True,
                )
            )
        text_col = Column(*text_children, gap=2.0, flex_grow=1, justify="center")

        left_children: list[Element] = ([lead] if lead is not None else []) + [text_col]
        left = Row(*left_children, gap=gap, align="center", flex_grow=1)

        right_items: list[Element] = []
        right_control = control if control is not None else trailing
        if right_control is not None:
            right_items.append(right_control)
        if chevron:
            right_items.append(
                Icon("chevron-right", size=12.0, color="#86868b", flex_shrink=0)
            )
        row_children: list[Element] = [left]
        if right_items:
            row_children.append(Row(*right_items, gap=6.0, align="center", flex_shrink=0))

        hover_bg = (
            hover_background
            if hover_background is not None
            else (themed("#0000000a", "#ffffff12") if on_click is not None else None)
        )
        super().__init__(
            *row_children,
            width=width,
            min_height=min_height,
            padding=padding,
            gap=gap,
            align="center",
            justify="space-between",
            background=background,
            hover_background=hover_bg,
            radius=radius,
            cursor="pointer" if on_click is not None else None,
            focusable=True if on_click is not None else False,
            on_click=on_click,
            enabled=enabled,
        )
        if on_click is not None:
            self._property(p.PROP_FOCUS_OUTLINE_OFFSET, -2.0)
