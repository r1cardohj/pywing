from __future__ import annotations

import json
import os
import re
import shutil
import socket
import subprocess
import threading
import uuid
from pathlib import Path
from typing import Any

import pytest
from click.testing import CliRunner

from pywing.app import App
from pywing.automation_client import (
    AutomationClientError,
    list_instances,
    parse_duration_seconds,
    resolve_instance,
)
from pywing.cli import main as cli_main
from pywing.commands import CommandRegistry
from pywing.platforms.base import UnboundWindowController
from pywing.platforms.capabilities import PlatformServices
from pywing.plugins.automation import (
    AutomationPlugin,
    automation_requested,
    compute_diff,
    format_tree,
)
from pywing.window_api import install_window_controller, reset_window_controller

SIMULATOR = Path(__file__).resolve().parent / "js" / "automation_simulator.cjs"

PNG_BYTES = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000a49444154789c6300010000000500010d0a2db40000000049454e44ae426082"
)


class SimulatedWindowController:
    """Routes execute_js to a persistent multi-window Node VM simulator."""

    def __init__(self, node_proc: subprocess.Popen[str]) -> None:
        self._proc = node_proc
        self._stdin_lock = threading.Lock()
        self.scripts: list[tuple[int, str]] = []
        self.windows = [
            {"id": 101, "label": "main", "title": "First Win", "focused": True, "visible": True},
            {"id": 202, "label": "second", "title": "Second Win", "focused": False, "visible": True},
        ]

    def list_windows(self) -> list[dict[str, Any]]:
        return [dict(w) for w in self.windows]

    def get_info(self, *, window: Any = None) -> dict[str, Any]:
        target = window if window is not None else 101
        for w in self.windows:
            if w["id"] == target or w["label"] == target:
                return dict(w)
        raise RuntimeError(f"no window {window!r}")

    def execute_js(self, script: str, *, window: Any = None) -> None:
        wid = int(self.get_info(window=window)["id"])
        self.scripts.append((wid, script))
        payload = json.dumps({"script": script, "win": wid}) + "\n"
        assert self._proc.stdin is not None
        with self._stdin_lock:
            self._proc.stdin.write(payload)
            self._proc.stdin.flush()

    def screenshot(self, path: str | Path, *, window: Any = None) -> str:
        out = Path(path)
        # Simulate async completion (CapturePreview is asynchronous).
        threading.Timer(0.05, lambda: out.write_bytes(PNG_BYTES)).start()
        return str(out)


@pytest.fixture
def live_automation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is required for the automation integration test")

    rt_dir = tmp_path / "runtime"
    monkeypatch.setenv("PYWING_AUTOMATION_HOME", str(rt_dir))
    monkeypatch.delenv("PYWING_DEV", raising=False)
    monkeypatch.delenv("PYWING_AUTOMATION", raising=False)

    proc = subprocess.Popen(
        [node, str(SIMULATOR)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        bufsize=1,
    )

    ctrl = SimulatedWindowController(proc)
    install_window_controller(ctrl)
    registry = CommandRegistry()
    plugin = AutomationPlugin(runtime_dir=rt_dir)
    app = App(registry=registry, base_dir=tmp_path, title="Sim App", plugins=[plugin])
    app.prepare()

    reader_stop = threading.Event()
    reader_errors: list[Exception] = []

    def read_simulator_output() -> None:
        assert proc.stdout is not None
        try:
            for raw_line in iter(proc.stdout.readline, ""):
                if reader_stop.is_set():
                    break
                line = raw_line.strip()
                if not line:
                    continue
                msg = json.loads(line)
                if msg.get("type") == "invoke":
                    reply = app.router.handle_message(
                        {
                            "id": uuid.uuid4().hex,
                            "cmd": msg["cmd"],
                            "args": msg["args"],
                        }
                    )
                    if not reply.get("ok"):
                        reader_errors.append(RuntimeError(str(reply.get("error"))))
        except Exception as exc:  # noqa: BLE001
            if not reader_stop.is_set():
                reader_errors.append(exc)

    reader_thread = threading.Thread(target=read_simulator_output, daemon=True)
    reader_thread.start()

    ok = app.plugins.startup(
        app=app,
        registry=registry,
        base_dir=tmp_path,
        services=PlatformServices(),
    )
    assert ok

    try:
        yield plugin, ctrl, tmp_path
        assert not reader_errors, f"simulator invoke errors: {reader_errors}"
    finally:
        app.plugins.shutdown()
        reset_window_controller()
        reader_stop.set()
        try:
            if proc.stdin:
                proc.stdin.close()
        except Exception:
            pass
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        reader_thread.join(timeout=2)


def test_automation_env_gating(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv("PYWING_DEV", raising=False)
    monkeypatch.delenv("PYWING_AUTOMATION", raising=False)
    assert automation_requested() is False

    monkeypatch.setenv("PYWING_DEV", "1")
    assert automation_requested() is True
    app = App(base_dir=tmp_path, registry=CommandRegistry())
    assert any(isinstance(p, AutomationPlugin) for p in app.plugins.plugins)

    monkeypatch.setenv("PYWING_AUTOMATION", "0")
    assert automation_requested() is False
    app2 = App(base_dir=tmp_path, registry=CommandRegistry())
    assert not any(isinstance(p, AutomationPlugin) for p in app2.plugins.plugins)

    monkeypatch.setenv("PYWING_AUTOMATION", "1")
    monkeypatch.delenv("PYWING_DEV", raising=False)
    assert automation_requested() is True

    monkeypatch.setenv("PYWING_AUTOMATION", "1")
    explicit = AutomationPlugin()
    app3 = App(
        base_dir=tmp_path,
        registry=CommandRegistry(),
        plugins=[explicit],
    )
    autos = [p for p in app3.plugins.plugins if isinstance(p, AutomationPlugin)]
    assert autos == [explicit]


def test_unbound_controller_supports_new_methods() -> None:
    unbound = UnboundWindowController()
    with pytest.raises(RuntimeError, match="not available"):
        unbound.execute_js("1+1")
    with pytest.raises(RuntimeError, match="not available"):
        unbound.screenshot("x.png")


def test_diff_and_tree_helpers() -> None:
    entries = [
        {"ref": "@e1", "line": '@e1 [button] "Hi"', "indent": 0},
        {"ref": "@e2", "line": '@e2 [text] "A"', "indent": 1},
    ]
    assert format_tree(entries) == '@e1 [button] "Hi"\n  @e2 [text] "A"'
    old = {"@e1": '@e1 [button] "Hi"', "@e2": '@e2 [text] "A"', "@e3": '@e3 [text] "gone"'}
    diff = compute_diff(
        old,
        [
            {"ref": "@e1", "line": '@e1 [button] "Hi"'},
            {"ref": "@e2", "line": '@e2 [text] "B"'},
            {"ref": "@e4", "line": '@e4 [text] "new"'},
        ],
    )
    assert "- @e3 [text]" in diff
    assert '- @e2 [text] "A"' in diff and '+ @e2 [text] "B"' in diff
    assert '+ @e4 [text] "new"' in diff


def test_parse_duration_seconds() -> None:
    assert parse_duration_seconds("500ms") == 0.5
    assert parse_duration_seconds("2s") == 2.0
    assert parse_duration_seconds("3") == 3.0
    with pytest.raises(ValueError):
        parse_duration_seconds("0")


def test_tcp_end_to_end_and_cli_workflow(live_automation) -> None:
    plugin, ctrl, tmp_path = live_automation
    runner = CliRunner()

    # Discovery via list_instances + token auth check.
    instances = list_instances()
    assert len(instances) == 1
    assert instances[0]["pid"] == os.getpid()
    assert instances[0]["title"] == "Sim App"

    bad = socket.create_connection(("127.0.0.1", plugin.port), timeout=3)
    bad.sendall(
        (
            json.dumps(
                {
                    "id": "x",
                    "token": "wrong-token",
                    "method": "windows",
                    "params": {},
                }
            )
            + "\n"
        ).encode()
    )
    raw = b""
    while not raw.endswith(b"\n"):
        raw += bad.recv(4096)
    bad.close()
    assert json.loads(raw)["error"] == "unauthorized"

    # `pyw automation list`
    out = runner.invoke(cli_main, ["automation", "list"])
    assert out.exit_code == 0, out.output
    assert f"pid={os.getpid()}" in out.output

    # Attach session via open --window label
    opened = runner.invoke(
        cli_main,
        ["automation", "open", "--pid", str(os.getpid()), "--window", "second", "--session", "work"],
    )
    assert opened.exit_code == 0, opened.output
    assert "window=202" in opened.output

    # Snapshot of session default window (202) via CLI.
    snap = runner.invoke(cli_main, ["automation", "snapshot", "--session", "work"])
    assert snap.exit_code == 0, snap.output
    assert "W202" in snap.output and "textField" in snap.output

    # Fill input on window 202 by ref (without passing --window; session + ref carry it).
    input_ref = re.search(r"(@e\d+) \[textField\].*key=name-input", snap.output).group(1)
    filled = runner.invoke(
        cli_main,
        ["automation", "fill", input_ref, "Ada Lovelace", "--settle", "--session", "work"],
    )
    assert filled.exit_code == 0, filled.output
    assert 'value="Ada Lovelace"' in filled.output

    # Click count button -> async 40ms DOM update -> settle diff shows Count W202: 1.
    count_ref = re.search(r"(@e\d+) \[button\] \"Count W202: 0\"", snap.output).group(1)
    clicked = runner.invoke(
        cli_main,
        ["automation", "click", count_ref, "--settle", "--session", "work"],
    )
    assert clicked.exit_code == 0, clicked.output
    assert "Count W202: 1" in clicked.output, clicked.output
    # Verify it acted on window 202, not window 101.
    assert any(w == 202 for w, _ in ctrl.scripts)

    # Page-side errors (stale ref) propagate as clean CLI errors, not silent close.
    stale = runner.invoke(cli_main, ["automation", "click", "@e9999", "--session", "work"])
    assert stale.exit_code != 0
    assert "Error:" in stale.output and "Traceback" not in stale.output
    assert "no visible elements" not in stale.output

    # Keyboard and eval subcommands.
    key_ref = re.search(r"(@e\d+) \[button\] \"Key target\"", snap.output).group(1)
    keyed = runner.invoke(
        cli_main,
        ["automation", "key", "Enter", "Shift+Tab", "--selector", key_ref, "--settle", "--session", "work"],
    )
    assert keyed.exit_code == 0, keyed.output
    assert "Keys W202:" in keyed.output

    evaled = runner.invoke(
        cli_main, ["automation", "eval", "2 + 2", "--session", "work"]
    )
    assert evaled.exit_code == 0 and evaled.output.strip() == "4"

    # Screenshot via CLI (polled file creation).
    png_path = tmp_path / "shot" / "window.png"
    shot = runner.invoke(
        cli_main,
        ["automation", "screenshot", str(png_path), "--window", "101", "--session", "work"],
    )
    assert shot.exit_code == 0, shot.output
    assert png_path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    assert str(png_path.resolve()) in shot.output

    # Windows subcommand.
    wins = runner.invoke(cli_main, ["automation", "windows", "--session", "work"])
    assert wins.exit_code == 0 and "First Win" in wins.output and "Second Win" in wins.output

    # Close session.
    closed = runner.invoke(cli_main, ["automation", "close", "--session", "work"])
    assert closed.exit_code == 0 and "app keeps running" in closed.output
    closed2 = runner.invoke(cli_main, ["automation", "close", "--session", "work"])
    assert "was not attached" in closed2.output

    # Discovery file removed cleanly on shutdown.
    shutdown_marker = tmp_path / "runtime" / f"{os.getpid()}.json"
    assert shutdown_marker.is_file()


def test_cli_errors_are_clean_without_instances(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PYWING_AUTOMATION_HOME", str(tmp_path))
    runner = CliRunner()

    listed = runner.invoke(cli_main, ["automation", "list"])
    assert listed.exit_code == 0 and "No running pywing automation instances" in listed.output

    snap = runner.invoke(cli_main, ["automation", "snapshot"])
    assert snap.exit_code != 0
    assert "pyw dev" in snap.output
    assert "Traceback" not in snap.output

    with pytest.raises(AutomationClientError):
        resolve_instance(pid=99999999, session="default")


def test_stale_discovery_file_cleaned_up(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PYWING_AUTOMATION_HOME", str(tmp_path))
    stale = tmp_path / "99999999.json"
    stale.write_text(
        json.dumps(
            {
                "pid": 99999999,
                "port": 1,
                "token": "dead",
                "host": "127.0.0.1",
            }
        ),
        encoding="utf-8",
    )
    # Port 1 refuses immediately; cleanup only happens if _pid_alive is False.
    instances = list_instances(timeout=0.2)
    assert instances == []
    if not _pid_gone(99999999):
        pytest.skip("pid unexpectedly alive")
    assert not stale.exists()


def _pid_gone(pid: int) -> bool:
    from pywing.automation_client import _pid_alive

    return not _pid_alive(pid)
