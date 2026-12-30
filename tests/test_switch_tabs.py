from __future__ import annotations

from pywing import Signal
from pywing.ui import Switch, Tabs
from pywing.ui import protocol as p
from pywing.ui.events import KeyEvent


def test_switch_toggle_roles_and_transition_bindings() -> None:
    value = Signal(False)
    changes: list[bool] = []
    sw = Switch(value, label="启用通知", on_change=lambda v: changes.append(v))
    assert sw.properties[p.PROP_ROLE] == "switch"
    assert sw.bindings[p.PROP_CHECKED].value is False
    assert sw.handlers["click"]() is True
    assert value.value is True
    assert sw.bindings[p.PROP_CHECKED].value is True
    assert changes == [True]

    track = sw.switch_track
    spacer = track.children[0]
    thumb = sw.switch_thumb
    # Spacer width drives thumb position; C++ transition property is set.
    assert spacer.bindings[p.PROP_WIDTH].value.value == 18.0
    assert spacer.properties[p.PROP_TRANSITION] == 180.0
    assert thumb.properties[p.PROP_WIDTH].value == 22.0
    assert track.bindings[p.PROP_BACKGROUND] is not None

    # Space and Enter keys toggle; unrelated keys do not.
    assert sw.handlers["key"](KeyEvent(key=32, modifiers=0)) is True
    assert value.value is False
    assert sw.handlers["key"](KeyEvent(key=13, modifiers=0)) is True
    assert value.value is True
    assert sw.handlers["key"](KeyEvent(key=65, modifiers=0)) is False
    assert changes == [True, False, True]

    # Internal signal works when initial value passed as plain bool.
    sw2 = Switch(True)
    assert sw2.value_signal.value is True
    sw2.handlers["click"]()
    assert sw2.value_signal.value is False


def test_tabs_selection_keyboard_and_sliding_indicator() -> None:
    selected = Signal("a")
    changes: list = []
    tabs = Tabs(
        selected,
        [("a", "第一页"), ("b", "第二页"), ("c", "禁用页", False), ("d", "第四页")],
        on_change=lambda v: changes.append(v),
        tab_width=120.0,
        gap=4.0,
    )
    header = tabs.tabs_header
    assert header.properties[p.PROP_ROLE] == "tablist"
    assert len(tabs.tab_rows) == 4
    for row in tabs.tab_rows:
        assert row.properties[p.PROP_ROLE] == "tab"

    assert selected.value == "a"
    assert tabs.tab_rows[0].bindings[p.PROP_SELECTED].value is True
    assert tabs.tab_rows[1].bindings[p.PROP_SELECTED].value is False

    # Indicator spacer width = index * pitch + inset (pitch=124, inset=12).
    spacer_binding = tabs.tabs_indicator_spacer.bindings[p.PROP_WIDTH]
    assert abs(spacer_binding.value.value - 12.0) < 1e-6

    # Click selects enabled tab and fires on_change once.
    assert tabs.tab_rows[1].handlers["click"]() is True
    assert selected.value == "b"
    assert tabs.tab_rows[1].bindings[p.PROP_SELECTED].value is True
    assert tabs.tab_rows[0].bindings[p.PROP_SELECTED].value is False
    assert abs(spacer_binding.value.value - 136.0) < 1e-6
    assert changes == ["b"]

    # Re-clicking selected tab does not fire on_change again.
    tabs.tab_rows[1].handlers["click"]()
    assert changes == ["b"]

    # Disabled tab click is rejected.
    assert tabs.tab_rows[2].handlers["click"]() is False
    assert selected.value == "b"

    # Arrow keys skip disabled option c; wrap around enabled items.
    assert tabs.handle_key(KeyEvent(key=39, modifiers=0)) is True  # Right: b -> d
    assert selected.value == "d"
    tabs.handle_key(KeyEvent(key=39, modifiers=0))  # Right: wrap d -> a
    assert selected.value == "a"
    tabs.handle_key(KeyEvent(key=37, modifiers=0))  # Left: wrap a -> d
    assert selected.value == "d"
    assert tabs.handle_key(KeyEvent(key=36, modifiers=0)) is True  # Home
    assert selected.value == "a"
    assert tabs.handle_key(KeyEvent(key=35, modifiers=0)) is True  # End
    assert selected.value == "d"
    assert tabs.handle_key(KeyEvent(key=65, modifiers=0)) is False
    assert abs(spacer_binding.value.value - 12.0) > 1e-6
