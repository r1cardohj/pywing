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


def _demo_app(
    tmp_path: Path,
    *,
    with_node_modules: bool = True,
    plugins: str = "",
) -> Path:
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
        'before_build_command = "npm run build"\n'
        + plugins,
        encoding="utf-8",
    )
    (app_dir / "package.json").write_text('{"name":"demo"}\n', encoding="utf-8")
    if with_node_modules:
        (app_dir / "node_modules").mkdir()
    return app_dir


def test_doctor_json_schema_without_project(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    result = CliRunner().invoke(main, ["doctor", "--json"])
    assert result.exit_code in {0, 1}, result.output
    data = json.loads(result.output)
    assert set(data) == {"schema_version", "platform", "checks", "summary", "ok"}
    assert data["schema_version"] == 1
    assert data["platform"] == sys.platform
    assert data["ok"] is (result.exit_code == 0)
    assert set(data["summary"]) == {"ok", "warn", "fail", "skip"}

    ids = set()
    for item in data["checks"]:
        assert set(item) == {"id", "name", "status", "detail", "fix"}
        assert item["status"] in {"ok", "warn", "fail", "skip"}
        assert isinstance(item["detail"], str)
        assert item["fix"] is None or isinstance(item["fix"], str)
        ids.add(item["id"])
    assert {
        "platform",
        "python",
        "pip",
        "uv",
        "node",
        "npm",
        "fastbuild",
        "cache",
        "build-runtime",
        "project-toml",
    } <= ids
    project = next(item for item in data["checks"] if item["id"] == "project-toml")
    assert project["status"] == "skip"


def test_doctor_json_exit_codes_for_healthy_and_broken_results(monkeypatch) -> None:
    import pywing.doctor as doctor

    healthy = [CheckResult("python", "Python", "ok", "3.12")]
    monkeypatch.setattr(doctor, "run_doctor", lambda path: healthy)
    ok_result = CliRunner().invoke(main, ["doctor", "--json"])
    assert ok_result.exit_code == 0, ok_result.output
    ok_data = json.loads(ok_result.output)
    assert ok_data["ok"] is True
    assert ok_data["summary"] == {"ok": 1, "warn": 0, "fail": 0, "skip": 0}

    broken = [
        CheckResult("node", "Node.js", "fail", "missing", "Install Node.js")
    ]
    monkeypatch.setattr(doctor, "run_doctor", lambda path: broken)
    fail_result = CliRunner().invoke(main, ["doctor", "--json"])
    assert fail_result.exit_code == 1
    fail_data = json.loads(fail_result.output)
    assert fail_data["ok"] is False
    assert fail_data["summary"]["fail"] == 1
    assert fail_data["checks"][0]["fix"] == "Install Node.js"


def test_doctor_reports_project_and_builtin_plugin(tmp_path: Path) -> None:
    app_dir = _demo_app(tmp_path, plugins="\n[plugins]\nclipboard = true\n")
    results = run_doctor(app_dir)
    by_id = {item.id: item for item in results}
    assert by_id["project-toml"].status == "ok"
    assert by_id["project-entry"].status == "ok"
    assert by_id["npm-install"].status == "ok"
    assert by_id["plugin-clipboard"].status == "ok"
    assert "builtin" in by_id["plugin-clipboard"].detail
    assert "build-fastbuild" in by_id


def test_doctor_reports_missing_node_modules(tmp_path: Path) -> None:
    app_dir = _demo_app(tmp_path, with_node_modules=False)
    results = run_doctor(app_dir)
    by_id = {item.id: item for item in results}
    assert by_id["npm-install"].status == "fail"
    assert "npm install" in (by_id["npm-install"].fix or "")


def test_doctor_reports_missing_entry(tmp_path: Path) -> None:
    app_dir = _demo_app(tmp_path)
    (app_dir / "src-pywing" / "main.py").unlink()
    results = run_doctor(app_dir)
    by_id = {item.id: item for item in results}
    assert by_id["project-entry"].status == "fail"
    assert "entry" in (by_id["project-entry"].fix or "")


def test_doctor_invalid_config_has_actionable_diagnostic(tmp_path: Path) -> None:
    app_dir = _demo_app(tmp_path)
    (app_dir / "pywing.toml").write_text('[app]\nwidth = "wide"\n', encoding="utf-8")
    result = CliRunner().invoke(main, ["doctor", "--path", str(app_dir)])
    assert result.exit_code == 1
    assert "[app].width" in result.output
    assert "whole number" in result.output
    assert "Traceback" not in result.output


def test_doctor_captures_unknown_config_warnings(tmp_path: Path) -> None:
    app_dir = _demo_app(tmp_path)
    toml = app_dir / "pywing.toml"
    toml.write_text(
        toml.read_text(encoding="utf-8").replace('title = "Demo"', 'titel = "Demo"'),
        encoding="utf-8",
    )
    results = run_doctor(app_dir)
    by_id = {item.id: item for item in results}
    warning = by_id["project-toml-warning-0"]
    assert warning.status == "warn"
    assert 'unknown field "titel"' in warning.detail
    assert 'did you mean "title"?' in warning.detail


def test_doctor_detects_busy_dev_port(tmp_path: Path) -> None:
    app_dir = _demo_app(tmp_path)
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.listen(1)
    try:
        toml = app_dir / "pywing.toml"
        toml.write_text(
            toml.read_text(encoding="utf-8").replace("5173", str(port)),
            encoding="utf-8",
        )
        results = run_doctor(app_dir)
        by_id = {item.id: item for item in results}
        assert by_id["dev-port"].status == "fail"
        assert str(port) in by_id["dev-port"].detail
        assert by_id["dev-port"].fix
    finally:
        sock.close()


def test_doctor_missing_plugin_is_blocking(tmp_path: Path) -> None:
    app_dir = _demo_app(
        tmp_path,
        plugins='\n[plugins.definitely_missing_pkg]\ntoken = "do-not-print"\n',
    )
    result = CliRunner().invoke(main, ["doctor", "--path", str(app_dir), "--json"])
    assert result.exit_code == 1
    data = json.loads(result.output)
    plugin = next(item for item in data["checks"] if item["id"] == "plugin-definitely_missing_pkg")
    assert plugin["status"] == "fail"
    assert "Install the plugin" in plugin["fix"]
    assert "do-not-print" not in result.output


def test_doctor_plugin_compatibility_and_secret_redaction(
    tmp_path: Path, monkeypatch
) -> None:
    import pywing.doctor as doctor
    from pywing.plugins.config import PluginCompatibilityError

    app_dir = _demo_app(
        tmp_path,
        plugins='\n[plugins.versioned]\napi_key = "do-not-print"\n',
    )

    def incompatible(config):
        raise PluginCompatibilityError(
            "plugin 'versioned' requires pywing>=99; token=do-not-print"
        )

    monkeypatch.setattr(doctor, "plugin_overview", incompatible)
    result = CliRunner().invoke(main, ["doctor", "--path", str(app_dir), "--json"])
    assert result.exit_code == 1
    assert "do-not-print" not in result.output
    assert "<redacted>" in result.output
    data = json.loads(result.output)
    plugin = next(item for item in data["checks"] if item["id"] == "plugin-versioned")
    assert plugin["status"] == "fail"
    assert "compatible" in plugin["fix"]


def test_check_result_redacts_home_and_secrets() -> None:
    item = CheckResult(
        "secret",
        "Secret check",
        "fail",
        f"{Path.home() / 'app'} token=secret-token",
        'password: "secret-password"',
    )
    data = item.to_dict()
    assert str(Path.home()) not in data["detail"]
    assert "secret-token" not in data["detail"]
    assert "~" in data["detail"]
    assert "secret-password" not in data["fix"]
    report = format_report([item])
    assert "secret-token" not in report
    assert "secret-password" not in report


def test_cache_unwritable_has_remediation(tmp_path: Path, monkeypatch) -> None:
    import pywing.doctor as doctor

    monkeypatch.setattr(doctor, "cache_root", lambda: tmp_path / "cache")
    monkeypatch.setattr(doctor.os, "access", lambda path, mode: False)
    result = doctor._cache_check()
    assert result.status == "fail"
    assert "PYWING_CACHE_DIR" in result.fix


def test_build_runtime_missing_is_warning(tmp_path: Path, monkeypatch) -> None:
    import pywing.doctor as doctor

    monkeypatch.setattr(doctor, "cache_root", lambda: tmp_path)
    monkeypatch.setattr(doctor, "runtime_triple", lambda: "x86_64-test")
    result = doctor._build_runtime_check()
    assert result.status == "warn"
    assert "pyw build" in result.fix

    minor = f"{sys.version_info.major}.{sys.version_info.minor}"
    incomplete = tmp_path / "runtimes" / f"cpython-{minor}-x86_64-test"
    incomplete.mkdir(parents=True)
    broken = doctor._build_runtime_check()
    assert broken.status == "fail"
    assert "Remove the incomplete runtime" in broken.fix


def test_fastbuild_uses_prebuilt_launcher(tmp_path: Path, monkeypatch) -> None:
    import pywing.doctor as doctor

    monkeypatch.delenv("PYWING_LAUNCHER_BIN", raising=False)
    if sys.platform == "darwin":
        host = tmp_path / "pywing_host"
        host.write_bytes(b"host")
        monkeypatch.setattr(doctor, "host_exe_path", lambda: host)
        result = doctor._fastbuild_check()
        assert result.status == "ok"
        assert str(host) in result.detail
        return

    monkeypatch.setattr(
        doctor, "packaged_launcher_path", lambda: tmp_path / "pywing-launcher"
    )
    result = doctor._fastbuild_check()
    assert result.status == "ok"
    assert "prebuilt" in result.detail


def test_macos_webview_check_uses_host_and_dylib_not_pyobjc(monkeypatch, tmp_path: Path) -> None:
    import pywing.doctor as doctor

    monkeypatch.setattr(doctor.sys, "platform", "darwin")
    host = tmp_path / "pywing_host"
    host.write_bytes(b"host")
    monkeypatch.setattr(doctor, "host_exe_path", lambda: host)

    real_is_file = Path.is_file

    def fake_is_file(self: Path) -> bool:
        if self.name == "pywing_native.dylib":
            return True
        return real_is_file(self)

    monkeypatch.setattr(Path, "is_file", fake_is_file)
    result = doctor._platform_webview_check()
    assert result.status == "ok"
    assert "PyObjC" not in result.name
    assert "pyobjc" not in (result.fix or "").lower()

    monkeypatch.setattr(Path, "is_file", lambda self: False)
    missing = doctor._platform_webview_check()
    assert missing.status == "fail"
    assert "pywing_host" in missing.detail
    assert "build_host.sh" in (missing.fix or "")


def test_missing_node_and_npm_are_blocking(monkeypatch) -> None:
    import pywing.doctor as doctor

    monkeypatch.setattr(doctor.shutil, "which", lambda name: None)
    for check in (doctor._node_check(), doctor._npm_check()):
        assert check.status == "fail"
        assert "Install Node.js" in check.fix


def test_windows_webview_check(monkeypatch) -> None:
    import pywing.doctor as doctor

    monkeypatch.setattr(doctor, "_windows_webview2_version", lambda: "120.0.0.0")
    result = doctor._windows_webview_check()
    assert result.status == "ok"
    assert "120.0.0.0" in result.detail

    monkeypatch.setattr(doctor, "_windows_webview2_version", lambda: None)
    missing = doctor._windows_webview_check()
    assert missing.status == "fail"
    assert "webview2" in missing.fix.lower()


def test_format_report_summary_and_exit_code() -> None:
    results = [
        CheckResult("python", "Python", "ok", "3.12"),
        CheckResult("npm", "npm", "fail", "missing", "Install Node.js"),
        CheckResult("uv", "uv", "skip", "optional"),
    ]
    report = format_report(results)
    assert "[ok  ] Python: 3.12" in report
    assert "[fail] npm: missing" in report
    assert "Fix: Install Node.js" in report
    assert "Result: FAIL" in report
    assert summarize(results) == {"ok": 1, "warn": 0, "fail": 1, "skip": 1}
    assert doctor_exit_code(results) == 1
    assert doctor_exit_code(results[:1]) == 0


def test_doctor_text_output_mentions_summary(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    result = CliRunner().invoke(main, ["doctor"])
    assert "pywing doctor" in result.output
    assert "Summary:" in result.output
    assert "Result:" in result.output


@pytest.mark.parametrize("status", ["ok", "warn", "skip"])
def test_nonblocking_statuses_return_zero(status: str) -> None:
    assert doctor_exit_code([CheckResult("check", "Check", status, "detail")]) == 0
