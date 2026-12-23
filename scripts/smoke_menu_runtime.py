"""Windows GUI smoke for runtime menu updates (set_checked / set_enabled).

Exercises real Win32 HMENU state transitions via three caller paths:
1. Frontend IPC ``menu_set_checked`` / ``menu_set_enabled`` commands.
2. Python ``pywing.menu.set_checked`` / ``set_enabled`` from a native menu action
   callback running on the UI thread (must run inline, never deadlock).
3. Python calls from a background worker thread (marshalled to the UI thread).
"""

from __future__ import annotations

import json
import sys
import tempfile
import threading
import time
from pathlib import Path

import win32con
import win32gui

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from pywing import App, Menu, MenuItem, command, get_window  # noqa: E402
from pywing.menu import set_checked, set_enabled  # noqa: E402

RESULT: dict[str, object] = {
    "js": None,
    "toggle_called": 0,
    "passed": False,
    "error": "timeout",
}


@command(name="_smoke_menu_js_done")
def _js_done(r1: bool = False, r2: bool = False, r3: bool = True) -> str:
    RESULT["js"] = [r1, r2, r3]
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

            RESULT["passed"] = True
            RESULT["error"] = ""
        except Exception as exc:  # noqa: BLE001 - reported in JSON summary
            RESULT["error"] = str(exc)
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
        watchdog = threading.Timer(30.0, lambda: get_window().quit())
        watchdog.daemon = True
        watchdog.start()
        app.run()
        watchdog.cancel()

    print(json.dumps(RESULT))
    return 0 if RESULT.get("passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())
