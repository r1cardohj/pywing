from __future__ import annotations

import ctypes
import sys
from types import SimpleNamespace

import pytest
from native_ui_support import NATIVE_UI_AVAILABLE, native_window_context

from pywing import Button, Column, Signal, Text, TextInput
from pywing.ui import protocol as p
from pywing.ui.builder import UiBuilder
from pywing.ui.native import (
    FEEDBACK_CAPTURE_POINTER,
    FEEDBACK_HANDLED,
    FEEDBACK_RELEASE_POINTER,
    POINTER_DOWN,
    POINTER_UP,
    NativeUiContext,
    NativeUiError,
    PnUiColor,
    PnUiInsets,
    PnUiLength,
    PnUiValue,
)
from pywing.ui.view import NativeView

native_only = pytest.mark.skipif(
    not NATIVE_UI_AVAILABLE,
    reason="native UI foundations require native UI on Windows or macOS",
)


def _node_id(builder: UiBuilder, element: object) -> int:
    return next(node for node, item in builder._elements.items() if item is element)


def _snapshot_by_id(context: NativeUiContext) -> dict[int, dict]:
    return {item["id"]: item for item in context.snapshot()}


def _center(context: NativeUiContext, node: int) -> tuple[float, float]:
    bounds = context.node_bounds(node)
    return bounds["x"] + bounds["width"] / 2, bounds["y"] + bounds["height"] / 2


@native_only
def test_transaction_rejects_subtree_dangling_reference_atomically() -> None:
    with native_window_context(300, 200) as (context, _window):
        setup = p.Transaction()
        setup.create_node(2, p.NodeKind.COLUMN)
        setup.create_node(3, p.NodeKind.BUTTON)
        setup.create_node(4, p.NodeKind.COLUMN)
        setup.set_root_child(2)
        setup.set_children(2, [3])
        setup.set_property(3, p.PROP_TEXT, "survivor")
        context.apply(setup.finish())
        context.frame()
        bounds_before = context.node_bounds(3)

        bad = p.Transaction()
        bad.destroy_node(2)
        bad.set_children(4, [3])
        with pytest.raises(NativeUiError, match=r"operation 1"):
            context.apply(bad.finish())

        assert context.node_bounds(2)["width"] > 0
        assert context.node_bounds(3) == pytest.approx(bounds_before)
        context.frame()
        assert _snapshot_by_id(context)[3]["text"] == "survivor"


@native_only
def test_transaction_rejects_cycles_root_misuse_and_reparents_cleanly() -> None:
    with native_window_context(300, 200) as (context, _window):
        setup = p.Transaction()
        for node_id in range(2, 7):
            setup.create_node(node_id, p.NodeKind.COLUMN)
        setup.set_root_child(2)
        setup.set_children(2, [3, 5])
        setup.set_children(3, [4])
        setup.set_children(5, [6])
        context.apply(setup.finish())
        context.frame()

        for mutate in (
            lambda t: t.set_children(4, [2]),
            lambda t: t.set_children(3, [3]),
            lambda t: t.set_root_child(p.ROOT_ID),
            lambda t: t.set_children(p.ROOT_ID, [3]),
        ):
            tx = p.Transaction()
            tx.set_property(2, p.PROP_TEXT, "must-not-commit")
            mutate(tx)
            with pytest.raises(NativeUiError, match=r"operation 1"):
                context.apply(tx.finish())
            assert _snapshot_by_id(context)[2]["text"] == ""

        replace_root = p.Transaction()
        replace_root.set_root_child(5)
        context.apply(replace_root.finish())
        context.frame()
        assert context.node_bounds(2)["width"] >= 0
        snap = _snapshot_by_id(context)
        assert snap[5]["parent"] == p.ROOT_ID
        assert 2 not in snap

        reparent = p.Transaction()
        reparent.set_root_child(2)
        reparent.set_children(2, [3, 5])
        reparent.set_children(5, [3, 4])
        context.apply(reparent.finish())
        context.frame()
        snap = _snapshot_by_id(context)
        assert snap[3]["parent"] == 5
        assert snap[4]["parent"] == 5


@native_only
def test_malformed_transaction_reports_zero_based_operation_index() -> None:
    with native_window_context(200, 120) as (context, _window):
        first = p.Transaction()
        first.create_node(2, p.NodeKind.COLUMN)
        with pytest.raises(NativeUiError, match=r"operation 0"):
            context.apply(b"\x0c\x00\x00\x00")

        broken = first.finish() + b"\x0c\x00\x00\x00"
        with pytest.raises(NativeUiError, match=r"operation 1"):
            context.apply(broken)


def test_decode_event_value_supports_all_value_types() -> None:
    def value(kind: p.ValueType, **kwargs) -> PnUiValue:
        val = PnUiValue(type=int(kind))
        for name, field_value in kwargs.items():
            setattr(val.data, name, field_value)
        return val

    assert NativeUiContext._decode_value(value(p.ValueType.NONE)) is None
    assert NativeUiContext._decode_value(value(p.ValueType.BOOL, boolean=1)) is True
    assert NativeUiContext._decode_value(value(p.ValueType.BOOL, boolean=0)) is False
    assert NativeUiContext._decode_value(value(p.ValueType.INT32, int32_value=-7)) == -7
    assert NativeUiContext._decode_value(value(p.ValueType.FLOAT64, float64_value=1.25)) == 1.25
    assert NativeUiContext._decode_value(value(p.ValueType.ENUM, enum_value=4)) == 4
    assert NativeUiContext._decode_value(value(p.ValueType.STRING)) == ""
    color = NativeUiContext._decode_value(
        value(p.ValueType.COLOR, color=PnUiColor(0.1, 0.2, 0.3, 0.5))
    )
    assert isinstance(color, p.Color) and color.a == pytest.approx(0.5)
    length = NativeUiContext._decode_value(
        value(p.ValueType.LENGTH, length=PnUiLength(int(p.LengthKind.PERCENT), 0.5))
    )
    assert length == p.Length(p.LengthKind.PERCENT, 0.5)
    insets = NativeUiContext._decode_value(
        value(p.ValueType.INSETS, insets=PnUiInsets(1, 2, 3, 4))
    )
    assert insets == p.Insets(1, 2, 3, 4)


@native_only
def test_non_focusable_click_target_and_key_event_once_per_press() -> None:
    clicks: list[str] = []
    keys = []
    editor_changes: list[str] = []
    card = Column(
        Text("Row label"),
        on_click=lambda: clicks.append("card"),
        width=240,
        height=48,
        background="#e2e8f0",
    )
    button = Button(
        "Press",
        on_click=lambda: clicks.append("button"),
        on_key=keys.append,
        width=160,
        height=40,
    )
    editor = TextInput(
        Signal(""),
        on_change=editor_changes.append,
        on_key=lambda event: None,
        width=180,
        height=40,
    )
    with native_window_context(360, 240) as (context, _window):
        builder = UiBuilder(context, post=lambda fn: fn(), changed=lambda: None)
        try:
            builder.attach(NativeView(lambda: Column(card, button, editor, gap=10)))
            context.frame()

            card_node = _node_id(builder, card)
            x, y = _center(context, card_node)
            context.pointer(POINTER_DOWN, x, y, 1)
            context.pointer(POINTER_UP, x, y, 1)
            context.frame()
            while (event := context.next_event()) is not None:
                builder.dispatch(event)
            assert clicks == ["card"]
            assert context.focused_node() == 0

            button_node = _node_id(builder, button)
            bx, by = _center(context, button_node)
            context.pointer(POINTER_DOWN, bx, by, 1)
            context.pointer(POINTER_UP, bx, by, 1)
            while (event := context.next_event()) is not None:
                builder.dispatch(event)
            assert clicks == ["card", "button"]
            assert context.focused_node() == button_node

            context.key(13, down=True)
            context.key(13, down=False)
            while (event := context.next_event()) is not None:
                builder.dispatch(event)
            assert clicks == ["card", "button", "button"]
            assert len(keys) == 1 and keys[0].repeat is False

            context.key(13, p.MOD_REPEAT, down=True)
            context.key(13, down=False)
            while (event := context.next_event()) is not None:
                builder.dispatch(event)
            assert clicks == ["card", "button", "button"]
            assert len(keys) == 2 and keys[1].repeat is True

            editor_node = _node_id(builder, editor)
            ex, ey = _center(context, editor_node)
            context.pointer(POINTER_DOWN, ex, ey, 1)
            context.pointer(POINTER_UP, ex, ey, 1)
            while context.next_event() is not None:
                pass
            context.text("界")
            context.key(8, down=True)
            context.key(8, down=False)
            values = []
            key_values = []
            while (event := context.next_event()) is not None:
                if event.type == p.EventType.CHANGE:
                    values.append(event.value)
                elif event.type == p.EventType.KEY:
                    key_values.append(event.value)
            assert values == ["界", ""]
            assert all(isinstance(item, str) for item in values)
            assert key_values == [0]
            assert editor_changes == []
        finally:
            builder.close()


@native_only
def test_enabled_and_visible_disable_focus_input_and_hit_targets() -> None:
    editor_enabled = Signal(True)
    editor_visible = Signal(True)
    button_enabled = Signal(True)
    value = Signal("abc")
    changes: list[str] = []
    clicks: list[str] = []
    editor = TextInput(
        value,
        on_change=changes.append,
        enabled=editor_enabled,
        visible=editor_visible,
        width=180,
        height=40,
    )
    button = Button(
        "Action",
        on_click=lambda: clicks.append("go"),
        enabled=button_enabled,
        width=140,
        height=40,
    )
    with native_window_context(360, 240) as (context, _window):
        builder = UiBuilder(context, post=lambda fn: fn(), changed=lambda: None)
        try:
            builder.attach(NativeView(lambda: Column(editor, button, gap=12)))
            context.frame()
            editor_node = _node_id(builder, editor)
            button_node = _node_id(builder, button)

            ex, ey = _center(context, editor_node)
            context.pointer(POINTER_DOWN, ex, ey, 1)
            context.pointer(POINTER_UP, ex, ey, 1)
            assert context.focused_node() == editor_node

            editor_enabled.set(False)
            assert builder._elements[editor_node].properties[p.PROP_ENABLED] is False
            assert context.focused_node() == 0
            context.text("!")
            context.key(8)
            assert value.value == "abc"
            assert changes == []

            bx, by = _center(context, button_node)
            context.pointer(POINTER_DOWN, bx, by, 1)
            context.pointer(POINTER_UP, bx, by, 1)
            while (event := context.next_event()) is not None:
                builder.dispatch(event)
            assert clicks == ["go"] and context.focused_node() == button_node

            context.key(9)
            assert context.focused_node() == button_node

            button_enabled.set(False)
            context.pointer(POINTER_DOWN, bx, by, 1)
            context.pointer(POINTER_UP, bx, by, 1)
            while (event := context.next_event()) is not None:
                builder.dispatch(event)
            context.key(13)
            while (event := context.next_event()) is not None:
                builder.dispatch(event)
            assert clicks == ["go"]
            assert context.focused_node() == 0

            editor_enabled.set(True)
            editor_visible.set(False)
            context.frame()
            snap = _snapshot_by_id(context)
            assert editor_node not in snap
            context.pointer(POINTER_DOWN, ex, ey, 1)
            context.pointer(POINTER_UP, ex, ey, 1)
            assert context.focused_node() != editor_node
        finally:
            builder.close()


@native_only
def test_ime_composition_swallows_editing_navigation_tab_and_submit() -> None:
    value = Signal("ab")
    submits: list[bool] = []
    keys = []
    editor = TextInput(
        value,
        on_submit=lambda: submits.append(True),
        on_key=keys.append,
        width=220,
        height=40,
    )
    with native_window_context(320, 120) as (context, _window):
        builder = UiBuilder(context, post=lambda fn: fn(), changed=lambda: None)
        try:
            builder.attach(NativeView(lambda: Column(editor)))
            context.frame()
            editor_node = _node_id(builder, editor)
            x, y = _center(context, editor_node)
            context.pointer(POINTER_DOWN, x, y, 1)
            context.pointer(POINTER_UP, x, y, 1)
            context.composition("ni", 2)

            def drain() -> None:
                while (event := context.next_event()) is not None:
                    builder.dispatch(event)

            for key in (8, 37, 39, 36, 35, 13, 9):
                feedback = context.key(key, down=True)
                context.key(key, down=False)
                drain()
                assert not (feedback.flags & FEEDBACK_HANDLED)

            assert value.value == "ab"
            assert submits == []
            assert keys == []
            assert context.focused_node() == editor_node
            assert _snapshot_by_id(context)[editor_node]["composing"] is True

            context.composition("", 0)
            feedback = context.key(8, down=True)
            drain()
            assert feedback.flags & FEEDBACK_HANDLED
            assert value.value == "a"
        finally:
            builder.close()


@native_only
def test_window_focus_out_cancels_pressed_pointer_without_activating() -> None:
    clicks: list[bool] = []
    button = Button("Hold", on_click=lambda: clicks.append(True), width=140, height=40)
    with native_window_context(240, 120) as (context, _window):
        builder = UiBuilder(context, post=lambda fn: fn(), changed=lambda: None)
        try:
            builder.attach(NativeView(lambda: Column(button)))
            context.frame()
            button_node = _node_id(builder, button)
            x, y = _center(context, button_node)
            down = context.pointer(POINTER_DOWN, x, y, 1)
            assert down.flags & FEEDBACK_CAPTURE_POINTER

            out = context.focus(False)
            assert out.flags & FEEDBACK_RELEASE_POINTER
            context.pointer(POINTER_UP, x, y, 1)
            while (event := context.next_event()) is not None:
                builder.dispatch(event)
            assert clicks == []

            context.focus(True)
            context.key(13)
            while (event := context.next_event()) is not None:
                builder.dispatch(event)
            assert clicks == [True]
        finally:
            builder.close()


@pytest.mark.skipif(sys.platform != "win32", reason="Win32 host input routing")
def test_native_host_mouse_leave_focus_and_ime_gating(tmp_path) -> None:
    from native_ui_support import native_host_runtime, send_host_message

    from pywing.host.backend import HostNativeBackend

    WM_MOUSELEAVE = 0x02A3
    WM_KEYDOWN = 0x0100
    WM_KEYUP = 0x0101
    WM_SETFOCUS = 0x0007
    WM_KILLFOCUS = 0x0008
    WM_IME_STARTCOMPOSITION = 0x010D
    WM_IME_ENDCOMPOSITION = 0x010E

    value = Signal("abc")
    field = TextInput(value, width=220, height=36)
    button = Button("B", width=80, height=36)
    view = NativeView(lambda: Column(field, button, gap=10, padding=12))

    with native_host_runtime(360, 200) as (context, _dll, host_ptr, hwnd):
        backend = HostNativeBackend(
            hwnd,
            view,
            host_ptr=host_ptr,
            context=context,
            post=lambda fn: fn(),
        )
        try:
            field_id = backend.builder.node_id(field)
            button_id = backend.builder.node_id(button)
            context.focus_node(field_id)
            backend.paint()
            assert context.focused_node() == field_id

            # Real C++ WM_SETFOCUS / WM_KILLFOCUS route focus in/out to engine.
            send_host_message(hwnd, WM_KILLFOCUS, 0, 0)
            context.frame()
            assert context.frame().next_frame_ns == 0
            send_host_message(hwnd, WM_SETFOCUS, 0, 0)
            assert context.frame().next_frame_ns > 0

            # Hover move + real C++ WM_MOUSELEAVE clear hover shading on screen.
            base_png = tmp_path / "hover_base.png"
            context.capture_png(base_png)
            base_bytes = base_png.read_bytes()
            b_bounds = backend.node_bounds(button_id)
            bx = b_bounds["x"] + 10
            by = b_bounds["y"] + 10
            context.pointer(2, bx, by)  # POINTER_MOVE
            context.frame()
            hover_png = tmp_path / "hover_active.png"
            context.capture_png(hover_png)
            assert hover_png.read_bytes() != base_bytes

            send_host_message(hwnd, WM_MOUSELEAVE, 0, 0)
            context.frame()
            left_png = tmp_path / "hover_left.png"
            context.capture_png(left_png)
            assert left_png.read_bytes() == base_bytes

            # Composition flag is exposed in snapshots, and WndProc gates keys while composing.
            context.composition("ni", 2)
            context.frame()
            focused_node = next(n for n in context.snapshot() if n["id"] == field_id)
            assert focused_node.get("composing") is True
            context.composition("", 0)
            context.frame()

            send_host_message(hwnd, WM_IME_STARTCOMPOSITION, 0, 0)
            send_host_message(hwnd, WM_KEYDOWN, 8, 0)
            send_host_message(hwnd, WM_KEYUP, 8, 1 << 30)
            context.frame()
            backend.drain_events()
            assert value.value == "abc"

            send_host_message(hwnd, WM_IME_ENDCOMPOSITION, 0, 0)
            send_host_message(hwnd, WM_KEYDOWN, 8, 0)
            send_host_message(hwnd, WM_KEYUP, 8, 0)
            context.frame()
            backend.drain_events()
            assert value.value == "ab"
        finally:
            backend.destroy()


@pytest.mark.skipif(sys.platform != "win32", reason="Win32 IME state tracking")
def test_windows_ime_tracks_composition_lifecycle() -> None:
    from pywing.platforms.win.ime import (
        WM_IME_ENDCOMPOSITION,
        WM_IME_STARTCOMPOSITION,
        WindowsIme,
    )

    ime = WindowsIme(1, SimpleNamespace(focused_node=lambda: 0), 1.0)
    changes: list[tuple[str, int]] = []
    ime.handle_message(WM_IME_STARTCOMPOSITION, 0, 0, lambda text: None, lambda t, c: changes.append((t, c)))
    assert ime.composing is True
    ime.handle_message(WM_IME_ENDCOMPOSITION, 0, 0, lambda text: None, lambda t, c: changes.append((t, c)))
    assert ime.composing is False
    assert changes[-1] == ("", 0)


@pytest.mark.skipif(sys.platform != "win32", reason="Win32 DPI awareness")
def test_ensure_dpi_awareness_enables_process_dpi_awareness() -> None:
    from pywing.platforms.win.dpi import ensure_dpi_awareness

    assert ensure_dpi_awareness() is True
    awareness = ctypes.c_int(0)
    if hasattr(ctypes.windll, "shcore"):
        ctypes.windll.shcore.GetProcessDpiAwareness(None, ctypes.byref(awareness))
        assert awareness.value in (1, 2)
