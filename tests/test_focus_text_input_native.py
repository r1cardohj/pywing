from __future__ import annotations

import pytest
from native_ui_support import NATIVE_UI_AVAILABLE, native_window_context

from pywing.ui import Button, Column, Signal, TextInput
from pywing.ui.builder import UiBuilder
from pywing.ui.native import POINTER_DOWN, POINTER_UP, NativeUiContext
from pywing.ui.protocol import MOD_CTRL, MOD_SHIFT
from pywing.ui.view import NativeView

pytestmark = pytest.mark.skipif(
    not NATIVE_UI_AVAILABLE,
    reason="focus integration requires native UI on Windows or macOS",
)


def drain(context: NativeUiContext, builder: UiBuilder) -> None:
    while (event := context.next_event()) is not None:
        builder.dispatch(event)


def test_focus_navigation_keyboard_activation_and_text_input_editing() -> None:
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

    with native_window_context(400, 240) as (context, _window):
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


def test_text_input_scrolls_horizontally_to_keep_caret_visible() -> None:
    value = Signal("")
    editor = TextInput(value, width=160, font_size=16)
    with native_window_context(300, 120) as (context, _window):
        builder = UiBuilder(context, post=lambda fn: fn(), changed=lambda: None)
        try:
            builder.attach(NativeView(lambda: editor))
            context.frame()
            box = context.node_bounds(next(iter(builder._elements)))
            inner_left = box["x"] + 8
            inner_right = box["x"] + box["width"] - 8

            context.pointer(POINTER_DOWN, inner_left + 5, box["y"] + box["height"] / 2, 1)
            context.pointer(POINTER_UP, inner_left + 5, box["y"] + box["height"] / 2, 1)
            drain(context, builder)

            context.text("0123456789" * 12)
            context.frame()
            caret = context.caret_rect(next(iter(builder._elements)))
            assert inner_left - 0.1 <= caret["x"] <= inner_right + 0.1

            context.key(36)
            context.frame()
            home_caret = context.caret_rect(next(iter(builder._elements)))
            assert abs(home_caret["x"] - inner_left) < 1.5

            context.key(35)
            context.frame()
            end_caret = context.caret_rect(next(iter(builder._elements)))
            assert end_caret["x"] >= home_caret["x"] + 50
            assert end_caret["x"] <= inner_right + 0.1

            context.composition("nihao", 5)
            context.frame()
            ime_caret = context.caret_rect(next(iter(builder._elements)))
            assert inner_left - 0.1 <= ime_caret["x"] <= inner_right + 0.1
            context.composition("", 0)

            click_x = inner_left + 30
            context.pointer(POINTER_DOWN, click_x, box["y"] + box["height"] / 2, 1)
            context.pointer(POINTER_UP, click_x, box["y"] + box["height"] / 2, 1)
            drain(context, builder)
            context.frame()
            click_caret = context.caret_rect(next(iter(builder._elements)))
            assert abs(click_caret["x"] - click_x) < 14.0
        finally:
            builder.close()


def test_clipboard_undo_redo_and_drag_selection() -> None:
    from pywing.ui.native import FEATURE_CLIPBOARD

    value = Signal("")
    editor = TextInput(value, width=260, font_size=16)
    with native_window_context(320, 120) as (context, _window):
        if not (context.features() & FEATURE_CLIPBOARD):
            pytest.skip("native UI library not rebuilt with clipboard/undo support")
        builder = UiBuilder(context, post=lambda fn: fn(), changed=lambda: None)
        try:
            builder.attach(NativeView(lambda: editor))
            context.frame()
            node = next(iter(builder._elements))
            box = context.node_bounds(node)

            def click(x: float) -> None:
                y = box["y"] + box["height"] / 2
                context.pointer(POINTER_DOWN, x, y, 1)
                context.pointer(POINTER_UP, x, y, 1)
                drain(context, builder)

            def key(ch: int | str, mods: int = 0) -> None:
                code = ord(ch) if isinstance(ch, str) else ch
                context.key(code, mods, down=True)
                context.key(code, mods, down=False)
                drain(context, builder)

            click(box["x"] + 12)
            context.text("hello world")
            drain(context, builder)
            assert value.value == "hello world"

            # Select all and copy initial text, move to end and paste to append.
            key("a", MOD_CTRL)
            key("c", MOD_CTRL)
            key(35)  # End collapses selection to end
            key("v", MOD_CTRL)
            assert value.value == "hello worldhello world"

            # Select all, cut -> empty; paste restores the cut text.
            key("a", MOD_CTRL)
            key("x", MOD_CTRL)
            assert value.value == ""
            key("v", MOD_CTRL)
            assert value.value == "hello worldhello world"

            # Undo/redo (Ctrl/Cmd+Z and Ctrl/Cmd+Shift+Z).
            key("z", MOD_CTRL)
            assert value.value == ""
            key("z", MOD_CTRL | MOD_SHIFT)
            assert value.value == "hello worldhello world"
            context.text("XY")
            drain(context, builder)
            assert value.value.endswith("XY")
            key("z", MOD_CTRL)
            assert value.value == "hello worldhello world"

            # Drag selection from the start, then cut and undo it.
            drag_end = box["x"] + 52
            y = box["y"] + box["height"] / 2
            context.key(36)  # Home
            context.frame()
            context.pointer(POINTER_DOWN, box["x"] + 9, y, 1)
            context.pointer(2, drag_end, y)  # POINTER_MOVE
            context.pointer(POINTER_UP, drag_end, y, 1)
            drain(context, builder)
            key("x", MOD_CTRL)
            cut_expected = value.value
            assert len(cut_expected) < len("hello worldhello world")
            key("z", MOD_CTRL)
            assert value.value == "hello worldhello world"
        finally:
            builder.close()
