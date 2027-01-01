from __future__ import annotations

import io
from pathlib import Path

import pytest

from pywing.frontend import _url_port, _with_vite_bind_flags, start_vite_dev
from pywing.project import load_project


def _project(tmp_path: Path, before_dev: str = "pnpm run dev") -> Path:
    (tmp_path / "src-pywing").mkdir()
    (tmp_path / "src-pywing" / "main.py").write_text("", encoding="utf-8")
    (tmp_path / "package.json").write_text('{"name":"demo"}', encoding="utf-8")
    (tmp_path / "pywing.toml").write_text(
        "[app]\n"
        'name = "demo"\n'
        'entry = "src-pywing/main.py"\n'
        "\n"
        "[build]\n"
        'dev_url = "http://127.0.0.1:5173"\n'
        f'before_dev_command = "{before_dev}"\n',
        encoding="utf-8",
    )
    return tmp_path


def test_with_vite_bind_flags_appends_when_missing() -> None:
    assert (
        _with_vite_bind_flags("npm run dev", host="127.0.0.1", port=5173)
        == "npm run dev -- --host 127.0.0.1 --port 5173 --strictPort"
    )


def test_with_vite_bind_flags_keeps_existing_port_adds_strict() -> None:
    cmd = "npm run dev -- --port 3000"
    assert (
        _with_vite_bind_flags(cmd, host="127.0.0.1", port=5173)
        == "npm run dev -- --port 3000 --host 127.0.0.1 --strictPort"
    )


def test_with_vite_bind_flags_idempotent_when_complete() -> None:
    cmd = "npm run dev -- --host 127.0.0.1 --port 5173 --strictPort"
    assert _with_vite_bind_flags(cmd, host="127.0.0.1", port=5173) == cmd


def test_url_port_parsing() -> None:
    assert _url_port("http://127.0.0.1:5173/") == 5173
    assert _url_port("http://localhost:3000") == 3000
    assert _url_port("http://[::1]:5173/") == 5173
    assert _url_port("http://127.0.0.1") is None


def test_start_vite_dev_runs_before_dev_command(monkeypatch, tmp_path: Path) -> None:
    root = _project(tmp_path, before_dev="pnpm run dev")
    project = load_project(root)
    captured: dict = {}

    class FakeProc:
        def __init__(self) -> None:
            self.stdout = io.BytesIO(
                "  ->  Local: http://127.0.0.1:5173/\n".encode("utf-8")
            )
            self.pid = 1

        def poll(self):
            return None

    def fake_popen(*args, **kwargs):
        captured["args"] = args
        captured["kwargs"] = kwargs
        return FakeProc()

    monkeypatch.setattr("pywing.frontend.ensure_npm_install", lambda *a, **k: None)
    monkeypatch.setattr("pywing.frontend._port_open", lambda host, port: False)
    monkeypatch.setattr("pywing.frontend.wait_http", lambda *a, **k: None)
    monkeypatch.setattr("pywing.frontend.subprocess.Popen", fake_popen)
    monkeypatch.setattr(
        "pywing.frontend.threading.Thread",
        lambda *a, **k: type("T", (), {"start": lambda self: None})(),
    )

    logs: list[str] = []
    proc, url = start_vite_dev(project, log=logs.append)

    assert proc is not None
    assert url == "http://127.0.0.1:5173"
    assert any("pnpm run dev -- --host 127.0.0.1 --port 5173 --strictPort" in m for m in logs)
    # Unix path uses argv list when command starts with npm/pnpm via sh -lc for pnpm
    args = captured["args"]
    assert args
    # pnpm goes through sh -lc on non-Windows
    if isinstance(args[0], list):
        joined = " ".join(args[0])
    else:
        joined = str(args[0])
    assert "pnpm run dev" in joined
    assert "--port" in joined
    assert "5173" in joined


def test_start_vite_dev_fails_when_port_busy_with_before_dev(
    monkeypatch, tmp_path: Path
) -> None:
    root = _project(tmp_path)
    project = load_project(root)

    monkeypatch.setattr("pywing.frontend.ensure_npm_install", lambda *a, **k: None)
    monkeypatch.setattr("pywing.frontend._port_open", lambda host, port: True)

    def boom(*args, **kwargs):
        raise AssertionError("should not start frontend when port is busy")

    monkeypatch.setattr("pywing.frontend.subprocess.Popen", boom)

    with pytest.raises(RuntimeError, match="already in use") as excinfo:
        start_vite_dev(project, log=lambda _m: None)
    assert "5173" in str(excinfo.value)
    assert "will not reuse" in str(excinfo.value)


def test_start_vite_dev_rejects_local_url_on_wrong_port(
    monkeypatch, tmp_path: Path
) -> None:
    root = _project(tmp_path, before_dev="npm run dev")
    project = load_project(root)

    class FakeProc:
        def __init__(self) -> None:
            self.stdout = io.BytesIO(
                "  ->  Local: http://127.0.0.1:5174/\n".encode("utf-8")
            )
            self.pid = 1
            self._stopped = False

        def poll(self):
            return None

        def terminate(self):
            self._stopped = True

        def wait(self, timeout=None):
            return 0

        def kill(self):
            self._stopped = True

    monkeypatch.setattr("pywing.frontend.ensure_npm_install", lambda *a, **k: None)
    monkeypatch.setattr("pywing.frontend._port_open", lambda host, port: False)
    monkeypatch.setattr("pywing.frontend.subprocess.Popen", lambda *a, **k: FakeProc())
    monkeypatch.setattr("pywing.frontend.stop_process", lambda proc: None)

    with pytest.raises(RuntimeError, match="will not follow a different port"):
        start_vite_dev(project, log=lambda _m: None)


def test_start_vite_dev_external_url_without_command(
    monkeypatch, tmp_path: Path
) -> None:
    (tmp_path / "src-pywing").mkdir()
    (tmp_path / "src-pywing" / "main.py").write_text("", encoding="utf-8")
    (tmp_path / "pywing.toml").write_text(
        '[app]\nname = "demo"\nui = "web"\nentry = "src-pywing/main.py"\n\n'
        '[build]\ndev_url = "http://127.0.0.1:5173"\n',
        encoding="utf-8",
    )
    project = load_project(tmp_path)
    assert project.uses_dev_server
    monkeypatch.setattr("pywing.frontend._port_open", lambda host, port: True)
    monkeypatch.setattr("pywing.frontend.wait_http", lambda *a, **k: None)
    proc, url = start_vite_dev(project, log=lambda _m: None)
    assert proc is None
    assert url == "http://127.0.0.1:5173"

    monkeypatch.setattr("pywing.frontend._port_open", lambda host, port: False)
    try:
        start_vite_dev(project, log=lambda _m: None)
    except RuntimeError as exc:
        assert "before_dev_command is empty" in str(exc)
    else:
        raise AssertionError("expected unreachable external dev server to fail")
