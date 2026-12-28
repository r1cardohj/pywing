from __future__ import annotations

import sys

import pytest

from pywing.platforms.win.native import DLL_PATH, Native
from pywing.platforms.win.native_ui import NativeUi, NativeUiContext
from pywing.ui import Button, Column, Signal, TextInput
from pywing.ui.builder import UiBuilder
from pywing.ui.protocol import MOD_CTRL, MOD_SHIFT
from pywing.ui.view import NativeView

pytestmark = pytest.mark.skipif(
    sys.platform != "win32" or not DLL_PATH.is_file(),
    reason="focus integration requires Windows and pywing_native.dll",
)


def drain(context: NativeUiContext, builder: UiBuilder) -> None:
    while (event := context.next_event()) is not None:
        builder.dispatch(event)


def test_focus_navigation_keyboard_activation_and_text_input_editing() -> None:
    import win32gui

    from pywing.platforms.win.ui_backend import POINTER_DOWN, POINTER_UP
    from pywing.platforms.win.win32_window import create_main_window, destroy_window

    clicks: list[str] = []
    changes: list[str] = []
    submits: list[bool] = []
    focus_log: list[str] = []
    keys: list[object] = []
    value = Signal("")
    first = Button("First", on_click=lambda: clicks.append("first"))
    second = Button(
        "Second",
        on_click=lambda: clicks.append("second"),
        on_focus=lambda: focus_log.append("second-focus"),
        on_blur=lambda: focus_log.append("second-blur"),
    )
    editor = TextInput(
        value,
        on_change=changes.append,
        on_submit=lambda: submits.append(True),
        on_key=keys.append,
    )
    root = Column(first, second, editor, gap=12, width="fill", height="fill")

    window = create_main_window(
        title="focus and text input test",
        width=400,
        height=240,
        wndproc=lambda hwnd, msg, wparam, lparam: win32gui.DefWindowProc(
            hwnd, msg, wparam, lparam
        ),
    )
    context = NativeUi(Native().dll).create(window.hwnd, 400, 240, 1.0)
    builder = UiBuilder(context, post=lambda fn: fn(), changed=lambda: None)
    try:
        builder.attach(NativeView(root))
        context.frame()
        def node(element):
            return next(n for n, item in builder._elements.items() if item is element)
        first_node, second_node, editor_node = node(first), node(second), node(editor)
        assert context.focused_node() == 0

        first_bounds = context.node_bounds(first_node)
        x = first_bounds["x"] + first_bounds["width"] / 2
        y = first_bounds["y"] + first_bounds["height"] / 2
        context.pointer(POINTER_DOWN, x, y, 1)
        context.pointer(POINTER_UP, x, y, 1)
        drain(context, builder)
        assert context.focused_node() == first_node
        assert clicks == ["first"]

        context.key(9)
        drain(context, builder)
        assert context.focused_node() == second_node
        assert "second-focus" in focus_log

        context.key(13)
        drain(context, builder)
        assert clicks == ["first", "second"]

        context.key(9, MOD_SHIFT)
        drain(context, builder)
        assert context.focused_node() == first_node
        assert "second-blur" in focus_log

        context.key(9)
        context.key(9)
        drain(context, builder)
        assert context.focused_node() == editor_node
        caret = context.caret_rect(editor_node)
        assert caret["width"] > 0
        assert caret["height"] > 0

        context.composition("ni", 2)
        composition_caret = context.caret_rect(editor_node)
        assert composition_caret["x"] > caret["x"]
        assert value.value == ""
        assert changes == []
        context.composition("", 0)
        assert value.value == ""

        context.text("界")
        drain(context, builder)
        assert value.value == "界"
        assert changes == ["界"]

        context.key(8)
        drain(context, builder)
        assert value.value == ""

        context.key(ord("A"), MOD_CTRL)
        context.text("新文本")
        drain(context, builder)
        assert value.value == "新文本"

        changes_before = len(changes)
        value.set("from-program")
        assert value.value == "from-program"
        assert len(changes) == changes_before

        context.key(13)
        drain(context, builder)
        assert submits == [True]
        assert keys
        context.frame()
    finally:
        builder.close()
        context.destroy()
        destroy_window(window.hwnd)
