from __future__ import annotations

import ctypes
import shutil
import sys
import time
from pathlib import Path
from typing import Any

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows-only")

ROOT = Path(__file__).resolve().parents[1]
ICON_PATH = ROOT / "examples" / "window-demo" / "src" / "icon.ico"


def _win32():
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.IsWindow.argtypes = [wintypes.HWND]
    user32.IsWindow.restype = wintypes.BOOL
    user32.PostMessageW.argtypes = [
        wintypes.HWND,
        wintypes.UINT,
        wintypes.WPARAM,
        wintypes.LPARAM,
    ]
    user32.PostMessageW.restype = wintypes.BOOL
    user32.SendMessageW.argtypes = [
        wintypes.HWND,
        wintypes.UINT,
        wintypes.WPARAM,
        wintypes.LPARAM,
    ]
    user32.SendMessageW.restype = ctypes.c_ssize_t
    return user32


def _is_window(hwnd: int) -> bool:
    return bool(_win32().IsWindow(int(hwnd)))


def _wm_get_icon(hwnd: int, icon_type: int) -> int:
    return int(_win32().SendMessageW(int(hwnd), 0x007F, int(icon_type), 0))


def _close_hwnd(hwnd: int) -> None:
    _win32().PostMessageW(int(hwnd), 0x0010, 1, 0)


def _wait_for(predicate, *, timeout: float = 12.0, interval: float = 0.1) -> Any:
    deadline = time.monotonic() + timeout
    last_exc: Exception | None = None
    while time.monotonic() < deadline:
        try:
            value = predicate()
            if value:
                return value
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
        time.sleep(interval)
    detail = f" (last error: {last_exc})" if last_exc else ""
    raise AssertionError(f"condition not met within {timeout:.1f}s{detail}")


def _kill_tree(proc: Any) -> None:
    import psutil

    try:
        root = psutil.Process(proc.pid)
        procs = [*root.children(recursive=True), root]
        for p in procs:
            try:
                p.kill()
            except psutil.NoSuchProcess:
                pass
        for p in procs:
            try:
                p.wait(timeout=5)
            except Exception:  # noqa: BLE001
                pass
    except Exception:  # noqa: BLE001
        if proc.poll() is None:
            proc.kill()


def _finish_session(app: Any) -> None:
    proc = app._proc
    app.close()
    try:
        if proc is not None and proc.poll() is None:
            _kill_tree(proc)
            proc.wait(timeout=10)
    finally:
        if app._work_dir is not None:
            shutil.rmtree(app.temp_dir, ignore_errors=True)


@pytest.fixture(scope="module")
def host_exe() -> Path:
    from pywing.host.launcher import ensure_host_exe

    exe = ensure_host_exe(build=False)
    assert exe.is_file()
    return exe


def test_controller_open_forwards_content(monkeypatch) -> None:
    from pywing.host import window_ops as ops
    from pywing.platforms.capabilities import NotSupportedError
    from pywing.ui.view import NativeView

    monkeypatch.setattr(ops, "_IsWindow", lambda hwnd: True)
    captured: list[dict[str, Any]] = []

    def on_open(kwargs: dict[str, Any]) -> int:
        captured.append(kwargs)
        return 9001

    ctrl = ops.HostWindowController(hwnd=100, label="main", on_open=on_open)
    view = NativeView(lambda: None)  # type: ignore[arg-type]
    assert ctrl.open(title="Sub", content=view) == 9001
    assert captured[0]["content"] is view
    assert ctrl.open(title="Plain") == 9001
    assert captured[1]["content"] is None

    bare = ops.HostWindowController(hwnd=100, label="main")
    with pytest.raises(NotSupportedError, match="additional windows"):
        bare.open(title="Sub")
    with pytest.raises(NotSupportedError, match="additional windows"):
        bare.open(title="Sub", content=view)


def test_controller_set_icon_loads_and_sends(monkeypatch, tmp_path: Path) -> None:
    from pywing.host import window_ops as ops

    icon_file = tmp_path / "app.ico"
    icon_file.write_bytes(ICON_PATH.read_bytes())
    monkeypatch.setattr(ops, "_IsWindow", lambda hwnd: True)
    loaded: list[tuple[str, int, int]] = []
    sent: list[tuple[int, int, int, int]] = []
    handles = iter([10001, 20002])

    monkeypatch.setattr(
        ops,
        "_LoadImageW",
        lambda inst, path, kind, w, h, flags: (loaded.append((path, w, h)) or next(handles)),
    )
    monkeypatch.setattr(
        ops,
        "_SendMessageW",
        lambda hwnd, msg, wp, lp: (sent.append((hwnd, msg, wp, lp)) or 0),
    )

    ctrl = ops.HostWindowController(hwnd=555, label="main")
    ctrl.window_states[777] = {"label": "sub", "icon": None}
    ctrl.set_icon(str(icon_file), window=777)
    assert ctrl.get_info(window=777)["icon"] == str(icon_file)
    assert len(loaded) == 2
    assert all(p == str(icon_file.resolve()) for p, _, _ in loaded)
    assert sent == [
        (777, ops.WM_SETICON, ops.ICON_SMALL, 10001),
        (777, ops.WM_SETICON, ops.ICON_BIG, 20002),
    ]
    assert ctrl._icon_handles == [10001, 20002]

    ctrl.set_icon(str(tmp_path / "missing.ico"), window=777)
    assert len(sent) == 2


WEBVIEW_MAIN_PY = '''
from __future__ import annotations

from pathlib import Path

from pywing import App, Button, Column, NativeView, Signal, Text, command
from pywing.window_api import get_window

ROOT = Path(__file__).resolve().parents[1]
ICON = r"{icon_path}"


@command
def open_native_child(label: str = "native-child", title: str = "Native Child Title", icon: str = "") -> int:
    count = Signal(0)

    def tree():
        return Column(
            Text("Native Child Title"),
            Text(count.map(lambda v: f"Child Count {{v}}")),
            Button("Child Add", on_click=lambda: count.update(lambda v: v + 1)),
            Button("Quit All", on_click=lambda: get_window().quit()),
            padding=24,
            gap=14,
            width="fill",
            height="fill",
        )

    return int(get_window().open(
        label=label or None,
        title=title,
        width=560,
        height=440,
        icon=icon or ICON or None,
        content=NativeView(tree),
    ))


@command
def close_native_window(target: int) -> str:
    get_window().close(window=int(target), force=True)
    return "ok"


@command
def native_exec_js(target: int) -> str:
    try:
        get_window().execute_js("1+1", window=int(target))
    except Exception as exc:
        return type(exc).__name__
    return "unexpected-ok"


app = App(
    base_dir=ROOT,
    title="WV Main",
    width=820,
    height=600,
    url="pywing://localhost/",
    splash=False,
)

if __name__ == "__main__":
    app.run()
'''


WEBVIEW_INDEX_HTML = """<!doctype html>
<html lang="en">
<head><meta charset="utf-8" /><title>WV Main</title></head>
<body>
  <h1>Web Main Ready</h1>
  <button id="open-native" type="button">Open Native</button>
  <div id="child-id"></div>
  <script>
    window.__lastChild = null;
    document.getElementById('open-native').addEventListener('click', async () => {
      const hwnd = await window.pywing.invoke('open_native_child', {
        label: 'native-child', title: 'Native Child Title'
      });
      window.__lastChild = hwnd;
      document.getElementById('child-id').textContent = String(hwnd);
    });
  </script>
</body>
</html>
"""


NATIVE_MAIN_PY = '''
from __future__ import annotations

from pywing import App, Button, Column, NativeView, Signal, Text
from pywing.window_api import get_window

main_count = Signal(0)
opened_count = Signal(0)


def build_sub_tree(box: dict[str, int], title: str):
    sub_count = Signal(0)

    def tree():
        return Column(
            Text(title),
            Text(sub_count.map(lambda v: f"Sub Count {v}")),
            Button("Sub Add", on_click=lambda: sub_count.update(lambda v: v + 1)),
            Button("Close Sub", on_click=lambda: get_window().close(window=box["hwnd"], force=True)),
            Button("Quit App", on_click=lambda: get_window().quit()),
            padding=24,
            gap=14,
            width="fill",
            height="fill",
        )
    return tree


def open_sub(title: str = "Sub Native Window") -> int:
    box: dict[str, int] = {}
    view = NativeView(build_sub_tree(box, title))
    hwnd = int(get_window().open_window(title=title, width=560, height=440, content=view))
    box["hwnd"] = hwnd
    opened_count.update(lambda n: n + 1)
    return hwnd


def main_tree():
    return Column(
        Text("Main Native Root"),
        Text(main_count.map(lambda v: f"Main Count {v}")),
        Button("Main Inc", on_click=lambda: main_count.update(lambda v: v + 1)),
        Button("Open Native Sub", on_click=lambda: open_sub()),
        Text(opened_count.map(lambda n: f"Opened {n}")),
        padding=24,
        gap=14,
        width="fill",
        height="fill",
    )


if __name__ == "__main__":
    App(
        title="Native Main Root Title",
        width=780,
        height=560,
        content=NativeView(main_tree),
        splash=False,
    ).run()
'''


def _write_webview_project(root: Path) -> Path:
    proj = root / "wv-app"
    (proj / "src-pywing").mkdir(parents=True)
    (proj / "src").mkdir(parents=True)
    (proj / "pywing.toml").write_text(
        '[app]\nname = "wv-native-child"\nentry = "src-pywing/main.py"\n'
        'title = "WV Main"\nwidth = 820\nheight = 600\nurl = "pywing://localhost/"\n'
        '[build]\nfrontend_dir = "src"\nfrontend_dist = "src"\n',
        encoding="utf-8",
    )
    (proj / "src-pywing" / "main.py").write_text(
        WEBVIEW_MAIN_PY.format(icon_path=str(ICON_PATH).replace("\\", "/")),
        encoding="utf-8",
    )
    (proj / "src" / "index.html").write_text(WEBVIEW_INDEX_HTML, encoding="utf-8")
    return proj


def _write_native_project(root: Path) -> Path:
    proj = root / "native-app"
    (proj / "src-pywing").mkdir(parents=True)
    (proj / "src").mkdir(parents=True)
    (proj / "pywing.toml").write_text(
        '[app]\nname = "native-child-app"\nui = "native"\nentry = "src-pywing/main.py"\n'
        'title = "Native Main Root Title"\nwidth = 780\nheight = 560\nurl = "about:blank"\n'
        '[build]\nfrontend_dir = "src"\nfrontend_dist = "src"\n',
        encoding="utf-8",
    )
    (proj / "src-pywing" / "main.py").write_text(NATIVE_MAIN_PY, encoding="utf-8")
    return proj


def test_webview_primary_opens_native_child_and_close_orders(
    host_exe: Path, tmp_path: Path
) -> None:
    from pywing.testing import launch

    proj = _write_webview_project(tmp_path)
    app = launch(
        executable=host_exe,
        args=["--path", str(proj)],
        manage_process=False,
        startup_timeout=45.0,
        command_timeout=20.0,
        session="native-child-a",
    )
    try:
        app.start()
        app.wait_for("#open-native", timeout=25.0)
        assert app.eval("1 + 2") == 3
        assert "Web Main Ready" in app.snapshot()
        main_hwnd = int(app.windows()[0]["id"])

        app.click("#open-native")
        app.wait_until("window.__lastChild > 0", timeout=15.0)
        child1 = int(app.eval("window.__lastChild") or 0)
        assert child1 and child1 != main_hwnd and _is_window(child1)

        wins = _wait_for(lambda: len(app.windows()) == 2 and app.windows())
        by_label = {w["label"]: w for w in wins}
        assert by_label["native-child"]["id"] == child1
        child_info = by_label["native-child"]
        assert child_info["title"] == "Native Child Title"
        assert child_info["icon"] and Path(child_info["icon"]) == ICON_PATH
        for key in (
            "min_size",
            "max_size",
            "theme",
            "icon",
            "fullscreen",
            "decorations",
            "resizable",
        ):
            assert key in child_info
        # WM_SETICON applied real icons to the native child window.
        assert _wm_get_icon(child1, 0) != 0 or _wm_get_icon(child1, 1) != 0

        snap1 = _wait_for(
            lambda: (lambda s: s if "Native Child Title" in s and "Child Count 0" in s else None)(
                app.snapshot(window=child1)
            )
        )
        assert "Child Add" in snap1
        app.click("Child Add", window=child1)
        _wait_for(lambda: "Child Count 1" in app.snapshot(window=child1) or None)
        assert "Web Main Ready" in app.snapshot()
        app.eval(
            f"window.pywing.invoke('native_exec_js', {{target: {child1}}})"
            ".then(v => { window.__execRes = v; })"
        )
        assert _wait_for(lambda: app.eval("window.__execRes") or None) == "NotSupportedError"

        app.eval(
            "window.pywing.invoke('open_native_child', {label: 'native-child-2', title: 'Second Native Child'})"
            ".then(v => { window.__child2 = v; })"
        )
        child2 = int(_wait_for(lambda: int(app.eval("window.__child2") or 0) or None, timeout=15.0))
        _wait_for(lambda: len(app.windows()) == 3 or None)
        assert child2 != child1 and _is_window(child2)
        app.click("Child Add", window=child2)
        _wait_for(lambda: "Child Count 1" in app.snapshot(window=child2) or None)
        assert "Child Count 1" in app.snapshot(window=child1)
        app.click("Child Add", window=child1)
        _wait_for(lambda: "Child Count 2" in app.snapshot(window=child1) or None)
        assert "Child Count 1" in app.snapshot(window=child2)

        shot = app.screenshot(tmp_path / "native-child.png", window=child1)
        assert shot.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")

        # Close first child via WindowController.close: primary and second child survive.
        app.eval(f"window.pywing.invoke('close_native_window', {{target: {child1}}})")
        _wait_for(lambda: not _is_window(child1))
        _wait_for(lambda: len(app.windows()) == 2 and all(w["id"] != child1 for w in app.windows()) or None)
        assert app.eval("6 * 7") == 42

        # Close primary WebView while native child stays open: session keeps running.
        _close_hwnd(main_hwnd)
        _wait_for(lambda: not _is_window(main_hwnd))
        assert app.process.poll() is None
        assert app.snapshot(window=child2)
        app.click("Child Add", window=child2)
        _wait_for(lambda: "Child Count 2" in app.snapshot(window=child2) or None)

        # Quit from the native child button closes everything with exit code 0.
        try:
            app.click("Quit All", settle=False, window=child2)
        except Exception:  # noqa: BLE001 — app exits during click
            pass
        rc = app.process.wait(timeout=25.0)
        assert rc == 0
    finally:
        _finish_session(app)


def test_native_primary_opens_native_children_and_close_orders(
    host_exe: Path, tmp_path: Path
) -> None:
    from pywing.testing import launch

    proj = _write_native_project(tmp_path)
    app = launch(
        executable=host_exe,
        args=["--path", str(proj)],
        manage_process=False,
        startup_timeout=45.0,
        command_timeout=20.0,
        session="native-child-b",
    )
    try:
        app.start()
        main_hwnd = int(app.windows()[0]["id"])
        _wait_for(lambda: "Main Count 0" in app.snapshot(window=main_hwnd) or None)

        app.click("Open Native Sub", window=main_hwnd)
        wins = _wait_for(lambda: len(app.windows()) == 2 and app.windows())
        child1 = next(int(w["id"]) for w in wins if int(w["id"]) != main_hwnd)
        assert child1 != main_hwnd and _is_window(child1)
        assert "Sub Native Window" in app.snapshot(window=child1)

        app.click("Sub Add", window=child1)
        _wait_for(lambda: "Sub Count 1" in app.snapshot(window=child1) or None)
        assert "Main Count 0" in app.snapshot(window=main_hwnd)

        app.click("Main Inc", window=main_hwnd)
        _wait_for(lambda: "Main Count 1" in app.snapshot(window=main_hwnd) or None)
        assert "Sub Count 1" in app.snapshot(window=child1)

        try:
            app.click("Close Sub", settle=False, window=child1)
        except Exception:  # noqa: BLE001 — window closes before reply
            pass
        _wait_for(lambda: not _is_window(child1))
        _wait_for(lambda: len(app.windows()) == 1 and app.windows()[0]["id"] == main_hwnd or None)

        app.click("Main Inc", window=main_hwnd)
        _wait_for(lambda: "Main Count 2" in app.snapshot(window=main_hwnd) or None)

        # Open another child and close the primary native window first.
        app.click("Open Native Sub", window=main_hwnd)
        child2 = _wait_for(
            lambda: next(
                (int(w["id"]) for w in app.windows() if int(w["id"]) != main_hwnd),
                None,
            )
        )
        _wait_for(lambda: "Sub Count 0" in app.snapshot(window=child2) or None)
        _close_hwnd(main_hwnd)
        _wait_for(lambda: not _is_window(main_hwnd))
        assert app.process.poll() is None
        app.click("Sub Add", window=child2)
        _wait_for(lambda: "Sub Count 1" in app.snapshot(window=child2) or None)

        try:
            app.click("Quit App", settle=False, window=child2)
        except Exception:  # noqa: BLE001 — app exits during click
            pass
        rc = app.process.wait(timeout=25.0)
        assert rc == 0
    finally:
        _finish_session(app)
