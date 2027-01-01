from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import psutil
import pytest
from click.testing import CliRunner

from pywing.automation_client import list_instances, send_request
from pywing.host.webview_backend import HostWebviewBackend
from pywing.platforms.capabilities import NotSupportedError
from pywing.testing import launch

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = ROOT / "examples" / "webview-host"
HOST_CLASS = "PywingNativeHostWindow"

pytestmark = pytest.mark.skipif(
    sys.platform != "win32", reason="C++ WebView host runs on Windows"
)


@pytest.fixture(scope="module")
def host_exe() -> Path:
    from pywing.host.launcher import ensure_host_exe

    exe = ensure_host_exe()
    assert exe.is_file()
    return exe


def _window_class_name(hwnd: int) -> str:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    buf = ctypes.create_unicode_buffer(256)
    length = user32.GetClassNameW(ctypes.c_void_p(hwnd), buf, len(buf))
    return buf[:length]


def _copy_example(tmp_path: Path) -> Path:
    dst = tmp_path / "webview-app"
    shutil.copytree(EXAMPLE, dst, ignore=shutil.ignore_patterns("dist", "__pycache__"))
    return dst


def _start_pyw_dev(
    project_root: Path, runtime_dir: Path, *, extra: list[str] | None = None
) -> tuple[subprocess.Popen[bytes], dict[str, Any]]:
    pyw_exe = Path(sys.executable).parent / "pyw.exe"
    cmd = (
        [str(pyw_exe)]
        if pyw_exe.is_file()
        else [sys.executable, "-m", "pywing.cli"]
    ) + ["dev", "--path", str(project_root), *(extra or [])]

    env = dict(os.environ)
    env["PYWING_AUTOMATION_HOME"] = str(runtime_dir)
    env["PYTHONIOENCODING"] = "utf-8"
    proc = subprocess.Popen(
        cmd,
        cwd=str(ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        deadline = time.monotonic() + 45.0
        last_err = ""
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                out, err = proc.communicate(timeout=2)
                raise RuntimeError(
                    f"pyw dev exited early ({proc.returncode}): "
                    f"{(out or b'')[-1500:]!r} {(err or b'')[-1500:]!r}"
                )
            for inst in list_instances(root=runtime_dir, timeout=0.5):
                try:
                    snap = send_request(
                        inst,
                        "snapshot",
                        {"session": "e2e", "timeout": 5.0},
                        timeout=8.0,
                    )
                    if snap.get("text"):
                        return proc, inst
                except Exception as exc:  # noqa: BLE001
                    last_err = str(exc)
            time.sleep(0.25)
        raise TimeoutError(f"pyw dev automation did not become ready: {last_err}")
    except Exception:
        _kill_tree(proc)
        raise


def _kill_tree(proc: subprocess.Popen[bytes]) -> None:
    if proc.poll() is None:
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            pass


def _close_dev_window(instance: dict[str, Any]) -> None:
    wins = send_request(instance, "windows", {}, timeout=5)
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.PostMessageW.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.c_size_t,
        ctypes.c_ssize_t,
    ]
    user32.PostMessageW(ctypes.c_void_p(int(wins[0]["id"])), 0x0010, 0, 0)


def test_pywing_metadata_has_no_pywin32_runtime_dependency() -> None:
    import tomllib

    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert not any(
        "pywin32" in dep.lower() for dep in data["project"]["dependencies"]
    )


def test_webview_host_exe_bridge_automation_and_screenshot(
    host_exe: Path, tmp_path: Path
) -> None:
    with launch(
        executable=host_exe,
        args=["--path", str(EXAMPLE.resolve())],
        startup_timeout=35.0,
    ) as app:
        wins = app.windows()
        assert len(wins) == 1
        info = wins[0]
        assert info["title"] == "pywing WebView host"
        assert info["label"] == "main"
        assert info["visible"] is True
        assert _window_class_name(int(info["id"])) == HOST_CLASS
        for key in (
            "id",
            "label",
            "title",
            "bounds",
            "visible",
            "focused",
            "minimized",
            "maximized",
            "fullscreen",
            "decorations",
            "resizable",
            "always_on_top",
            "theme",
            "min_size",
            "max_size",
            "icon",
        ):
            assert key in info

        assert app.eval("1 + 2") == 3
        assert app.eval("typeof window.pywing === 'object'") is True
        assert app.eval("location.href") == "pywing://localhost/"
        # Full JS bridge invoke -> Python command -> postMessage reply round trip.
        assert app.eval("window.pywing.invoke('add', {a: 20, b: 22})") == 42

        snap = app.snapshot()
        assert "Greet" in snap and "textField" in snap
        app.fill("#name", "Ada")
        assert app.text("#name") == "Ada"
        app.click("#go")
        assert app.text("#result") == "Hello, Ada!"

        app.fill("#name", "")
        app.type_text("Grace")
        assert app.text("#name") == "Grace"
        app.key("Enter", selector="#name")
        assert app.text("#result") == "Hello, Grace!"

        shot = app.screenshot(tmp_path / "webview-host.png")
        assert shot.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
        assert shot.stat().st_size > 1000


def test_direct_app_run_webview_uses_cpp_host() -> None:
    with launch(EXAMPLE.resolve(), startup_timeout=35.0) as app:
        info = app.windows()[0]
        assert _window_class_name(int(info["id"])) == HOST_CLASS
        assert app.eval("window.pywing.invoke('add', {a: 7, b: 8})") == 15
        app.fill("#name", "Direct")
        app.click("#go")
        assert app.text("#result") == "Hello, Direct!"


def test_pyw_dev_default_webview_host_and_automation(tmp_path: Path) -> None:
    from pywing.devprotocol import hwnd_path

    runtime_dir = tmp_path / "runtime"
    runtime_dir.mkdir()
    proc, instance = _start_pyw_dev(EXAMPLE.resolve(), runtime_dir)
    try:
        assert int(instance["pid"]) != proc.pid
        assert (
            psutil.Process(int(instance["pid"])).name().lower()
            == "pywing_host.exe"
        )
        hwnd_file = hwnd_path(EXAMPLE.resolve())
        assert hwnd_file.is_file()

        result = send_request(
            instance,
            "eval",
            {"expr": "window.pywing.invoke('add', {a: 3, b: 4})", "session": "e2e"},
            timeout=15,
        )
        assert result["result"] == 7
        send_request(
            instance, "fill", {"selector": "#name", "value": "Dev"}, timeout=15
        )
        send_request(
            instance, "click", {"selector": "#go"}, timeout=15
        )
        text = send_request(
            instance, "text", {"selector": "#result"}, timeout=15
        )
        assert text["value"] == "Hello, Dev!"

        _close_dev_window(instance)
        proc.communicate(timeout=25)
        assert proc.returncode == 0
    finally:
        _kill_tree(proc)
        from pywing.devprotocol import clear_dev_state

        clear_dev_state(EXAMPLE.resolve())


def test_pyw_build_packages_webview_host_and_packaged_exe_runs(
    tmp_path: Path,
) -> None:
    from pywing.cli import main

    app_src = _copy_example(tmp_path)
    result = CliRunner().invoke(
        main, ["build", "--path", str(app_src), "--no-types", "--skip-frontend"]
    )
    assert result.exit_code == 0, result.output

    bundles = [
        p
        for p in (app_src / "dist").iterdir()
        if p.is_dir()
        and list(p.glob("*.exe"))
        and (p / "app" / "pywing.toml").is_file()
    ]
    assert len(bundles) == 1, result.output
    bundle = bundles[0]
    project_exes = list(bundle.glob("*.exe"))
    assert len(project_exes) == 1
    host = project_exes[0]
    assert not (bundle / "pywing_host.exe").exists()
    assert (bundle / "runtime" / "python312.dll").is_file()
    assert not (bundle / "python312.dll").exists()
    assert (bundle / "WebView2Loader.dll").is_file()
    site = bundle / "app" / "site-packages"
    assert not (site / "pywin32").exists()

    with launch(
        executable=host,
        env={"PYWING_AUTOMATION": "1"},
        startup_timeout=45.0,
    ) as app:
        assert app.eval("window.pywing.invoke('add', {a: 40, b: 2})") == 42
        app.fill("#name", "Packaged")
        app.click("#go")
        assert app.text("#result") == "Hello, Packaged!"

    automation_home = tmp_path / "bare-automation"
    automation_home.mkdir()
    bare_env = dict(os.environ)
    bare_env.pop("PYWING_DEV", None)
    bare_env.pop("PYWING_AUTOMATION", None)
    bare_env["PYWING_AUTOMATION_HOME"] = str(automation_home)
    proc = subprocess.Popen(
        [str(host)], cwd=str(bundle), env=bare_env
    )
    try:
        time.sleep(3.0)
        assert proc.poll() is None
        assert list(automation_home.glob("*.json")) == []
    finally:
        proc.terminate()
        proc.wait(timeout=10)


def test_host_window_controller_webview_ops_and_unsupported_exports() -> None:
    from pywing.host.context import PN_E_UNSUPPORTED
    from pywing.host.window_ops import HostWindowController

    class _FakeWebview:
        def __init__(self) -> None:
            self.scripts: list[str] = []

        def execute_script(self, script: str) -> None:
            self.scripts.append(script)

        def document_uri(self) -> str:
            return "pywing://localhost/current"

        def capture_preview(self, path: str, *, wait_timeout: float) -> str:
            Path(path).write_bytes(b"png")
            return path

    fake = _FakeWebview()
    controller = HostWindowController(
        hwnd=12345, label="main", webview=fake
    )
    controller._is_alive = lambda hwnd: hwnd == 12345  # type: ignore[method-assign]
    controller.execute_js("1+1")
    assert fake.scripts == ["1+1"]
    assert controller.document_uri() == "pywing://localhost/current"
    assert controller.get_info()["label"] == "main"

    class _UnsupportedWebview:
        def set_zoom(self, zoom: float) -> None:
            backend = HostWebviewBackend.__new__(HostWebviewBackend)
            backend._closed = False
            backend.host_ptr = 1

            class _D:
                def pn_host_webview_set_zoom(self, *args):
                    return PN_E_UNSUPPORTED

            backend.dll = _D()
            backend.set_zoom(zoom)

        def show_devtools(self) -> None:
            raise NotSupportedError("WebView show_devtools is not supported")

    ctrl2 = HostWindowController(
        hwnd=12345, label="main", webview=_UnsupportedWebview()
    )
    ctrl2._is_alive = lambda hwnd: hwnd == 12345  # type: ignore[method-assign]
    with pytest.raises(NotSupportedError):
        ctrl2.set_zoom(1.25)
    with pytest.raises(NotSupportedError):
        ctrl2.show_devtools()
    with pytest.raises(NotSupportedError, match="additional windows"):
        ctrl2.open(title="second")
    with pytest.raises(NotSupportedError, match="additional windows"):
        ctrl2.open_window(title="second")


def test_webview_backend_document_uri_frees_host_string() -> None:
    raw = ctypes.create_string_buffer(b"pywing://localhost/index.html")
    freed: list[int] = []

    class _Dll:
        def pn_host_webview_document_uri(self, host, out_ptr):
            ctypes.cast(out_ptr, ctypes.POINTER(ctypes.c_void_p))[0] = (
                ctypes.addressof(raw)
            )
            return 0

        def pn_host_free_string(self, host, ptr):
            freed.append(ptr.value if hasattr(ptr, "value") else int(ptr))

    backend = HostWebviewBackend.__new__(HostWebviewBackend)
    backend.hwnd = 1
    backend.host_ptr = 5
    backend.dll = _Dll()
    backend._closed = False
    backend._created = True
    assert backend.document_uri() == "pywing://localhost/index.html"
    assert freed == [ctypes.addressof(raw)]


def test_host_webview_backend_drains_sync_events_first_and_releases_batch() -> None:
    import pywing.host.context as ctx
    from pywing.events import EarlyEventBuffer

    events = [
        ctx.PnHostWebEvent(type=3, text=b"pywing://localhost/", request_id=0),
        ctx.PnHostWebEvent(
            type=2, text=b"pywing://localhost/next", request_id=11
        ),
        ctx.PnHostWebEvent(
            type=5, text=b"pywing://localhost/app.js", request_id=12
        ),
    ]
    arr = (ctx.PnHostWebEvent * 3)(*events)
    batch_obj = ctx.PnHostWebEventBatch(events=arr, count=3)
    calls: list[str] = []

    class _Dll:
        def pn_host_webview_take_events(self, host, out_ptr):
            ctypes.cast(out_ptr, ctypes.POINTER(ctypes.c_void_p))[0] = (
                ctypes.addressof(batch_obj)
            )
            return 3

        def pn_host_webview_release_events(self, host, batch):
            calls.append("release")

    backend = HostWebviewBackend.__new__(HostWebviewBackend)
    backend.hwnd = 1
    backend.host_ptr = 99
    backend.dll = _Dll()
    backend._closed = False
    backend._created = True
    backend.page_ready = False
    backend.bridge_js = ""
    backend.early_events = EarlyEventBuffer()
    seen: list[tuple[int, str]] = []

    def on_event(e):
        seen.append((e.type, e.text))
        calls.append(f"h{e.type}")

    backend.on_event = on_event
    n = backend.drain_events()
    assert n == 3
    assert seen[0] == (2, "pywing://localhost/next")
    assert seen[1] == (5, "pywing://localhost/app.js")
    assert seen[2] == (3, "pywing://localhost/")
    assert calls[0] == "release"


def test_launcher_webview_dev_starts_vite_and_exports_dev_url(
    monkeypatch, tmp_path: Path
) -> None:
    from pywing.host import launcher
    from pywing.project import load_project

    (tmp_path / "src-pywing").mkdir()
    entry = tmp_path / "src-pywing" / "main.py"
    entry.write_text("app = object()\n", encoding="utf-8")
    (tmp_path / "pywing.toml").write_text(
        '[app]\nname = "vite-web"\nui = "web"\nentry = "src-pywing/main.py"\n'
        '[build]\ndev_url = "http://127.0.0.1:5173"\n'
        'before_dev_command = "npm run dev"\nfrontend_dist = "src"\n',
        encoding="utf-8",
    )
    project = load_project(tmp_path)
    assert project.uses_dev_server

    vite_proc = SimpleNamespace(poll=lambda: None)
    stopped: list[Any] = []
    captured: dict[str, Any] = {}

    class _HostProc:
        returncode = 0

        def __init__(self, cmd, cwd, env):
            captured["cmd"] = cmd
            captured["cwd"] = cwd
            captured["env"] = env

        def poll(self):
            return 0

        def wait(self, timeout=None):
            return 0

    monkeypatch.setattr(
        "pywing.frontend.start_vite_dev",
        lambda proj, log=None: (vite_proc, "http://127.0.0.1:5173"),
    )
    monkeypatch.setattr(
        "pywing.frontend.stop_process", lambda p: stopped.append(p)
    )
    monkeypatch.setattr(launcher, "ensure_host_exe", lambda: tmp_path / "pywing_host.exe")
    monkeypatch.setattr(launcher.subprocess, "Popen", _HostProc)

    launcher.run_native_dev(project, reload=False, log=lambda _m: None)
    assert captured["cmd"][1:] == ["--path", str(tmp_path.resolve())]
    assert captured["env"]["PYWING_DEV"] == "1"
    assert captured["env"]["PYWING_DEV_URL"] == "http://127.0.0.1:5173"
    assert captured["env"]["PYWING_PROJECT_ROOT"] == str(tmp_path.resolve())
    assert stopped == [vite_proc]


@pytest.mark.skip(
    reason="Unsupported: C++ PnHost owns a single WebView2 controller; secondary windows (window.open / get_window().open) are not implemented in pywing_host.exe"
)
def test_webview_secondary_windows_unsupported_placeholder() -> None:
    pass


@pytest.mark.skip(
    reason="Unsupported: native/pywing_native.cpp has no pn_set_zoom or pn_show_devtools exports; pn_host_webview_set_zoom and pn_host_webview_show_devtools return PN_E_UNSUPPORTED"
)
def test_webview_set_zoom_and_show_devtools_unsupported_placeholder() -> None:
    pass


def test_close_to_tray_hides_primary_and_force_close_exits(
    tmp_path: Path, host_exe: Path
) -> None:
    app_dir = tmp_path / "close-tray-app"
    (app_dir / "src-pywing").mkdir(parents=True)
    (app_dir / "src").mkdir()
    (app_dir / "pywing.toml").write_text(
        '[app]\nname = "close-tray-test"\nentry = "src-pywing/main.py"\n'
        'title = "Close Tray Test"\nwidth = 520\nheight = 360\n'
        'url = "pywing://localhost/"\n'
        '[build]\nfrontend_dir = "src"\nfrontend_dist = "src"\n',
        encoding="utf-8",
    )
    (app_dir / "src" / "index.html").write_text(
        "<!doctype html><html><body><h1>close tray</h1></body></html>",
        encoding="utf-8",
    )
    (app_dir / "src-pywing" / "main.py").write_text(
        "from pywing import App\n"
        "if __name__ == '__main__':\n"
        "    App(url='pywing://localhost/', title='Close Tray Test', close_to_tray=True, splash=False).run()\n",
        encoding="utf-8",
    )
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    hwnd_ptr = lambda hwnd: ctypes.c_void_p(int(hwnd))  # noqa: E731
    with launch(
        executable=host_exe,
        args=["--path", str(app_dir)],
        env={"PYWING_AUTOMATION": "1"},
        startup_timeout=45.0,
    ) as app:
        hwnd = int(app.windows()[0]["id"])
        assert user32.IsWindow(hwnd_ptr(hwnd))
        assert user32.PostMessageW(hwnd_ptr(hwnd), 0x0010, 0, 0)
        deadline = time.monotonic() + 10.0
        while time.monotonic() < deadline:
            if user32.IsWindow(hwnd_ptr(hwnd)) and not user32.IsWindowVisible(
                hwnd_ptr(hwnd)
            ):
                break
            time.sleep(0.1)
        assert user32.IsWindow(hwnd_ptr(hwnd)), (
            "close-to-tray destroyed the primary window"
        )
        assert not user32.IsWindowVisible(hwnd_ptr(hwnd)), (
            "close-to-tray did not hide the window"
        )
        assert app.eval("1 + 1") == 2

        assert user32.PostMessageW(hwnd_ptr(hwnd), 0x0010, 1, 0)
        deadline = time.monotonic() + 10.0
        while time.monotonic() < deadline and user32.IsWindow(hwnd_ptr(hwnd)):
            time.sleep(0.1)
        assert not user32.IsWindow(hwnd_ptr(hwnd))
