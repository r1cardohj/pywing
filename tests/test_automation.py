from __future__ import annotations

import json
import os
import socket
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
from pywing.automation_driver import (
    clear_automation_drivers,
    register_automation_driver,
)
from pywing.cli import main as cli_main
from pywing.platforms.base import UnboundWindowController
from pywing.platforms.capabilities import PlatformServices
from pywing.plugins.automation import (
    AutomationError,
    AutomationPlugin,
    automation_requested,
    compute_diff,
    format_tree,
)
from pywing.window_api import install_window_controller, reset_window_controller

PNG_BYTES = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000a49444154789c6300010000000500010d0a2db40000000049454e44ae426082"
)


class FakeWindowController:
    def __init__(self) -> None:
        self.windows = [
            {"id": 101, "label": "main", "title": "First Win", "focused": True, "visible": True},
            {"id": 202, "label": "second", "title": "Second Win", "focused": False, "visible": True},
        ]

    def list_windows(self) -> list[dict[str, Any]]:
        return [dict(w) for w in self.windows]

    def get_info(self, *, window: Any = None) -> dict[str, Any]:
        target = 101 if window is None else window
        for w in self.windows:
            if w["id"] == target or w["label"] == target:
                return dict(w)
        raise RuntimeError(f"no window {window!r}")


class FakeNativeDriver:
    def __init__(self, window_id: int) -> None:
        self.window_id = window_id
        self.name = ""
        self.count = 0
        self.actions: list[tuple[str, str, dict[str, Any]]] = []

    def _entries(self) -> list[dict[str, Any]]:
        return [
            {
                "ref": "@e1",
                "line": f'@e1 [button] "Count W{self.window_id}: {self.count}"',
                "indent": 0,
            },
            {
                "ref": "@e2",
                "line": f'@e2 [textField] key=name-input value="{self.name}"',
                "indent": 0,
            },
        ]

    def snapshot(self, session: str, *, interactive: bool = False, full: bool = False) -> dict[str, Any]:
        return {"entries": self._entries()}

    def action(self, action: str, *, session: str, params: dict[str, Any]) -> dict[str, Any]:
        self.actions.append((action, session, params))
        result: dict[str, Any] = {"ok": True, "settled": True}
        if action in {"click", "press"} and params.get("selector") == "@e1":
            self.count += 1
        elif action == "fill":
            self.name = params.get("value", "")
        elif action == "type":
            self.name += params.get("text", "")
        elif action == "text":
            result["value"] = self.name
        result["entries"] = self._entries()
        return result

    def screenshot(self, path: str) -> None:
        Path(path).write_bytes(PNG_BYTES)


@pytest.fixture
def live_automation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    rt_dir = tmp_path / "runtime"
    monkeypatch.setenv("PYWING_AUTOMATION_HOME", str(rt_dir))
    monkeypatch.delenv("PYWING_DEV", raising=False)
    monkeypatch.delenv("PYWING_AUTOMATION", raising=False)
    clear_automation_drivers()

    ctrl = FakeWindowController()
    install_window_controller(ctrl)
    drivers = {101: FakeNativeDriver(101), 202: FakeNativeDriver(202)}
    for wid, driver in drivers.items():
        register_automation_driver(wid, driver)

    plugin = AutomationPlugin(runtime_dir=rt_dir)
    app = App(base_dir=tmp_path, title="Sim App", plugins=[plugin], splash=False)
    ok = app.plugins.startup(
        app=app,
        base_dir=tmp_path,
        services=PlatformServices(),
    )
    assert ok

    try:
        yield plugin, drivers, tmp_path
    finally:
        app.plugins.shutdown()
        reset_window_controller()
        clear_automation_drivers()


def test_automation_env_gating(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv("PYWING_DEV", raising=False)
    monkeypatch.delenv("PYWING_AUTOMATION", raising=False)
    assert automation_requested() is False

    monkeypatch.setenv("PYWING_DEV", "1")
    assert automation_requested() is True
    app = App(base_dir=tmp_path)
    assert any(isinstance(p, AutomationPlugin) for p in app.plugins.plugins)

    monkeypatch.setenv("PYWING_AUTOMATION", "0")
    assert automation_requested() is False
    app2 = App(base_dir=tmp_path)
    assert not any(isinstance(p, AutomationPlugin) for p in app2.plugins.plugins)

    monkeypatch.setenv("PYWING_AUTOMATION", "1")
    monkeypatch.delenv("PYWING_DEV", raising=False)
    assert automation_requested() is True

    explicit = AutomationPlugin()
    app3 = App(base_dir=tmp_path, plugins=[explicit])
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


def test_native_driver_actions_snapshots_and_unsupported_methods(
    live_automation,
) -> None:
    plugin, drivers, tmp_path = live_automation

    snap = plugin._handle_request("snapshot", {"window": "main", "session": "s1"})
    assert snap["window"] == 101
    assert '@e1 [button]' in snap["text"] and "Count W101: 0" in snap["text"]

    filled = plugin._handle_request(
        "fill",
        {"window": 101, "selector": "@e2", "value": "Ada", "session": "s1", "settle": True},
    )
    assert filled["ok"] is True
    assert '@e2 [textField]' in filled["diff"]
    assert "Ada" in filled["diff"]

    # Ref @e2 remembered from window 101 routes later action even with window 202 default.
    clicked = plugin._handle_request(
        "click",
        {"window": 202, "selector": "@e1", "session": "s1", "settle": True},
    )
    assert clicked["window"] == 101
    assert "Count W101: 1" in clicked["diff"]
    assert len(drivers[101].actions) >= 2
    assert drivers[202].actions == []

    text = plugin._handle_request(
        "text", {"window": 101, "selector": "@e2", "session": "s1"}
    )
    assert text == {"value": "Ada", "window": 101}

    out = tmp_path / "shots" / "win.png"
    shot = plugin._handle_request("screenshot", {"window": 101, "path": str(out)})
    assert shot["size"] == len(PNG_BYTES) and shot["window"] == 101
    assert out.read_bytes() == PNG_BYTES

    with pytest.raises(AutomationError, match="unknown automation method"):
        plugin._handle_request("eval", {"expr": "1+1"})


def test_actions_without_native_driver_raise_automation_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PYWING_AUTOMATION_HOME", str(tmp_path))
    clear_automation_drivers()
    ctrl = FakeWindowController()
    install_window_controller(ctrl)
    plugin = AutomationPlugin(runtime_dir=tmp_path)
    plugin._ctx = None

    try:
        with pytest.raises(AutomationError, match="snapshot is only supported on native UI windows"):
            plugin._handle_request("snapshot", {"window": 101})
        with pytest.raises(AutomationError, match="screenshot is only supported on native UI windows"):
            plugin._handle_request("screenshot", {"window": 101, "path": str(tmp_path / "a.png")})
        for action in ("click", "press", "fill", "key", "type", "text"):
            with pytest.raises(AutomationError, match=f"{action} is only supported on native UI windows"):
                plugin._handle_request(action, {"window": 101, "selector": "@e1"})
        with pytest.raises(AutomationError, match="unknown automation method"):
            plugin._handle_request("eval", {"expr": "2+2"})
    finally:
        reset_window_controller()


def test_tcp_server_discovery_auth_and_cli_workflow(live_automation) -> None:
    plugin, drivers, tmp_path = live_automation
    runner = CliRunner()

    instances = list_instances()
    assert len(instances) == 1
    assert instances[0]["pid"] == os.getpid()
    assert instances[0]["title"] == "Sim App"

    bad = socket.create_connection(("127.0.0.1", plugin.port), timeout=3)
    bad.sendall(
        (
            json.dumps({"id": "x", "token": "wrong-token", "method": "windows", "params": {}})
            + "\n"
        ).encode()
    )
    raw = b""
    while not raw.endswith(b"\n"):
        raw += bad.recv(4096)
    bad.close()
    reply = json.loads(raw)
    assert reply["ok"] is False and reply["error"] == "unauthorized"

    out = runner.invoke(cli_main, ["automation", "list"])
    assert out.exit_code == 0, out.output
    assert f"pid={os.getpid()}" in out.output

    opened = runner.invoke(
        cli_main,
        ["automation", "open", "--pid", str(os.getpid()), "--window", "second", "--session", "work"],
    )
    assert opened.exit_code == 0, opened.output
    assert "window=202" in opened.output or "202" in opened.output

    snap = runner.invoke(cli_main, ["automation", "snapshot", "--session", "work"])
    assert snap.exit_code == 0, snap.output
    assert "Count W202: 0" in snap.output and "textField" in snap.output

    filled = runner.invoke(
        cli_main,
        ["automation", "fill", "@e2", "Ada Lovelace", "--settle", "--session", "work"],
    )
    assert filled.exit_code == 0, filled.output
    assert "Ada Lovelace" in filled.output

    clicked = runner.invoke(
        cli_main, ["automation", "click", "@e1", "--settle", "--session", "work"]
    )
    assert clicked.exit_code == 0, clicked.output
    assert "Count W202: 1" in clicked.output
    assert drivers[202].count == 1 and drivers[101].count == 0

    for subcmd, extra in (
        ("press", ["@e1"]),
        ("key", ["Enter", "--selector", "@e2"]),
        ("type", ["xyz"]),
    ):
        res = runner.invoke(cli_main, ["automation", subcmd, *extra, "--session", "work"])
        assert res.exit_code == 0, (subcmd, res.output)

    text_res = runner.invoke(
        cli_main, ["automation", "text", "@e2", "--session", "work"]
    )
    assert text_res.exit_code == 0 and "Ada Lovelace" in text_res.output

    png_path = tmp_path / "shot" / "window.png"
    shot = runner.invoke(
        cli_main,
        ["automation", "screenshot", str(png_path), "--window", "101", "--session", "work"],
    )
    assert shot.exit_code == 0, shot.output
    assert png_path.read_bytes() == PNG_BYTES

    wins = runner.invoke(cli_main, ["automation", "windows", "--session", "work"])
    assert wins.exit_code == 0 and "First Win" in wins.output and "Second Win" in wins.output

    evaled = runner.invoke(
        cli_main, ["automation", "eval", "2 + 2", "--session", "work"]
    )
    assert evaled.exit_code != 0

    closed = runner.invoke(cli_main, ["automation", "close", "--session", "work"])
    assert closed.exit_code == 0 and "app keeps running" in closed.output
    closed2 = runner.invoke(cli_main, ["automation", "close", "--session", "work"])
    assert "was not attached" in closed2.output

    shutdown_marker = tmp_path / "runtime" / f"{os.getpid()}.json"
    assert shutdown_marker.is_file()
    plugin.on_shutdown()
    assert not shutdown_marker.exists()


def test_cli_subcommands_via_mocked_send_request(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import pywing.automation_client as client

    monkeypatch.setenv("PYWING_AUTOMATION_HOME", str(tmp_path))
    inst = {"pid": 4242, "port": 12345, "token": "tok", "windows": [{"id": 7, "label": "main"}]}
    monkeypatch.setattr(client, "resolve_instance", lambda **kw: inst)
    monkeypatch.setattr(client, "load_session", lambda session: {"pid": 4242, "window": 7})

    calls: list[tuple[str, dict[str, Any]]] = []

    def fake_send(instance, method, params=None, *, timeout=30.0):
        calls.append((method, dict(params or {})))
        if method == "snapshot":
            return {"text": '@e1 [button] "OK"', "entries": []}
        if method == "text":
            return {"value": "hello"}
        if method == "screenshot":
            out = tmp_path / "s.png"
            out.write_bytes(PNG_BYTES)
            return {"path": str(out), "size": len(PNG_BYTES)}
        if method == "windows":
            return [{"id": 7, "label": "main"}]
        return {"ok": True, "diff": "+ @e1 [button] \"OK\""}

    monkeypatch.setattr(client, "send_request", fake_send)
    runner = CliRunner()

    for args, expected_method in (
        (["automation", "snapshot"], "snapshot"),
        (["automation", "click", "@e1"], "click"),
        (["automation", "press", "@e1"], "press"),
        (["automation", "fill", "@e2", "Bob"], "fill"),
        (["automation", "key", "Enter"], "key"),
        (["automation", "type", "abc"], "type"),
        (["automation", "text", "@e2"], "text"),
        (["automation", "windows"], "windows"),
        (["automation", "screenshot", str(tmp_path / "s.png")], "screenshot"),
    ):
        result = runner.invoke(cli_main, args)
        assert result.exit_code == 0, (args, result.output)
        assert calls[-1][0] == expected_method

    eval_res = runner.invoke(cli_main, ["automation", "eval", "1+1"])
    assert eval_res.exit_code != 0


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
    instances = list_instances(timeout=0.2)
    assert instances == []
    if not _pid_gone(99999999):
        pytest.skip("pid unexpectedly alive")
    assert not stale.exists()


def _pid_gone(pid: int) -> bool:
    from pywing.automation_client import _pid_alive

    return not _pid_alive(pid)
