from __future__ import annotations

import json
import logging
from typing import Any

import pytest

import pywing.window_api as window_api
from pywing.app import App
from pywing.host.menus import find_menu_item_ids, menu_bar_to_host_json
from pywing.menu import Menu, MenuItem
from pywing.ui import Action, Button, Column, Shortcut, Signal, Text
from pywing.ui import protocol as p
from pywing.ui.builder import UiBuilder
from pywing.ui.events import KeyEvent, UiEvent
from pywing.ui.shortcuts import KeyChord, ShortcutRouter, parse_shortcut
from pywing.ui.view import NativeView


@pytest.mark.parametrize(
    ("text", "key", "modifiers"),
    [
        ("Ctrl+Shift+K", ord("K"), p.MOD_CTRL | p.MOD_SHIFT),
        ("ctrl+shift+k", ord("K"), p.MOD_CTRL | p.MOD_SHIFT),
        ("Cmd+K", ord("K"), p.MOD_CTRL),
        ("Command+K", ord("K"), p.MOD_CTRL),
        ("Meta+K", ord("K"), p.MOD_CTRL),
        ("Control+K", ord("K"), p.MOD_CTRL),
        ("Alt+F4", 115, p.MOD_ALT),
        ("Option+Left", 37, p.MOD_ALT),
        ("Ctrl+Escape", 27, p.MOD_CTRL),
        ("Ctrl+Space", 32, p.MOD_CTRL),
        ("Ctrl+PageUp", 33, p.MOD_CTRL),
        ("Ctrl+page_down", 34, p.MOD_CTRL),
        ("Ctrl+Backspace", 8, p.MOD_CTRL),
        ("Ctrl+Del", 46, p.MOD_CTRL),
        ("F1", 112, 0),
        ("F5", 116, 0),
        ("f12", 123, 0),
        ("F24", 135, 0),
        ("Ctrl+9", ord("9"), p.MOD_CTRL),
        ("Ctrl+/", ord("/"), p.MOD_CTRL),
    ],
)
def test_parse_shortcut_valid(text: str, key: int, modifiers: int) -> None:
    assert parse_shortcut(text) == KeyChord(key=key, modifiers=modifiers)


@pytest.mark.parametrize(
    "text",
    ["", "   ", "+", "Ctrl+", "Foo+X", "Ctrl+NotAKey", "Ctrl+SuperKey+S"],
)
def test_parse_shortcut_invalid(text: str) -> None:
    with pytest.raises(ValueError):
        parse_shortcut(text)


@pytest.mark.parametrize("text", ["S", "1", "Space", "Escape", "Left", "Enter"])
def test_parse_shortcut_rejects_unmodified_unless_allowed(text: str) -> None:
    with pytest.raises(ValueError, match="Ctrl or Alt"):
        parse_shortcut(text)
    assert parse_shortcut(text, allow_unmodified=True).modifiers == 0


def test_action_shortcut_validation_and_properties() -> None:
    enabled = Signal(True)
    checked = Signal(False)
    act = Action(
        "Run Task",
        shortcut="Ctrl+R",
        on_trigger=lambda: "done",
        id="run-task",
        enabled=enabled,
        checked=checked,
        icon="play",
    )
    assert act.id == "run-task"
    assert act.label == "Run Task"
    assert act.submenu is None
    assert act.accelerator == "Ctrl+R"
    assert act.enabled is True
    enabled.set(False)
    assert act.enabled is False
    checked.set(True)
    assert act.checked is True
    assert act.trigger() is False

    enabled.set(True)
    assert act.trigger() == "done"

    auto_a = Action("Save File")
    auto_b = Action("Save File")
    assert auto_a.id and auto_b.id and auto_a.id != auto_b.id

    with pytest.raises(ValueError):
        Action("Bad", on_trigger=lambda: None, action="quit")
    with pytest.raises(ValueError):
        Action("Bad", action="open")
    with pytest.raises(ValueError):
        Shortcut("", lambda: None)


def test_action_builtin_window_actions_and_default_toggle(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[Any, ...]] = []

    class FakeWindow:
        def show(self, window: Any = None) -> None:
            calls.append(("show", window))

        def hide(self, window: Any = None) -> None:
            calls.append(("hide", window))

        def quit(self) -> None:
            calls.append(("quit",))

    monkeypatch.setattr(window_api, "get_window", lambda: FakeWindow())
    assert Action("Show", action="show").trigger() is True
    assert Action("Hide", action="hide").trigger(42) is True
    assert Action("Quit", action="quit").trigger() is True
    assert calls == [("show", None), ("hide", 42), ("quit",)]

    toggle = Action("Toggle", checked=False)
    assert toggle.checked is False
    assert toggle.trigger() is True
    assert toggle.checked is True

    plain = Action("Noop")
    assert plain.trigger() is False
    plain.set_checked(True)
    assert plain.checked is True
    plain.set_enabled(False)
    assert plain.enabled is False


def test_shortcut_router_matching_lifo_repeat_and_enabled(caplog: pytest.LogCaptureFixture) -> None:
    router = ShortcutRouter()
    calls: list[str] = []

    assert router.handle_key(None) is False  # type: ignore[arg-type]
    assert router.handle_key(object()) is False  # type: ignore[arg-type]

    act = Action("Save", shortcut="Ctrl+S", on_trigger=lambda: calls.append("action"))
    router.bind(act)
    assert len(router) == 1 and router.has_bindings
    assert router.handle_key(KeyEvent(ord("S"), p.MOD_CTRL | p.MOD_SHIFT)) is False
    assert router.handle_key(KeyEvent(ord("s"), p.MOD_CTRL)) is True
    assert calls == ["action"]

    repeat = KeyEvent(ord("S"), p.MOD_CTRL, repeat=True)
    assert router.handle_key(repeat) is False
    assert calls == ["action"]

    act.set_enabled(False)
    assert router.handle_key(KeyEvent(ord("S"), p.MOD_CTRL)) is False
    act.set_enabled(True)

    first_unsub = router.bind(lambda: calls.append("first"), shortcut="Ctrl+B")
    second_unsub = router.bind(lambda: calls.append("second"), shortcut="Ctrl+B")
    assert router.handle_key(KeyEvent(ord("B"), p.MOD_CTRL)) is True
    assert calls[-1] == "second"
    second_unsub()
    second_unsub()  # idempotent
    assert router.handle_key(KeyEvent(ord("B"), p.MOD_CTRL)) is True
    assert calls[-1] == "first"
    first_unsub()

    repeat_router = ShortcutRouter()
    repeat_router.bind(lambda: calls.append("rep"), shortcut="F6", allow_repeat=True)
    assert repeat_router.handle_key(KeyEvent(117, 0, repeat=True)) is True

    # F6 keycode 117 must not be mangled into Ctrl+U (85) by lowercase folding.
    collision_router = ShortcutRouter()
    collision_router.bind(lambda: calls.append("ctrl-u"), shortcut="Ctrl+U")
    collision_router.bind(lambda: calls.append("f6"), shortcut="F6")
    assert collision_router.handle_key(KeyEvent(117, 0)) is True
    assert calls[-1] == "f6"
    assert collision_router.handle_key(KeyEvent(117, p.MOD_CTRL)) is True
    assert calls[-1] == "ctrl-u"

    decline_router = ShortcutRouter()
    decline_router.bind(lambda: False, shortcut="Ctrl+D")
    assert decline_router.handle_key(KeyEvent(ord("D"), p.MOD_CTRL)) is False

    def boom() -> None:
        raise RuntimeError("shortcut boom")

    err_router = ShortcutRouter()
    unsub_err = err_router.bind(boom, shortcut="Ctrl+E")
    with caplog.at_level(logging.ERROR, logger="pywing.ui.shortcuts"):
        assert err_router.handle_key(KeyEvent(ord("E"), p.MOD_CTRL)) is True
    assert any("shortcut handler failed" in rec.getMessage() for rec in caplog.records)

    err_router.unbind(KeyChord(ord("E"), p.MOD_CTRL))
    assert len(err_router) == 0
    unsub_err()

    err_router.bind(boom, shortcut="Ctrl+E")
    err_router.clear()
    assert len(err_router) == 0 and not err_router.has_bindings
    with pytest.raises(ValueError):
        err_router.bind(lambda: None)
    with pytest.raises(TypeError):
        err_router.bind(123)


class _FakeNative:
    def __init__(self) -> None:
        self.batches: list[bytes] = []

    def apply(self, operations: bytes) -> None:
        self.batches.append(operations)
        return None


def _node_id(builder: UiBuilder, element: Any) -> int:
    return next(nid for nid, el in builder._elements.items() if el is element)


def test_uibuilder_shortcut_mask_and_per_sequence_dedup() -> None:
    native = _FakeNative()
    builder = UiBuilder(native, post=lambda fn: fn(), changed=lambda: None)
    child_keys: list[KeyEvent] = []
    child = Button("hello", on_key=lambda ev: child_keys.append(ev) or False)
    root = Column(child, Text("other"))
    builder.attach(NativeView(lambda: root))
    root_id = builder._root_node
    assert root_id is not None
    assert not (root.event_mask & p.EVENT_KEY)
    assert root.handlers.get("key") is None

    fired: list[str] = []
    unsubscribe = builder.shortcuts.bind(
        Shortcut("Ctrl+K", lambda: fired.append("hit")), allow_repeat=False
    )
    assert root.event_mask & p.EVENT_KEY
    assert native.batches  # live mask update committed after attach

    child_id = _node_id(builder, child)
    ev_child = UiEvent(p.EventType.KEY, child_id, 101, detail=ord("K"), value=p.MOD_CTRL)
    assert builder.dispatch(ev_child) is True
    # Even if the chain event for root is observed directly, filters run once.
    ev_root = UiEvent(p.EventType.KEY, root_id, 101, detail=ord("K"), value=p.MOD_CTRL)
    assert builder.dispatch(ev_root) is True
    assert fired == ["hit"]
    assert child_keys == []

    # Non-matching key runs child key handler once, then root pass-through.
    seq = 102
    assert builder.dispatch(
        UiEvent(p.EventType.KEY, child_id, seq, detail=ord("X"), value=p.MOD_CTRL)
    ) is False
    assert builder.dispatch(
        UiEvent(p.EventType.KEY, root_id, seq, detail=ord("X"), value=p.MOD_CTRL)
    ) is False
    assert len(child_keys) == 1
    assert child_keys[0].key == ord("X")

    # Custom key filter runs once per sequence and can consume before widget handler.
    extra: list[int] = []
    unsub_filter = builder.add_key_filter(lambda ev: extra.append(ev.key) or False)
    assert builder.dispatch(
        UiEvent(p.EventType.KEY, child_id, 103, detail=ord("J"), value=p.MOD_CTRL)
    ) is False
    builder.dispatch(
        UiEvent(p.EventType.KEY, root_id, 103, detail=ord("J"), value=p.MOD_CTRL)
    )
    assert extra == [ord("J")]

    unsubscribe()
    assert len(builder.shortcuts) == 0
    assert root.event_mask & p.EVENT_KEY  # custom filter still active
    unsub_filter()
    assert not (root.event_mask & p.EVENT_KEY)
    assert "key" not in root.handlers

    unsubscribe = builder.shortcuts.bind(Shortcut("Ctrl+K", lambda: None))
    assert root.event_mask & p.EVENT_KEY
    builder.close()
    assert len(builder.shortcuts) == 0
    assert unsubscribe is not None


def test_button_action_binding_and_menu_serialization() -> None:
    act = Action("Run Now", shortcut="Ctrl+R", enabled=False)
    btn = Button(action=act)
    assert btn.properties[p.PROP_TEXT] == "Run Now"
    assert "click" in btn.handlers
    assert btn.properties[p.PROP_ENABLED] is False
    prop_binding = btn.bindings[p.PROP_ENABLED]
    act.set_enabled(True)
    assert prop_binding.value is True

    custom = Button("Custom Label", action=act, enabled=False)
    assert custom.properties[p.PROP_TEXT] == "Custom Label"
    assert custom.properties[p.PROP_ENABLED] is False

    with pytest.raises(TypeError):
        Button()
    with pytest.raises(TypeError):
        Button(action=object())
    assert Button("Plain").properties[p.PROP_TEXT] == "Plain"

    menu_act = Action("Menu Run", shortcut="Ctrl+K", checked=True)
    wrapped = Action("Wrapped", shortcut="Ctrl+J", enabled=False, checked=True)
    menu = Menu(
        items=[
            menu_act,
            None,
            MenuItem("wrap", "Wrapped Item", action=wrapped),
            MenuItem("quit", "Quit", action="quit", accelerator="⌘Q"),
        ]
    )
    rows, cmd_map = menu_bar_to_host_json(menu)
    encoded = json.dumps(rows)
    assert "Menu Run" in encoded and "Ctrl+K" in encoded
    assert any(item is menu_act for item in cmd_map.values())

    def find_row(nodes: list[Any]) -> dict[str, Any]:
        for node in nodes:
            if node is None:
                continue
            if node["text"].startswith("Menu Run"):
                return node
            for child in node.get("items") or ():
                if child is not None and child["text"].startswith("Menu Run"):
                    return child
        raise AssertionError("leaf row not found")

    leaf = find_row(rows)
    assert leaf["checked"] is True and leaf["enabled"] is True

    from pywing.host.menus import menu_entries_to_host_json

    entries = menu_entries_to_host_json(
        menu.items, counter=[500], cmd_map={}
    )
    wrap_row = next(r for r in entries if r and r["text"].startswith("Wrapped Item"))
    assert wrap_row["enabled"] is False
    assert wrap_row["checked"] is True
    assert "Ctrl+J" in wrap_row["text"]
    assert "quit" in find_menu_item_ids(menu)


def test_app_actions_parameter_validation(tmp_path: Any) -> None:
    sc = Shortcut("Ctrl+Shift+P", lambda: None)
    app = App(base_dir=tmp_path, actions=[sc])
    assert app.actions == [sc]
    assert App(base_dir=tmp_path).actions == []
    with pytest.raises(TypeError):
        App(base_dir=tmp_path, actions=[object()])
