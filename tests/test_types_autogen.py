from __future__ import annotations

import runpy
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from click.testing import CliRunner

import pywing.devserver as devserver
from pywing.cli import main
from pywing.ipc_codegen import should_auto_generate, write_types_file


def _project(tmp_path: Path, body: str = "", ipc_toml: str = "", build_toml: str = "") -> Path:
    root = tmp_path / "app"
    entry_dir = root / "src-pywing"
    entry_dir.mkdir(parents=True)
    (root / "pywing.toml").write_text(
        '[app]\nname = "auto-demo"\nentry = "src-pywing/main.py"\n'
        + f"[build]\nbefore_build_command = \"\"\n{build_toml}\n"
        + (f"[ipc]\n{ipc_toml}\n" if ipc_toml else ""),
        encoding="utf-8",
    )
    entry = entry_dir / "main.py"
    entry.write_text(
        body
        or "from pywing import command\n@command\ndef greet(name: str = 'hi') -> str:\n    return name\n",
        encoding="utf-8",
    )
    return root


def test_should_auto_generate_precedence(tmp_path: Path) -> None:
    root = _project(tmp_path)
    target = root / "src" / "generated" / "pywing.ts"
    assert should_auto_generate(root, target) is False
    target.parent.mkdir(parents=True)
    target.write_text("old", encoding="utf-8")
    assert should_auto_generate(root, target) is True

    (root / "pywing.toml").write_text(
        '[app]\nname="d"\n[ipc]\nauto_generate = false\n', encoding="utf-8"
    )
    assert should_auto_generate(root, target) is False
    assert should_auto_generate(root, target, override=True) is True

    (root / "pywing.toml").write_text(
        '[app]\nname="d"\n[ipc]\nauto_generate = true\n', encoding="utf-8"
    )
    (target).unlink()
    assert should_auto_generate(root, target) is True
    assert should_auto_generate(root, target, override=False) is False

    (root / "pywing.toml").write_text(
        '[app]\nname="d"\n[ipc]\nauto_generate = "yes"\n', encoding="utf-8"
    )
    with pytest.raises(ValueError, match="auto_generate"):
        should_auto_generate(root, target)


def test_write_types_file_only_writes_on_change(tmp_path: Path) -> None:
    target = tmp_path / "out" / "t.ts"
    assert write_types_file(target, "abc\n") is True
    first_mtime = target.stat().st_mtime_ns
    assert write_types_file(target, "abc\n") is False
    assert target.stat().st_mtime_ns == first_mtime
    assert write_types_file(target, "abc2\n") is True


def test_cli_build_auto_generates_before_build_only_when_enabled(
    tmp_path: Path, monkeypatch
) -> None:
    calls: list[Path] = []
    seen_files: list[str] = []

    def fake_build(project, **kwargs):
        calls.append(project.root)
        target = project.root / "src" / "generated" / "pywing.ts"
        seen_files.append(target.read_text(encoding="utf-8") if target.is_file() else "")
        out = project.root / "dist" / "fake-setup.exe"
        out.parent.mkdir(exist_ok=True)
        out.write_text("fake", encoding="utf-8")
        return out

    monkeypatch.setattr("pywing.fastbuild.build_fast", fake_build)
    runner = CliRunner()

    # 1) No generated file and no config -> untouched, no file created.
    root1 = _project(tmp_path / "c1")
    r1 = runner.invoke(main, ["build", "--path", str(root1)])
    assert r1.exit_code == 0, r1.output
    assert not (root1 / "src" / "generated" / "pywing.ts").exists()

    # 2) Existing file gets refreshed BEFORE build_fast runs.
    root2 = _project(tmp_path / "c2")
    target2 = root2 / "src" / "generated" / "pywing.ts"
    target2.parent.mkdir(parents=True)
    target2.write_text("// stale content", encoding="utf-8")
    r2 = runner.invoke(main, ["build", "--path", str(root2)])
    assert r2.exit_code == 0, r2.output
    assert "greet" in seen_files[-1] and "stale content" not in seen_files[-1]

    # 3) Bad annotations fail build with helpful message unless --no-types.
    root3 = _project(
        tmp_path / "c3",
        body="from pywing import command\n@command\ndef bad(s: set[str]) -> int:\n    return len(s)\n",
    )
    t3 = root3 / "src" / "generated" / "pywing.ts"
    t3.parent.mkdir(parents=True)
    t3.write_text("KEEP_OLD", encoding="utf-8")
    r3 = runner.invoke(main, ["build", "--path", str(root3)])
    assert r3.exit_code != 0
    assert "typed IPC generation failed" in r3.output and "--no-types" in r3.output
    assert t3.read_text(encoding="utf-8") == "KEEP_OLD"

    r3b = runner.invoke(main, ["build", "--path", str(root3), "--no-types"])
    assert r3b.exit_code == 0, r3b.output
    assert t3.read_text(encoding="utf-8") == "KEEP_OLD"


def test_cli_dev_no_reload_initial_auto_generation(tmp_path: Path, monkeypatch) -> None:
    root = _project(tmp_path)
    target = root / "src" / "generated" / "pywing.ts"
    target.parent.mkdir(parents=True)
    target.write_text("// stale", encoding="utf-8")

    import sys

    called: list[tuple] = []
    if sys.platform in {"win32", "darwin"}:
        def fake_host_dev(project, *, reload, log=None, on_python_change=None):
            called.append((project.root, reload))

        monkeypatch.setattr(
            "pywing.host.launcher.run_native_dev", fake_host_dev
        )
    else:
        monkeypatch.setattr(
            runpy, "run_path", lambda *a, **kw: called.append((a, kw))
        )
    (root / "pywing.toml").write_text(
        '[app]\nname = "auto-demo"\nentry = "src-pywing/main.py"\nurl = "pywing://localhost/"\n',
        encoding="utf-8",
    )
    res = CliRunner().invoke(main, ["dev", "--path", str(root), "--no-reload"])
    assert res.exit_code == 0, res.output
    assert called, "expected host/supervisor to start"
    assert "greet" in target.read_text(encoding="utf-8")


def test_run_with_reload_invokes_python_change_hook_and_survives_errors(
    tmp_path: Path, monkeypatch
) -> None:
    root = _project(tmp_path)
    src_file = root / "src-pywing" / "main.py"
    # Avoid vite (uses_dev_server False).
    (root / "pywing.toml").write_text(
        '[app]\nname = "auto-demo"\nentry = "src-pywing/main.py"\nurl = "pywing://localhost/"\n',
        encoding="utf-8",
    )

    holder: dict = {}

    class FakeObserver:
        def schedule(self, handler, path, recursive=True):
            holder["handler"] = handler

        def start(self):
            pass

        def stop(self):
            pass

        def join(self, timeout=None):
            pass

    stop_event = __import__("threading").Event()

    class FakeProc:
        pid = 999999
        returncode = 0

        def poll(self):
            return 0 if stop_event.is_set() else None

    monkeypatch.setattr("watchdog.observers.Observer", FakeObserver)
    monkeypatch.setattr(devserver, "_start_app", lambda *a, **kw: FakeProc())
    monkeypatch.setattr(devserver, "_stop_process", lambda p: None)
    monkeypatch.setattr(devserver, "stop_frontend", lambda p: None)

    hook_calls: list[int] = []

    def hook() -> None:
        hook_calls.append(len(hook_calls) + 1)
        if len(hook_calls) == 2:
            raise RuntimeError("temporary bad annotation while typing")

    import threading

    from pywing.project import load_project

    logs: list[str] = []
    worker = threading.Thread(
        target=lambda: devserver.run_with_reload(
            load_project(root),
            debounce_s=0.02,
            log=logs.append,
            on_python_change=hook,
        ),
        daemon=True,
    )
    worker.start()
    try:
        deadline = time.time() + 3
        while "handler" not in holder and time.time() < deadline:
            time.sleep(0.01)
        assert "handler" in holder
        handler = holder["handler"]
        for i in (1, 2):
            src_file.write_text(
                src_file.read_text(encoding="utf-8") + f"\n# edit {i} {time.time()}\n",
                encoding="utf-8",
            )
            handler.on_any_event(
                SimpleNamespace(event_type="modified", is_directory=False, src_path=str(src_file))
            )
            time.sleep(0.15)
    finally:
        stop_event.set()
        worker.join(timeout=5)
    assert not worker.is_alive(), "run_with_reload did not exit cleanly"
    assert len(hook_calls) == 2, f"expected 2 hook runs, got {hook_calls}; logs={logs[-10:]}"
    assert any("python-change hook failed" in line for line in logs)
