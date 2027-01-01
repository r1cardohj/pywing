from __future__ import annotations

import ctypes as c
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

import pywing
import pywing.events as pywing_events
import pywing.menu_api as menu_api
from pywing.close_request import CloseRequestRegistry
from pywing.host.context import (
    PN_HOST_CLOSE_REQUESTED,
    PN_HOST_HOTKEY,
    PN_HOST_MENU_COMMAND,
    PN_HOST_TRAY_ICON,
    PN_HOST_WINDOW_CLOSED,
    PnHostEvent,
)
from pywing.host.menus import menu_bar_to_host_json
from pywing.host.native_events import HostEventBridge, _default_event_reader
from pywing.menu import Menu, MenuItem
from pywing.platforms.capabilities import PlatformServices
from pywing.plugins.base import PluginContext
from pywing.plugins.global_shortcut import GlobalShortcutPlugin
from pywing.tray import TrayOptions

HOST = 0x1000
HWND = 4242


class FakeController:
    def __init__(self, hwnd: int = HWND, close_to_tray: bool = False) -> None:
        self.hwnd = hwnd
        self.close_to_tray = close_to_tray
        self.visible = True
        self.calls: list[tuple[Any, ...]] = []
        self.close_requests = CloseRequestRegistry()
        self.window_states = {hwnd: {"host_ptr": HOST, "label": "main"}}

    def resolve_window(self, ref: Any = None) -> int:
        if ref is None:
            return self.hwnd
        if isinstance(ref, int) and ref == self.hwnd:
            return ref
        if ref in self.window_states:
            return int(ref)
        raise KeyError(f"unknown window {ref!r}")

    def show(self, window: Any = None) -> None:
        self.visible = True
        self.calls.append(("show", window))

    def hide(self, window: Any = None) -> None:
        self.visible = False
        self.calls.append(("hide", window))

    def close(self, window: Any = None, *, force: bool = False) -> None:
        self.calls.append(("close", window, force))

    def quit(self) -> None:
        self.calls.append(("quit",))

    def get_info(self, *, window: Any = None) -> dict[str, Any]:
        return {"id": self.resolve_window(window), "visible": self.visible}

    def set_close_interception(self, enabled: bool, *, window: Any = None) -> None:
        hwnd = self.resolve_window(window)
        self.close_requests.set_enabled(hwnd, enabled)
        self.calls.append(("set_close_interception", enabled, hwnd))

    def resolve_close(
        self, request_id: str, allow: bool, *, window: Any = None
    ) -> None:
        hwnd = self.resolve_window(window)
        decision = self.close_requests.resolve(hwnd, request_id, allow)
        self.calls.append(("resolve_close", request_id, allow, hwnd))
        if decision is True:
            self.close(window=hwnd, force=True)

    def _close_to_tray_enabled(self, hwnd: int) -> bool:
        return bool(self.close_to_tray) and int(hwnd) == self.hwnd


class FakeDll:
    def __init__(self) -> None:
        self.menu_bar_calls: list[tuple[int, bytes]] = []
        self.item_state_calls: list[tuple[int, ...]] = []
        self.tray_add_calls: list[tuple[int, bytes, bytes]] = []
        self.tray_remove_calls: list[int] = []
        self.menu_bar_status = 0
        self.tray_status = 0

    def pn_host_menu_bar_set(self, host_ptr: int, data: bytes) -> int:
        self.menu_bar_calls.append((host_ptr, data))
        return self.menu_bar_status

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
            (host_ptr, cmd, has_checked, checked, has_enabled, enabled)
        )
        return 0

    def pn_host_tray_add(
        self, host_ptr: int, tooltip: bytes, icon: bytes
    ) -> int:
        self.tray_add_calls.append((host_ptr, tooltip, icon))
        return self.tray_status

    def pn_host_tray_remove(self, host_ptr: int) -> int:
        self.tray_remove_calls.append(host_ptr)
        return 0


class FakeShortcutService:
    def __init__(self) -> None:
        self.handled: list[int] = []
        self.polls = 0

    def handle_hotkey_event(self, hotkey_id: int) -> None:
        self.handled.append(int(hotkey_id))

    def poll_released(self) -> None:
        self.polls += 1


class FakeServices:
    def __init__(self, global_shortcut: Any = None) -> None:
        self.global_shortcut = global_shortcut


@pytest.fixture(autouse=True)
def clean_menu_controller():
    menu_api.reset_menu_controller()
    yield
    menu_api.reset_menu_controller()


def _make_bridge(
    tmp_path: Path,
    *,
    menu: Menu | None = None,
    tray: TrayOptions | None = None,
    close_to_tray: bool = False,
    dll: FakeDll | None = None,
    controller: FakeController | None = None,
    services: Any = None,
    batches: list[list[tuple[int, int, str]]] | None = None,
    menu_popup: Any = None,
    post: Any = None,
):
    app = SimpleNamespace(
        menu=menu,
        tray=tray,
        options=SimpleNamespace(close_to_tray=close_to_tray),
        base_dir=tmp_path,
    )
    dll = dll or FakeDll()
    controller = controller or FakeController(close_to_tray=close_to_tray)
    pending_batches = list(batches or [])

    def event_reader() -> list[tuple[int, int, str]]:
        if pending_batches:
            return pending_batches.pop(0)
        return []

    bridge = HostEventBridge(
        app,
        controller,
        dll,
        HOST,
        HWND,
        services if services is not None else FakeServices(),
        post=post or (lambda fn: fn()),
        event_reader=event_reader,
        menu_popup=menu_popup,
    )
    return bridge, app, dll, controller, pending_batches


def _cmd_for_item_id(cmd_map: dict[int, MenuItem], item_id: str) -> int:
    return next(cmd for cmd, item in cmd_map.items() if item.id == item_id)


def test_menu_bar_attach_and_command_actions(tmp_path: Path) -> None:
    calls: list[str] = []

    def boom() -> None:
        calls.append("boom")
        raise RuntimeError("user callback failed")

    menu = Menu(
        (
            MenuItem(
                "file",
                "File",
                submenu=Menu(
                    (
                        MenuItem("inc", "Increment", action=lambda: calls.append("inc")),
                        None,
                        MenuItem("bad", "Boom", action=boom),
                        MenuItem("show", "Show", action="show"),
                        MenuItem("hide", "Hide", action="hide"),
                        MenuItem("quit", "Quit", action="quit"),
                    )
                ),
            ),
        )
    )
    bridge, _, dll, controller, pending = _make_bridge(
        tmp_path,
        menu=menu,
    )
    bridge.attach()
    bridge.attach()
    assert len(dll.menu_bar_calls) == 1

    host_ptr, raw_json = dll.menu_bar_calls[0]
    assert host_ptr == HOST
    rows = json.loads(raw_json.decode("utf-8"))
    assert rows[0]["text"] == "File"
    leaf_ids = [r["id"] for r in rows[0]["items"] if r is not None and "id" in r]
    assert all(isinstance(cmd, int) for cmd in leaf_ids)

    _, cmd_map = menu_bar_to_host_json(menu, start_id=100)
    inc_cmd = _cmd_for_item_id(cmd_map, "inc")
    bad_cmd = _cmd_for_item_id(cmd_map, "bad")
    show_cmd = _cmd_for_item_id(cmd_map, "show")
    hide_cmd = _cmd_for_item_id(cmd_map, "hide")
    quit_cmd = _cmd_for_item_id(cmd_map, "quit")

    pending.append(
        [
            (PN_HOST_MENU_COMMAND, HWND, str(inc_cmd)),
            (PN_HOST_MENU_COMMAND, HWND, str(bad_cmd)),
            (PN_HOST_MENU_COMMAND, HWND, str(inc_cmd)),
            (PN_HOST_MENU_COMMAND, HWND, str(show_cmd)),
            (PN_HOST_MENU_COMMAND, HWND, str(hide_cmd)),
            (PN_HOST_MENU_COMMAND, HWND, str(quit_cmd)),
            (PN_HOST_MENU_COMMAND, HWND, "999999"),
        ]
    )
    assert bridge.drain() == 7
    assert calls == ["inc", "boom", "inc"]
    assert controller.calls == [
        ("show", HWND),
        ("hide", HWND),
        ("quit",),
    ]
    assert bridge.drain() == 0


def test_menu_runtime_set_checked_enabled_and_popup(tmp_path: Path, monkeypatch) -> None:
    menu = Menu(
        (
            MenuItem(
                "edit",
                "Edit",
                submenu=Menu(
                    (
                        MenuItem("toggle", "Toggle", checked=False),
                        MenuItem("other", "Other", enabled=True),
                    )
                ),
            ),
        )
    )
    popup_calls: list[tuple[int, bytes, int, int, int]] = []
    popup_results = [0]

    def fake_popup(host_ptr, data, has_pos, x, y):
        popup_calls.append((host_ptr, data, has_pos, x, y))
        return popup_results.pop(0) if popup_results else 0

    bridge, _, dll, _, _ = _make_bridge(
        tmp_path, menu=menu, menu_popup=fake_popup
    )
    bridge.attach()

    assert menu_api.set_checked("toggle", True) is True
    assert menu_api.set_enabled("toggle", False) is True
    assert menu_api.set_checked("missing", True) is False
    assert menu_api.set_enabled("missing", True) is False

    toggle_cmd = bridge._cmd_by_item_id["toggle"]
    assert (HOST, toggle_cmd, 1, 1, 0, 0) in dll.item_state_calls
    assert (HOST, toggle_cmd, 0, 0, 1, 0) in dll.item_state_calls

    def choose_paste(host_ptr, data, has_pos, x, y):
        popup_calls.append((host_ptr, data, has_pos, x, y))
        rows = json.loads(data.decode("utf-8"))
        return next(r["id"] for r in rows if r and r.get("text") == "Paste")

    bridge._menu_popup = choose_paste
    chosen = menu_api.popup_menu(
        [{"id": "copy", "label": "Copy"}, None, {"id": "paste", "label": "Paste"}],
        10,
        20,
    )
    assert chosen == "paste"
    assert popup_calls[-1][2] == 1

    monkeypatch.setattr(
        "pywing.host.native_events.client_css_to_screen",
        lambda hwnd, x, y: (round(x) + 1000, round(y) + 2000),
    )
    bridge._menu_popup = lambda h, d, has_pos, x, y: (
        popup_calls.append((h, d, has_pos, x, y)) or 0
    )
    assert menu_api.popup_menu([{"id": "a", "label": "A"}], 3, 4) is None
    assert popup_calls[-1][2:] == (1, 1003, 2004)

    # Dismissal (command 0) returns None and popup never runs actions.
    bridge._menu_popup = lambda *args: 0
    assert menu_api.popup_menu([{"id": "a", "label": "A"}]) is None


def test_tray_right_click_menu_and_default_and_left_toggle(tmp_path: Path) -> None:
    chosen: list[str] = []
    custom_menu = Menu(
        (
            MenuItem("ping", "Ping", action=lambda: chosen.append("ping")),
            MenuItem("hide-tray", "Hide", action="hide"),
        )
    )
    popup_payloads: list[bytes] = []

    def popup_custom(host_ptr, data, has_pos, x, y):
        popup_payloads.append(data)
        rows = json.loads(data.decode("utf-8"))
        return next(r["id"] for r in rows if r and r.get("text") == "Ping")

    bridge, _, dll, controller, pending = _make_bridge(
        tmp_path,
        tray=TrayOptions(tooltip="Tip", icon="/tmp/icon.png", menu=custom_menu),
        menu_popup=popup_custom,
    )
    bridge.attach()
    assert dll.tray_add_calls == [(HOST, b"Tip", b"/tmp/icon.png")]

    pending.append([(PN_HOST_TRAY_ICON, HWND, "517")])
    assert bridge.drain() == 1
    assert chosen == ["ping"]
    assert controller.calls == []
    rows = json.loads(popup_payloads[0].decode("utf-8"))
    assert [r["text"] for r in rows if r is not None] == ["Ping", "Hide"]

    # Default tray menu when tray.menu is None, selecting Quit (string action).
    bridge2, _, _, controller2, pending2 = _make_bridge(
        tmp_path,
        tray=TrayOptions(tooltip="DefaultTray"),
        menu_popup=lambda h, data, hp, x, y: next(
            r["id"]
            for r in json.loads(data.decode("utf-8"))
            if r and r.get("text") == "Quit"
        ),
    )
    bridge2.attach()
    pending2.append([(PN_HOST_TRAY_ICON, HWND, "517")])
    assert bridge2.drain() == 1
    assert controller2.calls == [("quit",)]

    # Left click toggles primary window visibility.
    bridge3, _, _, controller3, pending3 = _make_bridge(
        tmp_path, tray=TrayOptions(tooltip="Toggle")
    )
    bridge3.attach()
    controller3.visible = True
    pending3.append(
        [
            (PN_HOST_TRAY_ICON, HWND, "514"),
            (PN_HOST_TRAY_ICON, HWND, "514"),
        ]
    )
    assert bridge3.drain() == 2
    assert controller3.calls == [("hide", None), ("show", None)]


def test_close_to_tray_hides_and_clears_without_close_event(tmp_path: Path) -> None:
    bridge, _, _, controller, pending = _make_bridge(
        tmp_path, close_to_tray=True, tray=TrayOptions(tooltip="CTT")
    )
    bridge.attach()
    assert ("set_close_interception", False, HWND) in controller.calls

    stale = controller.close_requests.begin(HWND)
    assert stale is not None
    events: list[dict[str, Any]] = []
    unsub = pywing.on("close-requested", events.append)
    try:
        pending.append([(PN_HOST_CLOSE_REQUESTED, HWND, "")])
        assert bridge.drain() == 1
        assert ("hide", HWND) in controller.calls
        assert not any(c[0] == "close" for c in controller.calls)
        assert controller.close_requests.resolve(HWND, stale, True) is None
        assert events == []
    finally:
        unsub()


def test_explicit_close_interception_event_and_resolve(tmp_path: Path) -> None:
    bridge, _, _, controller, pending = _make_bridge(
        tmp_path, close_to_tray=False
    )
    bridge.attach()
    controller.set_close_interception(True, window=HWND)

    received: list[dict[str, Any]] = []

    unsub = pywing.on("close-requested", received.append)
    try:
        pending.append(
            [
                (PN_HOST_CLOSE_REQUESTED, HWND, ""),
                (PN_HOST_CLOSE_REQUESTED, HWND, ""),
            ]
        )
        assert bridge.drain() == 2
        assert len(received) == 1
        assert received[0]["window"] == HWND
        assert isinstance(received[0]["request_id"], str) and received[0]["request_id"]

        controller.resolve_close(received[0]["request_id"], False, window=HWND)
        assert not any(c[0] == "close" for c in controller.calls)

        pending.append([(PN_HOST_CLOSE_REQUESTED, HWND, "")])
        assert bridge.drain() == 1
        assert len(received) == 2
        assert received[1]["request_id"] != received[0]["request_id"]
        controller.resolve_close(received[1]["request_id"], True, window=HWND)
        assert ("close", HWND, True) in controller.calls

        # Window closed clears pending close requests and leaves window_states alone.
        controller.close_requests.begin(HWND)
        pending.append([(PN_HOST_WINDOW_CLOSED, HWND, "")])
        bridge.drain()
        assert controller.close_requests._pending == {}
        assert HWND in controller.window_states
    finally:
        unsub()


def test_hotkey_routing_polling_and_reader_errors(tmp_path: Path) -> None:
    gs = FakeShortcutService()
    bridge, _, _, _, pending = _make_bridge(
        tmp_path, services=FakeServices(gs)
    )
    bridge.attach()
    bridge._last_hotkey_poll = 0.0
    pending.append([(PN_HOST_HOTKEY, HWND, "17"), (PN_HOST_HOTKEY, 0, "-17")])
    assert bridge.drain() == 2
    assert gs.handled == [17, -17]
    assert gs.polls == 1

    # Throttled within 0.05s.
    bridge.drain()
    assert gs.polls == 1
    bridge._last_hotkey_poll = 0.0
    bridge.drain()
    assert gs.polls == 2

    def failing_reader():
        raise RuntimeError("host dying")

    bridge._event_reader = failing_reader
    assert bridge.drain() == 0


def test_close_removes_tray_once_and_resets_menu_controller(tmp_path: Path) -> None:
    bridge, _, dll, _, _ = _make_bridge(
        tmp_path, tray=TrayOptions(tooltip="T")
    )
    bridge.attach()
    assert menu_api._controller is not None
    bridge.close()
    bridge.close()
    assert dll.tray_remove_calls == [HOST]
    assert menu_api._controller is None
    with pytest.raises(RuntimeError):
        menu_api.set_checked("x", True)

    empty_bridge, _, empty_dll, _, _ = _make_bridge(tmp_path)
    empty_bridge.attach()
    assert empty_dll.menu_bar_calls == []
    assert empty_dll.tray_add_calls == []
    empty_bridge.close()


def test_default_event_reader_reads_before_release() -> None:
    text_a = c.create_string_buffer(b"1234")
    text_b = c.create_string_buffer("中文".encode("utf-8"))
    arr = (PnHostEvent * 2)()
    arr[0].type = PN_HOST_MENU_COMMAND
    arr[0].window = c.c_void_p(0xABC)
    arr[0].text = c.cast(text_a, c.c_char_p)
    arr[1].type = PN_HOST_TRAY_ICON
    arr[1].window = None
    arr[1].text = c.cast(text_b, c.c_char_p)
    released: list[tuple[int, Any]] = []

    class Lib:
        def pn_host_take_host_events(self, host_ptr, out_events):
            pp = c.cast(out_events, c.POINTER(c.POINTER(PnHostEvent)))
            pp[0] = c.cast(arr, c.POINTER(PnHostEvent))
            return 2

        def pn_host_release_host_events(self, host_ptr, events):
            released.append((host_ptr, events))
            c.memset(text_a, ord("X"), 4)
            c.memset(text_b, ord("X"), 2)

    assert _default_event_reader(Lib(), 77) == [
        (PN_HOST_MENU_COMMAND, 0xABC, "1234"),
        (PN_HOST_TRAY_ICON, 0, "中文"),
    ]
    assert len(released) == 1 and released[0][0] == 77


def test_global_shortcut_plugin_emits_payload_and_has_no_commands(tmp_path: Path) -> None:
    callbacks: dict[str, Any] = {}

    class ShortcutService:
        def register(self, shortcut_id, accelerator, callback) -> None:
            callbacks[shortcut_id] = callback

        def unregister(self, shortcut_id) -> bool:
            return callbacks.pop(shortcut_id, None) is not None

        def unregister_all(self) -> None:
            callbacks.clear()

    assert "commands" not in GlobalShortcutPlugin.__dict__
    service = ShortcutService()
    services = PlatformServices(global_shortcut=service)
    plugin = GlobalShortcutPlugin(["Ctrl+Shift+F9"])
    app = SimpleNamespace(base_dir=tmp_path)
    assert plugin.on_startup(PluginContext(app=app, base_dir=tmp_path, services=services)) is True
    plugin.on_window_ready(1)

    received: list[dict[str, Any]] = []
    unsub = pywing_events.on("global-shortcut", received.append)
    try:
        callbacks["Ctrl+Shift+F9"]("Pressed")
        callbacks["Ctrl+Shift+F9"]("Released")
        assert len(received) == 2
        assert received[0]["shortcut"] == "Ctrl+Shift+F9"
        assert received[0]["state"] == "Pressed"
        assert isinstance(received[0]["id"], int) and received[0]["id"] > 0
        assert received[1] == {**received[0], "state": "Released"}
    finally:
        unsub()
        plugin.on_shutdown()
