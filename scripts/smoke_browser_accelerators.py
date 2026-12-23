"""Windows GUI smoke for browser accelerator defaults and opt-in override.

Runs three isolated child processes so keyboard verification never leaks
windows or state into a following case:

- ``default``: Ctrl+P/Ctrl+F/F3/Ctrl+R/F5/Ctrl+Shift+P reach DOM keydown without
  native reload, print dialog, or other extra top-level app windows.
- ``opt-in``: WindowOptions.browser_accelerator_keys=True restores native F5.
- ``debug``: App(debug=True) keeps browser accelerators enabled so F12 (or
  Ctrl+Shift+I) can still open WebView2 DevTools.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CASES = ("default", "opt-in", "debug")


def _run_case(case: str) -> int:
    import win32con
    import win32gui
    import win32process

    from pywing import App, command, get_window

    user32 = __import__("ctypes").windll.user32
    kernel32 = __import__("ctypes").windll.kernel32
    import ctypes

    class _Point(ctypes.Structure):
        _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

    user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
    user32.GetCursorPos.argtypes = [ctypes.POINTER(_Point)]

    result: dict[str, object] = {
        "case": case,
        "passed": False,
        "error": "timeout",
        "tokens": [],
        "keys": [],
        "active": "",
    }

    @command(name="_smoke_browser_ready")
    def _ready(token: str = "") -> str:
        tokens = result["tokens"]
        if isinstance(tokens, list):
            tokens.append(token)
        return "ok"

    @command(name="_smoke_browser_key")
    def _key(token: str = "", key: str = "") -> str:
        keys = result["keys"]
        if isinstance(keys, list):
            keys.append(key)
        return "ok"

    @command(name="_smoke_browser_state")
    def _state(token: str = "", active: str = "") -> str:
        result["active"] = active
        return "ok"

    def _frontend(directory: Path) -> Path:
        html = r"""<!doctype html>
<html><body style="margin:0;font:20px sans-serif;background:#fff;color:#222">
<input id="focus-target" style="position:fixed;left:20px;top:20px;width:320px;height:40px">
<h1 style="margin:80px 20px 0">pywing browser accelerator smoke</h1>
<script>
const token = Math.random().toString(36).slice(2) + Date.now().toString(36);
window.addEventListener("keydown", (event) => {
  if (["Control", "Shift", "Alt", "Meta"].includes(event.key)) return;
  const parts = [];
  if (event.ctrlKey) parts.push("Ctrl");
  if (event.shiftKey) parts.push("Shift");
  parts.push(event.key.toLowerCase());
  if (window.pywing && window.pywing._smoke_browser_key) {
    window.pywing._smoke_browser_key({ token, key: parts.join("+") }).catch(() => {});
  }
}, true);
function sendReady() {
  if (window.pywing && window.pywing._smoke_browser_ready) {
    window.pywing._smoke_browser_ready({ token }).catch(() => {});
  } else {
    setTimeout(sendReady, 50);
  }
}
sendReady();
function tick() {
  if (window.pywing && window.pywing._smoke_browser_state) {
    window.pywing._smoke_browser_state({
      token,
      active: document.activeElement ? document.activeElement.id : ""
    }).catch(() => {});
  }
  setTimeout(tick, 150);
}
tick();
</script></body></html>
"""
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "index.html").write_text(html, encoding="utf-8")
        return directory

    def _visible_top_windows() -> list[tuple[int, str, str]]:
        found: list[tuple[int, str, str]] = []

        def _cb(hwnd: int, _lparam) -> bool:
            if win32gui.IsWindowVisible(hwnd):
                found.append(
                    (
                        hwnd,
                        win32gui.GetWindowText(hwnd) or "",
                        win32gui.GetClassName(hwnd) or "",
                    )
                )
            return True

        win32gui.EnumWindows(_cb, None)
        return found

    def _visible_titled_windows() -> list[tuple[int, str]]:
        return [(w, t) for w, t, _cls in _visible_top_windows() if t]

    def _visible_pid_windows(pid: int) -> list[tuple[int, str]]:
        return [
            (w, t)
            for w, t in _visible_titled_windows()
            if win32process.GetWindowThreadProcessId(w)[1] == pid
        ]

    def _main_hwnd(pid: int, title: str) -> int | None:
        for hwnd, text in _visible_pid_windows(pid):
            if text == title and hwnd != win32gui.GetWindow(hwnd, win32con.GW_OWNER):
                return hwnd
        for hwnd, text in _visible_pid_windows(pid):
            if text == title:
                return hwnd
        return None

    def _focus(hwnd: int) -> None:
        children: list[tuple[int, str]] = []

        def _child_cb(child: int, _lparam) -> bool:
            children.append((child, win32gui.GetClassName(child)))
            return True

        win32gui.EnumChildWindows(hwnd, _child_cb, None)
        target = hwnd
        for class_name in ("Chrome_RenderWidgetHostHWND", "Chrome_WidgetWin_0"):
            match = next((c for c, cls in children if cls == class_name), None)
            if match is not None:
                target = match
                break

        fg = user32.GetForegroundWindow()
        fg_tid = win32process.GetWindowThreadProcessId(fg)[0] if fg else 0
        tid = win32process.GetWindowThreadProcessId(hwnd)[0]
        current = kernel32.GetCurrentThreadId()
        attached_fg = bool(fg_tid and fg_tid != current)
        user32.AttachThreadInput(current, tid, True)
        if attached_fg:
            user32.AttachThreadInput(current, fg_tid, True)
        try:
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
            win32gui.BringWindowToTop(hwnd)
            user32.SetActiveWindow(hwnd)
            try:
                win32gui.SetForegroundWindow(hwnd)
            except Exception:
                user32.SwitchToThisWindow(hwnd, True)
            try:
                user32.SetFocus(target)
            except Exception:
                pass
        finally:
            if attached_fg:
                user32.AttachThreadInput(current, fg_tid, False)
            user32.AttachThreadInput(current, tid, False)

    def _activate_dom_focus(hwnd: int) -> None:
        last_error = "focus target was not active"
        for _attempt in range(4):
            _focus(hwnd)
            if _wait_for(lambda: user32.GetForegroundWindow() == hwnd, 4.0):
                point = win32gui.ClientToScreen(hwnd, (100, 40))
                old = _Point()
                user32.GetCursorPos(ctypes.byref(old))
                try:
                    user32.SetCursorPos(point[0], point[1])
                    time.sleep(0.1)
                    user32.mouse_event(0x0002, 0, 0, 0, 0)  # LEFTDOWN
                    time.sleep(0.08)
                    user32.mouse_event(0x0004, 0, 0, 0, 0)  # LEFTUP
                finally:
                    user32.SetCursorPos(old.x, old.y)
                if _wait_for(
                    lambda: result.get("active") == "focus-target", 2.5
                ):
                    return
            last_error = (
                f"foreground={user32.GetForegroundWindow()} hwnd={hwnd} "
                f"active={result.get('active')!r}"
            )
        raise RuntimeError(f"DOM input focus not active ({last_error})")

    def _keybd(vk: int, down: bool) -> None:
        user32.keybd_event(vk, 0, 0 if down else 2, 0)
        time.sleep(0.035)

    def _focus_is_target(hwnd: int) -> bool:
        return user32.GetForegroundWindow() == hwnd

    def _press(hwnd: int, *, key_vk: int, ctrl: bool = False, shift: bool = False) -> None:
        if not _focus_is_target(hwnd):
            raise RuntimeError("refusing global key injection: target window is not foreground")
        if ctrl:
            _keybd(0x11, True)
        if shift:
            _keybd(0x10, True)
        _keybd(key_vk, True)
        _keybd(key_vk, False)
        if shift:
            _keybd(0x10, False)
        if ctrl:
            _keybd(0x11, False)
        time.sleep(0.12)

    def _wait_for(predicate, timeout: float) -> bool:
        deadline = time.perf_counter() + timeout
        while time.perf_counter() < deadline:
            if predicate():
                return True
            time.sleep(0.1)
        return predicate()

    with tempfile.TemporaryDirectory(
        prefix=f"pywing-accel-{case}-", ignore_cleanup_errors=True
    ) as tmp:
        frontend = _frontend(Path(tmp))
        title = f"pywing accel smoke {case}"
        debug = case == "debug"
        app = App(
            title=title,
            width=760,
            height=520,
            url="pywing://localhost/",
            base_dir=Path(tmp),
            debug=debug,
            splash=False,
        )
        app.frontend_dist = frontend
        if case == "opt-in":
            app.options = replace(
                app.options, browser_accelerator_keys=True
            )
        if case == "default" and app.options.browser_accelerator_keys is not False:
            raise RuntimeError("WindowOptions browser accelerators not default False")

        def _controller() -> None:
            passed = False
            error = "controller did not complete"
            try:
                if not _wait_for(lambda: bool(result["tokens"]), 15.0):
                    raise RuntimeError("webview never reported ready")
                hwnd = _main_hwnd(os.getpid(), title)
                if hwnd is None or not _wait_for(
                    lambda: _main_hwnd(os.getpid(), title) is not None, 5.0
                ):
                    raise RuntimeError("native window not found")
                hwnd = _main_hwnd(os.getpid(), title)
                assert hwnd is not None
                time.sleep(0.6)
                try:
                    _activate_dom_focus(hwnd)
                except Exception as exc:
                    raise RuntimeError(f"could not activate test window focus: {exc}") from exc
                baseline_all = {w for w, _ in _visible_titled_windows()}

                if case == "default":
                    for vk, ctrl, shift in (
                        (ord("P"), True, False),
                        (ord("F"), True, False),
                        (0x72, False, False),  # F3
                        (ord("R"), True, False),
                        (0x74, False, False),  # F5
                        (ord("P"), True, True),
                    ):
                        _press(hwnd, key_vk=vk, ctrl=ctrl, shift=shift)
                    expected = {
                        "ctrl+p", "ctrl+f", "f3", "ctrl+r", "f5", "ctrl+shift+p"
                    }
                    _wait_for(
                        lambda: expected.issubset(set(result["keys"])),
                        8.0,
                    )
                    time.sleep(2.0)
                    tokens = list(dict.fromkeys(result["tokens"]))
                    keys_seen = {key.lower() for key in result["keys"]}
                    all_now = _visible_titled_windows()
                    print_dialogs = [
                        t
                        for w, t in all_now
                        if w not in baseline_all
                        and (
                            "print" in t.lower()
                            or "打印" in t
                            or win32gui.GetClassName(w) == "#32770"
                        )
                    ]
                    if len(tokens) != 1:
                        raise RuntimeError(f"native reload detected: {tokens!r}")
                    missing = sorted(expected - keys_seen)
                    if missing:
                        raise RuntimeError(f"DOM keydown missing: {missing}; got {sorted(keys_seen)}")
                    if print_dialogs:
                        raise RuntimeError(f"print dialog opened: {print_dialogs}")
                    passed = True
                    error = ""

                elif case == "opt-in":
                    initial = result["tokens"][0]
                    _press(hwnd, key_vk=0x74)  # F5
                    if not _wait_for(
                        lambda: any(t != initial for t in result["tokens"]),
                        12.0,
                    ):
                        raise RuntimeError(
                            f"opt-in F5 did not reload page; tokens={result['tokens']!r}"
                        )
                    passed = True
                    error = ""

                else:  # debug
                    def _new_windows() -> list[tuple[int, str, str]]:
                        return [
                            (w, t, c)
                            for w, t, c in _visible_top_windows()
                            if w not in baseline_all and w != hwnd
                        ]

                    def _devtools_windows() -> list[tuple[int, str]]:
                        return [
                            (w, t)
                            for w, t, c in _new_windows()
                            if "devtools" in t.lower()
                            or c.startswith("Chrome_WidgetWin")
                        ]

                    _press(hwnd, key_vk=0x7B)  # F12
                    found = _wait_for(lambda: bool(_devtools_windows()), 8.0)
                    if not found:
                        _activate_dom_focus(hwnd)
                        _wait_for(
                            lambda: result.get("active") == "focus-target", 3.0
                        )
                        _press(hwnd, key_vk=ord("I"), ctrl=True, shift=True)
                        found = _wait_for(
                            lambda: bool(_devtools_windows()), 8.0
                        )
                    if not found:
                        raise RuntimeError(
                            f"DevTools shortcut did not open DevTools; "
                            f"new windows={_new_windows()}"
                        )
                    for dev_hwnd, _ in _devtools_windows():
                        win32gui.PostMessage(dev_hwnd, win32con.WM_CLOSE, 0, 0)
                    passed = True
                    error = ""
            except Exception as exc:  # noqa: BLE001 - reported in JSON
                error = str(exc)
            finally:
                result["passed"] = passed
                result["error"] = error
                time.sleep(0.3)
                try:
                    get_window().quit()
                except Exception:
                    pass

        import threading

        threading.Thread(target=_controller, daemon=True).start()
        watchdog = threading.Timer(45.0, lambda: get_window().quit())
        watchdog.daemon = True
        watchdog.start()
        app.run()
        watchdog.cancel()

    print(json.dumps(result, ensure_ascii=False))
    return 0 if result.get("passed") else 1


def main() -> int:
    if sys.platform != "win32":
        print("smoke_browser_accelerators.py requires Windows", file=sys.stderr)
        return 2
    if len(sys.argv) == 3 and sys.argv[1] == "--case":
        case = sys.argv[2]
        if case not in CASES:
            raise SystemExit(f"unknown case: {case}")
        return _run_case(case)

    failed = False
    for case in CASES:
        proc = subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve()), "--case", case],
            cwd=ROOT,
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        try:
            stdout, stderr = proc.communicate(timeout=60)
        except subprocess.TimeoutExpired:
            proc.kill()
            stdout, stderr = proc.communicate(timeout=10)
            print(f"[{case}] timed out", flush=True)
            failed = True
        out_text = stdout.decode("utf-8", errors="replace").strip()
        err_text = stderr.decode("utf-8", errors="replace").strip()
        if out_text:
            print(f"[{case}] {out_text}", flush=True)
        if err_text:
            print(f"[{case}] stderr: {err_text[-2000:]}", flush=True)
        if proc.returncode != 0:
            print(f"[{case}] FAILED (exit {proc.returncode})", flush=True)
            failed = True
        else:
            print(f"[{case}] OK", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
