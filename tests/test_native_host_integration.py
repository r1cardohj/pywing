from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import psutil
import pytest
from click.testing import CliRunner

from pywing.automation_client import list_instances, send_request
from pywing.testing import launch

ROOT = Path(__file__).resolve().parent.parent
HOST_EXE = ROOT / "native" / "build" / "host" / "pywing_host.exe"
COUNTER_PROJECT = ROOT / "examples" / "native-counter"
SHOWCASE_PROJECT = ROOT / "examples" / "native-showcase"
NATIVE_HOST_CLASS = "PywingNativeHostWindow"

pytestmark = pytest.mark.skipif(
    sys.platform != "win32", reason="C++ native host runs on Windows"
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


def _slider_track_ref(app: Any, label_prefix: str = "滑块值：") -> str:
    raw = app._call("snapshot", {"full": True, "interactive": False})
    entries = raw["entries"]
    app.snapshot()  # populate driver ref table for this session
    label_entry = next(
        entry for entry in entries if str(entry["text"]).startswith(label_prefix)
    )
    candidates = [
        entry
        for entry in entries
        if entry.get("parent") == label_entry["parent"]
        and entry["role"] == "group"
        and abs(float(entry["bounds"]["height"]) - 20.0) < 2.0
        and float(entry["bounds"]["width"]) > 200.0
    ]
    assert candidates, "slider track node not found in snapshot entries"
    return str(candidates[0]["ref"])


def _textbox_ref(snapshot_text: str) -> str:
    for line in snapshot_text.splitlines():
        if "[textbox]" in line:
            return line.strip().split()[0]
    raise AssertionError(f"no textbox in snapshot:\n{snapshot_text[:2000]}")


def _scroll_y_value(text: str) -> int:
    # e.g. "scroll_y = 279872 DIP（双向同步）"
    return int(text.split("=")[1].split()[0])


def test_pyw_build_and_dev_imports_have_no_pywin32_dependency() -> None:
    code = (
        "import sys, pywing.host.context, pywing.host.backend, "
        "pywing.host.window_ops, pywing.host.services, pywing.host.app_runner; "
        "bad = [m for m in sys.modules if m in {'win32gui', 'win32api', 'win32con', "
        "'win32clipboard', 'pythoncom'} or m.startswith('pyobjc')]; "
        "assert not bad, bad"
    )
    subprocess.run([sys.executable, "-c", code], check=True, timeout=30)


def test_host_exe_counter_click_window_and_screenshot(
    host_exe: Path, tmp_path: Path
) -> None:
    with launch(
        executable=host_exe,
        args=["--path", str(COUNTER_PROJECT.resolve())],
        startup_timeout=30.0,
    ) as app:
        wins = app.windows()
        assert len(wins) == 1
        info = wins[0]
        assert info["title"] == "pywing flex counter"
        assert info["label"] == "main"
        assert info["visible"] is True
        assert info["bounds"]["width"] > 300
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
        assert _window_class_name(int(info["id"])) == NATIVE_HOST_CLASS

        snap = app.snapshot()
        assert "Flex Counter" in snap and "Count 0" in snap
        assert "[textbox]" not in snap  # counter has no TextInput; fill tested on showcase
        inc_ref = app.find_ref("Increment")
        app.click(inc_ref)
        assert "Count 1" in app.snapshot()
        app.click("@e" + inc_ref.lstrip("@e"))
        assert "Count 2" in app.snapshot()
        app.click("Reset")
        assert "Count 0" in app.snapshot()

        shot = app.screenshot(tmp_path / "counter-exe.png")
        assert shot.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
        assert shot.stat().st_size > 1000


def test_host_exe_showcase_features_and_automation_methods(
    host_exe: Path, tmp_path: Path
) -> None:
    with launch(
        executable=host_exe,
        args=["--path", str(SHOWCASE_PROJECT.resolve())],
        startup_timeout=35.0,
    ) as app:
        assert "pywing Native UI" in app.windows()[0]["title"]
        snap = app.snapshot()
        assert "pywing Native UI 新能力演示" in snap
        assert len(snap.splitlines()) < 400

        # Theme toggle dark <-> light labels and pixels.
        light_shot = app.screenshot(tmp_path / "theme-light.png")
        app.click("切到深色主题")
        assert "切到浅色主题" in app.snapshot()
        dark_shot = app.screenshot(tmp_path / "theme-dark.png")
        assert dark_shot.read_bytes() != light_shot.read_bytes()
        app.click("切到浅色主题")
        assert "切到深色主题" in app.snapshot()

        # VirtualList 10k rows windowing, scroll-to-bottom, and wheel.
        app.click("滚到底部")
        bottom_text = app.text("scroll_y =")
        assert _scroll_y_value(bottom_text) == 279872
        bottom_snap = app.snapshot()
        assert "虚拟列表项 #10000" in bottom_snap
        assert len(bottom_snap.splitlines()) < 400

        app.click("回到顶部")
        assert _scroll_y_value(app.text("scroll_y =")) == 0
        row_selector = "虚拟列表项 #1"
        app.wheel(row_selector, dx=0, dy=120, settle=True)
        assert _scroll_y_value(app.text("scroll_y =")) > 0
        app.click("回到顶部")

        # Anchored dropdown opens and selects Alpha.
        app.click("展开浮层菜单")
        open_menu_snap = app.snapshot()
        assert "Alpha · 点击选择" in open_menu_snap
        app.click("Alpha · 点击选择")
        assert app.text("已选择：") == "已选择：Alpha"
        assert "Beta · 覆盖" not in app.snapshot()

        # Modal opens with auto-focused second textbox; Escape closes & restores focus.
        app.click("打开 Modal")
        modal_snap = app.snapshot()
        assert "Overlay Modal" in modal_snap
        assert modal_snap.count("[textbox]") == 2
        focused_lines = [
            line for line in modal_snap.splitlines() if "[focused]" in line
        ]
        assert len(focused_lines) == 1 and "textbox" in focused_lines[0]
        app.key("Escape")
        closed_snap = app.snapshot()
        assert "Overlay Modal" not in closed_snap
        assert closed_snap.count("[textbox]") == 1
        restored = [
            line for line in closed_snap.splitlines() if "打开 Modal" in line
        ]
        assert restored and any("[focused]" in line for line in restored)

        # Slider: hover does not change value, drag pointer capture changes it.
        assert "滑块值：32%" in app.text("滑块值：")
        app.hover("滑块值：")
        assert "滑块值：32%" in app.text("滑块值：")
        track_ref = _slider_track_ref(app)
        app.drag(track_ref, dx=100, dy=0, settle=True)
        assert "滑块值：82%" in app.text("滑块值：")
        app.key("Left", selector=track_ref)
        assert "滑块值：77%" in app.text("滑块值：")

        # fill / key / type / text on TextInput.
        tb_ref = _textbox_ref(app.snapshot())
        app.fill(tb_ref, "host 填充文本")
        assert app.text(tb_ref) == "host 填充文本"
        app.key("Ctrl+A", selector=tb_ref)
        app.type_text("typed on host")
        assert app.text(tb_ref) == "typed on host"


def test_direct_app_run_uses_cpp_host_and_screenshot_parity(
    host_exe: Path, tmp_path: Path
) -> None:
    exe_shot: bytes
    direct_shot: bytes

    with launch(
        executable=host_exe,
        args=["--path", str(COUNTER_PROJECT.resolve())],
        startup_timeout=30.0,
    ) as exe_app:
        assert _window_class_name(int(exe_app.windows()[0]["id"])) == NATIVE_HOST_CLASS
        exe_app.hover()  # neutralize hover state before comparing first light frame
        exe_shot = exe_app.screenshot(tmp_path / "exe-first.png").read_bytes()

    with launch(COUNTER_PROJECT, startup_timeout=30.0) as direct_app:
        assert _window_class_name(int(direct_app.windows()[0]["id"])) == NATIVE_HOST_CLASS
        direct_app.hover()  # neutralize hover state before comparing first light frame
        direct_shot = direct_app.screenshot(tmp_path / "direct-first.png").read_bytes()
        assert direct_shot == exe_shot
        direct_app.click("Increment")
        assert "Count 1" in direct_app.snapshot()


class _DevDriver:
    def __init__(self, instance: dict[str, Any], session: str = "e2e") -> None:
        self.instance = instance
        self.session = session

    def call(self, method: str, params: dict[str, Any] | None = None) -> Any:
        payload = dict(params or {})
        payload.setdefault("session", self.session)
        payload.setdefault("timeout", 20.0)
        return send_request(self.instance, method, payload, timeout=25.0)

    def snapshot(self) -> str:
        return str(self.call("snapshot")["text"])

    def text(self, selector: str) -> str:
        return str(self.call("text", {"selector": selector})["value"])

    def windows(self) -> list[dict[str, Any]]:
        return list(self.call("windows") or [])

    def close_window(self) -> None:
        wins = self.windows()
        assert wins
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.PostMessageW(ctypes.c_void_p(int(wins[0]["id"])), 0x0010, 0, 0)


def _start_pyw_dev(
    project_root: Path, runtime_dir: Path
) -> tuple[subprocess.Popen[bytes], dict[str, Any]]:
    pyw_exe = Path(sys.executable).parent / "pyw.exe"
    cmd = (
        [str(pyw_exe)]
        if pyw_exe.is_file()
        else [sys.executable, "-m", "pywing.cli"]
    ) + ["dev", "--path", str(project_root)]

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
        instance = _wait_for_automation(proc, runtime_dir)
        return proc, instance
    except Exception:
        _kill_tree(proc)
        raise


def _wait_for_automation(
    proc: subprocess.Popen[bytes], runtime_dir: Path, timeout: float = 45.0
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    last_err = ""
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            out, err = proc.communicate(timeout=2)
            raise RuntimeError(
                f"pyw dev exited early ({proc.returncode}): "
                f"{(out or b'')[-1500:]!r} {(err or b'')[-1500:]!r}"
            )
        instances = list_instances(root=runtime_dir, timeout=0.5)
        for inst in instances:
            try:
                snap = send_request(
                    inst,
                    "snapshot",
                    {"session": "e2e", "timeout": 5.0},
                    timeout=8.0,
                )
                if snap.get("text"):
                    return inst
            except Exception as exc:  # noqa: BLE001 — retry while starting up
                last_err = str(exc)
        time.sleep(0.25)
    raise TimeoutError(f"pyw dev automation did not become ready: {last_err}")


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


def test_pyw_dev_default_showcase_end_to_end(tmp_path: Path) -> None:
    runtime_dir = tmp_path / "runtime"
    runtime_dir.mkdir()
    proc, instance = _start_pyw_dev(SHOWCASE_PROJECT.resolve(), runtime_dir)
    try:
        # pyw dev spawns pywing_host.exe as a child process, not an in-process Python UI.
        assert int(instance["pid"]) != proc.pid
        assert psutil.Process(int(instance["pid"])).name().lower() == "pywing_host.exe"

        drv = _DevDriver(instance)
        from pywing.devprotocol import hwnd_path

        hwnd_file = hwnd_path(SHOWCASE_PROJECT)
        assert hwnd_file.is_file(), "PYWING_DEV=1 host did not write dev hwnd"
        assert int(hwnd_file.read_text(encoding="utf-8")) == int(drv.windows()[0]["id"])

        snap = drv.snapshot()
        assert "滚到底部" in snap
        tb = _textbox_ref(snap)
        drv.call("fill", {"selector": tb, "value": "dev 输入"})
        assert drv.text(tb) == "dev 输入"
        drv.call("key", {"selector": tb, "keys": ["Ctrl+A"]})
        drv.call("type", {"text": "replaced"})
        assert drv.text(tb) == "replaced"

        drv.call("hover", {"selector": "滑块值："})
        assert "滑块值：32%" in drv.text("滑块值：")

        drv.call("click", {"selector": "滚到底部", "settle": True})
        assert _scroll_y_value(drv.text("scroll_y =")) == 279872
        assert "虚拟列表项 #10000" in drv.snapshot()

        drv.call("click", {"selector": "展开浮层菜单", "settle": True})
        drv.call("click", {"selector": "Alpha · 点击选择", "settle": True})
        assert drv.text("已选择：") == "已选择：Alpha"

        drv.call("click", {"selector": "打开 Modal", "settle": True})
        assert drv.snapshot().count("[textbox]") == 2
        drv.call("key", {"keys": ["Escape"], "settle": True})
        after_modal = drv.snapshot()
        assert after_modal.count("[textbox]") == 1
        assert any(
            "打开 Modal" in line and "[focused]" in line
            for line in after_modal.splitlines()
        )

        # Drag slider track via its ref.
        raw = drv.call("snapshot", {"full": True, "interactive": False})
        label_entry = next(
            e for e in raw["entries"] if str(e["text"]).startswith("滑块值：")
        )
        track = next(
            e
            for e in raw["entries"]
            if e.get("parent") == label_entry["parent"]
            and e["role"] == "group"
            and abs(float(e["bounds"]["height"]) - 20.0) < 2.0
            and float(e["bounds"]["width"]) > 200.0
        )
        drv.call(
            "drag",
            {"selector": track["ref"], "dx": 60.0, "dy": 0.0, "settle": True},
        )
        assert "滑块值：62%" in drv.text("滑块值：")

        shot_path = tmp_path / "dev-showcase.png"
        shot_res = drv.call("screenshot", {"path": str(shot_path)})
        assert int(shot_res["size"]) > 1000

        drv.close_window()
        proc.communicate(timeout=25)
        assert proc.returncode == 0
    finally:
        _kill_tree(proc)


def test_pyw_dev_no_reload_and_reload_on_py_change(tmp_path: Path) -> None:
    app_dir = tmp_path / "counter-app"
    (app_dir / "src-pywing").mkdir(parents=True)
    shutil.copy2(COUNTER_PROJECT / "pywing.toml", app_dir / "pywing.toml")
    main_py = app_dir / "src-pywing" / "main.py"
    shutil.copy2(COUNTER_PROJECT / "src-pywing" / "main.py", main_py)

    # --no-reload: single-shot C++ host process without watcher loop.
    pyw_exe = Path(sys.executable).parent / "pyw.exe"
    base_cmd = [str(pyw_exe)] if pyw_exe.is_file() else [sys.executable, "-m", "pywing.cli"]
    runtime_noreload = tmp_path / "runtime-noreload"
    runtime_noreload.mkdir()
    env = dict(os.environ)
    env["PYWING_AUTOMATION_HOME"] = str(runtime_noreload)
    proc_noreload = subprocess.Popen(
        [*base_cmd, "dev", "--path", str(app_dir), "--no-reload"],
        cwd=str(tmp_path),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        inst_nr = _wait_for_automation(proc_noreload, runtime_noreload)
        assert psutil.Process(int(inst_nr["pid"])).name().lower() == "pywing_host.exe"
        drv = _DevDriver(inst_nr)
        drv.call("click", {"selector": "Increment", "settle": True})
        assert "Count 1" in drv.snapshot()
        drv.close_window()
        proc_noreload.communicate(timeout=20)
        assert proc_noreload.returncode == 0
    finally:
        _kill_tree(proc_noreload)
    time.sleep(0.5)

    # Default (--reload): .py edit restarts the C++ host exe.
    runtime_reload = tmp_path / "runtime-reload"
    runtime_reload.mkdir()
    env["PYWING_AUTOMATION_HOME"] = str(runtime_reload)
    proc_reload = subprocess.Popen(
        [*base_cmd, "dev", "--path", str(app_dir)],
        cwd=str(tmp_path),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        inst1 = _wait_for_automation(proc_reload, runtime_reload)
        pid1 = int(inst1["pid"])
        marker = tmp_path / "loaded.txt"
        updated = (
            main_py.read_text(encoding="utf-8").replace(
                "count = Signal(0)",
                f"open({str(marker)!r}, 'w').write('loaded')\ncount = Signal(0)",
                1,
            )
        )
        main_py.write_text(updated, encoding="utf-8")
        deadline = time.monotonic() + 25.0
        pid2: int | None = None
        while time.monotonic() < deadline:
            time.sleep(0.3)
            insts = [
                i
                for i in list_instances(root=runtime_reload, timeout=0.5)
                if int(i["pid"]) != pid1
            ]
            if insts and marker.exists():
                pid2 = int(insts[0]["pid"])
                break
        assert pid2 is not None and pid2 != pid1
        inst2 = next(
            i
            for i in list_instances(root=runtime_reload, timeout=0.5)
            if int(i["pid"]) == pid2
        )
        drv2 = _DevDriver(inst2)
        assert "Count 0" in drv2.snapshot()
        drv2.close_window()
        proc_reload.communicate(timeout=25)
        assert proc_reload.returncode == 0
    finally:
        _kill_tree(proc_reload)


def test_pyw_build_packages_cpp_host_and_runs_packaged_app(
    tmp_path: Path,
) -> None:
    from pywing.cli import main

    app_src = tmp_path / "counter-src"
    (app_src / "src-pywing").mkdir(parents=True)
    shutil.copy2(COUNTER_PROJECT / "pywing.toml", app_src / "pywing.toml")
    shutil.copy2(
        COUNTER_PROJECT / "src-pywing" / "main.py",
        app_src / "src-pywing" / "main.py",
    )

    result = CliRunner().invoke(
        main, ["build", "--path", str(app_src), "--no-types"]
    )
    assert result.exit_code == 0, result.output

    dist_dir = app_src / "dist"
    bundles = [
        p
        for p in dist_dir.iterdir()
        if p.is_dir() and list(p.glob("*.exe")) and (p / "app" / "pywing.toml").is_file()
    ]
    assert len(bundles) == 1, f"unexpected bundle layout: {list(dist_dir.iterdir())}"
    bundle = bundles[0]
    assert not (bundle / "pywing_host.exe").exists()
    project_name_exes = list(bundle.glob("*.exe"))
    assert len(project_name_exes) == 1
    host = project_name_exes[0]
    assert (bundle / "runtime" / "python312.dll").is_file()
    assert not (bundle / "python312.dll").exists()
    assert (bundle / "app" / "pywing.toml").is_file()
    host_pkg_dir = bundle / "app" / "site-packages" / "pywing" / "host"
    assert (host_pkg_dir / "app_runner.pyc").is_file() or (
        host_pkg_dir / "app_runner.py"
    ).is_file()

    # Packaged exe defaults --path to bundled app dir; automation only with opt-in.
    with launch(
        executable=host,
        env={"PYWING_AUTOMATION": "1"},
        startup_timeout=45.0,
    ) as app:
        assert "Count 0" in app.snapshot()
        app.click("Increment")
        assert "Count 1" in app.snapshot()

    automation_home = tmp_path / "bare-automation-home"
    automation_home.mkdir()
    bare_env = dict(os.environ)
    bare_env.pop("PYWING_DEV", None)
    bare_env.pop("PYWING_AUTOMATION", None)
    bare_env["PYWING_AUTOMATION_HOME"] = str(automation_home)
    proc = subprocess.Popen(
        [str(host)],
        cwd=str(bundle),
        env=bare_env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        time.sleep(3.0)
        assert proc.poll() is None, "packaged host exited unexpectedly when launched bare"
        assert list(automation_home.glob("*.json")) == []
    finally:
        proc.terminate()
        proc.wait(timeout=10)
