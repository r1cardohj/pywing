"""Windows GUI smoke for runtime menu updates (set_checked / set_enabled / popup).

Runs on a real App window with a native menu bar and verifies:
1. Frontend IPC ``menu_set_checked`` / ``menu_set_enabled`` updates HMENU state.
2. Python ``set_checked`` / ``set_enabled`` from a UI-thread menu action callback
   (inline execution, never deadlocks) and from a worker thread (marshalled).
3. ``menu.popup`` (via ``menu_popup`` IPC) returns the selected item id when keys
   pick a menu item, and returns null when Esc dismisses the popup.
"""

from __future__ import annotations

import ctypes
import json
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

import win32con
import win32gui

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from pywing import App, Menu, MenuItem, command, emit, get_window  # noqa: E402
from pywing.menu import set_checked, set_enabled  # noqa: E402
from pywing.platforms.win.native_menu import client_css_to_screen  # noqa: E402

RESULT: dict[str, Any] = {
    "js": None,
    "toggle_called": 0,
    "popup": {},
    "passed": False,
    "error": "timeout",
}
_USER32 = ctypes.windll.user32


@command(name="_smoke_menu_js_done")
def _js_done(r1: bool = False, r2: bool = False, r3: bool = True) -> str:
    RESULT["js"] = [r1, r2, r3]
    return "ok"


@command(name="_smoke_popup_result")
def _popup_result(stage: str = "", picked: Any = None) -> str:
    RESULT["popup"][stage] = picked
    return "ok"


def _toggle_wrap() -> None:
    RESULT["toggle_called"] = int(RESULT["toggle_called"]) + 1
    set_checked("wrap", True)
    set_enabled("save", True)


def _menu_states(sub: int, count: int = 3) -> list[tuple[bool, bool]]:
    out: list[tuple[bool, bool]] = []
    for i in range(count):
        st = win32gui.GetMenuState(sub, i, win32con.MF_BYPOSITION)
        out.append((bool(st & win32con.MF_CHECKED), bool(st & win32con.MF_GRAYED)))
    return out


def _popup_windows() -> list[int]:
    found: list[int] = []

    def cb(hwnd: int, _lparam) -> bool:
        if win32gui.IsWindowVisible(hwnd) and win32gui.GetClassName(hwnd) == "#32768":
            found.append(hwnd)
        return True

    win32gui.EnumWindows(cb, None)
    return found


def _wait_popup_window(timeout: float, exclude: set[int] | None = None) -> int | None:
    exclude = exclude or set()
    deadline = time.perf_counter() + timeout
    while time.perf_counter() < deadline:
        for hwnd in _popup_windows():
            if hwnd not in exclude and win32gui.IsWindow(hwnd):
                return hwnd
        time.sleep(0.05)
    return None


def _post_menu_key(hwnd: int, vk: int) -> None:
    scan = _USER32.MapVirtualKeyW(vk, 0)
    try:
        win32gui.PostMessage(hwnd, win32con.WM_KEYDOWN, vk, 1 | (scan << 16))
    except win32gui.error:
        return
    time.sleep(0.04)
    try:
        # Menu may already be closed/destroyed by the keydown above — ignore.
        win32gui.PostMessage(hwnd, win32con.WM_KEYUP, vk, 1 | (scan << 16) | (3 << 30))
    except win32gui.error:
        pass


def _dismiss_any_popup() -> None:
    for hwnd in _popup_windows():
        _post_menu_key(hwnd, 0x1B)


def main() -> int:
    title = "pywing menu update smoke"
    menu = Menu(
        items=(
            MenuItem(
                "view",
                "View",
                submenu=Menu(
                    (
                        MenuItem("wrap", "Word Wrap", action="show", checked=True),
                        MenuItem("save", "Save", action="show"),
                        MenuItem("toggle", "Toggle via Python", action=_toggle_wrap),
                    )
                ),
            ),
        )
    )

    def find_hwnd() -> int | None:
        found: list[int] = []

        def cb(hwnd: int, _lparam) -> bool:
            if win32gui.IsWindowVisible(hwnd) and win32gui.GetWindowText(hwnd) == title:
                found.append(hwnd)
            return True

        win32gui.EnumWindows(cb, None)
        return found[0] if found else None

    def controller() -> None:
        try:
            deadline = time.perf_counter() + 15
            while time.perf_counter() < deadline and (not RESULT["js"] or not find_hwnd()):
                time.sleep(0.1)
            hwnd = find_hwnd()
            assert hwnd is not None, f"window not found: {RESULT}"
            assert RESULT["js"] == [True, True, False], f"unexpected JS replies: {RESULT['js']}"
            time.sleep(0.4)
            sub = win32gui.GetSubMenu(win32gui.GetMenu(hwnd), 0)
            states = _menu_states(sub)
            assert states == [(False, False), (False, True), (False, False)], f"after JS updates got {states}"

            cmd_toggle = win32gui.GetMenuItemID(sub, 2)
            win32gui.SendMessage(hwnd, win32con.WM_COMMAND, cmd_toggle, 0)
            time.sleep(0.6)
            states2 = _menu_states(sub)
            assert states2 == [(True, False), (False, False), (False, False)], f"after UI menu action got {states2}"
            assert RESULT["toggle_called"] == 1

            set_checked("wrap", False)
            set_enabled("wrap", False)
            time.sleep(0.4)
            states3 = _menu_states(sub)
            assert states3 == [(False, True), (False, False), (False, False)], f"after worker thread got {states3}"

            # Context popup 1: CSS x/y position + select 2nd enabled item ("rename").
            emit("popup-go", {"stage": "select"})
            popup_hwnd = _wait_popup_window(10.0)
            assert popup_hwnd is not None, "select popup #32768 did not appear"
            left, top = win32gui.GetWindowRect(popup_hwnd)[:2]
            exp_x, exp_y = client_css_to_screen(hwnd, 140, 90)
            assert abs(left - exp_x) < 45 and abs(top - exp_y) < 45, (
                f"popup position ({left},{top}) far from expected ({exp_x},{exp_y})"
            )
            for vk in (0x28, 0x28, 0x0D):  # Down, Down (skips separator), Return
                _post_menu_key(popup_hwnd, vk)
                time.sleep(0.2)
            deadline = time.perf_counter() + 10.0
            while time.perf_counter() < deadline and "select" not in RESULT["popup"]:
                time.sleep(0.05)
            assert RESULT["popup"].get("select") == "rename", f"unexpected select result: {RESULT['popup']}"

            # Context popup 2: default cursor position + Esc dismissal -> null.
            emit("popup-go", {"stage": "cancel"})
            cancel_hwnd = _wait_popup_window(10.0, exclude={popup_hwnd})
            assert cancel_hwnd is not None, "cancel popup #32768 did not appear"
            for _attempt in range(3):
                if "cancel" in RESULT["popup"]:
                    break
                _post_menu_key(cancel_hwnd, 0x1B)  # VK_ESCAPE
                time.sleep(0.3)
            deadline = time.perf_counter() + 10.0
            while time.perf_counter() < deadline and "cancel" not in RESULT["popup"]:
                time.sleep(0.05)
            assert "cancel" in RESULT["popup"] and RESULT["popup"]["cancel"] is None, (
                f"unexpected cancel result: {RESULT['popup']}"
            )

            RESULT["passed"] = True
            RESULT["error"] = ""
        except Exception as exc:  # noqa: BLE001 - reported in JSON summary
            RESULT["error"] = str(exc)
            _dismiss_any_popup()
            time.sleep(0.3)
        finally:
            get_window().quit()

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        p = Path(tmp)
        (p / "index.html").write_text(
            """<html><body><h1>menu runtime smoke</h1><script>
function run() {
  if (!window.pywing) { setTimeout(run, 40); return; }
  Promise.all([
    pywing.menu_set_checked({ item_id: "wrap", checked: false }),
    pywing.menu_set_enabled({ item_id: "save", enabled: false }),
    pywing.menu_set_checked({ item_id: "nope", checked: true })
  ]).then(([r1, r2, r3]) => pywing._smoke_menu_js_done({ r1, r2, r3 }))
    .catch(() => pywing._smoke_menu_js_done({ r1: false, r2: false, r3: true }));
  if (window.pywing.listen) {
    window.pywing.listen("popup-go", (ev) => {
      const p = ev && ev.payload !== undefined ? ev.payload : ev;
      const stage = p.stage;
      const opts = stage === "select" ? { x: 140, y: 90 } : {};
      const items = [
        { id: "copy", label: "Copy", accelerator: "Ctrl+C" },
        null,
        { id: "rename", label: "Rename", checked: true },
        { id: "disabled", label: "Disabled", enabled: false }
      ];
      pywing.menu_popup({ items, ...opts }).then((picked) => {
        pywing._smoke_popup_result({ stage, picked: picked });
      });
    });
  }
}
run();
</script></body></html>""",
            encoding="utf-8",
        )
        app = App(
            title=title,
            width=640,
            height=420,
            url="pywing://localhost/",
            base_dir=p,
            menu=menu,
            splash=False,
        )
        app.frontend_dist = p
        threading.Thread(target=controller, daemon=True).start()
        watchdog = threading.Timer(45.0, lambda: get_window().quit())
        watchdog.daemon = True
        watchdog.start()
        app.run()
        watchdog.cancel()

    print(json.dumps(RESULT))
    return 0 if RESULT.get("passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())
