from __future__ import annotations

import logging
from dataclasses import replace
from typing import Any

import win32con
import win32gui

from pywing.menu import MenuItem

logger = logging.getLogger("pywing.win")

class MenuRuntimeMixin:
    def run_menu_action(self, item: MenuItem) -> None:
        action = item.action
        if action == "show":
            self.show_primary()
        elif action == "hide":
            self.hide_primary()
        elif action == "quit":
            self.quit_app()
        elif callable(action):
            try:
                action()
            except Exception:  # noqa: BLE001
                logger.exception("menu action failed: %s", item.id)

    def _menu_item_location(self, item_id: str) -> tuple[int, int] | None:
        bar = self.menu_bar_box.get("bar")
        if bar is None:
            return None
        return bar.item_locations.get(item_id)

    def _apply_menu_checked(self, item_id: str, checked: bool) -> bool:
        # Runs on the UI thread via win_ctrl.
        loc = self._menu_item_location(item_id)
        if loc is None:
            return False
        hmenu, cmd = loc
        flag = win32con.MF_CHECKED if checked else win32con.MF_UNCHECKED
        win32gui.CheckMenuItem(hmenu, cmd, win32con.MF_BYCOMMAND | flag)
        item = self.menu_id_map.get(cmd)
        if item is not None:
            self.menu_id_map[cmd] = replace(item, checked=checked)
        if self.primary_hwnd and win32gui.IsWindow(self.primary_hwnd):
            win32gui.DrawMenuBar(self.primary_hwnd)
        return True

    def _apply_menu_enabled(self, item_id: str, enabled: bool) -> bool:
        loc = self._menu_item_location(item_id)
        if loc is None:
            return False
        hmenu, cmd = loc
        flag = win32con.MF_ENABLED if enabled else win32con.MF_GRAYED
        win32gui.EnableMenuItem(hmenu, cmd, win32con.MF_BYCOMMAND | flag)
        item = self.menu_id_map.get(cmd)
        if item is not None:
            self.menu_id_map[cmd] = replace(item, enabled=enabled)
        if self.primary_hwnd and win32gui.IsWindow(self.primary_hwnd):
            win32gui.DrawMenuBar(self.primary_hwnd)
        return True

    def _apply_popup(self, model: Any, x: float | None, y: float | None) -> str | None:
        from pywing.platforms.win.native_menu import (
            build_popup_menu,
            client_css_to_screen,
            popup_at,
        )

        # Runs on the UI thread via win_ctrl; TrackPopupMenu is modal on that thread.
        if not self.primary_hwnd or not win32gui.IsWindow(self.primary_hwnd):
            raise RuntimeError("window is not available (App not running?)")
        screen_x = screen_y = None
        if x is not None and y is not None:
            screen_x, screen_y = client_css_to_screen(self.primary_hwnd, x, y)
        native = build_popup_menu(model, start_id=7000)
        try:
            cmd = popup_at(self.primary_hwnd, native, x=screen_x, y=screen_y)
            picked = native.id_map.get(cmd) if cmd else None
            return picked.id if picked is not None else None
        finally:
            native.destroy()
