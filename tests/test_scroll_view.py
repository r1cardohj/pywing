from __future__ import annotations

import pytest
from native_ui_support import NATIVE_UI_AVAILABLE, native_window_context

from pywing.ui import Button, Column, Row, Scroll, Text
from pywing.ui.builder import UiBuilder
from pywing.ui.native import FEATURE_SCROLL, POINTER_DOWN, POINTER_UP
from pywing.ui.view import NativeView

pytestmark = pytest.mark.skipif(
    not NATIVE_UI_AVAILABLE,
    reason="Scroll integration requires native UI on Windows or macOS",
)


def _wheel_at(context, x: float, y: float, dx: float, dy: float, count: int = 1) -> None:
    for _ in range(count):
        context.wheel(x, y, dx, dy)
    context.frame()


def _scroll_node(context, match_id: int | None = None) -> dict:
    for n in context.snapshot():
        if n["role"] == "scroll" and (match_id is None or n["id"] == match_id):
            return n
    raise AssertionError(f"no matching scroll node in snapshot (id={match_id})")


def test_vertical_scroll_wheel_clamps_and_moves_content() -> None:
    view = NativeView(
        lambda: Scroll(
            Column(*(Text(f"Row {i}", height=30) for i in range(20))),
            height=120,
            width=200,
        )
    )
    with native_window_context(300, 180) as (context, _window):
        if not (context.features() & FEATURE_SCROLL):
            pytest.skip("native UI library not rebuilt with Scroll support")
        builder = UiBuilder(context, post=lambda fn: fn(), changed=lambda: None)
        try:
            builder.attach(view)
            context.frame()
            box = _scroll_node(context)["bounds"]
            assert box["height"] == pytest.approx(120, abs=0.1)
            cx, cy = box["x"] + 40, box["y"] + 50

            _wheel_at(context, cx, cy, 0, 45, count=2)
            assert _scroll_node(context)["scroll_y"] == pytest.approx(90, abs=0.1)
            row_texts = [n for n in context.snapshot() if n["text"].startswith("Row")]
            assert row_texts[0]["bounds"]["y"] == pytest.approx(-90, abs=0.1)
            assert row_texts[4]["bounds"]["y"] == pytest.approx(30, abs=0.1)

            _wheel_at(context, cx, cy, 0, 1000, count=5)
            assert _scroll_node(context)["scroll_y"] == pytest.approx(480, abs=0.1)

            _wheel_at(context, cx, cy, 0, -5000, count=3)
            assert _scroll_node(context)["scroll_y"] == pytest.approx(0, abs=0.1)

            _wheel_at(context, cx, box["height"] + 40, 0, 50)
            assert _scroll_node(context)["scroll_y"] == pytest.approx(0, abs=0.1)
        finally:
            builder.close()


def test_nested_scroll_consumes_inner_first_then_bubbles_to_outer() -> None:
    view = NativeView(
        lambda: Scroll(
            Column(
                Scroll(
                    Column(*(Text(f"inner {i}", height=30) for i in range(10))),
                    height=90,
                    width=180,
                ),
                *(Text(f"outer {i}", height=30) for i in range(12)),
            ),
            height=140,
            width=200,
        )
    )
    with native_window_context(300, 200) as (context, _window):
        if not (context.features() & FEATURE_SCROLL):
            pytest.skip("native UI library not rebuilt with Scroll support")
        builder = UiBuilder(context, post=lambda fn: fn(), changed=lambda: None)
        try:
            builder.attach(view)
            context.frame()
            scrolls = [n for n in context.snapshot() if n["role"] == "scroll"]
            assert len(scrolls) == 2
            outer_s, inner_s = scrolls[0], scrolls[1]
            ib = inner_s["bounds"]
            ix, iy = ib["x"] + 20, ib["y"] + 20

            _wheel_at(context, ix, iy, 0, 100, count=3)
            inner_now = _scroll_node(context, inner_s["id"])
            outer_before = _scroll_node(context, outer_s["id"])["scroll_y"]
            assert inner_now["scroll_y"] == pytest.approx(210, abs=0.1)

            _wheel_at(context, ix, iy, 0, 50, count=1)
            assert _scroll_node(context, inner_s["id"])["scroll_y"] == pytest.approx(
                210, abs=0.1
            )
            assert _scroll_node(context, outer_s["id"])["scroll_y"] > outer_before
        finally:
            builder.close()


def test_children_outside_scroll_viewport_do_not_receive_clicks() -> None:
    clicked: list[int] = []
    view = NativeView(
        lambda: Scroll(
            Column(
                Button(
                    "Tall button",
                    on_click=lambda: clicked.append(1),
                    height=80,
                    width=180,
                )
            ),
            height=60,
            width=200,
        )
    )
    with native_window_context(260, 120) as (context, _window):
        if not (context.features() & FEATURE_SCROLL):
            pytest.skip("native UI library not rebuilt with Scroll support")
        builder = UiBuilder(context, post=lambda fn: fn(), changed=lambda: None)
        try:
            builder.attach(view)
            context.frame()
            btn = next(n for n in context.snapshot() if n["text"] == "Tall button")
            bb = btn["bounds"]
            assert bb["y"] + bb["height"] > 60

            def click_at(x: float, y: float) -> None:
                context.pointer(POINTER_DOWN, x, y, 1)
                context.pointer(POINTER_UP, x, y, 1)
                while (ev := context.next_event()) is not None:
                    builder.dispatch(ev)

            # Point is inside the child's bounds but below the Scroll viewport.
            click_at(bb["x"] + 20, 70)
            assert clicked == []

            # Same button clicked inside the visible viewport works.
            click_at(bb["x"] + 20, 30)
            assert clicked == [1]
        finally:
            builder.close()


def test_horizontal_scroll_wheel() -> None:
    view = NativeView(
        lambda: Scroll(
            Row(*(Text(f"H{i}", width=80, height=40) for i in range(8))),
            orientation="horizontal",
            width=200,
            height=60,
        )
    )
    with native_window_context(260, 100) as (context, _window):
        if not (context.features() & FEATURE_SCROLL):
            pytest.skip("native UI library not rebuilt with Scroll support")
        builder = UiBuilder(context, post=lambda fn: fn(), changed=lambda: None)
        try:
            builder.attach(view)
            context.frame()
            b = _scroll_node(context)["bounds"]
            _wheel_at(context, b["x"] + 30, b["y"] + 20, 70, 0)
            assert _scroll_node(context)["scroll_x"] == pytest.approx(70, abs=0.1)
            _wheel_at(context, b["x"] + 30, b["y"] + 20, 0, 30)
            assert _scroll_node(context)["scroll_x"] == pytest.approx(100, abs=0.1)
        finally:
            builder.close()


def test_vertical_scrollbar_thumb_drag_and_track_page() -> None:
    from pywing.ui.native import FEATURE_SCROLL_DRAG

    view = NativeView(
        lambda: Scroll(
            Column(*(Text(f"Row {i}", height=30) for i in range(20))),
            height=120,
            width=200,
            padding=0,
        )
    )
    with native_window_context(300, 180) as (context, _window):
        if not (context.features() & FEATURE_SCROLL_DRAG):
            pytest.skip("native UI library not rebuilt with scrollbar drag support")
        builder = UiBuilder(context, post=lambda fn: fn(), changed=lambda: None)
        try:
            builder.attach(view)
            context.frame()
            sb = _scroll_node(context)
            box = sb["bounds"]
            assert box["width"] == pytest.approx(200, abs=0.1)

            # Content height 20*30=600, viewport 120 -> thumb_h = max(24, 24) = 24;
            # travel = 120 - 24 = 96, max_scroll = 480. Dragging thumb by 24px
            # moves scroll_y by 24 / 96 * 480 = 120.
            grab_x = box["x"] + box["width"] - 4.0
            grab_y = box["y"] + 12.0  # center of initial 0..24 thumb
            context.pointer(POINTER_DOWN, grab_x, grab_y, 1)
            context.pointer(2, grab_x, grab_y + 24.0)
            context.pointer(POINTER_UP, grab_x, grab_y + 24.0, 1)
            context.frame()
            assert _scroll_node(context)["scroll_y"] == pytest.approx(120, abs=2.0)

            # Moving pointer after release must not keep scrolling.
            context.pointer(2, grab_x, grab_y + 80.0)
            context.frame()
            assert _scroll_node(context)["scroll_y"] == pytest.approx(120, abs=2.0)

            # Click on track below the current thumb pages down (~0.85 * viewport).
            before_page = _scroll_node(context)["scroll_y"]
            track_click_y = box["y"] + 112.0
            context.pointer(POINTER_DOWN, grab_x, track_click_y, 1)
            context.pointer(POINTER_UP, grab_x, track_click_y, 1)
            context.frame()
            after_page = _scroll_node(context)["scroll_y"]
            assert after_page > before_page + 50
            assert after_page <= 480 + 0.1
        finally:
            builder.close()
