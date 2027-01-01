"""Bridge native desktop host events (menu, tray, hotkey, close) to Python."""

from __future__ import annotations

import ctypes as c
import json
import logging
import time
from collections.abc import Callable
from typing import Any

from pywing.events import emit
from pywing.host.context import (
    PN_HOST_CLOSE_REQUESTED,
    PN_HOST_HOTKEY,
    PN_HOST_MENU_COMMAND,
    PN_HOST_TRAY_ICON,
    PN_HOST_WINDOW_CLOSED,
    PnHostEvent,
)
from pywing.host.menus import (
    client_css_to_screen,
    menu_bar_to_host_json,
    popup_menu_to_host_json,
)
from pywing.menu import Menu, MenuItem
from pywing.menu_api import (
    RuntimeMenuController,
    install_menu_controller,
    reset_menu_controller,
)
from pywing.ui.action import Action
from pywing.ui.async_bridge import schedule_awaitable

logger = logging.getLogger("pywing.host.native_events")

MenuPopupFn = Callable[[int, bytes, int, int, int], int]


def _default_event_reader(dll: Any, host_ptr: int) -> list[tuple[int, int, str]]:
    take = getattr(dll, "pn_host_take_host_events", None)
    release = getattr(dll, "pn_host_release_host_events", None)
    if take is None or release is None:
        return []
    pointer = c.POINTER(PnHostEvent)()
    count = int(take(int(host_ptr), c.byref(pointer)) or 0)
    if count <= 0 or not pointer:
        return []
    rows: list[tuple[int, int, str]] = []
    try:
        for index in range(count):
            raw = pointer[index]
            raw_text = raw.text or b""
            if not isinstance(raw_text, bytes):
                raw_text = str(raw_text).encode("utf-8")
            rows.append(
                (
                    int(raw.type),
                    int(raw.window or 0),
                    raw_text.decode("utf-8", errors="replace"),
                )
            )
    finally:
        release(int(host_ptr), pointer)
    return rows


class _MenuItemShortcutTarget:
    """Router target adapting a plain MenuItem's action and enabled flag."""

    def __init__(self, bridge: HostEventBridge, item: MenuItem) -> None:
        self._bridge = bridge
        self._item = item

    @property
    def enabled(self) -> bool:
        return bool(self._item.enabled)

    def trigger(self) -> bool:
        if not self._item.enabled or self._bridge._closed:
            return False
        self._bridge._run_action(self._item)
        return True


class HostEventBridge:
    def __init__(
        self,
        app: Any,
        controller: Any,
        dll: Any,
        host_ptr: int,
        hwnd: int,
        services: Any,
        *,
        post: Callable[[Callable[[], Any]], Any],
        event_reader: Callable[[], list[tuple[int, int, str]]] | None = None,
        menu_popup: MenuPopupFn | None = None,
        builder: Any = None,
    ) -> None:
        self.app = app
        self.controller = controller
        self.dll = dll
        self.host_ptr = int(host_ptr)
        self.hwnd = int(hwnd)
        self.services = services
        self._post = post
        self._event_reader = (
            event_reader
            if event_reader is not None
            else (lambda: _default_event_reader(self.dll, self.host_ptr))
        )
        self._menu_popup = (
            menu_popup if menu_popup is not None else self._call_menu_popup
        )
        self._menu_rows: list[Any] = []
        self._menu_overrides: dict[str, dict[str, bool]] = {}
        self._cmd_map: dict[int, Any] = {}
        self._menu_cmd_map = self._cmd_map
        self._cmd_by_item_id: dict[str, int] = {}
        self._tray: Any = None
        self._tray_added = False
        self._attached = False
        self._closed = False
        self._last_hotkey_poll = 0.0
        self._builder = builder
        self._shortcut_unsubs: list[Callable[[], None]] = []
        self._action_signal_unsubs: list[Callable[[], None]] = []

    def _call_menu_popup(
        self, host_ptr: int, data: bytes, has_pos: int, x: int, y: int
    ) -> int:
        return int(
            self.dll.pn_host_menu_popup(host_ptr, data, has_pos, x, y) or 0
        )

    def attach(self) -> None:
        if self._attached:
            return
        self._attached = True
        self._attach_menu_bar()
        install_menu_controller(
            RuntimeMenuController(
                run_on_ui=self._post,
                apply_checked=self._apply_checked,
                apply_enabled=self._apply_enabled,
                apply_popup=self._apply_popup,
            )
        )
        self._attach_shortcuts()
        self._attach_tray()

    @staticmethod
    def _iter_leaf_items(menu: Any) -> Any:
        for item in menu.items:
            if item is None:
                continue
            if item.submenu is not None:
                yield from HostEventBridge._iter_leaf_items(item.submenu)
            else:
                yield item

    def _attach_shortcuts(self) -> None:
        router = getattr(self._builder, "shortcuts", None) if self._builder is not None else None
        seen_shortcuts: set[tuple[int, str]] = set()

        def bind_target(target: Any, text: Any, *, is_menu_hint: bool) -> None:
            if router is None or not text:
                return
            clean = str(text).strip()
            key = (id(target), clean)
            if not clean or key in seen_shortcuts:
                return
            seen_shortcuts.add(key)
            try:
                unsubscribe = router.bind(target, clean)
            except ValueError:
                if is_menu_hint:
                    logger.debug(
                        "menu accelerator %r is display-only (not a shortcut chord)",
                        clean,
                    )
                else:
                    logger.warning("invalid Action shortcut %r skipped", clean)
                return
            self._shortcut_unsubs.append(unsubscribe)

        for action in getattr(self.app, "actions", None) or ():
            if hasattr(action, "trigger"):
                bind_target(action, getattr(action, "shortcut", None), is_menu_hint=False)

        app_menu = getattr(self.app, "menu", None)
        signal_pairs: list[tuple[Action, Any]] = []
        seen_signals: set[tuple[int, str]] = set()
        if isinstance(app_menu, Menu):
            for entry in self._iter_leaf_items(app_menu):
                action: Action | None = None
                if isinstance(entry, Action):
                    action = entry
                    bind_target(action, action.shortcut, is_menu_hint=False)
                elif isinstance(getattr(entry, "action", None), Action):
                    action = entry.action
                    bind_target(
                        action,
                        action.shortcut or entry.accelerator,
                        is_menu_hint=not bool(action.shortcut),
                    )
                else:
                    accelerator = getattr(entry, "accelerator", None)
                    if accelerator and entry.action is not None:
                        bind_target(
                            _MenuItemShortcutTarget(self, entry),
                            accelerator,
                            is_menu_hint=True,
                        )
                if action is not None:
                    pair_key = (id(action), str(entry.id))
                    if pair_key not in seen_signals:
                        seen_signals.add(pair_key)
                        signal_pairs.append((action, entry))

        for action, entry in signal_pairs:
            def refresh(_value: Any, act: Action = action, item: Any = entry) -> None:
                self._sync_action_entry(act, item)

            self._action_signal_unsubs.append(action.enabled_signal._subscribe(refresh))
            if action.checked_signal is not None:
                self._action_signal_unsubs.append(action.checked_signal._subscribe(refresh))

    def _sync_action_entry(self, action: Action, entry: Any) -> None:
        if self._closed:
            return
        item_id = entry.id
        if item_id not in self._cmd_by_item_id:
            return
        enabled = bool(action.enabled and getattr(entry, "enabled", True))
        checked = bool(action.checked or getattr(entry, "checked", False))
        self._apply_enabled(item_id, enabled)
        self._apply_checked(item_id, checked)

    def _attach_menu_bar(self) -> None:
        app_menu = getattr(self.app, "menu", None)
        if isinstance(app_menu, Menu) and app_menu.items:
            rows, cmd_map = menu_bar_to_host_json(
                app_menu, start_id=100, overrides=self._menu_overrides
            )
            self._menu_rows = rows
            self._cmd_map = cmd_map
            self._menu_cmd_map = cmd_map
            for cmd, item in cmd_map.items():
                if item.submenu is None:
                    self._cmd_by_item_id.setdefault(item.id, cmd)
            payload = json.dumps(rows, ensure_ascii=False).encode("utf-8")
            try:
                status = int(
                    self.dll.pn_host_menu_bar_set(self.host_ptr, payload) or 0
                )
                if status < 0:
                    logger.warning("pn_host_menu_bar_set failed: status %s", status)
            except Exception:  # noqa: BLE001 — menu bar must not block startup
                logger.warning("pn_host_menu_bar_set raised", exc_info=True)

    def _attach_tray(self) -> None:
        tray = getattr(self.app, "tray", None)
        if tray is not None:
            self._tray = tray
            tooltip = str(getattr(tray, "tooltip", "") or "").encode("utf-8")
            icon = getattr(tray, "icon", None)
            icon_bytes = str(icon).encode("utf-8") if icon else b""
            try:
                status = int(
                    self.dll.pn_host_tray_add(
                        self.host_ptr, tooltip, icon_bytes
                    )
                    or 0
                )
                if status < 0:
                    logger.warning("pn_host_tray_add failed: status %s", status)
                else:
                    self._tray_added = True
            except Exception:  # noqa: BLE001 — tray icon is optional at runtime
                logger.warning("pn_host_tray_add raised", exc_info=True)
            if self.controller._close_to_tray_enabled(self.hwnd):
                try:
                    self.controller.set_close_interception(
                        False, window=self.hwnd
                    )
                except Exception:  # noqa: BLE001
                    logger.warning(
                        "failed to enable close_to_tray interception",
                        exc_info=True,
                    )

    def _apply_checked(self, item_id: str, checked: bool) -> bool:
        cmd = self._cmd_by_item_id.get(item_id)
        if cmd is None:
            return False
        value = bool(checked)
        self._menu_overrides.setdefault(item_id, {})["checked"] = value
        try:
            status = int(
                self.dll.pn_host_menu_item_state(
                    self.host_ptr, int(cmd), 1, int(value), 0, 0
                )
                or 0
            )
        except Exception:  # noqa: BLE001
            logger.debug("menu_item_state checked failed", exc_info=True)
            return False
        return status >= 0

    def _apply_enabled(self, item_id: str, enabled: bool) -> bool:
        cmd = self._cmd_by_item_id.get(item_id)
        if cmd is None:
            return False
        value = bool(enabled)
        self._menu_overrides.setdefault(item_id, {})["enabled"] = value
        try:
            status = int(
                self.dll.pn_host_menu_item_state(
                    self.host_ptr, int(cmd), 0, 0, 1, int(value)
                )
                or 0
            )
        except Exception:  # noqa: BLE001
            logger.debug("menu_item_state enabled failed", exc_info=True)
            return False
        return status >= 0

    def _apply_popup(
        self, model: Menu, x: float | None, y: float | None
    ) -> str | None:
        rows, cmd_map = popup_menu_to_host_json(model, start_id=7000)
        payload = json.dumps(rows, ensure_ascii=False).encode("utf-8")
        if x is not None and y is not None:
            sx, sy = client_css_to_screen(self.hwnd, x, y)
            selected = self._menu_popup(
                self.host_ptr, payload, 1, int(round(sx)), int(round(sy))
            )
        else:
            selected = self._menu_popup(self.host_ptr, payload, 0, 0, 0)
        cmd = int(selected or 0)
        if cmd == 0:
            return None
        item = cmd_map.get(cmd)
        return item.id if item is not None else None

    def _run_action(self, item: Any, window_ref: Any = None) -> None:
        if isinstance(item, Action):
            try:
                item.trigger(window_ref=window_ref)
            except Exception:  # noqa: BLE001 — user action must not kill pump
                logger.exception("menu action %r failed", item.id)
            return
        action = item.action
        if action is None:
            return
        try:
            if isinstance(action, Action):
                action.trigger(window_ref=window_ref)
            elif callable(action):
                schedule_awaitable(action())
            elif action == "show":
                self.controller.show(window=window_ref)
            elif action == "hide":
                self.controller.hide(window=window_ref)
            elif action == "quit":
                self.controller.quit()
        except Exception:  # noqa: BLE001 — user action must not kill pump
            logger.exception("menu action %r failed", item.id)

    def _poll_hotkeys(self) -> None:
        now = time.monotonic()
        if now - self._last_hotkey_poll < 0.05:
            return
        self._last_hotkey_poll = now
        gs = getattr(self.services, "global_shortcut", None)
        if gs is None:
            return
        poll = getattr(gs, "poll_released", None)
        if callable(poll):
            try:
                poll()
            except Exception:  # noqa: BLE001
                logger.debug("global shortcut poll_released failed", exc_info=True)

    def drain(self) -> int:
        self._poll_hotkeys()
        try:
            batch = self._event_reader()
        except Exception:  # noqa: BLE001 — host may be shutting down
            logger.debug("take_host_events failed", exc_info=True)
            return 0
        processed = 0
        for etype, ev_window, text in batch:
            try:
                self._handle_event(int(etype), ev_window, text)
            except Exception:  # noqa: BLE001
                logger.exception("native host event %s handling failed", etype)
            processed += 1
        return processed

    def _handle_event(self, etype: int, ev_window: Any, text: str) -> None:
        if etype == PN_HOST_MENU_COMMAND:
            item = self._cmd_map.get(int(text or "0"))
            if item is not None:
                self._run_action(item, window_ref=ev_window or None)
        elif etype == PN_HOST_HOTKEY:
            gs = getattr(self.services, "global_shortcut", None)
            if gs is not None:
                try:
                    gs.handle_hotkey_event(int(text or "0"))
                except Exception:  # noqa: BLE001
                    logger.exception("handle_hotkey_event failed")
        elif etype == PN_HOST_TRAY_ICON:
            self._handle_tray_event(int(text or "0"))
        elif etype == PN_HOST_CLOSE_REQUESTED:
            self._handle_close_requested(ev_window)
        elif etype == PN_HOST_WINDOW_CLOSED:
            self.controller.close_requests.clear(int(ev_window or 0))

    def _handle_tray_event(self, code: int) -> None:
        if code == 517:
            model = (
                self._tray.menu
                if self._tray is not None and self._tray.menu is not None
                else Menu.tray_default()
            )
            rows, cmd_map = popup_menu_to_host_json(model, start_id=7000)
            payload = json.dumps(rows, ensure_ascii=False).encode("utf-8")
            try:
                selected = int(
                    self._menu_popup(self.host_ptr, payload, 0, 0, 0) or 0
                )
            except Exception:  # noqa: BLE001 — tray popup must not kill pump
                logger.debug("tray menu popup failed", exc_info=True)
                return
            item = cmd_map.get(selected)
            if item is not None:
                self._run_action(item, window_ref=None)
        elif code == 514:
            try:
                info = self.controller.get_info(window=None)
                if bool(info.get("visible")):
                    self.controller.hide(window=None)
                else:
                    self.controller.show(window=None)
            except Exception:  # noqa: BLE001
                logger.debug("tray left-click toggle failed", exc_info=True)

    def _handle_close_requested(self, ev_window: Any) -> None:
        target = int(ev_window or self.hwnd)
        if self.controller._close_to_tray_enabled(target):
            self.controller.close_requests.clear(target)
            window_arg: Any = target
            try:
                self.controller.resolve_window(target)
            except Exception:  # noqa: BLE001
                window_arg = None
            self.controller.hide(window=window_arg)
            return
        token = self.controller.close_requests.begin(target)
        if token is None:
            return
        emit("close-requested", {"window": int(target), "request_id": token})

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        for unsubscribe in self._shortcut_unsubs:
            try:
                unsubscribe()
            except Exception:  # noqa: BLE001
                logger.debug("shortcut unsubscribe failed", exc_info=True)
        self._shortcut_unsubs.clear()
        for unsubscribe in self._action_signal_unsubs:
            try:
                unsubscribe()
            except Exception:  # noqa: BLE001
                logger.debug("action signal unsubscribe failed", exc_info=True)
        self._action_signal_unsubs.clear()
        reset_menu_controller()
        if self._tray_added:
            try:
                self.dll.pn_host_tray_remove(self.host_ptr)
            except Exception:  # noqa: BLE001
                logger.debug("pn_host_tray_remove failed", exc_info=True)
            self._tray_added = False


__all__ = ["HostEventBridge"]
