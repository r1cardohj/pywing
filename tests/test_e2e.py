from __future__ import annotations

import os
from pathlib import Path

import pytest

from pywing.project import DEFAULT_TOML
from pywing.testing import E2ESession, E2ETimeoutError, launch

SIM_APP_SOURCE = r'''
from __future__ import annotations

import json
import os
import re
import threading
import time
import uuid
from pathlib import Path

from pywing.app import App
from pywing.commands import CommandRegistry
from pywing.platforms.capabilities import PlatformServices
from pywing.plugins.automation import AutomationPlugin
from pywing.window_api import install_window_controller

PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000a49444154789c6300010000000500010d0a2db40000000049454e44ae426082"
)

app = App(registry=CommandRegistry(), base_dir=Path.cwd(), title="Sim E2E App", plugins=[AutomationPlugin()])
app.prepare()

REF_MAP = {"@e1": "input", "@e2": "greet", "@e3": "count", "@e4": "greeting", "@e5": "keys"}


def resolve_kind(selector, win_id):
    s = str(selector or "")
    if s in REF_MAP:
        return REF_MAP[s]
    if s in ("#name", "input#name", "key=name"):
        return "input"
    if s in ("#greet", "button#greet"):
        return "greet"
    if s in ("#count", "button#count"):
        return "count"
    if s in ("#greeting", "#msg"):
        return "greeting"
    if s == "#keys":
        return "keys"
    raise ValueError(f"no element matches selector {s!r}")


class SimModel:
    def __init__(self, win_id, title):
        self.win_id = win_id
        self.title = title
        self.lock = threading.RLock()
        self.state = {
            "input": "world",
            "greeting": "Hello, nobody",
            "greet_clicks": 0,
            "keys": [],
        }

    def greeting_for(self, name):
        return f"Hello, {name}!"

    def entries(self):
        with self.lock:
            v = self.state["input"]
            g = self.state["greeting"]
            k = " ".join(self.state["keys"])
        return [
            {"ref": "@e1", "line": f'@e1 [textField] "Name" value="{v}" key=name', "indent": 0, "interactive": True},
            {"ref": "@e2", "line": '@e2 [button] "Greet"', "indent": 0, "interactive": True},
            {"ref": "@e3", "line": f'@e3 [button] "Clicks: {self.state["greet_clicks"]}"', "indent": 0, "interactive": True},
            {"ref": "@e4", "line": f'@e4 [text] "{g}"', "indent": 0, "interactive": False},
            {"ref": "@e5", "line": f'@e5 [button] "Keys: {k}"', "indent": 0, "interactive": True},
        ]

    def text_of(self, kind):
        with self.lock:
            if kind == "input":
                return self.state["input"]
            if kind == "greeting":
                return self.state["greeting"]
            if kind == "greet":
                return "Greet"
            if kind == "count":
                return f'Clicks: {self.state["greet_clicks"]}'
            return " ".join(self.state["keys"])


models = {1: SimModel(1, "Main Window"), 2: SimModel(2, "Second Window")}


class SimWinCtrl:
    def list_windows(self):
        return [
            {"id": 1, "label": "main", "title": "Main Window", "focused": True, "visible": True},
            {"id": 2, "label": "second", "title": "Second Window", "focused": False, "visible": True},
        ]

    def get_info(self, *, window=None):
        target = window if window is not None else "main"
        for w in self.list_windows():
            if w["id"] == target or w["label"] == target:
                return dict(w)
        raise RuntimeError(f"window not found: {window}")

    def execute_js(self, script, *, window=None):
        wid = int(self.get_info(window=window)["id"])
        model = models[wid]
        m = re.search(r"const __params = (\{.*?\});\nconst __reqId = (\"[^\"]+\");", script, re.S)
        assert m, "script missing __params/__reqId"
        req = json.loads(m.group(1))
        req_id = json.loads(m.group(2))
        action = req["action"]
        result = {}
        with model.lock:
            if action == "snapshot":
                result = {"entries": model.entries(), "title": model.title, "url": "pywing://localhost/"}
            elif action == "fill":
                kind = resolve_kind(req["selector"], wid)
                model.state[kind] = req["value"]
                result = {"ok": True, "entries": model.entries(), "title": model.title, "url": ""}
            elif action in ("click", "press"):
                kind = resolve_kind(req["selector"], wid)
                if kind == "greet":
                    model.state["greet_clicks"] += 1
                    name = model.state["input"]
                    clicks_at_schedule = model.state["greet_clicks"]
                    def delayed():
                        time.sleep(0.3)
                        with model.lock:
                            if model.state["greet_clicks"] == clicks_at_schedule:
                                model.state["greeting"] = model.greeting_for(name)
                    threading.Thread(target=delayed, daemon=True).start()
                result = {"ok": True, "entries": model.entries(), "title": model.title, "url": ""}
            elif action == "key":
                model.state["keys"].extend(req["keys"])
                result = {"ok": True, "entries": model.entries(), "title": model.title, "url": ""}
            elif action == "type":
                model.state["input"] += req["text"]
                result = {"ok": True, "entries": model.entries(), "title": model.title, "url": ""}
            elif action == "text":
                kind = resolve_kind(req["selector"], wid)
                result = {"value": model.text_of(kind)}
            elif action == "eval":
                expr = req["expr"]
                if expr == "greet_done":
                    result = {"result": model.state["greeting"] != "Hello, nobody"}
                elif expr == "self_quit":
                    def do_quit():
                        time.sleep(0.2)
                        app.plugins.shutdown()
                        os._exit(0)
                    threading.Thread(target=do_quit, daemon=True).start()
                    result = {"result": True}
                else:
                    result = {"result": eval(expr, {"__builtins__": {}}, {"title": model.title})}
            else:
                raise ValueError(action)

        if req.get("settle") and "entries" in result and action != "snapshot":
            pass
        app.router.handle_message({
            "id": uuid.uuid4().hex,
            "cmd": "plugin:automation|__reply",
            "args": {"request_id": req_id, "ok": True, "result": result, "error": None},
        })

    def screenshot(self, path, *, window=None):
        out = Path(path)
        def write_later():
            time.sleep(0.05)
            out.write_bytes(PNG)
        threading.Timer(0.05, lambda: out.write_bytes(PNG)).start()
        return str(out)


install_window_controller(SimWinCtrl())
ok = app.plugins.startup(app=app, registry=app.registry, base_dir=Path.cwd(), services=PlatformServices())
assert ok
print("SIM READY", flush=True)
try:
    while True:
        time.sleep(0.2)
except KeyboardInterrupt:
    pass
finally:
    app.plugins.shutdown()
'''


def _write_sim_app(tmp_path: Path) -> Path:
    script = tmp_path / "sim_app.py"
    script.write_text(SIM_APP_SOURCE, encoding="utf-8")
    return script


def test_launch_full_workflow_window_defaults_and_cleanup(tmp_path: Path, monkeypatch) -> None:
    script = _write_sim_app(tmp_path)
    monkeypatch.chdir(tmp_path)

    with launch(script, window="main", startup_timeout=20.0) as app:
        rt_dir = app.runtime_dir
        assert isinstance(app, E2ESession)
        assert app.process.poll() is None
        assert app.pid > 0

        tree = app.snapshot()
        assert '[button] "Greet"' in tree

        name_ref = app.find_ref("key=name")
        assert name_ref.startswith("@e")
        greet_ref = app.find_ref('"Greet"')

        diff = app.fill(name_ref, "Grace")
        assert 'value="Grace"' in diff

        # Default click without --settle triggers async 300ms DOM update; wait_for polls.
        app.click(greet_ref, settle=False)
        assert app.text("#greeting") != "Hello, Grace!"
        value = app.wait_for("#greeting", text="Hello, Grace!", timeout=5.0)
        assert value == "Hello, Grace!"

        assert app.wait_until("greet_done", timeout=3.0) is True
        assert app.eval("6 * 7") == 42
        with pytest.raises(E2ETimeoutError):
            app.wait_for("#greeting", text="never-appears", timeout=0.6, poll=0.1)

        app.key("Enter", "Shift+Tab", selector=greet_ref)
        assert "Enter" in app.text("#keys")

        # Default window is 'main' (1); explicit window override goes to window 2.
        assert app.text("input#name", window=2) == "world"
        app.fill("input#name", "WindowTwo", window=2)
        assert app.text("input#name") == "Grace"

        png = app.screenshot(tmp_path / "ok.png")
        assert png.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")

    assert app.process.poll() is not None
    assert not rt_dir.exists(), f"runtime temp dir leaked: {rt_dir}"
    assert not (tmp_path / "test-results").exists()


def test_launch_app_dir_via_pywing_toml_and_snapshot_settle_diff(tmp_path: Path) -> None:
    proj = tmp_path / "proj"
    (proj / "src-pywing").mkdir(parents=True)
    (proj / "src-pywing" / "main.py").write_text(SIM_APP_SOURCE, encoding="utf-8")
    (proj / "pywing.toml").write_text(
        DEFAULT_TOML.format(name="sim-app", title="Sim App"), encoding="utf-8"
    )

    with launch(proj, startup_timeout=20.0) as app:
        # establish baseline
        app.snapshot()
        diff = app.fill("input#name", "Settled", settle=True)
        assert 'value="Settled"' in diff
        assert 'value="world"' in diff


def test_launch_failure_adds_notes_and_saves_screenshot(tmp_path: Path) -> None:
    script = _write_sim_app(tmp_path)
    shots = tmp_path / "failure-shots"

    with pytest.raises(AssertionError, match="boom") as excinfo:
        with launch(
            script,
            startup_timeout=20.0,
            screenshots_dir=shots,
        ) as app:
            app.fill("input#name", "BeforeFailure")
            raise AssertionError("boom")

    notes = "\n".join(getattr(excinfo.value, "__notes__", []))
    assert "Last DOM snapshot (window=" in notes
    assert "BeforeFailure" in notes
    saved = list(shots.glob("e2e-failure-*.png"))
    assert len(saved) == 1
    assert saved[0].stat().st_size > 0


def test_launch_startup_crash_and_invalid_url_errors(tmp_path: Path) -> None:
    bad = tmp_path / "bad.py"
    bad.write_text("raise RuntimeError('boom-at-import')\n", encoding="utf-8")

    with pytest.raises(RuntimeError) as excinfo:
        launch(bad, startup_timeout=10.0).start()
    assert "boom-at-import" in str(excinfo.value)

    with pytest.raises(ValueError, match="loopback"):
        launch(tmp_path / "missing.py", url="https://evil.example.com").start()

    with pytest.raises(FileNotFoundError):
        launch(tmp_path / "missing.py").start()


def test_executable_and_manage_process_false_contract(tmp_path: Path) -> None:
    import shutil
    import subprocess
    import sys

    script = _write_sim_app(tmp_path)

    # Validation: exactly one target source required.
    with pytest.raises(ValueError):
        launch()
    with pytest.raises(ValueError):
        launch(script, executable=sys.executable)
    with pytest.raises(FileNotFoundError):
        launch(executable=tmp_path / "nope.exe").start()

    # manage_process=False: exiting `with` must NOT kill the process or delete files.
    s1 = launch(
        executable=sys.executable,
        args=[str(script)],
        manage_process=False,
        startup_timeout=20.0,
    )
    try:
        with s1 as app:
            assert app.process.poll() is None
        assert app.process.poll() is None, "manage_process=False killed running app"
        assert app.temp_dir.is_dir(), "manage_process=False removed live app files"
    finally:
        if s1.process.poll() is None:
            if os.name == "nt":
                subprocess.run(
                    ["taskkill", "/PID", str(s1.process.pid), "/T", "/F"],
                    capture_output=True,
                    check=False,
                )
            else:
                s1.process.kill()
            s1.process.wait(timeout=5)
        shutil.rmtree(s1.temp_dir, ignore_errors=True)

    # manage_process=False + executable=: test can verify app self-exits cleanly.
    with launch(
        executable=sys.executable,
        args=[str(script)],
        manage_process=False,
        startup_timeout=20.0,
    ) as s2:
        assert s2.eval("self_quit") is True
        rc = s2.process.wait(timeout=10)
        assert rc == 0
        s2_temp = s2.temp_dir
    assert s2.process.poll() == 0
    assert s2_temp.is_dir()
    shutil.rmtree(s2_temp, ignore_errors=True)
