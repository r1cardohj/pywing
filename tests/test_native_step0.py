from __future__ import annotations

import ctypes as c
import os
import struct
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from pywing.host import app_runner, native_freshness
from pywing.ui import protocol as p
from pywing.ui.native import NativeUiError
from pywing.ui.protocol_check import raise_if_host_error, verify_host_protocol

ROOT = Path(__file__).resolve().parents[1]


def _make_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    for rel, content in (
        ("native/include/pn_ui.h", "#define PN_UI_PROTOCOL_VERSION 1\n"),
        ("native/ui/ui_engine.cpp", "// engine\n"),
        ("native/pywing_ui.cpp", "// ui\n"),
        ("native/pywing_native.cpp", "// native\n"),
        ("src/pywing/ui/protocol.py", "PROTOCOL_VERSION = 1\n"),
    ):
        path = repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    import shutil

    fresh_dst = repo / "src" / "pywing" / "host" / "native_freshness.py"
    fresh_dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / "src" / "pywing" / "host" / "native_freshness.py", fresh_dst)
    return repo


def test_source_hash_and_binary_stamp(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path)
    stamp1 = native_freshness.expected_stamp_bytes(repo)
    (tmp_path / "bin.exe").write_bytes(b"MZ header" + stamp1 + b"payload")
    ok, reason = native_freshness.binary_stamp_status(tmp_path / "bin.exe", repo)
    assert ok, reason

    (repo / "native" / "ui" / "ui_engine.cpp").write_text("// changed", encoding="utf-8")
    ok2, reason2 = native_freshness.binary_stamp_status(tmp_path / "bin.exe", repo)
    assert not ok2
    assert "different native sources" in reason2

    unstamped = tmp_path / "old.dll"
    unstamped.write_bytes(b"MZ old binary")
    ok3, reason3 = native_freshness.binary_stamp_status(unstamped, repo)
    assert not ok3
    assert "no build stamp" in reason3


def test_source_hash_normalizes_line_endings(tmp_path: Path) -> None:
    repo_lf = _make_repo(tmp_path / "lf")
    repo_crlf = _make_repo(tmp_path / "crlf")
    for rel in ("native/ui/ui_engine.cpp", "native/include/pn_ui.h", "src/pywing/ui/protocol.py"):
        p_lf = repo_lf / rel
        p_lf.write_bytes(p_lf.read_bytes().replace(b"\r\n", b"\n").replace(b"\r", b"\n"))
        p_crlf = repo_crlf / rel
        p_crlf.write_bytes(p_lf.read_bytes().replace(b"\n", b"\r\n"))
    assert native_freshness.source_hash(repo_lf) == native_freshness.source_hash(repo_crlf)
    stamp = native_freshness.expected_stamp_bytes(repo_crlf)
    bin_file = tmp_path / "stamped.exe"
    bin_file.write_bytes(b"MZ" + stamp)
    ok, reason = native_freshness.binary_stamp_status(bin_file, repo_lf)
    assert ok, reason


def test_write_build_stamp_and_cli_verify(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path)
    script = ROOT / "scripts" / "write_build_stamp.py"
    res = subprocess.run([sys.executable, str(script), "--repo", str(repo)], capture_output=True, text=True)
    assert res.returncode == 0, res.stderr
    header = repo / "native" / "build" / "pywing_build_stamp.h"
    assert header.is_file()
    assert native_freshness.build_stamp(repo) in header.read_text(encoding="utf-8")

    verify_script = ROOT / "scripts" / "native_prebuilt_check.py"
    bad = subprocess.run(
        [sys.executable, str(verify_script), "--repo", str(repo), "verify", "--platform", "win32"],
        capture_output=True,
        text=True,
    )
    assert bad.returncode == 1

    bin_dir = repo / "src" / "pywing" / "platforms" / "win" / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    stamp = native_freshness.expected_stamp_bytes(repo)
    for name in ("pywing_host.exe", "pywing_native.dll"):
        (bin_dir / name).write_bytes(b"MZ" + stamp)

    ok = subprocess.run(
        [sys.executable, str(verify_script), "--repo", str(repo), "verify", "--platform", "win32"],
        capture_output=True,
        text=True,
    )
    assert ok.returncode == 0, ok.stderr

    (repo / "native" / "include" / "pn_ui.h").write_text("#define PN_UI_PROTOCOL_VERSION 2\n", encoding="utf-8")
    mismatch = subprocess.run(
        [sys.executable, str(verify_script), "--repo", str(repo), "verify", "--platform", "win32"],
        capture_output=True,
        text=True,
    )
    assert mismatch.returncode == 1
    assert "PROTOCOL_VERSION" in mismatch.stderr


def test_protocol_handshake_rules() -> None:
    class GoodDll:
        _name = "<fake>"
        pn_ui_get_protocol_version = staticmethod(lambda: p.PROTOCOL_VERSION)
        pn_ui_get_abi_major = staticmethod(lambda: p.ABI_MAJOR)

    verify_host_protocol(GoodDll())

    class LegacyDll:
        _name = "pywing_host.exe"
        pn_ui_get_abi_major = staticmethod(lambda: p.ABI_MAJOR)

    with pytest.raises(NativeUiError, match="protocol mismatch"):
        verify_host_protocol(LegacyDll())

    class NewerDll:
        _name = "pywing_host.exe"
        pn_ui_get_protocol_version = staticmethod(lambda: p.PROTOCOL_VERSION + 1)
        pn_ui_get_abi_major = staticmethod(lambda: p.ABI_MAJOR)

    with pytest.raises(NativeUiError, match="pywing_host.exe"):
        verify_host_protocol(NewerDll())


def test_raise_if_host_error_surfaces_and_clears() -> None:
    state = {"status": -3, "msg": b"invalid node creation (unsupported node kind)"}

    def take_last_error(_hp, buf, _cap):
        status = state["status"]
        if status < 0:
            c.memmove(buf, state["msg"], len(state["msg"]))
        state["status"] = 0
        return status

    dll = SimpleNamespace(pn_host_take_last_error=take_last_error)
    with pytest.raises(NativeUiError, match="invalid node creation"):
        raise_if_host_error(dll, 123, "UI transaction")
    raise_if_host_error(dll, 123, "UI transaction")


def test_worker_error_log_and_transaction(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("PYWING_DEV", "1")
    log_path = app_runner.write_worker_error_log(tmp_path, "Demo", "Traceback line\nValueError: x")
    assert log_path is not None
    assert log_path.parent == (tmp_path / ".pywing-dev")
    text = log_path.read_text(encoding="utf-8")
    assert "ValueError: x" in text and "Demo" in text

    data = app_runner.build_worker_error_transaction(
        "ValueError: x", "line1\nline2", str(log_path), "close hint"
    )
    offset = 0
    opcodes = []
    while offset < len(data):
        size, opcode, flags = struct.unpack_from("<IHH", data, offset)
        assert size >= 8 and flags == 0
        opcodes.append(opcode)
        offset += size
    assert offset == len(data)
    assert int(p.OpCode.CREATE_NODE) in opcodes
    assert int(p.OpCode.SET_ROOT_CHILD) in opcodes
    assert int(p.OpCode.SET_CHILDREN) in opcodes


def test_worker_failure_handler_renders_and_holds_until_closed(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("PYWING_DEV", "1")
    monkeypatch.setenv("PYWING_PROJECT_ROOT", str(tmp_path))
    monkeypatch.delenv("_PYWING_WORKER_RC", raising=False)

    captured: list[bytes] = []

    class FakeDll:
        def pn_host_apply_sync(self, _host, buf, size):
            captured.append(c.string_at(buf, size))
            return SimpleNamespace()

        def pn_host_frame_sync(self, _host):
            return SimpleNamespace()

        def pn_host_request_redraw(self, _host):
            return None

        def pn_host_should_quit(self, _host):
            return 1

    session = app_runner._WorkerSession.__new__(app_runner._WorkerSession)
    session.thread_id = None
    session._stopping = app_runner.threading.Event()
    session.host_ptr = 1001
    session.hwnd = 0
    session.dll = FakeDll()
    session.app = SimpleNamespace(base_dir=tmp_path, options=SimpleNamespace(title="Demo"))

    session._handle_worker_failure(RuntimeError("protocol exploded"))
    assert os.environ.get("_PYWING_WORKER_RC") == "1"
    assert captured and len(captured[0]) > 100
    log_file = tmp_path / ".pywing-dev" / "worker-error.log"
    assert log_file.is_file()
    assert "RuntimeError: protocol exploded" in log_file.read_text(encoding="utf-8")


def test_worker_failure_handler_fallback_does_not_raise(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("PYWING_DEV", "1")
    monkeypatch.setenv("PYWING_PROJECT_ROOT", str(tmp_path))
    monkeypatch.setattr(sys, "platform", "darwin")

    class BrokenDll:
        def pn_host_apply_sync(self, _host, _buf, _size):
            raise RuntimeError("host pipe broken")

    session = app_runner._WorkerSession.__new__(app_runner._WorkerSession)
    session._stopping = app_runner.threading.Event()
    session.host_ptr = 1
    session.hwnd = 2
    session.dll = BrokenDll()
    session.app = SimpleNamespace(base_dir=tmp_path, options=SimpleNamespace(title="Demo"))
    session._handle_worker_failure(ValueError("initial crash"))
    assert (tmp_path / ".pywing-dev" / "worker-error.log").is_file()


def test_launcher_auto_rebuilds_stale_host_and_strict_no_build(tmp_path: Path, monkeypatch) -> None:
    from pywing.host import launcher

    repo = tmp_path / "repo"
    (repo / "native" / "ui").mkdir(parents=True)
    (repo / "native" / "ui" / "ui_engine.cpp").write_text("// src", encoding="utf-8")
    (repo / "native" / "pywing_ui.cpp").write_text("// ui", encoding="utf-8")
    script = repo / "scripts" / "build_host.bat"
    script.parent.mkdir(parents=True)
    script.write_text("@echo off\n", encoding="utf-8")
    built = repo / "native" / "build" / "host" / "pywing_host.exe"
    built.parent.mkdir(parents=True)
    built.write_bytes(b"old unstamped host")

    monkeypatch.setattr(launcher, "_REPO_ROOT", repo)
    monkeypatch.setattr(launcher, "_packaged_host_exe", lambda: tmp_path / "missing-packaged.exe")
    monkeypatch.setattr(launcher.sys, "platform", "win32")
    monkeypatch.delenv("PYWING_HOST_SKIP_FRESHNESS", raising=False)

    with pytest.raises(RuntimeError, match="stale|missing"):
        launcher.ensure_host_exe(build=False)

    stamp = native_freshness.expected_stamp_bytes(repo)
    calls = []

    def fake_run(cmd, *, cwd, check=False):
        calls.append(cmd)
        built.write_bytes(b"MZ" + stamp + b"new host build")
        from subprocess import CompletedProcess

        return CompletedProcess(cmd, 0)

    monkeypatch.setattr(launcher.subprocess, "run", fake_run)
    exe = launcher.ensure_host_exe()
    assert exe == built
    assert calls == [["cmd.exe", "/c", str(script)]]
    assert launcher.ensure_host_exe() == built
    assert len(calls) == 1


def test_run_app_top_level_error_uses_error_panel(tmp_path: Path, monkeypatch) -> None:
    entry = tmp_path / "boom_entry.py"
    entry.write_text("raise RuntimeError('module top-level crash')\n", encoding="utf-8")
    fake_project = SimpleNamespace(entry=entry)

    calls = []
    monkeypatch.setattr(app_runner, "load_project", lambda _r: fake_project)
    monkeypatch.setattr(
        app_runner,
        "present_worker_failure",
        lambda dll, hp, hwnd, exc, title, root: calls.append(str(exc)) or True,
    )
    monkeypatch.setattr(
        app_runner,
        "load_host_library",
        lambda: SimpleNamespace(pn_host_hwnd=lambda _hp: 4321),
    )
    monkeypatch.setattr(app_runner._WORKER_LOCAL, "app_run_invoked", False, raising=False)

    with pytest.raises(RuntimeError, match="module top-level crash"):
        app_runner.run_app(101, 0, tmp_path)
    assert calls == ["module top-level crash"]


def test_updater_native_fit_uses_measured_button_bottom(monkeypatch) -> None:
    from pywing.plugins.updater import updater

    class FakeCtx:
        def snapshot(self):
            return [
                {"kind": 3, "bounds": {"y": 238.2, "height": 28.0}},
                {"kind": 3, "bounds": {"y": 238.2, "height": 28.0}},
            ]

    ctrl = SimpleNamespace(window_states={55: {"context": FakeCtx()}})
    monkeypatch.setattr("pywing.window_api.get_window", lambda: ctrl)
    from pywing.update_manifest import generate_keypair

    _, pub = generate_keypair()
    u = updater(public_key=pub, url="https://example.invalid/feed.json", auto_check=False)
    # ceil(238.2 + 28.0 + 22.0) = ceil(288.2) = 289
    assert u._measure_native_client_height(55) == 289


def test_launcher_uses_fresh_packaged_without_rebuild(tmp_path: Path, monkeypatch) -> None:
    from pywing.host import launcher

    repo = tmp_path / "repo"
    (repo / "native" / "ui").mkdir(parents=True)
    (repo / "native" / "ui" / "ui_engine.cpp").write_text("// src", encoding="utf-8")
    (repo / "native" / "pywing_ui.cpp").write_text("// ui", encoding="utf-8")
    (repo / "scripts").mkdir(parents=True)
    (repo / "scripts" / "build_host.bat").write_text("@echo off\n", encoding="utf-8")

    built = repo / "native" / "build" / "host" / "pywing_host.exe"
    built.parent.mkdir(parents=True)
    built.write_bytes(b"stale local build")
    stamp = native_freshness.expected_stamp_bytes(repo)
    packaged = tmp_path / "packaged" / "pywing_host.exe"
    packaged.parent.mkdir(parents=True)
    packaged.write_bytes(b"MZ" + stamp + b"fresh packaged")

    monkeypatch.setattr(launcher, "_REPO_ROOT", repo)
    monkeypatch.setattr(launcher, "_packaged_host_exe", lambda: packaged)
    monkeypatch.setattr(launcher.sys, "platform", "win32")
    monkeypatch.setattr(
        launcher.subprocess,
        "run",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("should not rebuild")),
    )
    assert launcher.ensure_host_exe() == packaged
    assert launcher.ensure_host_exe(build=False) == packaged


def test_native_host_env_sets_window_kind_env(tmp_path: Path) -> None:
    from pywing.host.launcher import native_host_env

    native_proj = SimpleNamespace(root=tmp_path, is_native_ui=True)
    web_proj = SimpleNamespace(root=tmp_path, is_native_ui=False)
    assert native_host_env(native_proj)["PYWING_NATIVE_UI_WINDOW"] == "1"
    assert native_host_env(web_proj)["PYWING_NATIVE_UI_WINDOW"] == "0"


def test_doctor_stamp_checks_statuses(monkeypatch, tmp_path) -> None:
    from pywing import doctor

    repo = _make_repo(tmp_path)
    monkeypatch.setattr(doctor.native_freshness, "default_repo_root", lambda: repo)
    monkeypatch.setattr(doctor.native_freshness, "watched_sources", lambda _r: [repo / "native/ui/ui_engine.cpp"])
    monkeypatch.setattr(doctor, "host_exe_path", lambda: tmp_path / "local-host")

    monkeypatch.setattr("sys.platform", "win32")
    monkeypatch.setattr(doctor.native_freshness, "binary_stamp_status", lambda _b, _r: (True, "ok"))
    checks = doctor._native_stamp_checks()
    assert [item.status for item in checks] == ["ok", "ok"]

    seen_paths: list[Path] = []

    def fake_status(path, _r):
        seen_paths.append(path)
        return (False, "stale")

    monkeypatch.setattr(doctor.native_freshness, "binary_stamp_status", fake_status)
    checks2 = doctor._native_stamp_checks()
    assert [item.status for item in checks2] == ["warn", "warn"]
    assert all(item.fix for item in checks2)
    assert any(p.parent.name == "bin" and p.parent.parent.name == "win" for p in seen_paths[1:])


@pytest.mark.skipif(sys.platform != "win32", reason="native_host_runtime runs PnHost on a worker thread (Windows)")
def test_real_host_apply_unknown_node_kind_raises_and_recovers() -> None:
    from native_ui_support import native_host_runtime

    with native_host_runtime(width=400, height=300) as (ctx, _dll, _host, _hwnd):
        tx = p.Transaction()
        tx.create_node(777001, 99)  # type: ignore[arg-type]
        tx.set_root_child(777001)
        with pytest.raises(NativeUiError, match="unsupported node kind"):
            ctx.apply(tx.finish())

        good = p.Transaction()
        good.create_node(777002, p.NodeKind.COLUMN)
        good.set_root_child(777002)
        ctx.apply(good.finish())


def test_worker_error_panel_uses_show_and_focus_on_darwin(monkeypatch) -> None:
    monkeypatch.setattr(sys, "platform", "darwin")
    calls: list[tuple[int, int, int]] = []
    dll = SimpleNamespace(
        pn_host_apply_sync=lambda *a: 0,
        pn_host_frame_sync=lambda *a: 0,
        pn_host_request_redraw=lambda *a: None,
        pn_host_window_action=lambda h, a, v: calls.append((h, a, v)) or 0,
    )
    ok = app_runner._render_worker_error_panel(dll, 123, 456, "RuntimeError: boom", "trace", "/tmp/err.log", "hint")
    assert ok is True
    # PN_HOST_WINDOW_SHOW=1, PN_HOST_WINDOW_FOCUS=3; 2 is PN_HOST_WINDOW_HIDE and must never be sent.
    assert (123, 1, 0) in calls
    assert (123, 3, 0) in calls
    assert all(a != 2 for _h, a, _v in calls)



@pytest.mark.skipif(sys.platform != "darwin", reason="macOS C++ host main-thread run loop")
def test_mac_host_apply_unknown_node_kind_raises_and_recovers(tmp_path: Path) -> None:
    import json as _json

    app_dir = tmp_path / "app"
    (app_dir / "src-pywing").mkdir(parents=True)
    (app_dir / "pywing.toml").write_text(
        '[app]\nname = "t"\nui = "native"\nentry = "src-pywing/main.py"\ntitle = "t"\nwidth = 400\nheight = 300\nurl = "about:blank"\n',
        encoding="utf-8",
    )
    out_file = tmp_path / "out.json"
    script = app_dir / "src-pywing" / "main.py"
    script.write_text(
        "import json, threading\n"
        "from pywing import App, Column, NativeView\n"
        "from pywing.host import app_runner\n"
        "from pywing.host.context import HostUiContext, load_host_library, NativeUiError\n"
        "import pywing.ui.protocol as p\n\n"
        "def run_check(host_ptr):\n"
        "    dll = load_host_library()\n"
        "    try:\n"
        "        ctx = HostUiContext(dll, host_ptr)\n"
        "        tx = p.Transaction()\n"
        "        tx.create_node(777001, 99)\n"
        "        tx.set_root_child(777001)\n"
        "        try:\n"
        "            ctx.apply(tx.finish())\n"
        "            raised, msg = False, ''\n"
        "        except NativeUiError as e:\n"
        "            raised, msg = True, str(e)\n"
        "        good = p.Transaction()\n"
        "        good.create_node(777002, p.NodeKind.COLUMN)\n"
        "        good.set_root_child(777002)\n"
        "        ctx.apply(good.finish())\n"
        f"        open({str(out_file)!r}, 'w').write(json.dumps({{'raised': raised, 'msg': msg, 'recovered': True}}))\n"
        "    except Exception as e:\n"
        f"        open({str(out_file)!r}, 'w').write(json.dumps({{'error': repr(e)}}))\n"
        "    finally:\n"
        "        dll.pn_host_post_quit(int(host_ptr))\n\n"
        "orig = app_runner.run_host_loop_for_app\n"
        "def wrapped(app_arg, host_ptr, *a, **k):\n"
        "    threading.Thread(target=run_check, args=(host_ptr,), daemon=True).start()\n"
        "    return orig(app_arg, host_ptr, *a, **k)\n"
        "app_runner.run_host_loop_for_app = wrapped\n"
        "App(title='t', width=400, height=300, content=NativeView(lambda: Column(width='fill', height='fill')), splash=False).run()\n",
        encoding="utf-8",
    )
    host_bin = ROOT / "src" / "pywing" / "platforms" / "mac" / "bin" / "pywing_host"
    res = subprocess.run(
        [str(host_bin), "--path", str(app_dir), "--python-home", sys.base_prefix],
        capture_output=True,
        text=True,
        timeout=45,
        cwd=str(app_dir),
        env={**os.environ, "PYTHONPATH": str(ROOT / "src")},
    )
    assert out_file.is_file(), f"no result file; rc={res.returncode}\n{res.stderr[-1500:]}\n{res.stdout[-1500:]}"
    data = _json.loads(out_file.read_text(encoding="utf-8"))
    assert data.get("raised") is True, data
    assert "unsupported node kind" in data.get("msg", ""), data
    assert data.get("recovered") is True
