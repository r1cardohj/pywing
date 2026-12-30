from __future__ import annotations

import ctypes
import sys

import pytest

from pywing.menu import Menu, MenuItem

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Win32 menus only")

MF_BYCOMMAND = 0x00000000
MF_BYPOSITION = 0x00000400


def _get_submenu(handle: int, pos: int) -> int:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.GetSubMenu.argtypes = [ctypes.c_void_p, ctypes.c_int]
    user32.GetSubMenu.restype = ctypes.c_void_p
    value = user32.GetSubMenu(ctypes.c_void_p(handle), pos)
    return int(value or 0)


def _menu_state(handle: int, cmd: int, flags: int) -> int:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.GetMenuState.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.c_uint32,
    ]
    user32.GetMenuState.restype = ctypes.c_uint32
    return int(user32.GetMenuState(ctypes.c_void_p(handle), cmd, flags))


def test_build_menu_bar_with_submenu() -> None:
    from pywing.host.menus import build_menu_bar

    menu = Menu(
        (
            MenuItem(
                "window",
                "Window",
                submenu=Menu(
                    (
                        MenuItem("show", "Show", action="show"),
                        MenuItem("hide", "Hide", action="hide"),
                    )
                ),
            ),
            MenuItem("quit", "Quit", action="quit"),
        )
    )
    native = build_menu_bar(menu, start_id=9000)
    try:
        assert native.handle
        labels = {item.label for item in native.id_map.values()}
        assert labels == {"Show", "Hide", "Quit"}
        assert all(item.submenu is None for item in native.id_map.values())
    finally:
        native.destroy()


def test_host_menu_json_label_shows_hint_but_item_label_stays_clean() -> None:
    from pywing.host.menus import menu_bar_to_host_json

    save = MenuItem("save", "Save", action="quit", accelerator="Ctrl+S")
    model = Menu(
        (
            MenuItem(
                "file",
                "File",
                submenu=Menu((save, None, MenuItem("open", "Open", action="show"))),
            ),
        )
    )
    payload, cmd_map = menu_bar_to_host_json(model)
    leaves = payload[0]["items"]
    assert leaves[0]["text"] == "Save\tCtrl+S"
    assert leaves[2]["text"] == "Open"
    saved = next(item for item in cmd_map.values() if item.id == "save")
    assert saved.label == "Save"
    assert saved.accelerator == "Ctrl+S"


def test_real_win32_menu_checked_and_unchecked_flags() -> None:
    from pywing.host.menus import build_menu_bar

    model = Menu(
        (
            MenuItem(
                "view",
                "View",
                submenu=Menu(
                    (
                        MenuItem("minimap", "Minimap", action="show", checked=True),
                        MenuItem("wrap", "Word Wrap", action="show"),
                        MenuItem(
                            "locked",
                            "Locked",
                            action="show",
                            checked=True,
                            enabled=False,
                        ),
                    )
                ),
            ),
        )
    )
    native = build_menu_bar(model)
    try:
        sub = _get_submenu(native.handle, 0)
        s_minimap = _menu_state(sub, 0, MF_BYPOSITION)
        s_wrap = _menu_state(sub, 1, MF_BYPOSITION)
        s_locked = _menu_state(sub, 2, MF_BYPOSITION)
        assert s_minimap & 0x8
        assert not (s_wrap & 0x8)
        assert s_locked & 0x8
        assert s_locked & 0x1
    finally:
        native.destroy()


def test_item_locations_point_to_owning_submenu_and_command_id() -> None:
    from pywing.host.menus import build_menu_bar

    leaf = MenuItem("wrap", "Word Wrap", action="show")
    model = Menu(
        (
            MenuItem(
                "view",
                "View",
                submenu=Menu(
                    (leaf, None, MenuItem("open", "Open", action="show"))
                ),
            ),
        )
    )
    native = build_menu_bar(model)
    try:
        hmenu, cmd = native.item_locations["wrap"]
        assert hmenu != native.handle
        assert hmenu == _get_submenu(native.handle, 0)
        assert native.id_map[cmd] is leaf
        state = _menu_state(hmenu, cmd, MF_BYCOMMAND)
        assert state != 0xFFFFFFFF and state != -1
    finally:
        native.destroy()


def test_menu_bar_json_and_runtime_overrides() -> None:
    from pywing.host.menus import find_menu_item_ids, menu_bar_to_host_json

    model = Menu(
        (
            MenuItem(
                "file",
                "File",
                submenu=Menu((MenuItem("open", "Open", action="quit"),)),
            ),
        )
    )
    assert find_menu_item_ids(model) == {"open"}
    payload, cmd_map = menu_bar_to_host_json(
        model, overrides={"open": {"checked": True, "enabled": False}}
    )
    leaf = payload[0]["items"][0]
    assert leaf["checked"] is True and leaf["enabled"] is False
    assert cmd_map[leaf["id"]].id == "open"
