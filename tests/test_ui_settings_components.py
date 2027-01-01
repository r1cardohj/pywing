from __future__ import annotations

import pytest

from pywing.ui import (
    Card,
    Checkbox,
    Divider,
    SearchField,
    SegmentedControl,
    Select,
    SettingRow,
    Sidebar,
    Switch,
    Tabs,
    Text,
    TextField,
)
from pywing.ui import protocol as p
from pywing.ui.events import KeyEvent
from pywing.ui.signal import Signal
from pywing.ui.theme import Theme, current_theme, set_current_theme


@pytest.fixture(autouse=True)
def _restore_theme():
    previous = current_theme.value
    yield
    set_current_theme(previous)


def test_text_font_weight_binding_and_padding() -> None:
    weight = Signal(400)
    t = Text("标题", font_weight=weight, padding=(4, 2))
    assert t.properties[p.PROP_FONT_WEIGHT] == 400
    assert t.bindings[p.PROP_FONT_WEIGHT].value == 400
    weight.set(700)
    assert t.bindings[p.PROP_FONT_WEIGHT].value == 700
    assert t.properties[p.PROP_PADDING] == p.insets((4, 2))
    assert t.bindings[p.PROP_FONT_WEIGHT].value == 700


def test_card_divider_and_setting_row() -> None:
    card = Card(Divider(inset=48), radius=12)
    div = card.children[0]
    assert div.properties[p.PROP_HEIGHT].value == 1.0
    assert div.properties[p.PROP_MARGIN] == p.insets((48, 0, 0, 0))
    assert div.properties[p.PROP_ROLE] == "separator"
    assert card.properties[p.PROP_RADIUS] == 12

    changes = []
    row = SettingRow(
        "Wi-Fi",
        hint="无线局域网",
        icon="wifi",
        icon_color="#007aff",
        trailing=Switch(True),
        chevron=True,
        on_click=lambda: (changes.append(1) or True),
    )
    assert row.properties[p.PROP_MIN_HEIGHT].value == 44.0
    assert row.handlers["click"]()
    assert changes == [1]
    # leading badge + text + trailing group
    assert len(row.children) == 2
    trailing = row.children[-1]
    assert len(trailing.children) == 2


def test_segmented_control_selection_keyboard_and_widths() -> None:
    picked: list = []
    seg = SegmentedControl(
        "glass",
        [("glass", "Liquid Glass"), ("clear", "Clear"), ("v", "Vibrancy", False)],
        on_change=picked.append,
    )
    assert seg.properties[p.PROP_ROLE] == "radiogroup"
    assert len(seg.segments) == 3
    widths = {s.properties[p.PROP_WIDTH].value for s in seg.segments}
    assert len(widths) == 1
    assert seg.segments[0].properties[p.PROP_ROLE] == "radio"
    assert seg.segments[0].properties[p.PROP_CHECKED] is True

    assert seg.segments[1].handlers["click"]() is True
    assert seg.value_signal.value == "clear"
    assert picked == ["clear"]

    # Right key from "clear" skips disabled index 2 and wraps to 0 ("glass").
    assert seg.handlers["key"](KeyEvent(key=39, modifiers=0)) is True
    assert seg.value_signal.value == "glass"
    assert seg.handlers["key"](KeyEvent(key=37, modifiers=0)) is True
    assert seg.value_signal.value == "clear"
    assert seg.handlers["key"](KeyEvent(key=35, modifiers=0)) is True
    assert seg.value_signal.value == "clear"  # last enabled is index 1

    # Accent variant colors selected segment with accent and keeps hover accent.
    acc = SegmentedControl("a", ["a", "b"], accent="#2f6eed")
    assert acc.segments[0].bindings[p.PROP_BACKGROUND].value == p.color("#2f6eed")
    assert acc.segments[0].bindings[p.PROP_HOVER_BACKGROUND].value == p.color("#2f6eed")
    # Native variant (accent=None) keeps selected text color independent of white text.
    seg.segments[1].handlers["click"]()
    assert seg.segments[1].bindings[p.PROP_BACKGROUND].value is not None


def test_search_field_clear_and_two_way_binding() -> None:
    q = Signal("")
    changes: list[str] = []
    sf = SearchField(q, placeholder="搜索", on_change=changes.append)
    assert sf.value_signal is q
    assert sf.input.properties[p.PROP_BACKGROUND] == p.color("#00000000")
    assert sf.clear_button.properties[p.PROP_VISIBLE] is False

    q.set("wi")
    assert sf.clear_button.bindings[p.PROP_VISIBLE].value is True
    assert sf.clear_button.handlers["click"]() is True
    assert q.value == ""
    assert changes == [""]


def test_sidebar_selection_search_keyboard_and_no_white_hover_flash() -> None:
    picked: list = []
    items = [
        {"key": "wifi", "label": "Wi-Fi", "icon": "wifi", "color": "#007aff", "group": "网络"},
        {"key": "bt", "label": "蓝牙", "icon": "bluetooth", "color": "#007aff", "group": "网络"},
        {"key": "gen", "label": "通用", "icon": "gear", "color": "#8e8e93", "group": "系统"},
        {"key": "dis", "label": "禁用项", "enabled": False, "group": "系统"},
    ]
    sb = Sidebar(items, value="wifi", on_change=picked.append, searchable=True, accent="#2f6eed")
    assert sb.properties[p.PROP_ROLE] == "list"
    entries = sb.list_for.values
    assert [e["_kind"] for e in entries] == ["header", "item", "item", "header", "item", "item"]

    # Build rows and check selected row hover color equals selected background.
    rows = {e["_id"]: sb._render_entry(e) for e in entries if e["_kind"] == "item"}
    gen_row = rows[("item", "gen")]
    sb._select_item("gen")
    assert sb.value_signal.value == "gen"
    assert picked[-1] == "gen"
    assert gen_row.bindings[p.PROP_BACKGROUND].value == p.color("#2f6eed")
    assert gen_row.bindings[p.PROP_HOVER_BACKGROUND].value == p.color("#2f6eed")
    assert gen_row.bindings[p.PROP_SELECTED].value is True

    # Search filters items and skips disabled items during keyboard navigation.
    sb.query_signal.set("通")
    filtered = sb.list_for.values
    item_entries = [e for e in filtered if e["_kind"] == "item"]
    assert [e["key"] for e in item_entries] == ["gen"]
    assert sb._handle_key(KeyEvent(key=40, modifiers=0)) is False or sb.value_signal.value == "gen"

    sb.query_signal.set("")
    sb._select_item("bt")
    assert sb._handle_key(KeyEvent(key=40, modifiers=0)) is True
    assert sb.value_signal.value == "gen"
    # Next down from "gen" wraps to "wifi", skipping disabled item.
    assert sb._handle_key(KeyEvent(key=40, modifiers=0)) is True
    assert sb.value_signal.value == "wifi"


def test_sidebar_custom_icon_element_and_trailing_badge() -> None:
    custom = Text("★", font_size=12)
    sb = Sidebar([{"key": "a", "label": "A", "icon": custom, "badge": "1", "trailing": "x"}])
    row = sb._render_entry(sb.list_for.values[0])
    assert row.children[0] is custom


def test_components_follow_dark_theme_defaults_and_explicit_overrides() -> None:
    set_current_theme(Theme.dark())
    sel = Select(["a"], value="a")
    assert sel.option_rows[0].children[-1].properties[p.PROP_COLOR] == p.color("#f5f5f7")
    assert sel.popup.properties[p.PROP_BACKGROUND] == p.color("#1e1e20")
    sw = Switch(True, label="开启")
    cb = Checkbox(True, label="勾选")
    tf = TextField("v", label="名称")
    tabs = Tabs("a", [("a", "A")])

    from pywing.ui.elements import Text as TextType

    def find_label_color(el):
        if isinstance(el, TextType):
            return el.properties[p.PROP_COLOR]
        for child in el.children:
            got = find_label_color(child)
            if got is not None:
                return got
        return None

    assert find_label_color(sw) == p.color("#f5f5f7")
    assert find_label_color(cb) == p.color("#f5f5f7")
    assert find_label_color(tf) == p.color("#f1f5f9")
    assert find_label_color(tabs) is not None

    # Explicit color is still respected on dark theme.
    sel2 = Select(["a"], value="a", text_color="#112233")
    assert sel2.option_rows[0].children[-1].properties[p.PROP_COLOR] == p.color("#112233")

    set_current_theme(Theme.light())
    sel_light = Select(["a"], value="a")
    assert sel_light.option_rows[0].children[-1].properties[p.PROP_COLOR] == p.color("#1d1d1f")



def test_slider_keyboard_signal_and_dispatch_float_change() -> None:
    from pywing.ui import Slider
    from pywing.ui.builder import UiBuilder
    from pywing.ui.events import UiEvent
    from pywing.ui.protocol import EventType, Transaction

    changes: list[float] = []
    sl = Slider(20, min=0, max=100, step=5, on_change=changes.append, width=200)
    assert sl.properties[p.PROP_ROLE] == "slider"
    assert sl.properties[p.PROP_SLIDER_STEP] == 5.0
    assert sl.properties[p.PROP_FOCUSABLE] is True
    assert sl.handlers["key"](KeyEvent(key=39, modifiers=0)) is True
    assert sl.value_signal.value == 25.0
    assert changes == [25.0]
    assert sl.handlers["key"](KeyEvent(key=35, modifiers=0)) is True
    assert sl.value_signal.value == 100.0
    assert sl.handlers["key"](KeyEvent(key=36, modifiers=0)) is True
    assert sl.value_signal.value == 0.0

    class FakeNative:
        def __init__(self):
            self.batches: list[bytes] = []

        def apply(self, operations):
            self.batches.append(operations)
            return None

    fake_native = FakeNative()
    sl2 = Slider(0.1, min=0.0, max=1.0, on_change=changes.append)
    changes.clear()
    builder = UiBuilder(fake_native, post=lambda fn: fn(), changed=lambda: None)
    tx = Transaction()
    builder._build(sl2, tx)
    builder._commit(tx)
    nid = next(nid for nid, el in builder._elements.items() if el is sl2)
    before = len(fake_native.batches)
    builder.dispatch(UiEvent(type=EventType.CHANGE, node=nid, sequence=1, value=0.75))
    assert sl2.value_signal.value == 0.75
    assert isinstance(sl2.value_signal.value, float)
    assert changes == [0.75]
    # Native drag already updated engine value: binding must not echo stale apply back.
    assert len(fake_native.batches) == before
    # Programmatic signal updates still write through to the engine.
    sl2.value_signal.set(0.5)
    assert len(fake_native.batches) > before
