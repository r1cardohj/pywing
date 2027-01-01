"""Menu model conversion for the C++ host and pure-ctypes HMENU helpers."""

from __future__ import annotations

import ctypes as c
import sys
from ctypes import wintypes
from dataclasses import dataclass, field
from typing import Any

from pywing.menu import Menu, menu_display_label

MF_SEPARATOR = 0x00000800
MF_STRING = 0x00000000
MF_POPUP = 0x00000010
MF_CHECKED = 0x00000008
MF_GRAYED = 0x00000001
MF_BYCOMMAND = 0x00000000
MF_BYPOSITION = 0x00000400

user32 = c.WinDLL("user32", use_last_error=True) if sys.platform == "win32" else None


def _bind(name: str, argtypes: list[Any], restype: Any) -> Any:
    fn = getattr(user32, name)
    fn.argtypes = argtypes
    fn.restype = restype
    return fn


if user32 is not None:
    _CreateMenu = _bind("CreateMenu", [], wintypes.HMENU)
    _CreatePopupMenu = _bind("CreatePopupMenu", [], wintypes.HMENU)
    _AppendMenuW = _bind(
        "AppendMenuW",
        [wintypes.HMENU, wintypes.UINT, c.c_size_t, wintypes.LPCWSTR],
        wintypes.BOOL,
    )
    _DestroyMenu = _bind("DestroyMenu", [wintypes.HMENU], wintypes.BOOL)
    _GetSubMenu = _bind("GetSubMenu", [wintypes.HMENU, c.c_int], wintypes.HMENU)
    _GetMenuState = _bind(
        "GetMenuState", [wintypes.HMENU, wintypes.UINT, wintypes.UINT], wintypes.UINT
    )
    _ClientToScreen = _bind(
        "ClientToScreen", [wintypes.HWND, c.c_void_p], wintypes.BOOL
    )
    _GetCursorPos = _bind("GetCursorPos", [c.c_void_p], wintypes.BOOL)


@dataclass
class NativeMenu:
    handle: int
    id_map: dict[int, Any] = field(default_factory=dict)
    item_locations: dict[str, tuple[int, int]] = field(default_factory=dict)
    _owned_handles: list[int] = field(default_factory=list)

    def destroy(self) -> None:
        if user32 is None:
            return
        handle = self.handle
        self.handle = 0
        if handle:
            _DestroyMenu(handle)
        for extra in self._owned_handles:
            if extra and extra != handle:
                _DestroyMenu(extra)
        self._owned_handles.clear()


def _build_native_entries(
    entries: Any,
    parent: int,
    native: NativeMenu,
    counter: list[int],
) -> None:
    for item in entries:
        if item is None:
            _AppendMenuW(parent, MF_SEPARATOR, 0, None)
            continue
        if item.submenu is not None:
            sub = _CreatePopupMenu()
            if not sub:
                continue
            flags = MF_POPUP | (0 if item.enabled else MF_GRAYED)
            _AppendMenuW(
                parent, flags, int(sub), item.label
            )
            _build_native_entries(item.submenu.items, int(sub), native, counter)
            continue
        cmd = counter[0]
        counter[0] += 1
        flags = MF_STRING
        if item.checked:
            flags |= MF_CHECKED
        if not item.enabled:
            flags |= MF_GRAYED
        _AppendMenuW(parent, flags, cmd, menu_display_label(item))
        native.id_map[cmd] = item
        native.item_locations[item.id] = (int(parent), cmd)


def build_menu_bar(menu: Menu, start_id: int = 9000) -> NativeMenu:
    if user32 is None:
        raise RuntimeError("Win32 menus are only available on Windows")
    handle = _CreateMenu()
    if not handle:
        raise OSError("CreateMenu failed")
    native = NativeMenu(int(handle))
    counter = [int(start_id)]
    try:
        for item in menu.items:
            if item is None:
                continue
            if item.submenu is None:
                cmd = counter[0]
                counter[0] += 1
                flags = MF_STRING
                if item.checked:
                    flags |= MF_CHECKED
                if not item.enabled:
                    flags |= MF_GRAYED
                _AppendMenuW(handle, flags, cmd, menu_display_label(item))
                native.id_map[cmd] = item
                native.item_locations[item.id] = (int(handle), cmd)
            else:
                sub = _CreatePopupMenu()
                _AppendMenuW(handle, MF_POPUP, int(sub), item.label)
                _build_native_entries(
                    item.submenu.items, int(sub), native, counter
                )
    except Exception:
        native.destroy()
        raise
    return native


def build_popup_menu(menu: Menu, start_id: int = 7000) -> NativeMenu:
    if user32 is None:
        raise RuntimeError("Win32 menus are only available on Windows")
    handle = _CreatePopupMenu()
    if not handle:
        raise OSError("CreatePopupMenu failed")
    native = NativeMenu(int(handle))
    counter = [int(start_id)]
    try:
        _build_native_entries(menu.items, int(handle), native, counter)
    except Exception:
        native.destroy()
        raise
    return native


def _leaf_host_json(
    item: Any,
    cmd: int,
    overrides: dict[str, dict[str, bool]] | None,
) -> dict[str, Any]:
    state = (overrides or {}).get(item.id, {})
    action = getattr(item, "action", None)
    has_action = action is not None and hasattr(action, "trigger") and hasattr(action, "enabled_signal")
    default_enabled = item.enabled and (bool(action.enabled) if has_action else True)
    default_checked = item.checked or (bool(action.checked) if has_action else False)
    return {
        "id": int(cmd),
        "text": menu_display_label(item),
        "enabled": bool(state.get("enabled", default_enabled)),
        "checked": bool(state.get("checked", default_checked)),
    }


def menu_entries_to_host_json(
    entries: Any,
    *,
    counter: list[int],
    cmd_map: dict[int, Any],
    overrides: dict[str, dict[str, bool]] | None = None,
) -> list[Any]:
    rows: list[Any] = []
    for item in entries:
        if item is None:
            rows.append(None)
            continue
        if item.submenu is not None:
            rows.append(
                {
                    "text": item.label,
                    "enabled": bool(item.enabled),
                    "items": menu_entries_to_host_json(
                        item.submenu.items,
                        counter=counter,
                        cmd_map=cmd_map,
                        overrides=overrides,
                    ),
                }
            )
            continue
        cmd = counter[0]
        counter[0] += 1
        cmd_map[cmd] = item
        rows.append(_leaf_host_json(item, cmd, overrides))
    return rows


def menu_bar_to_host_json(
    menu: Menu,
    *,
    start_id: int = 100,
    overrides: dict[str, dict[str, bool]] | None = None,
) -> tuple[list[Any], dict[int, Any]]:
    cmd_map: dict[int, Any] = {}
    counter = [int(start_id)]
    nested: list[Any] = []
    flat_buffer: list[Any] = []

    def flush_flat() -> None:
        if not flat_buffer:
            return
        nested.append({"text": "Menu", "items": list(flat_buffer)})
        flat_buffer.clear()

    for item in menu.items:
        if item is None:
            continue
        if item.submenu is not None:
            flush_flat()
            cmd = counter[0]
            counter[0] += 1
            cmd_map[cmd] = item
            nested.append(
                {
                    "text": item.label,
                    "enabled": bool(item.enabled),
                    "items": menu_entries_to_host_json(
                        item.submenu.items,
                        counter=counter,
                        cmd_map=cmd_map,
                        overrides=overrides,
                    ),
                }
            )
        else:
            cmd = counter[0]
            counter[0] += 1
            cmd_map[cmd] = item
            flat_buffer.append(_leaf_host_json(item, cmd, overrides))
    flush_flat()
    return nested, cmd_map


def popup_menu_to_host_json(
    model: Menu, *, start_id: int = 7000
) -> tuple[list[Any], dict[int, Any]]:
    cmd_map: dict[int, Any] = {}
    rows = menu_entries_to_host_json(
        model.items, counter=[int(start_id)], cmd_map=cmd_map
    )
    return rows, cmd_map


def find_menu_item_ids(menu: Menu) -> set[str]:
    found: set[str] = set()

    def visit(entries: Any) -> None:
        for item in entries:
            if item is None:
                continue
            if item.submenu is not None:
                visit(item.submenu.items)
            else:
                found.add(item.id)

    visit(menu.items)
    return found


class _POINT(c.Structure):
    _fields_ = [("x", c.c_long), ("y", c.c_long)]


def client_css_to_screen(
    hwnd: int, x: float, y: float
) -> tuple[int, int]:
    if user32 is None:
        if sys.platform == "darwin":
            from pywing.host.mac_window_ops import (
                client_css_to_screen as mac_client_css_to_screen,
            )

            return mac_client_css_to_screen(hwnd, x, y)
        return int(round(x)), int(round(y))
    origin = _POINT(0, 0)
    setter = getattr(user32, "SetThreadDpiAwarenessContext", None) if user32 else None
    get_dpi = getattr(user32, "GetDpiForWindow", None) if user32 else None
    if setter is None or get_dpi is None:
        _ClientToScreen(int(hwnd), c.byref(origin))
        return int(origin.x) + round(x), int(origin.y) + round(y)
    setter.argtypes = [c.c_void_p]
    setter.restype = c.c_void_p
    get_dpi.argtypes = [wintypes.HWND]
    get_dpi.restype = wintypes.UINT
    old_ctx = setter(c.c_void_p(-4))
    try:
        dpi = get_dpi(wintypes.HWND(int(hwnd))) or 96
        _ClientToScreen(int(hwnd), c.byref(origin))
    finally:
        setter(c.c_void_p(old_ctx) if old_ctx else c.c_void_p(0))
    scale = dpi / 96.0
    return int(origin.x) + round(x * scale), int(origin.y) + round(y * scale)


__all__ = [
    "MF_BYPOSITION",
    "MF_BYCOMMAND",
    "MF_CHECKED",
    "MF_GRAYED",
    "NativeMenu",
    "build_menu_bar",
    "build_popup_menu",
    "client_css_to_screen",
    "find_menu_item_ids",
    "menu_bar_to_host_json",
    "menu_entries_to_host_json",
    "popup_menu_to_host_json",
]
