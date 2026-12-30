from __future__ import annotations

import time

from pywing import Button, Column, Signal, Text
from pywing.ui import Modal, Select, Toast
from pywing.ui import protocol as p
from pywing.ui.builder import UiBuilder
from pywing.ui.events import KeyEvent, PointerEvent
from pywing.ui.view import NativeView


class FakeNative:
    def __init__(self) -> None:
        self.batches: list[bytes] = []

    def apply(self, operations: bytes) -> None:
        self.batches.append(operations)


def node_for(builder: UiBuilder, element) -> int:
    return next(nid for nid, el in builder._elements.items() if el is element)


# ------------------------------------------------------------------ Modal


def test_modal_scoping_roles_and_close_semantics() -> None:
    closed: list[str] = []
    is_open = Signal(True)
    modal = Modal(
        is_open,
        Text("弹窗内容"),
        title="确认操作",
        on_close=lambda: closed.append("x"),
    )
    assert modal.properties[p.PROP_OVERLAY] is True
    assert modal.properties[p.PROP_FOCUS_SCOPE] is True
    assert modal.properties[p.PROP_Z_INDEX] == 200
    assert modal.bindings[p.PROP_VISIBLE].value is True
    assert modal.card.properties[p.PROP_ROLE] == "dialog"
    assert modal.card.handlers["click"]() is True, "clicks inside card must not bubble to scrim"
    assert is_open.value is True

    modal.handlers["key"](KeyEvent(key=27, modifiers=0))
    assert is_open.value is False
    assert closed == ["x"]

    modal.open()
    modal.handlers["key"](KeyEvent(key=13, modifiers=0))  # Enter is not close
    assert is_open.value is True

    modal.handlers["click"]()
    assert is_open.value is False
    assert closed == ["x", "x"]


def test_modal_backdrop_and_esc_can_be_disabled() -> None:
    is_open = Signal(True)
    modal = Modal(is_open, close_on_esc=False, close_on_backdrop=False)
    assert modal.handlers["key"](KeyEvent(key=27, modifiers=0)) is False
    assert modal.handlers["click"]() is True, "backdrop still eats click"
    assert is_open.value is True


# ------------------------------------------------------------------ Select


def test_select_click_and_roles_and_z_order() -> None:
    chosen: list = []
    sel = Select(
        [("a", "Alpha"), ("b", "Beta"), ("c", "禁用项", False)],
        value="a",
        on_change=lambda v: chosen.append(v),
    )
    assert sel.trigger.properties[p.PROP_ROLE] == "combobox"
    assert sel.trigger.bindings[p.PROP_EXPANDED].value is False
    assert sel.popup.properties[p.PROP_ROLE] == "listbox"
    assert sel.popup.properties[p.PROP_OVERLAY] is True
    assert sel.popup.properties[p.PROP_Z_INDEX] > 200
    for row in sel.option_rows:
        assert row.properties[p.PROP_ROLE] == "option"
        assert row.properties.get(p.PROP_HOVER_BACKGROUND) is not None, "highlight bar must use native C++ hover_background"
        assert p.PROP_ACTIVE in row.bindings
        label_text = row.children[-1]
        assert label_text.properties.get(p.PROP_HOVER_COLOR) is not None

    assert sel.toggle() is True
    assert sel.open_signal.value is True
    assert sel.trigger.bindings[p.PROP_EXPANDED].value is True

    assert sel.option_rows[1].handlers["click"]() is True
    assert sel.value_signal.value == "b"
    assert chosen == ["b"]
    assert sel.open_signal.value is False
    assert sel.option_rows[1].bindings[p.PROP_SELECTED].value is True

    # Disabled option does not select or close.
    sel.toggle()
    assert sel.option_rows[2].handlers["click"]() is False
    assert sel.value_signal.value == "b"
    assert sel.open_signal.value is True
    # Backdrop click closes without selecting.
    assert sel.backdrop.handlers["click"]() is True
    assert sel.open_signal.value is False


def test_select_pointer_hover_updates_highlight_and_sticks() -> None:
    sel = Select(
        [("a", "Alpha"), ("b", "Beta"), ("c", "禁用项", False), ("d", "Delta")],
        value="a",
    )
    sel.open_dropdown()
    assert sel.highlight.value == 0

    # Pointer move on option index 3 updates highlight without consuming event.
    move_ev = PointerEvent(x=50, y=80, button=0, modifiers=0, phase="move")
    assert sel.option_rows[3].handlers["pointer"](move_ev) is False
    assert sel.highlight.value == 3
    assert sel.option_rows[3].bindings[p.PROP_ACTIVE].value is True
    assert sel.option_rows[0].bindings[p.PROP_ACTIVE].value is False

    # Moving out of options (no further pointer events on rows) leaves last hovered highlighted;
    # releasing mouse (phase="up") must not clobber highlight either.
    up_ev = PointerEvent(x=50, y=20, button=1, modifiers=0, phase="up")
    assert sel.option_rows[3].handlers["pointer"](up_ev) is False
    assert sel.highlight.value == 3

    # Disabled option does not take highlight; keyboard navigation resumes from last hover.
    sel.option_rows[2].handlers["pointer"](move_ev)
    assert sel.highlight.value == 3
    sel.trigger.handlers["key"](KeyEvent(key=40, modifiers=0))
    assert sel.highlight.value == 0


def test_select_keyboard_navigation_and_modal_escape_passthrough() -> None:
    sel = Select([(1, "一"), (2, "二"), (3, "三", False), (4, "四")], value=1)
    # Down opens popup and highlights current option index 0.
    assert sel.trigger.handlers["key"](KeyEvent(key=40, modifiers=0)) is True
    assert sel.open_signal.value is True and sel.highlight.value == 0
    # Down skips disabled option 3 -> 1 -> 3(idx of 4).
    sel.trigger.handlers["key"](KeyEvent(key=40, modifiers=0))
    assert sel.highlight.value == 1
    sel.trigger.handlers["key"](KeyEvent(key=40, modifiers=0))
    assert sel.highlight.value == 3
    # Wrap to 0 -> Enter chooses option 1 and closes.
    sel.trigger.handlers["key"](KeyEvent(key=40, modifiers=0))
    assert sel.highlight.value == 0
    assert sel.trigger.handlers["key"](KeyEvent(key=13, modifiers=0)) is True
    assert sel.value_signal.value == 1 and sel.open_signal.value is False

    # Escape stops propagation when popup open; when closed does not consume.
    sel.toggle()
    assert sel.trigger.handlers["key"](KeyEvent(key=27, modifiers=0)) is True
    assert sel.open_signal.value is False
    assert sel.trigger.handlers["key"](KeyEvent(key=27, modifiers=0)) is False

    # Home / End jump within enabled options.
    sel.toggle()
    sel.trigger.handlers["key"](KeyEvent(key=35, modifiers=0))
    assert sel.highlight.value == 3
    sel.trigger.handlers["key"](KeyEvent(key=36, modifiers=0))
    assert sel.highlight.value == 0
    sel.close_dropdown()


def test_select_disabled_and_outside_value_update() -> None:
    from pywing.ui.builder import UiBuilder

    native = FakeNative()
    builder = UiBuilder(native, post=lambda fn: fn(), changed=lambda: None)
    sel = Select(["a", "b"], value="a")
    builder.attach(NativeView(lambda: Column(sel)))
    sel.value_signal.set("b")
    assert sel.trigger.bindings[p.PROP_TEXT].value == "b"
    assert sel.option_rows[1].bindings[p.PROP_SELECTED].value is True
    builder.close()


# ------------------------------------------------------------------- Toast


def test_toast_show_hide_and_auto_dismiss() -> None:
    toast = Toast(closable=True)
    assert toast.properties[p.PROP_OVERLAY] is True
    assert toast.bindings[p.PROP_VISIBLE].value is False
    toast.show("已保存", duration=0.08, kind="success")
    assert toast.bindings[p.PROP_VISIBLE].value is True
    assert toast.message.value == "已保存"
    assert toast.kind_signal.value == "success"
    time.sleep(0.25)
    assert toast.visible_signal.value is False, "toast did not auto-hide after duration"

    toast.show("常驻", duration=0)
    assert toast.visible_signal.value is True
    toast.hide()
    assert toast.visible_signal.value is False
    toast.dispose()


def test_toast_closable_button_handler() -> None:
    toast = Toast(closable=True)
    toast.show("手动关闭", duration=0)
    # Last child in pill is the close row.
    close_row = toast.pill.children[-1]
    close_row.handlers["click"]()
    assert toast.visible_signal.value is False


def test_overlays_coexist_in_one_builder_tree() -> None:
    native = FakeNative()
    builder = UiBuilder(native, post=lambda fn: fn(), changed=lambda: None)
    modal = Modal(Signal(False), Text("m"), title="M")
    sel = Select(["x", "y"], value="x")
    toast = Toast()
    builder.attach(NativeView(lambda: Column(Button("open"), modal, sel, toast)))
    modal.open()
    sel.open_dropdown()
    toast.show("ok", duration=0)
    # Dispatch Escape on a focused popup option path is engine-level; direct handlers cover policy.
    assert modal.visible_signal.value is True
    assert sel.open_signal.value is True
    assert toast.visible_signal.value is True
    assert node_for(builder, modal.card) in builder._elements
    builder.close()
