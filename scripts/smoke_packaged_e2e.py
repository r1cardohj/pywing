"""Exercise IPC and plugins through a real fastbuild-packaged application.

The fixture frontend drives the native bridge and writes a JSON report through a
Python command. The app is launched twice to verify configuration persistence,
plugin shutdown, and that neither the launcher nor backend process remains.
Failed runs always retain the bundle, logs, and reports for CI artifacts.
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path

from smoke_fastbuild import _clean_launch_env, _write_dist

REPO_ROOT = Path(__file__).resolve().parent.parent
APP_NAME = "packaged-e2e"
BUNDLE_NAME = "packaged-e2e-fast"
CONFIG_VALUE = "persisted-e2e-value"
LAUNCH_TIMEOUT = float(os.environ.get("PYWING_E2E_LAUNCH_TIMEOUT", "90"))
BUILD_TIMEOUT = float(os.environ.get("PYWING_E2E_BUILD_TIMEOUT", "600"))

FRONTEND = r"""<!doctype html>
<html><body><p>pywing packaged E2E</p>
<script>
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function waitForBridge() {
  if (window.pywing) return;
  await new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error("bridge readiness timeout")), 10000);
    window.addEventListener("pywing-ready", () => {
      clearTimeout(timer);
      resolve();
    }, { once: true });
  });
}

async function run() {
  const checks = {};
  let phase = "unknown";
  try {
    await waitForBridge();
    phase = await pywing.e2e_phase();

    checks.sync = (await pywing.e2e_sync({ a: 2, b: 3 })) === 5;
    checks.async = (await pywing.e2e_async({ a: 4, b: 5 })) === 9;

    let rejection = "";
    try {
      await pywing.e2e_fail();
    } catch (error) {
      rejection = String(error && error.message ? error.message : error);
    }
    checks.exception = rejection.includes("intentional e2e failure");

    const seen = [];
    const unlisten = pywing.listen("e2e-progress", ({ payload }) => seen.push(payload.step));
    const streamResult = await pywing.e2e_stream({ steps: 4 });
    await sleep(100);
    unlisten();
    checks.events = streamResult === "done" &&
      seen.length === 4 && seen.every((step, index) => step === index + 1);

    const previousClipboard = await pywing.plugins.clipboard.readText();
    try {
      await pywing.plugins.clipboard.writeText("pywing-e2e-clipboard");
      checks.builtinPlugin =
        (await pywing.plugins.clipboard.readText()) === "pywing-e2e-clipboard";
    } finally {
      await pywing.plugins.clipboard.writeText(previousClipboard);
    }

    checks.thirdPartyPlugin =
      (await pywing.plugin("e2e").ping({ value: "bridge" })) === "pong:bridge";

    if (phase === "write") {
      const initial = await pywing.e2e_read_config();
      await pywing.e2e_write_config({ value: "persisted-e2e-value" });
      const written = await pywing.e2e_read_config();
      checks.configPersistence = initial === "" && written === "persisted-e2e-value";
    } else {
      checks.configPersistence =
        (await pywing.e2e_read_config()) === "persisted-e2e-value";
    }

    await pywing.e2e_finish({
      report: { ok: Object.values(checks).every(Boolean), checks, phase },
    });
  } catch (error) {
    const message = String(error && error.message ? error.message : error);
    await pywing.e2e_finish({
      report: { ok: false, checks, error: message, phase },
    });
  }
}

run();
</script></body></html>
"""

BACKEND = '''from __future__ import annotations

import asyncio
import json
import os
import threading
import time
from pathlib import Path

from pywing import App, command, emit, get_window
from pywing.project import resolve_app_root

ROOT = resolve_app_root(Path(__file__))
REPORT_PATH = Path(os.environ["PYWING_E2E_REPORT"])
CONFIG_PATH = Path(os.environ["PYWING_E2E_CONFIG"])


def _write_report(report):
    report["python_pid"] = os.getpid()
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")


@command
def e2e_phase() -> str:
    return os.environ.get("PYWING_E2E_PHASE", "unknown")


@command
def e2e_sync(a: int, b: int) -> int:
    return int(a) + int(b)


@command
async def e2e_async(a: int, b: int) -> int:
    await asyncio.sleep(0.05)
    return int(a) + int(b)


@command
def e2e_fail() -> None:
    raise RuntimeError("intentional e2e failure")


@command
async def e2e_stream(steps: int = 4) -> str:
    for step in range(1, int(steps) + 1):
        emit("e2e-progress", {"step": step})
        await asyncio.sleep(0.03)
    return "done"


@command
def e2e_read_config() -> str:
    if not CONFIG_PATH.is_file():
        return ""
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))["value"]


@command
def e2e_write_config(value: str) -> str:
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(json.dumps({"value": value}), encoding="utf-8")
    return value


@command
def e2e_finish(report: dict) -> str:
    _write_report(report)
    get_window().quit()
    return "ok"


def _watchdog() -> None:
    time.sleep(45)
    if REPORT_PATH.is_file():
        return
    _write_report({"ok": False, "error": "backend watchdog timeout"})
    try:
        get_window().quit()
    except Exception:
        pass


if __name__ == "__main__":
    threading.Thread(target=_watchdog, daemon=True).start()
    App(
        url="pywing://localhost/",
        base_dir=ROOT,
        title="pywing packaged E2E",
        width=640,
        height=400,
        splash=False,
    ).run()
'''

PLUGIN = '''from __future__ import annotations

import os
from pathlib import Path

from pywing.plugins.base import Plugin


class E2EPlugin(Plugin):
    name = "e2e"

    def commands(self):
        return {"ping": self.ping}

    def ping(self, value: str = "") -> str:
        if os.environ.get("PYWING_E2E_SIMULATE_FAILURE") == "1":
            return "unexpected-plugin-result"
        return f"pong:{value}"

    def on_shutdown(self) -> None:
        marker = os.environ.get("PYWING_E2E_SHUTDOWN_MARKER")
        if marker:
            Path(marker).write_text("plugin shutdown complete", encoding="utf-8")


def create() -> E2EPlugin:
    return E2EPlugin()
'''


def _write_file(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _create_project(work_dir: Path) -> tuple[Path, Path]:
    fixture_site = work_dir / "fixture-site"
    project_dir = work_dir / "app"
    _write_dist(
        fixture_site,
        "pywing-plugin-e2e",
        files={"pywing_plugin_e2e/__init__.py": PLUGIN},
        top_level=["pywing_plugin_e2e"],
        requires=("pywing>=0.0.6,<0.2",),
        entry_points="[pywing.plugins]\ne2e = pywing_plugin_e2e:create\n",
    )
    _write_file(
        project_dir / "pyproject.toml",
        "[project]\n"
        'name = "packaged-e2e"\n'
        'version = "0.0.1"\n'
        'requires-python = ">=3.12"\n'
        "dependencies = []\n",
    )
    _write_file(
        project_dir / "pywing.toml",
        "[app]\n"
        f'name = "{APP_NAME}"\n'
        'entry = "src-pywing/main.py"\n'
        'title = "Packaged E2E"\n'
        "\n"
        "[build]\n"
        'frontend_dist = "src"\n'
        f'artifact_name = "{BUNDLE_NAME}"\n'
        "prune_stdlib = true\n"
        "\n"
        "[plugins]\n"
        "clipboard = true\n"
        "e2e = true\n",
    )
    _write_file(project_dir / "src" / "index.html", FRONTEND)
    _write_file(project_dir / "src-pywing" / "main.py", BACKEND)
    return fixture_site, project_dir


def _text(value: object) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return str(value or "")


def _build(project_dir: Path, fixture_site: Path, work_dir: Path) -> Path:
    env = os.environ.copy()
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = (
        str(fixture_site) if not existing else str(fixture_site) + os.pathsep + existing
    )
    command = [
        sys.executable,
        "-m",
        "pywing.cli",
        "build",
        "--path",
        str(project_dir),
        "--skip-frontend",
        "--no-sign",
        "--console",
    ]
    log_path = work_dir / "logs" / "build.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    print("building packaged E2E bundle", flush=True)
    try:
        completed = subprocess.run(
            command,
            cwd=REPO_ROOT,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=BUILD_TIMEOUT,
        )
    except subprocess.TimeoutExpired as exc:
        log_path.write_text(
            _text(exc.stdout) + _text(exc.stderr) + f"\nbuild timeout: {exc}",
            encoding="utf-8",
        )
        raise
    output = (completed.stdout or "") + (completed.stderr or "")
    log_path.write_text(output, encoding="utf-8")
    print(output, end="", flush=True)
    if completed.returncode != 0:
        raise RuntimeError(f"fastbuild failed with exit code {completed.returncode}")

    bundle = project_dir / "dist" / BUNDLE_NAME
    launcher = bundle / (f"{APP_NAME}.exe" if sys.platform == "win32" else APP_NAME)
    if not launcher.is_file():
        raise RuntimeError(f"packaged launcher not found: {launcher}")
    return launcher


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if sys.platform == "win32":
        import ctypes

        kernel32 = ctypes.windll.kernel32
        kernel32.OpenProcess.restype = ctypes.c_void_p
        handle = kernel32.OpenProcess(0x1000, False, pid)
        if not handle:
            return False
        try:
            exit_code = ctypes.c_ulong()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                return False
            return exit_code.value == 259  # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _terminate_pid(pid: int) -> None:
    if pid <= 0:
        return
    if sys.platform == "win32":
        subprocess.run(
            ["taskkill", "/PID", str(pid), "/T", "/F"],
            capture_output=True,
            check=False,
        )
        return
    try:
        os.kill(pid, signal.SIGKILL)
    except OSError:
        pass


def _terminate_process_tree(process: subprocess.Popen[str]) -> None:
    if process.poll() is not None:
        return
    if sys.platform == "win32":
        _terminate_pid(process.pid)
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except OSError:
            process.kill()
    try:
        process.communicate(timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        pass


def _launch(launcher: Path, work_dir: Path, phase: str) -> dict[str, object]:
    report_path = work_dir / f"report-{phase}.json"
    shutdown_marker = work_dir / f"shutdown-{phase}.txt"
    for path in (report_path, shutdown_marker):
        path.unlink(missing_ok=True)

    env = _clean_launch_env()
    env.update(
        {
            "PYWING_E2E_PHASE": phase,
            "PYWING_E2E_REPORT": str(report_path),
            "PYWING_E2E_CONFIG": str(work_dir / "config.json"),
            "PYWING_E2E_SHUTDOWN_MARKER": str(shutdown_marker),
        }
    )
    popen_kwargs: dict[str, object] = {}
    if sys.platform != "win32":
        popen_kwargs["start_new_session"] = True
    print(f"launching packaged app ({phase})", flush=True)
    process = subprocess.Popen(
        [str(launcher)],
        cwd=work_dir,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        **popen_kwargs,
    )
    try:
        output, _ = process.communicate(timeout=LAUNCH_TIMEOUT)
    except subprocess.TimeoutExpired as exc:
        _terminate_process_tree(process)
        raise RuntimeError(f"packaged app timed out during phase {phase}") from exc
    finally:
        output = output if "output" in locals() else ""
        log_path = work_dir / "logs" / f"launch-{phase}.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_path.write_text(output or "", encoding="utf-8")
        if output:
            print(output, end="", flush=True)

    if process.returncode != 0:
        raise RuntimeError(
            f"packaged app exited with code {process.returncode} during {phase}"
        )
    if not report_path.is_file():
        raise RuntimeError(f"packaged app did not write {report_path}")
    report = json.loads(report_path.read_text(encoding="utf-8"))
    if report.get("ok") is not True:
        raise RuntimeError(f"packaged app assertions failed during {phase}: {report}")
    if report.get("phase") != phase:
        raise RuntimeError(f"phase mismatch in {report_path}: {report}")
    checks = report.get("checks")
    if not isinstance(checks, dict) or not checks:
        raise RuntimeError(f"report has no checks: {report}")
    failed_checks = [name for name, passed in checks.items() if passed is not True]
    if failed_checks:
        raise RuntimeError(f"failed checks during {phase}: {failed_checks}: {report}")
    if not shutdown_marker.is_file():
        raise RuntimeError("plugin on_shutdown marker was not written")

    backend_pid = int(report.get("python_pid") or 0)
    time.sleep(0.1)
    alive = [pid for pid in (process.pid, backend_pid) if _pid_alive(pid)]
    if alive:
        for pid in alive:
            _terminate_pid(pid)
        raise RuntimeError(f"application processes remain after shutdown: {alive}")
    print(f"phase {phase} passed; launcher/backend exited cleanly", flush=True)
    return report


def _work_dir() -> tuple[Path, bool]:
    override = os.environ.get("PYWING_E2E_WORK_DIR")
    if override:
        path = Path(override).expanduser().resolve()
        path.mkdir(parents=True, exist_ok=True)
        return path, True
    return Path(tempfile.mkdtemp(prefix="pywing-packaged-e2e-")).resolve(), False


def main() -> int:
    work_dir, retain_on_success = _work_dir()
    succeeded = False
    try:
        fixture_site, project_dir = _create_project(work_dir)
        launcher = _build(project_dir, fixture_site, work_dir)
        _launch(launcher, work_dir, "write")
        _launch(launcher, work_dir, "read")
        succeeded = True
        print("packaged E2E IPC and plugin tests passed", flush=True)
        if retain_on_success:
            print(f"artifacts: {work_dir}", flush=True)
        return 0
    except Exception:
        failure = work_dir / "failure.txt"
        failure.write_text(traceback.format_exc(), encoding="utf-8")
        traceback.print_exc()
        print(f"failed artifacts retained at: {work_dir}", file=sys.stderr, flush=True)
        return 1
    finally:
        if succeeded and not retain_on_success:
            shutil.rmtree(work_dir, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
