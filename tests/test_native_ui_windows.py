from __future__ import annotations

import sys

import pytest

from pywing.platforms.win.native import DLL_PATH, Native
from pywing.platforms.win.native_ui import NativeUi
from pywing.ui import Button, Column, For, Show, Signal, Text
from pywing.ui.builder import UiBuilder
from pywing.ui.protocol import EventType
from pywing.ui.view import NativeView

pytestmark = pytest.mark.skipif(
    sys.platform != "win32" or not DLL_PATH.is_file(),
    reason="native UI integration requires Windows and pywing_native.dll",
)


def test_cpp_native_ui_button_round_trip() -> None:
    import win32gui

    from pywing.platforms.win.ui_backend import POINTER_DOWN, POINTER_UP
    from pywing.platforms.win.win32_window import create_main_window, destroy_window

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
    window = create_main_window(
        title="native UI C ABI test",
        width=420,
        height=300,
        wndproc=lambda hwnd, msg, wparam, lparam: win32gui.DefWindowProc(
            hwnd, msg, wparam, lparam
        ),
    )
    context = NativeUi(Native().dll).create(window.hwnd, 420, 300, 1.0)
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
        context.destroy()
        destroy_window(window.hwnd)


def test_cpp_native_ui_dynamic_structure_round_trip() -> None:
    import win32gui

    from pywing.platforms.win.win32_window import create_main_window, destroy_window

    visible = Signal(False)
    items = Signal([1, 2])
    view = NativeView(
        lambda: Column(
            Show(visible, Text("Visible"), Text("Hidden")),
            For(items, key=lambda item: item, child=lambda item: Text(str(item))),
        )
    )
    window = create_main_window(
        title="native UI dynamic structure test",
        width=420,
        height=300,
        wndproc=lambda hwnd, msg, wparam, lparam: win32gui.DefWindowProc(
            hwnd, msg, wparam, lparam
        ),
    )
    context = NativeUi(Native().dll).create(window.hwnd, 420, 300, 1.0)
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
        context.destroy()
        destroy_window(window.hwnd)
