"""Verify the packaged hello example: window appears, native menu exists."""

from __future__ import annotations

import subprocess
import time
from pathlib import Path

import psutil
import win32gui

EXE = Path(__file__).resolve().parents[2] / "examples" / "hello" / "dist" / "pyw-hello-onefile.exe"


def find_hello_window() -> int:
    found: list[int] = []

    def _enum(hwnd: int, _) -> bool:
        if win32gui.IsWindowVisible(hwnd) and win32gui.GetWindowText(hwnd) == "pyw hello":
            found.append(hwnd)
        return True

    win32gui.EnumWindows(_enum, None)
    return found[0] if found else 0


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
        webviews = []
        deadline = time.time() + 20
        while time.time() < deadline:
            webviews = [p for p in ps.children(recursive=True) if "webview" in p.name().lower()]
            if webviews:
                break
            time.sleep(0.5)
        menu = win32gui.GetMenu(hwnd)
        print(f"window hwnd={hwnd}")
        print(f"native menu handle={menu} ({'present' if menu else 'MISSING'})")
        print(f"webview child processes={len(webviews)}")
        ok = bool(menu) and bool(webviews)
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
