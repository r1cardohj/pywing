"""Shared small UI helpers for the Polls example."""

from __future__ import annotations

from typing import Any

from pywing import Button, Column, Text
from pywing.ui import Router


def card(*children: Any, **kwargs: Any) -> Column:
    return Column(
        *children,
        gap=kwargs.pop("gap", 14),
        padding=kwargs.pop("padding", 20),
        width=kwargs.pop("width", "fill"),
        background=kwargs.pop("background", "#ffffff"),
        border_color=kwargs.pop("border_color", "#e2e8f0"),
        border_width=kwargs.pop("border_width", 1),
        radius=kwargs.pop("radius", 12),
        **kwargs,
    )


def primary_button(label: str, on_click: Any, color: str = "#2563eb", **kwargs: Any) -> Button:
    return Button(
        label,
        on_click=on_click,
        height=38,
        background=color,
        color="#ffffff",
        font_weight=600,
        transition=120,
        **kwargs,
    )


def missing_page(router: Router, message: str) -> Column:
    return Column(
        Text(message, font_size=18, color="#dc2626"),
        primary_button("回到投票列表", lambda: router.push("list")),
        padding=24,
        gap=16,
        width="fill",
        height="fill",
    )
