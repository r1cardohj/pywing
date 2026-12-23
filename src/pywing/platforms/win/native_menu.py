"""Build Win32 HMENU from pywing.menu.Menu (supports nested submenus)."""

from __future__ import annotations

from dataclasses import dataclass, field

import win32con
import win32gui

from pywing.menu import Menu, MenuItem, menu_display_label

_ID_BASE = 5000


@dataclass
class NativeMenu:
    handle: int
    id_map: dict[int, MenuItem]
    _owned: list[int] = field(default_factory=list)
    """Submenu handles owned by this tree (destroyed with the root)."""
    item_locations: dict[str, tuple[int, int]] = field(default_factory=dict)
    """Leaf ``MenuItem.id`` -> ``(owning HMENU, command id)`` for runtime updates."""

    def destroy(self) -> None:
        # Destroying the root menu also destroys attached popups on Windows,
        # but we still clear owned handles defensively.
        if self.handle:
            try:
                win32gui.DestroyMenu(self.handle)
            except Exception:  # noqa: BLE001
                pass
            self.handle = 0
        self._owned.clear()


def _append_items(
    handle: int,
    menu: Menu,
    id_map: dict[int, MenuItem],
    owned: list[int],
    next_id: int,
    locations: dict[str, tuple[int, int]],
) -> int:
    for item in menu.items:
        if item is None:
            win32gui.AppendMenu(handle, win32con.MF_SEPARATOR, 0, "")
            continue

        if item.submenu is not None:
            sub = win32gui.CreatePopupMenu()
            owned.append(int(sub))
            next_id = _append_items(sub, item.submenu, id_map, owned, next_id, locations)
            flags = win32con.MF_POPUP | win32con.MF_STRING
            if not item.enabled:
                flags |= win32con.MF_GRAYED
            # For MF_POPUP, the id slot carries the submenu HMENU.
            win32gui.AppendMenu(handle, flags, sub, item.label)
            continue

        flags = win32con.MF_STRING
        if item.checked:
            flags |= win32con.MF_CHECKED
        if not item.enabled:
            flags |= win32con.MF_GRAYED
        win32gui.AppendMenu(
            handle, flags, next_id, menu_display_label(item)
        )
        id_map[next_id] = item
        locations[item.id] = (int(handle), next_id)
        next_id += 1
    return next_id


def build_popup_menu(menu: Menu, *, start_id: int = _ID_BASE) -> NativeMenu:
    handle = win32gui.CreatePopupMenu()
    id_map: dict[int, MenuItem] = {}
    owned: list[int] = []
    locations: dict[str, tuple[int, int]] = {}
    _append_items(handle, menu, id_map, owned, start_id, locations)
    return NativeMenu(
        handle=handle, id_map=id_map, _owned=owned, item_locations=locations
    )


def build_menu_bar(menu: Menu, *, start_id: int = _ID_BASE) -> NativeMenu:
    """Top-level menu bar; items with ``submenu`` become dropdowns."""
    handle = win32gui.CreateMenu()
    id_map: dict[int, MenuItem] = {}
    owned: list[int] = []
    locations: dict[str, tuple[int, int]] = {}
    _append_items(handle, menu, id_map, owned, start_id, locations)
    return NativeMenu(
        handle=handle, id_map=id_map, _owned=owned, item_locations=locations
    )


def popup_at_cursor(hwnd: int, native: NativeMenu) -> int | None:
    """Show a popup menu at the cursor; return selected command id or None."""
    try:
        win32gui.SetForegroundWindow(hwnd)
    except Exception:  # noqa: BLE001 — focus steal often denied; menu still works
        pass
    x, y = win32gui.GetCursorPos()
    cmd = win32gui.TrackPopupMenu(
        native.handle,
        win32con.TPM_RETURNCMD | win32con.TPM_RIGHTBUTTON,
        x,
        y,
        0,
        hwnd,
        None,
    )
    # Per MSDN: required after TrackPopupMenu so the menu dismisses correctly.
    win32gui.PostMessage(hwnd, win32con.WM_NULL, 0, 0)
    return int(cmd) if cmd else None
