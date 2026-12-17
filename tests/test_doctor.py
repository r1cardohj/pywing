from __future__ import annotations

import json
import socket
import sys
from pathlib import Path

import pytest
from click.testing import CliRunner

from pywing.cli import main
from pywing.doctor import (
    CheckResult,
    doctor_exit_code,
    format_report,
    run_doctor,
    summarize,
)


def _demo_app(tmp_path: Path, *, with_package_json: bool = True) -> Path:
    app_dir = tmp_path / "demo"
    (app_dir / "src-pywing").mkdir(parents=True)
    (app_dir / "src-pywing" / "main.py").write_text("print('hi')\n", encoding="utf-8")
    (app_dir / "pywing.toml").write_text(
        '[app]\nname = "demo"\nentry = "src-pywing/main.py"\n'
        'title = "Demo"\n\n'
        "[build]\n"
        'bundle = "dir"\n'
        'dev_url = "http://127.0.0.1:5173"\n'
        'before_dev_command = "npm run dev"\n'
        'before_build_command = "npm run build"\n',
        encoding="utf-8",
    )
    if with_package_json:
        (app_dir / "package.json").write_text('{"name":"demo"}\n', encoding="utf-8")
    return app_dir


def test_doctor_help_and_json_without_project(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    runner = CliRunner()
    result = runner.invoke(main, ["doctor", "--json"])
    assert result.exit_code in {0, 1}, result.output
    data = json.loads(result.output)
    assert "checks" in data
    assert "summary" in data
    ids = {item["id"] for item in data["checks"]}
    assert "python" in ids
    assert "pip" in ids
    assert "uv" in ids
    assert "node" in ids
    assert "npm" in ids
    assert "fastbuild" in ids
    assert "nuitka" not in ids
    assert "project-toml" in ids
    project = next(item for item in data["checks"] if item["id"] == "project-toml")
    assert project["status"] == "skip"
    by_id = {item["id"]: item for item in data["checks"]}
    assert by_id["python"]["status"] == "ok"
    assert by_id["pip"]["status"] == "ok"
    # uv is optional: missing → skip (not warn/fail); present → ok.
    assert by_id["uv"]["status"] in {"ok", "skip"}
    if by_id["uv"]["status"] == "skip":
        assert "optional" in by_id["uv"]["detail"].lower()
        assert by_id["uv"]["fix"] is None


def test_doctor_reports_project_and_npm_install(tmp_path: Path) -> None:
    app_dir = _demo_app(tmp_path)
    runner = CliRunner()
    result = runner.invoke(main, ["doctor", "--path", str(app_dir), "--json"])
    assert result.exit_code in {0, 1}, result.output
    data = json.loads(result.output)
    by_id = {item["id"]: item for item in data["checks"]}
    assert by_id["project-toml"]["status"] == "ok"
    assert by_id["project-entry"]["status"] == "ok"
    assert by_id["npm-install"]["status"] == "fail"
    assert "npm install" in (by_id["npm-install"]["fix"] or "")
    assert by_id["dev-port"]["status"] == "ok"
    assert "build-fastbuild" in by_id
    assert "build-nuitka" not in by_id
    assert "nuitka" not in by_id


def test_doctor_npm_install_ok_when_node_modules_present(tmp_path: Path) -> None:
    app_dir = _demo_app(tmp_path)
    (app_dir / "node_modules").mkdir()
    results = run_doctor(app_dir)
    by_id = {item.id: item for item in results}
    assert by_id["npm-install"].status == "ok"


def test_doctor_detects_busy_dev_port(tmp_path: Path) -> None:
    app_dir = _demo_app(tmp_path)
    (app_dir / "node_modules").mkdir()
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.listen(1)
    try:
        toml = (app_dir / "pywing.toml").read_text(encoding="utf-8")
        (app_dir / "pywing.toml").write_text(
            toml.replace("5173", str(port)),
            encoding="utf-8",
        )
        results = run_doctor(app_dir)
        by_id = {item.id: item for item in results}
        assert by_id["dev-port"].status == "fail"
        assert str(port) in by_id["dev-port"].detail
        assert by_id["dev-port"].fix
    finally:
        sock.close()


def test_doctor_invalid_project_path(tmp_path: Path) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    result = CliRunner().invoke(main, ["doctor", "--path", str(empty)])
    assert result.exit_code != 0
    assert "pywing.toml" in result.output


def test_doctor_linux_webview_fix_mentions_apt_or_dnf(monkeypatch) -> None:
    if not sys.platform.startswith("linux"):
        pytest.skip("Linux-only typelib messaging")

    import pywing.doctor as doctor

    monkeypatch.setitem(sys.modules, "gi", None)

    class Boom:
        def require_version(self, *args, **kwargs):
            raise ImportError("no gi")

    # Force the import path used by _linux_webview_check.
    def fake_check():
        return doctor.CheckResult(
            id="linux-webview",
            name="Linux WebView (GTK/WebKitGTK)",
            status="fail",
            detail="PyGObject (gi) is not importable in this Python",
            fix=doctor._linux_install_hint(gi_missing=True),
        )

    monkeypatch.setattr(doctor, "_linux_webview_check", fake_check)
    monkeypatch.setattr(doctor, "_platform_webview_check", fake_check)
    results = [
        fake_check(),
    ]
    report = format_report(results)
    assert "Fix:" in report
    assert "apt install" in report or "dnf install" in report
    assert "python -m venv --system-site-packages" in report
    assert "uv venv" not in report
    assert "uv sync" not in report


def test_linux_install_hint_prefers_apt(monkeypatch, tmp_path: Path) -> None:
    import pywing.doctor as doctor

    monkeypatch.setattr(doctor.shutil, "which", lambda name: "/usr/bin/apt-get" if name == "apt-get" else None)
    monkeypatch.setattr(doctor.Path, "is_file", lambda self: False)
    hint = doctor._linux_install_hint()
    assert hint.startswith("sudo apt install")
    assert "gir1.2-webkit2-4.1" in hint


def test_linux_install_hint_prefers_dnf(monkeypatch) -> None:
    import pywing.doctor as doctor

    def which(name: str):
        if name == "dnf":
            return "/usr/bin/dnf"
        return None

    monkeypatch.setattr(doctor.shutil, "which", which)
    monkeypatch.setattr(doctor.Path, "is_file", lambda self: str(self) == "/etc/redhat-release")
    # Path("/etc/redhat-release").is_file() uses real Path — stub which only.
    # Prefer dnf via which alone when debian_version is absent.
    real_is_file = Path.is_file

    def is_file(self: Path) -> bool:  # noqa: ANN001
        if self.name == "debian_version":
            return False
        if self.name == "redhat-release":
            return True
        return real_is_file(self)

    monkeypatch.setattr(Path, "is_file", is_file)
    hint = doctor._linux_install_hint()
    assert hint.startswith("sudo dnf install")
    assert "webkit2gtk4.1" in hint


def test_windows_webview_registry_ok(monkeypatch) -> None:
    import pywing.doctor as doctor

    monkeypatch.setattr(doctor, "_windows_webview2_version", lambda: "120.0.0.0")
    result = doctor._windows_webview_check()
    assert result.status == "ok"
    assert "120.0.0.0" in result.detail

    monkeypatch.setattr(doctor, "_windows_webview2_version", lambda: None)
    missing = doctor._windows_webview_check()
    assert missing.status == "fail"
    assert missing.fix
    assert "webview2" in missing.fix.lower()


def test_format_report_and_exit_code() -> None:
    results = [
        CheckResult("python", "Python", "ok", "3.12"),
        CheckResult("npm", "npm", "fail", "missing", fix="Install Node.js"),
        CheckResult("uv", "uv", "skip", "optional; not on PATH"),
        CheckResult("skip", "Skip", "skip", "n/a"),
    ]
    report = format_report(results)
    assert "[ok  ] Python: 3.12" in report
    assert "[fail] npm: missing" in report
    assert "Fix: Install Node.js" in report
    assert "Install uv" not in report
    assert "Result: FAIL" in report
    assert summarize(results) == {"ok": 1, "warn": 0, "fail": 1, "skip": 2}
    assert doctor_exit_code(results) == 1
    assert doctor_exit_code(results[:1]) == 0


def test_uv_missing_is_skip_not_warn(monkeypatch) -> None:
    import pywing.doctor as doctor

    monkeypatch.setattr(doctor.shutil, "which", lambda name: None)
    result = doctor._uv_check()
    assert result.status == "skip"
    assert "optional" in result.detail.lower()
    assert result.fix is None


def test_pip_check_ok_via_module(monkeypatch) -> None:
    import pywing.doctor as doctor

    monkeypatch.setattr(
        doctor,
        "_run_version",
        lambda argv: "pip 24.0 from /tmp" if "-m" in argv else None,
    )
    result = doctor._pip_check()
    assert result.status == "ok"
    assert "pip 24.0" in result.detail


def test_doctor_build_section_requires_fastbuild(tmp_path: Path, monkeypatch) -> None:
    import pywing.doctor as doctor

    app_dir = _demo_app(tmp_path)
    (app_dir / "node_modules").mkdir()
    monkeypatch.setattr(
        doctor,
        "_fastbuild_check",
        lambda: CheckResult(
            id="fastbuild",
            name="fastbuild",
            status="fail",
            detail="no C++ compiler found",
            fix="sudo apt install build-essential",
        ),
    )
    results = run_doctor(app_dir)
    by_id = {item.id: item for item in results}
    assert by_id["fastbuild"].status == "fail"
    assert by_id["build-fastbuild"].status == "fail"
    assert "build-essential" in (by_id["build-fastbuild"].fix or "")
    assert "nuitka" not in by_id
    assert all("nuitka" not in (item.fix or "").lower() for item in results)
    assert all("nuitka" not in item.detail.lower() for item in results)


def test_doctor_text_output_mentions_summary(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    result = CliRunner().invoke(main, ["doctor"])
    assert "pywing doctor" in result.output
    assert "Summary:" in result.output
    assert "Result:" in result.output
