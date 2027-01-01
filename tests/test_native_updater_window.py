from __future__ import annotations

import ctypes
import json
import os
import sys
import time
from pathlib import Path

import pytest

from pywing.e2e import launch
from pywing.host.launcher import ensure_host_exe

pytestmark = pytest.mark.skipif(
    sys.platform != "win32", reason="native updater window runs on Windows C++ host"
)

WM_CLOSE = 0x0010


def _child_windows(sess, exclude_title: str) -> list[dict]:
    return [w for w in sess.windows() if w["title"] != exclude_title]


def _write_cmd(work: Path, seq: int, payload: dict) -> None:
    tmp = work / f"cmd-{seq}.tmp"
    tmp.write_text(json.dumps({"seq": seq, "payload": payload}), encoding="utf-8")
    for _ in range(80):
        try:
            os.replace(tmp, work / "cmd.json")
            return
        except PermissionError:
            time.sleep(0.05)
    os.replace(tmp, work / "cmd.json")


def _wait_ack(work: Path, seq: int, timeout: float = 15.0) -> dict:
    ack = work / "ack.json"
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if ack.is_file():
                data = json.loads(ack.read_text(encoding="utf-8"))
                if data.get("seq") == seq:
                    return data
        except (json.JSONDecodeError, PermissionError):
            pass
        time.sleep(0.05)
    raise AssertionError(f"command {seq} not acknowledged")


def test_native_updater_window_from_native_main(tmp_path: Path) -> None:
    from pywing.update_manifest import generate_keypair

    _priv, pub = generate_keypair()
    app_dir = tmp_path / "native-main-app"
    (app_dir / "src-pywing").mkdir(parents=True)
    (app_dir / "pywing.toml").write_text(
        '[app]\nname = "upd-native-main"\nentry = "src-pywing/main.py"\n'
        'title = "Native Main Host"\nwidth = 720\nheight = 520\nui = "native"\n',
        encoding="utf-8",
    )
    (app_dir / "src-pywing" / "main.py").write_text(
        f'''
from pywing import App, Button, Column, NativeView, Text
from pywing.plugins.updater import updater
from pywing.ui import Signal

count = Signal(0)
u = updater(public_key={pub!r}, url="https://example.invalid/feed.json", auto_check=False, language="en", app_name="Demo App", version="1.0.0")
u._can_install = lambda: True
u._state = "up-to-date"

def open_upd():
    u.open_window(auto_check=False)

view = NativeView(Column(
    Text(count.map(lambda n: f"Main Count {{n}}")),
    Button("Open Updater", on_click=open_upd),
    Button("Main Inc", on_click=lambda: count.update(lambda n: n + 1)),
    padding=20,
    gap=10,
))
app = App(title="Native Main Host", content=view, width=720, height=520, splash=False, plugins=[u])
if __name__ == "__main__":
    app.run()
''',
        encoding="utf-8",
    )

    env = dict(os.environ)
    env.pop("PYWING_DEV", None)
    env["PYWING_HOST_PYTHON_HOME"] = sys.base_prefix
    env["PYWING_HOST_SITE_PACKAGES"] = str(Path(__file__).resolve().parents[1] / ".venv" / "Lib" / "site-packages")
    env["PYWING_UPDATER_DATA_DIR"] = str(tmp_path / "native-data")

    with launch(
        executable=ensure_host_exe(),
        args=["--path", str(app_dir)],
        env=env,
        startup_timeout=45.0,
    ) as sess:
        try:
            assert "Main Count 0" in sess.snapshot()
            sess.click("Open Updater", timeout=10.0)
            child_hwnd = None
            deadline = time.monotonic() + 15.0
            while time.monotonic() < deadline and child_hwnd is None:
                for w in sess.windows():
                    if w["title"] == "Software Update":
                        child_hwnd = int(w["id"])
                        break
                time.sleep(0.2)
            assert child_hwnd is not None, f"native updater not opened from native main: {sess.windows()}"
            deadline = time.monotonic() + 10.0
            while time.monotonic() < deadline and "up to date" not in sess.snapshot(window=child_hwnd):
                time.sleep(0.1)
            assert "up to date" in sess.snapshot(window=child_hwnd)
            class _ClientRect(ctypes.Structure):
                _fields_ = [
                    ("left", ctypes.c_long),
                    ("top", ctypes.c_long),
                    ("right", ctypes.c_long),
                    ("bottom", ctypes.c_long),
                ]

            cr = _ClientRect()
            ctypes.windll.user32.GetClientRect(ctypes.c_void_p(child_hwnd), ctypes.byref(cr))
            raw_snap = sess._call("snapshot", {"window": child_hwnd, "full": True})
            btn_bottom = max(
                float(e["bounds"]["y"]) + float(e["bounds"]["height"])
                for e in raw_snap["entries"]
                if e.get("role") == "button"
            )
            assert abs((cr.bottom - btn_bottom) - 22.0) < 4.0, (cr.bottom, btn_bottom)
            sess.click("OK", window=child_hwnd, timeout=10.0)
            deadline = time.monotonic() + 8.0
            user32 = ctypes.WinDLL("user32", use_last_error=True)
            while time.monotonic() < deadline and user32.IsWindow(ctypes.c_void_p(child_hwnd)):
                time.sleep(0.1)
            assert not user32.IsWindow(ctypes.c_void_p(child_hwnd))
            # Main native window still responsive.
            sess.click("Main Inc", window=int(next(w["id"] for w in sess.windows() if w["title"] == "Native Main Host")))
            deadline = time.monotonic() + 5.0
            main_hwnd = int(next(w["id"] for w in sess.windows() if w["title"] == "Native Main Host"))
            while time.monotonic() < deadline and "Main Count 1" not in sess.snapshot(window=main_hwnd):
                time.sleep(0.1)
            assert "Main Count 1" in sess.snapshot(window=main_hwnd)
        finally:
            pass
