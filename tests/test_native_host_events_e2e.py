"""Real-window E2E tests for native menu, tray/close interception, and hotkeys."""

from __future__ import annotations

import ctypes
import sys
import time
from pathlib import Path
from typing import Any

import pytest

from pywing.host.menus import menu_bar_to_host_json
from pywing.menu import Menu, MenuItem
from pywing.testing import launch

ROOT = Path(__file__).resolve().parents[1]


def _find_host_exe() -> Path | None:
    if sys.platform not in ("win32", "darwin"):
        return None
    from pywing.host.launcher import host_exe_path

    exe = host_exe_path()
    return exe if exe.is_file() else None


_HOST_EXE = _find_host_exe()

pytestmark = pytest.mark.skipif(
    _HOST_EXE is None,
    reason="native pywing_host binary is available only on Windows and macOS",
)


_MAC_HELPERS = r'''
import ctypes as C

_LIBOBJC = C.CDLL("/usr/lib/libobjc.A.dylib")
_LIBOBJC.objc_getClass.restype = C.c_void_p
_LIBOBJC.objc_getClass.argtypes = [C.c_char_p]
_LIBOBJC.sel_registerName.restype = C.c_void_p
_LIBOBJC.sel_registerName.argtypes = [C.c_char_p]
_OBJC_ADDR = C.cast(_LIBOBJC.objc_msgSend, C.c_void_p).value
_OBJC_ID = C.CFUNCTYPE(C.c_void_p, C.c_void_p, C.c_void_p)(_OBJC_ADDR)
_OBJC_IDX = C.CFUNCTYPE(C.c_void_p, C.c_void_p, C.c_void_p, C.c_long)(_OBJC_ADDR)
_OBJC_LNG = C.CFUNCTYPE(C.c_long, C.c_void_p, C.c_void_p)(_OBJC_ADDR)
_OBJC_SEND_ID = C.CFUNCTYPE(None, C.c_void_p, C.c_void_p, C.c_void_p)(_OBJC_ADDR)
_OBJC_PERFORM_MAIN = C.CFUNCTYPE(
    None, C.c_void_p, C.c_void_p, C.c_void_p, C.c_void_p, C.c_bool
)(_OBJC_ADDR)


def mac_fire_menu_tag(tag):
    app = _OBJC_ID(_LIBOBJC.objc_getClass(b"NSApplication"), _LIBOBJC.sel_registerName(b"sharedApplication"))
    main_menu = _OBJC_ID(app, _LIBOBJC.sel_registerName(b"mainMenu"))

    def find(m):
        if not m:
            return None
        count = _OBJC_LNG(m, _LIBOBJC.sel_registerName(b"numberOfItems"))
        for i in range(count):
            item = _OBJC_IDX(m, _LIBOBJC.sel_registerName(b"itemAtIndex:"), i)
            if _OBJC_LNG(item, _LIBOBJC.sel_registerName(b"tag")) == tag:
                return item
            sub = _OBJC_ID(item, _LIBOBJC.sel_registerName(b"submenu"))
            hit = find(sub)
            if hit:
                return hit
        return None

    item = find(main_menu)
    if not item:
        return
    target = _OBJC_ID(item, _LIBOBJC.sel_registerName(b"target"))
    action = _OBJC_ID(item, _LIBOBJC.sel_registerName(b"action"))
    if target and action:
        _OBJC_PERFORM_MAIN(
            target,
            _LIBOBJC.sel_registerName(b"performSelectorOnMainThread:withObject:waitUntilDone:"),
            action,
            item,
            False,
        )


def mac_perform_close(window_ptr):
    window = int(window_ptr)
    _OBJC_PERFORM_MAIN(
        window,
        _LIBOBJC.sel_registerName(b"performSelectorOnMainThread:withObject:waitUntilDone:"),
        _LIBOBJC.sel_registerName(b"performClose:"),
        None,
        False,
    )
'''


def _write_project(tmp_path: Path, name: str, source: str) -> Path:
    project = tmp_path / name
    (project / "src-pywing").mkdir(parents=True)
    (project / "pywing.toml").write_text(
        f'[app]\nname = "{name}"\nentry = "src-pywing/main.py"\n'
        f'title = "{name}"\nui = "native"\n',
        encoding="utf-8",
    )
    (project / "src-pywing" / "main.py").write_text(source, encoding="utf-8")
    return project


def _post_win32(hwnd: int, msg: int, wparam: int, lparam: int = 0) -> None:
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.PostMessageW.argtypes = [
        wintypes.HWND,
        wintypes.UINT,
        wintypes.WPARAM,
        wintypes.LPARAM,
    ]
    user32.PostMessageW.restype = wintypes.BOOL
    assert user32.PostMessageW(int(hwnd), msg, wparam, lparam)


def _wait_until(predicate, timeout: float = 10.0, interval: float = 0.1) -> Any:
    deadline = time.monotonic() + timeout
    last: Any = None
    while time.monotonic() < deadline:
        try:
            value = predicate()
            last = value
            if value:
                return value
        except Exception as exc:  # noqa: BLE001
            last = exc
        time.sleep(interval)
    raise AssertionError(f"condition not met within {timeout}s (last={last!r})")


def _menu_e2e_model() -> Menu:
    return Menu(
        (
            MenuItem(
                "app",
                "App",
                submenu=Menu(
                    (
                        MenuItem("inc", "Menu Increment"),
                        MenuItem("toggle", "Toggle Item", checked=False),
                    )
                ),
            ),
        )
    )


def test_e2e_menu_command_and_runtime_item_state(tmp_path: Path) -> None:
    _, cmd_map = menu_bar_to_host_json(_menu_e2e_model(), start_id=100)
    inc_cmd = next(cmd for cmd, item in cmd_map.items() if item.id == "inc")
    toggle_cmd = next(cmd for cmd, item in cmd_map.items() if item.id == "toggle")

    source = f'''
import sys
from pywing import App, Button, Column, Menu, MenuItem, NativeView, Signal, Text
from pywing.menu_api import set_checked, set_enabled

count = Signal(0)
toggle_count = Signal(0)
check_label = Signal("pending")
{_MAC_HELPERS if sys.platform == "darwin" else ""}

def on_inc():
    count.update(lambda n: n + 1)

def on_toggle():
    toggle_count.update(lambda n: n + 1)

menu = Menu(
    items=(
        MenuItem(
            id="app",
            label="App",
            submenu=Menu(
                items=(
                    MenuItem(id="inc", label="Menu Increment", action=on_inc),
                    MenuItem(id="toggle", label="Toggle Item", action=on_toggle, checked=False),
                )
            ),
        ),
    )
)

def check_toggle():
    ok_c = set_checked("toggle", True)
    ok_e = set_enabled("toggle", True)
    check_label.set(f"{{ok_c}}-{{ok_e}}")

def fire_mac():
    mac_fire_menu_tag({inc_cmd})

ui = lambda: Column(
    Text(count.map(lambda n: f"menu-count={{n}}")),
    Text(check_label.map(lambda s: f"check-state={{s}}")),
    Button("Fire Mac Menu", on_click=fire_mac, width=200, height=36),
    Button("Check Toggle", on_click=check_toggle, width=200, height=36),
    padding=20, gap=12, width="fill", height="fill",
)

app = App(
    title="E2E Menu Bridge",
    width=560, height=360,
    menu=menu,
    splash=False,
    content=NativeView(ui),
)
app.run()
'''
    project = _write_project(tmp_path, "menu-events", source)

    with launch(
        executable=_HOST_EXE,
        args=["--path", str(project)],
        startup_timeout=30.0,
        command_timeout=20.0,
        session="menu-bridge",
        screenshots_dir=tmp_path / "shots",
    ) as app:
        app.wait_for("menu-count=", text="menu-count=0", timeout=15.0)
        hwnd = int(app.windows()[0]["id"])

        if sys.platform == "win32":
            _post_win32(hwnd, 0x0111, inc_cmd, 0)
            _post_win32(hwnd, 0x0111, inc_cmd, 0)
        else:
            app.click("Fire Mac Menu")
            app.click("Fire Mac Menu")

        app.wait_for("menu-count=", text="menu-count=2", timeout=15.0)
        app.click("Check Toggle")
        app.wait_for("check-state=", text="check-state=True-True", timeout=10.0)

        if sys.platform == "win32":
            from ctypes import wintypes

            user32 = ctypes.WinDLL("user32", use_last_error=True)
            user32.GetMenu.argtypes = [wintypes.HWND]
            user32.GetMenu.restype = wintypes.HMENU
            user32.GetMenuState.argtypes = [
                wintypes.HMENU,
                wintypes.UINT,
                wintypes.UINT,
            ]
            user32.GetMenuState.restype = wintypes.UINT
            user32.GetSubMenu.argtypes = [wintypes.HMENU, ctypes.c_int]
            user32.GetSubMenu.restype = wintypes.HMENU
            menu_handle = user32.GetMenu(wintypes.HWND(hwnd))
            assert menu_handle
            submenu_handle = user32.GetSubMenu(menu_handle, 0)
            assert submenu_handle
            state = user32.GetMenuState(submenu_handle, toggle_cmd, 0)
            assert state != 0xFFFFFFFF and (state & 0x0008)


def test_e2e_close_to_tray_hides_window_and_app_survives(tmp_path: Path) -> None:
    source = f'''
import ctypes, sys
from pywing import App, Button, Column, NativeView, Text, get_window
from pywing.tray import TrayOptions

{_MAC_HELPERS if sys.platform == "darwin" else ""}

def request_close():
    if sys.platform == "darwin":
        wid = get_window().get_info(window=None)["id"]
        mac_perform_close(wid)
    else:
        user32 = ctypes.windll.user32
        hwnd = get_window().get_info(window=None)["id"]
        user32.PostMessageW(ctypes.c_void_p(hwnd), 0x0010, 0, 0)

ui = lambda: Column(
    Text("close-to-tray-alive"),
    Button("Request Close", on_click=request_close, width=200, height=36),
    Button("Quit App", on_click=lambda: get_window().quit(), width=200, height=36),
    padding=20, gap=12, width="fill", height="fill",
)

App(
    title="E2E Close To Tray",
    width=520, height=320,
    close_to_tray=True,
    tray=TrayOptions(tooltip="E2E Close Tray"),
    splash=False,
    content=NativeView(ui),
).run()
'''
    project = _write_project(tmp_path, "close-to-tray", source)

    with launch(
        executable=_HOST_EXE,
        args=["--path", str(project)],
        startup_timeout=30.0,
        command_timeout=20.0,
        session="close-tray",
        screenshots_dir=tmp_path / "shots",
    ) as app:
        wins = app.windows()
        assert wins and wins[0].get("visible") is not False
        hwnd = int(wins[0]["id"])

        if sys.platform == "win32":
            _post_win32(hwnd, 0x0010, 0, 0)
        else:
            app.click("Request Close")

        _wait_until(lambda: app.windows() and not app.windows()[0]["visible"], 15.0)
        assert app.process.poll() is None
        assert "close-to-tray-alive" in app.text("close-to-tray-alive")

        app.click("Quit App", settle=False, timeout=5.0)
        app.process.wait(timeout=15.0)


def test_e2e_explicit_close_interception_deny_then_allow(tmp_path: Path) -> None:
    source = f'''
import ctypes, sys
import pywing
from pywing import App, Button, Column, NativeView, Signal, Text, get_window

close_count = Signal(0)
intercept_label = Signal("off")
seen_requests = []

{_MAC_HELPERS if sys.platform == "darwin" else ""}

def on_close_request(payload):
    seen_requests.append(payload)
    close_count.set(len(seen_requests))
    allow = len(seen_requests) >= 2
    get_window().resolve_close(
        payload["request_id"], allow, window=payload["window"]
    )

pywing.on("close-requested", on_close_request)

def enable_intercept():
    get_window().set_close_interception(True, window=None)
    intercept_label.set("on")

def request_close():
    wid = get_window().get_info(window=None)["id"]
    if sys.platform == "darwin":
        mac_perform_close(wid)
    else:
        ctypes.windll.user32.PostMessageW(ctypes.c_void_p(wid), 0x0010, 0, 0)

ui = lambda: Column(
    Text(close_count.map(lambda n: f"close-events={{n}}")),
    Text(intercept_label.map(lambda s: f"intercept={{s}}")),
    Button("Enable Close Intercept", on_click=enable_intercept, width=240, height=36),
    Button("Request Intercepted Close", on_click=request_close, width=240, height=36),
    padding=20, gap=12, width="fill", height="fill",
)

App(
    title="E2E Close Intercept",
    width=560, height=360,
    close_to_tray=False,
    tray=False,
    splash=False,
    content=NativeView(ui),
).run()
'''
    project = _write_project(tmp_path, "close-intercept", source)

    with launch(
        executable=_HOST_EXE,
        args=["--path", str(project)],
        startup_timeout=30.0,
        command_timeout=20.0,
        session="close-intercept",
        screenshots_dir=tmp_path / "shots",
    ) as app:
        app.click("Enable Close Intercept")
        app.wait_for("intercept=", text="intercept=on", timeout=10.0)

        app.click("Request Intercepted Close")
        app.wait_for("close-events=", text="close-events=1", timeout=10.0)
        assert app.process.poll() is None
        _wait_until(lambda: app.windows() and app.windows()[0]["visible"], 5.0)

        try:
            app.click("Request Intercepted Close", settle=False, timeout=5.0)
        except Exception:  # noqa: BLE001 — process quits cleanly before RPC reply
            pass
        app.process.wait(timeout=15.0)


@pytest.mark.skipif(sys.platform != "win32", reason="Win32 WM_HOTKEY integration test")
def test_e2e_windows_global_hotkey_message(tmp_path: Path) -> None:
    source = '''
import pywing
from pywing import App, Button, Column, NativeView, Signal, Text
from pywing.plugins.global_shortcut import global_shortcut

gs = global_shortcut(["Ctrl+Shift+F24"])
pressed = Signal(0)
reg_state = Signal("pending")

def on_hotkey(payload):
    if payload.get("state") == "Pressed":
        pressed.update(lambda n: n + 1)

pywing.on("global-shortcut", on_hotkey)

def check_reg():
    reg_state.set("yes" if gs.is_registered("Ctrl+Shift+F24") else "no")

ui = lambda: Column(
    Text(pressed.map(lambda n: f"hotkey-pressed={n}")),
    Text(reg_state.map(lambda s: f"hotkey-reg={s}")),
    Button("Check Hotkey Reg", on_click=check_reg, width=220, height=36),
    padding=20, gap=12, width="fill", height="fill",
)

App(
    title="E2E Global Hotkey",
    width=480, height=300,
    plugins=[gs],
    splash=False,
    content=NativeView(ui),
).run()
'''
    project = _write_project(tmp_path, "global-hotkey", source)

    with launch(
        executable=_HOST_EXE,
        args=["--path", str(project)],
        startup_timeout=30.0,
        command_timeout=20.0,
        session="global-hotkey",
        screenshots_dir=tmp_path / "shots",
    ) as app:
        app.click("Check Hotkey Reg")
        app.wait_for("hotkey-reg=", text="hotkey-reg=", timeout=10.0)
        if "hotkey-reg=no" in app.text("hotkey-reg="):
            pytest.skip("RegisterHotKey unavailable in this runner session")

        hwnd = int(app.windows()[0]["id"])
        _post_win32(hwnd, 0x0312, 1, 0)
        app.wait_for("hotkey-pressed=", text="hotkey-pressed=1", timeout=10.0)
