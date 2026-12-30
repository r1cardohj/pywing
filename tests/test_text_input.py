from __future__ import annotations

from pywing import Button, Column, Signal, TextInput
from pywing.ui import protocol as p
from pywing.ui.builder import UiBuilder
from pywing.ui.events import KeyEvent, UiEvent
from pywing.ui.view import NativeView


class FakeNative:
    def __init__(self) -> None:
        self.batches: list[bytes] = []

    def apply(self, operations: bytes) -> None:
        self.batches.append(operations)


def test_text_input_signal_change_and_callbacks() -> None:
    value = Signal("initial")
    changes: list[str] = []
    submits: list[bool] = []
    keys: list[KeyEvent] = []
    focus_log: list[str] = []
    native = FakeNative()
    builder = UiBuilder(native, post=lambda fn: fn(), changed=lambda: None)
    element = TextInput(
        value,
        on_change=changes.append,
        on_submit=lambda: submits.append(True),
        on_key=keys.append,
        on_focus=lambda: focus_log.append("focus"),
        on_blur=lambda: focus_log.append("blur"),
    )
    builder.attach(NativeView(lambda: Column(element)))
    node = next(node for node, item in builder._elements.items() if item is element)

    assert element.event_mask & p.EVENT_CHANGE
    assert element.event_mask & p.EVENT_SUBMIT
    assert element.event_mask & p.EVENT_KEY

    builder.dispatch(UiEvent(p.EventType.CHANGE, node, 1, value="新"))
    assert value.value == "新"
    assert changes == ["新"]

    value.set("programmatic")
    assert changes == ["新"]
    assert native.batches[-1].endswith(b"programmatic")

    builder.dispatch(UiEvent(p.EventType.SUBMIT, node, 2))
    builder.dispatch(UiEvent(p.EventType.KEY, node, 3, detail=13, value=p.MOD_SHIFT))
    builder.dispatch(UiEvent(p.EventType.FOCUS_CHANGED, node, 4, detail=1))
    builder.dispatch(UiEvent(p.EventType.FOCUS_CHANGED, node, 5, detail=0))
    assert submits == [True]
    assert keys == [KeyEvent(key=13, modifiers=p.MOD_SHIFT)]
    assert focus_log == ["focus", "blur"]
    builder.close()


def test_text_input_rejects_read_only_binding_value() -> None:
    import pytest

    with pytest.raises(TypeError, match="string or Signal"):
        TextInput(object())  # type: ignore[arg-type]


def test_button_exposes_focus_and_key_events() -> None:
    button = Button("OK", on_focus=lambda: None, on_blur=lambda: None, on_key=lambda event: None)
    assert button.event_mask & p.EVENT_FOCUS_CHANGED
    assert button.event_mask & p.EVENT_KEY
