from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from pywing.close_request import CloseRequestRegistry
from pywing.host.context import PN_HOST_MENU_COMMAND
from pywing.host.native_events import HostEventBridge
from pywing.menu import Menu, MenuItem
from pywing.menu_api import reset_menu_controller
from pywing.ui import Action, Column, Shortcut, Signal, Text
from pywing.ui import protocol as p
from pywing.ui.builder import UiBuilder
from pywing.ui.events import KeyEvent, UiEvent
from pywing.ui.view import NativeView

HOST = 0x1000
HWND = 5150


class _Controller:
    def __init__(self) -> None:
        self.close_requests = CloseRequestRegistry()
        self.calls: list[Any] = []

    def show(self, window: Any = None) -> None:
        self.calls.append(("show", window))

    def hide(self, window: Any = None) -> None:
        self.calls.append(("hide", window))

    def quit(self) -> None:
        self.calls.append(("quit",))

    def _close_to_tray_enabled(self, hwnd: int) -> bool:
        return False


class _Dll:
    def __init__(self) -> None:
        self.item_state_calls: list[tuple[int, ...]] = []
        self.menu_bar_payloads: list[bytes] = []

    def pn_host_menu_bar_set(self, host_ptr: int, payload: bytes) -> int:
        self.menu_bar_payloads.append(payload)
        return 0

    def pn_host_menu_item_state(
        self,
        host_ptr: int,
        cmd: int,
        has_checked: int,
        checked: int,
        has_enabled: int,
        enabled: int,
    ) -> int:
        self.item_state_calls.append(
            (int(host_ptr), int(cmd), int(has_checked), int(checked), int(has_enabled), int(enabled))
        )
        return 0


class _Native:
    def apply(self, operations: bytes) -> None:
        return None


@pytest.fixture(autouse=True)
def _clean_menu_controller():
    reset_menu_controller()
    yield
    reset_menu_controller()


def test_bridge_mounts_shortcuts_syncs_action_state_and_cleans_up(tmp_path: Path) -> None:
    calls: list[str] = []
    menu_action = Action(
        "Run Demo",
        id="run-demo",
        shortcut="Ctrl+K",
        on_trigger=lambda: calls.append("menu-action"),
        enabled=Signal(True),
        checked=Signal(False),
    )
    wrapped_action = Action("Wrapped", on_trigger=lambda: calls.append("wrapped"))
    palette_shortcut = Shortcut("Ctrl+Shift+P", lambda: calls.append("palette"))
    menu = Menu(
        (
            MenuItem(
                "app",
                "App",
                submenu=Menu(
                    (
                        menu_action,
                        MenuItem("palette-item", "Palette", action=lambda: calls.append("f9"), accelerator="F9"),
                        MenuItem("m-item", "Plain Item", action=lambda: calls.append("m"), accelerator="Ctrl+M"),
                        MenuItem("glyph", "Glyph", action=lambda: None, accelerator="⌘G"),
                        MenuItem("wrapped-item", "Wrapped Item", action=wrapped_action),
                    )
                ),
            ),
        )
    )
    app = SimpleNamespace(
        menu=menu,
        actions=[palette_shortcut],
        tray=None,
        options=SimpleNamespace(close_to_tray=False),
        base_dir=tmp_path,
    )
    builder = UiBuilder(_Native(), post=lambda fn: fn(), changed=lambda: None)
    root_el = Column(Text("state"), width="fill", height="fill")
    builder.attach(NativeView(lambda: root_el))
    dll = _Dll()

    bridge = HostEventBridge(
        app,
        _Controller(),
        dll,
        HOST,
        HWND,
        SimpleNamespace(global_shortcut=None),
        post=lambda fn: fn(),
        builder=builder,
    )
    bridge.attach()
    root_id = builder._root_node
    assert root_id is not None

    seq = 1
    assert builder.dispatch(UiEvent(p.EventType.KEY, root_id, seq, detail=ord("K"), value=p.MOD_CTRL)) is True
    assert calls[-1] == "menu-action"

    assert bridge._run_action(menu_action) is None
    assert calls[-1] == "menu-action"

    cmd_for_menu_action = next(cmd for cmd, item in bridge._cmd_map.items() if item is menu_action)
    bridge._handle_event(PN_HOST_MENU_COMMAND, HWND, str(cmd_for_menu_action))
    assert calls.count("menu-action") == 3

    assert builder.shortcuts.handle_key(KeyEvent(ord("P"), p.MOD_CTRL | p.MOD_SHIFT)) is True
    assert calls[-1] == "palette"
    assert builder.shortcuts.handle_key(KeyEvent(120, 0)) is True
    assert calls[-1] == "f9"
    assert builder.shortcuts.handle_key(KeyEvent(ord("M"), p.MOD_CTRL)) is True
    assert calls[-1] == "m"
    assert builder.shortcuts.handle_key(KeyEvent(ord("G"), p.MOD_CTRL)) is False  # "⌘G" unparseable, skipped

    menu_action.set_checked(True)
    enabled_calls = [c for c in dll.item_state_calls if c[1] == cmd_for_menu_action and c[2] == 1 and c[3] == 1]
    assert enabled_calls

    menu_action.set_enabled(False)
    disable_calls = [c for c in dll.item_state_calls if c[1] == cmd_for_menu_action and c[4] == 1 and c[5] == 0]
    assert disable_calls
    count_before = calls.count("menu-action")
    assert builder.shortcuts.handle_key(KeyEvent(ord("K"), p.MOD_CTRL)) is False
    assert calls.count("menu-action") == count_before

    menu_action.set_enabled(True)
    assert builder.shortcuts.handle_key(KeyEvent(ord("K"), p.MOD_CTRL)) is True
    assert calls.count("menu-action") == count_before + 1

    bridge.close()
    assert len(builder.shortcuts) == 0
    dll_calls_after_close = len(dll.item_state_calls)
    menu_action.set_enabled(False)
    menu_action.set_checked(False)
    assert len(dll.item_state_calls) == dll_calls_after_close
    assert builder.shortcuts.handle_key(KeyEvent(ord("K"), p.MOD_CTRL)) is False

    bridge.close()  # idempotent
    json.dumps(json.loads(dll.menu_bar_payloads[0].decode("utf-8")))
