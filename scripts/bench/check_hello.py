"""Verify the packaged hello example: window appears, native menu exists."""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

import psutil
import win32gui

EXE = (
    Path(__file__).resolve().parents[2]
    / "examples"
    / "hello"
    / "dist"
    / "pywing-hello-fast"
    / "pywing-hello.exe"
)
if "--exe" in sys.argv:
    EXE = Path(sys.argv[sys.argv.index("--exe") + 1]).resolve()


def find_hello_window() -> int:
    found: list[int] = []

    def _enum(hwnd: int, _) -> bool:
        if win32gui.IsWindowVisible(hwnd) and win32gui.GetWindowText(hwnd) == "pywing hello":
            found.append(hwnd)
        return True

    win32gui.EnumWindows(_enum, None)
    return found[0] if found else 0


def has_webview_child(hwnd: int) -> bool:
    """WebView2 hosts a Chrome_WidgetWin_* child window inside the app window."""
    found: list[int] = []

    def _enum(child: int, _) -> bool:
        if win32gui.GetClassName(child).startswith("Chrome_WidgetWin"):
            found.append(child)
        return True

    win32gui.EnumChildWindows(hwnd, _enum, None)
    return bool(found)


def main() -> int:
    proc = subprocess.Popen([str(EXE)])
    ps = psutil.Process(proc.pid)
    try:
        hwnd = 0
        deadline = time.time() + 30
        while time.time() < deadline:
            hwnd = find_hello_window()
            if hwnd:
                break
            time.sleep(0.2)
        if not hwnd:
            print("FAIL: hello window never appeared")
            return 1

        # Wait for WebView2 to attach; a fresh exe's first run can be slow
        # (AV scan), so poll instead of assuming a fixed delay is enough.
        # Child-window detection is more reliable than the process tree:
        # instances sharing a user-data dir reuse the same browser process.
        webview_ready = False
        deadline = time.time() + 20
        while time.time() < deadline:
            if has_webview_child(hwnd):
                webview_ready = True
                break
            time.sleep(0.5)
        menu = win32gui.GetMenu(hwnd)
        print(f"window hwnd={hwnd}")
        print(f"native menu handle={menu} ({'present' if menu else 'MISSING'})")
        print(f"webview attached={webview_ready}")
        ok = bool(menu) and webview_ready
        print("PASS" if ok else "FAIL")
        return 0 if ok else 1
    finally:
        for p in [ps, *ps.children(recursive=True)]:
            try:
                p.kill()
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass


if __name__ == "__main__":
    raise SystemExit(main())
