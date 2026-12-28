from __future__ import annotations

import pytest
from native_ui_support import NATIVE_UI_AVAILABLE, native_window_context

from pywing.ui import Button, Column, For, Show, Signal, Text
from pywing.ui.builder import UiBuilder
from pywing.ui.native import POINTER_DOWN, POINTER_UP
from pywing.ui.protocol import EventType
from pywing.ui.view import NativeView

pytestmark = pytest.mark.skipif(
    not NATIVE_UI_AVAILABLE,
    reason="native UI integration requires pywing_native on Windows or macOS",
)


def test_cpp_native_ui_button_round_trip() -> None:
    count = Signal(0)
    view = NativeView(
        lambda: Column(
            Text(count.map(str), font_size=40),
            Button("Increment", on_click=lambda: count.update(lambda value: value + 1)),
            gap=12,
            width="fill",
            height="fill",
            align="center",
            justify="center",
        )
    )
    with native_window_context(420, 300) as (context, _window):
        builder = UiBuilder(context, post=lambda fn: fn(), changed=lambda: None)
        try:
            builder.attach(view)
            context.frame()
            button_node = next(
                node for node, element in builder._elements.items() if isinstance(element, Button)
            )
            bounds = context.node_bounds(button_node)
            assert bounds["width"] > 0
            assert bounds["height"] >= 36
            x = bounds["x"] + bounds["width"] / 2
            y = bounds["y"] + bounds["height"] / 2
            context.pointer(POINTER_DOWN, x, y, 1)
            feedback = context.pointer(POINTER_UP, x, y, 1)
            assert feedback.flags & (1 << 0)
            event = context.next_event()
            assert event is not None
            assert event.type == EventType.CLICK
            builder.dispatch(event)
            assert context.next_event() is None
            assert count.value == 1
            context.frame()
        finally:
            builder.close()


def test_cpp_native_ui_dynamic_structure_round_trip() -> None:
    visible = Signal(False)
    items = Signal([1, 2])
    view = NativeView(
        lambda: Column(
            Show(visible, Text("Visible"), Text("Hidden")),
            For(items, key=lambda item: item, child=lambda item: Text(str(item))),
        )
    )
    with native_window_context(420, 300) as (context, _window):
        builder = UiBuilder(context, post=lambda fn: fn(), changed=lambda: None)
        try:
            builder.attach(view)
            context.frame()
            visible.set(True)
            context.frame()
            assert any(isinstance(element, Show) for element in builder._elements.values())

            for_node = next(
                node for node, element in builder._elements.items() if isinstance(element, For)
            )
            rows = builder._structures[for_node].rows
            original = dict(rows)
            items.set([2, 1, 3])
            context.frame()
            rows = builder._structures[for_node].rows
            assert rows[1] == original[1]
            assert rows[2] == original[2]
            assert 3 in rows

            items.set([3])
            context.frame()
            rows = builder._structures[for_node].rows
            assert 1 not in rows
            assert 2 not in rows
        finally:
            builder.close()


def test_cpp_native_ui_screenshot_png(tmp_path) -> None:
    view = NativeView(lambda: Column(Text("Hello Metal", font_size=28), padding=20))
    with native_window_context(320, 180) as (context, _window):
        builder = UiBuilder(context, post=lambda fn: fn(), changed=lambda: None)
        try:
            builder.attach(view)
            context.frame()
            target = tmp_path / "native" / "capture.png"
            target.parent.mkdir()
            context.capture_png(str(target))
            data = target.read_bytes()
            assert data.startswith(b"\x89PNG\r\n\x1a\n")
            assert len(data) > 1000
            assert context.node_bounds(2)["width"] > 0
        finally:
            builder.close()
