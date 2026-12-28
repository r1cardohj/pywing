from __future__ import annotations

import sys
from collections.abc import Iterator
from contextlib import contextmanager

import pytest

from pywing.platforms.win.native import DLL_PATH, Native
from pywing.platforms.win.native_ui import NativeUi, NativeUiContext
from pywing.ui import Button, Column, NativeView, Row, Text
from pywing.ui.builder import UiBuilder

pytestmark = pytest.mark.skipif(
    sys.platform != "win32" or not DLL_PATH.is_file(),
    reason="flex layout integration requires Windows and pywing_native.dll",
)


@contextmanager
def layout(root, width: int = 400, height: int = 300) -> Iterator[tuple[NativeUiContext, UiBuilder]]:
    import win32gui

    from pywing.platforms.win.win32_window import create_main_window, destroy_window

    window = create_main_window(
        title="flex layout test",
        width=width,
        height=height,
        wndproc=lambda hwnd, msg, wparam, lparam: win32gui.DefWindowProc(
            hwnd, msg, wparam, lparam
        ),
    )
    context = NativeUi(Native().dll).create(window.hwnd, width, height, 1.0)
    builder = UiBuilder(context, post=lambda fn: fn(), changed=lambda: None)
    try:
        builder.attach(NativeView(root))
        context.frame()
        yield context, builder
    finally:
        builder.close()
        context.destroy()
        destroy_window(window.hwnd)


def bounds(context: NativeUiContext, builder: UiBuilder, element) -> dict[str, float]:
    node = next(node for node, item in builder._elements.items() if item is element)
    return context.node_bounds(node)


def assert_near(actual: float, expected: float) -> None:
    assert abs(actual - expected) < 0.05, f"expected {expected}, got {actual}"


def test_row_grow_distributes_free_space_by_factor() -> None:
    first = Text("a", width=50)
    second = Text("b", width=50, flex_grow=1)
    third = Text("c", width=50, flex_grow=2)
    root = Row(first, second, third, height=80)
    with layout(root) as (context, builder):
        a = bounds(context, builder, first)
        b = bounds(context, builder, second)
        c = bounds(context, builder, third)
        assert_near(a["width"], 50)
        assert_near(b["width"], 50 + 250 / 3)
        assert_near(c["width"], 50 + 500 / 3)
        assert_near(b["x"], 50)
        assert_near(c["x"], 50 + 50 + 250 / 3)


def test_row_shrink_respects_flex_shrink_factor() -> None:
    first = Text("a", width=100, flex_shrink=1)
    second = Text("b", width=100, flex_shrink=0)
    root = Row(first, second, width=150, height=60)
    with layout(root) as (context, builder):
        a = bounds(context, builder, first)
        b = bounds(context, builder, second)
        assert_near(a["width"], 50)
        assert_near(b["width"], 100)
        assert_near(b["x"], 50)


def test_margin_and_flex_basis_are_included_in_outer_size() -> None:
    first = Text("a", margin=(10, 0, 20, 0), flex_basis=60)
    second = Text("b", width=100)
    root = Row(first, second, width=300, height=70, align="start")
    with layout(root) as (context, builder):
        a = bounds(context, builder, first)
        b = bounds(context, builder, second)
        assert_near(a["x"], 10)
        assert_near(a["width"], 60)
        assert_near(b["x"], 90)
        assert_near(b["width"], 100)


def test_space_between_and_center_alignment() -> None:
    first = Text("a", width=80, height=30)
    second = Text("b", width=80, height=30)
    root = Row(first, second, justify="space-between", align="center", height=100)
    with layout(root) as (context, builder):
        a = bounds(context, builder, first)
        b = bounds(context, builder, second)
        assert_near(a["x"], 0)
        assert_near(b["x"], 320)
        assert_near(a["y"], 35)
        assert_near(b["y"], 35)


def test_wrap_creates_multiple_lines_and_align_content_positions_them() -> None:
    items = [Text(str(index), width=80, height=20) for index in range(3)]
    root = Row(
        *items,
        wrap=True,
        gap=10,
        align_content="start",
        height=200,
    )
    with layout(root, width=200) as (context, builder):
        first = bounds(context, builder, items[0])
        second = bounds(context, builder, items[1])
        third = bounds(context, builder, items[2])
        assert_near(first["x"], 0)
        assert_near(second["x"], 90)
        assert_near(third["x"], 0)
        assert_near(third["y"], 30)


def test_reverse_direction_and_min_max_constraints() -> None:
    first = Text("a", width=50, height=20)
    second = Text("b", width=50, height=20)
    limited = Button("limited", min_width=40, max_width=70)
    root = Column(
        Column(first, second, direction="row-reverse", width=200, height=40),
        Column(limited, width=200, height=40),
        width="fill",
        height="fill",
    )
    with layout(root, width=200, height=100) as (context, builder):
        a = bounds(context, builder, first)
        b = bounds(context, builder, second)
        item = bounds(context, builder, limited)
        assert_near(a["x"], 150)
        assert_near(b["x"], 100)
        assert_near(item["width"], 70)


def test_column_fill_remains_equal_split() -> None:
    first = Text("a", height="fill")
    second = Text("b", height="fill")
    root = Column(first, second, gap=20, height="fill")
    with layout(root, height=200) as (context, builder):
        a = bounds(context, builder, first)
        b = bounds(context, builder, second)
        assert_near(a["height"], 90)
        assert_near(b["height"], 90)
        assert_near(b["y"], 110)


def test_min_width_wins_over_max_width_and_align_self_overrides_parent() -> None:
    first = Text("a", width=100, min_width=60, max_width=50)
    second = Text("b", width=40, height=20, align_self="end")
    root = Row(first, second, height=100)
    with layout(root) as (context, builder):
        a = bounds(context, builder, first)
        b = bounds(context, builder, second)
        assert_near(a["width"], 60)
        assert_near(b["y"], 80)


def test_flex_basis_percentage_overrides_width() -> None:
    first = Text("a", width=90, flex_basis="25%")
    root = Row(first, height=60)
    with layout(root, width=400) as (context, builder):
        a = bounds(context, builder, first)
        assert_near(a["width"], 100)
