"""Capture the native splash window before WebView2 finishes attaching."""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

import win32gui
from PIL import ImageGrab

ROOT = Path(__file__).resolve().parents[2]
BENCH = ROOT / "scripts" / "bench"
OUT = ROOT / "scripts" / "bench" / "splash.png"

CODE = """
from pywing import App, SplashOptions
app = App(
    title="pywing splash",
    width=640,
    height=400,
    url="pywing://localhost/",
    base_dir=r"%s",
    background="#eef3ef",
    splash=SplashOptions(
        text="pywing hello",
        subtitle="Starting pywing…",
        animation=r"%s",
        animation_fps=12,
    ),
)
app.run()
""" % (BENCH, ROOT / "examples" / "hello" / "public" / "splash.gif")


def find_window(title: str) -> int:
    found: list[int] = []

    def _enum(hwnd: int, _) -> bool:
        if win32gui.IsWindowVisible(hwnd) and win32gui.GetWindowText(hwnd) == title:
            found.append(hwnd)
        return True

    win32gui.EnumWindows(_enum, None)
    return found[0] if found else 0


def main() -> int:
    if "--exe" in sys.argv:
        # Packaged hello: proves splash assets survive fastbuild bundling.
        cmd = [
            str(
                ROOT
                / "examples"
                / "hello"
                / "dist"
                / "pywing-hello-fast"
                / "pywing-hello.exe"
            )
        ]
        title = "pywing hello"
    else:
        cmd = [sys.executable, "-c", CODE]
        title = "pywing splash"
    proc = subprocess.Popen(cmd, cwd=str(BENCH))
    try:
        hwnd = 0
        deadline = time.time() + 20
        while time.time() < deadline:
            hwnd = find_window(title)
            if hwnd:
                break
            time.sleep(0.02)
        if not hwnd:
            print("no window")
            return 1

        # Raise our window so the capture cannot include other apps' content.
        import win32con

        win32gui.SetWindowPos(
            hwnd,
            win32con.HWND_TOPMOST,
            0,
            0,
            0,
            0,
            win32con.SWP_NOMOVE | win32con.SWP_NOSIZE,
        )
        try:
            win32gui.SetForegroundWindow(hwnd)
        except Exception:
            pass  # foreground stealing is often denied; TOPMOST is enough
        time.sleep(0.15)

        # Screenshot only the pywing window, never the rest of the screen.
        rect = win32gui.GetWindowRect(hwnd)
        image = ImageGrab.grab(bbox=rect)
        image.save(OUT)
        print(f"saved {OUT} ({image.size[0]}x{image.size[1]})")

        # A second capture a few frames later proves the GIF is animating.
        time.sleep(0.35)
        second = ImageGrab.grab(bbox=rect)
        second_path = OUT.with_name("splash2.png")
        second.save(second_path)
        changed = sum(
            1
            for a, b in zip(
                image.convert("RGB").getdata(),
                second.convert("RGB").getdata(),
                strict=True,
            )
            if a != b
        )
        print(f"saved {second_path}; pixels changed between frames: {changed}")
        return 0
    finally:
        proc.kill()


if __name__ == "__main__":
    raise SystemExit(main())
