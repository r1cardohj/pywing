"""End-to-end Windows auto-update smoke with a real Inno install and upgrade.

Builds two real Inno installers (v1.0.0 and v1.1.0) of a minimal pywing app with
the built-in ``updater`` plugin enabled, installs v1.0.0 silently, then starts a
local loopback HTTP server serving the signed v1.1.0 manifest and installer.

The installed v1.0.0 process opens pywing's bundled update checker window
(`Software Update`); page-driven IPC calls to ``info`` and ``check`` are recorded
by the app harness to prove the bundled WebView page and bridge actually ran.
The app then downloads and verifies the installer and triggers in-place upgrade.
The plugin's external helper waits for the old process to exit, runs Inno
silently, and relaunches v1.1.0, which proves its version via its window title
and ``updater-info.json`` before exiting cleanly.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import win32_smoke as w32

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from pywing.fastbuild.builder import build_fast  # noqa: E402
from pywing.plugins.updater import PRIVATE_KEY_ENV  # noqa: E402
from pywing.project import load_project  # noqa: E402
from pywing.update_manifest import generate_keypair, verify_manifest  # noqa: E402

RESULT: dict[str, object] = {"passed": False}

ENTRY = r'''
from __future__ import annotations

import json
import os
import threading
import traceback
from pathlib import Path

from pywing import App, get_window
from pywing.project import resolve_app_root

HERE = Path(__file__).resolve()
ROOT = resolve_app_root(HERE)


_LOG_LOCK = threading.Lock()


def _log(msg: str) -> None:
    path = os.environ.get("E2E_LOG")
    if path:
        with _LOG_LOCK, open(path, "a", encoding="utf-8") as fh:
            fh.write(msg + "\n")
            fh.flush()


def _version() -> str:
    info = json.loads((Path(ROOT) / "updater-info.json").read_text(encoding="utf-8"))
    return str(info["version"])


def main() -> None:
    ver = _version()
    app = App(url="pywing://localhost/", base_dir=ROOT, title=f"UpdSmoke {ver}", width=720, height=500, splash=False)
    u = next(p for p in app.plugins.plugins if p.name == "updater")

    # Wrap instance attributes before app.run()/prepare() binds commands so the
    # plugin is still enabled via standard [plugins.updater] TOML (fastbuild then
    # bundles its optional crypto dependencies and stdlib roots normally).
    orig_info = u.info
    orig_check = u.check

    def info_spy():
        _log("page_info_ipc")
        return orig_info()

    _check_state = {"spy_hits": 0}

    def check_spy(user_initiated: bool = True):
        _check_state["spy_hits"] += 1
        _log(f"page_check_ipc:{user_initiated}")
        return orig_check(user_initiated=user_initiated)

    orig_fetch = u._fetch_manifest

    def fetch_spy(url: str):
        if _check_state["spy_hits"] == 0:
            frames = [f"{f.name}:{f.lineno}" for f in traceback.extract_stack(limit=12)[:-1]]
            _log("check_bypass:" + "|".join(reversed(frames)))
        return orig_fetch(url)

    u.info = info_spy
    u.check = check_spy
    u._fetch_manifest = fetch_spy
    _log(f"startup:{ver}:{os.getpid()}")

    if ver == "1.0.0" and os.environ.get("PYWING_UPD_E2E_AUTO_INSTALL") == "1":
        def drive() -> None:
            try:
                wid = u.open_window(auto_check=True)
                _log(f"updater_window_opened:{wid}")
                import time as _time

                deadline = _time.time() + 15
                while _time.time() < deadline and getattr(u, "_state", None) != "available":
                    _time.sleep(0.1)
                _log(f"page_check_reached:{getattr(u, '_state', None)}:{getattr(u, '_available_version', None)}")
                if getattr(u, "_state", None) != "available":
                    return
                _time.sleep(1.2)
                downloaded = u.download()
                _log(f"download:{downloaded['state']}")
                if downloaded["state"] != "downloaded":
                    return
                _time.sleep(0.4)
                started = u.install()
                _log(f"install:{started['state']}")
            except Exception as exc:
                _log(f"drive_error:{type(exc).__name__}:{exc}")

        t = threading.Timer(1.5, drive)
        t.daemon = True
        t.start()
    elif ver == "1.1.0":
        def finish() -> None:
            _log("v1.1.0_running")
            get_window().quit()

        t = threading.Timer(5.0, finish)
        t.daemon = True
        t.start()

    app.run()


if __name__ == "__main__":
    main()
'''


class _Routes:
    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}


def _find_windows_for_pid(pid: int, titles: list[str] | None = None) -> list[tuple[int, str]]:
    out: list[tuple[int, str]] = []

    def cb(hwnd: int, _lparam):
        if w32.IsWindowVisible(hwnd):
            _tid, wpid = w32.GetWindowThreadProcessId(hwnd)
            if wpid == pid:
                title = w32.GetWindowText(hwnd)
                if not titles or any(t in title for t in titles):
                    out.append((hwnd, title))
        return True

    w32.EnumWindows(cb, None)
    return out


def _all_matching_titles(substrings: tuple[str, ...]) -> set[str]:
    found: set[str] = set()

    def cb(hwnd: int, _lparam):
        if w32.IsWindowVisible(hwnd):
            title = w32.GetWindowText(hwnd)
            if any(s in title for s in substrings):
                found.add(title)
        return True

    w32.EnumWindows(cb, None)
    return found


def _build_version(src_dir: Path, version: str, pub: str, port: int, priv: str) -> tuple[Path, Path]:
    (src_dir / "src-pywing").mkdir(parents=True)
    (src_dir / "dist-frontend").mkdir(parents=True)
    (src_dir / "src-pywing" / "main.py").write_text(ENTRY, encoding="utf-8")
    (src_dir / "dist-frontend" / "index.html").write_text(
        f"<!doctype html><title>App {version}</title>", encoding="utf-8"
    )
    (src_dir / "pyproject.toml").write_text(
        f'[project]\nname = "upd-e2e"\nversion = "{version}"\ndependencies = []\n',
        encoding="utf-8",
    )
    (src_dir / "pywing.toml").write_text(
        f'''[app]
name = "upd-e2e"
title = "UpdSmoke"
bundle_id = "com.pywing.upd-e2e"
entry = "src-pywing/main.py"
[build]
bundle = "installer"
before_build_command = ""
prune_pywin32 = true
[plugins.updater]
url = "http://127.0.0.1:{port}/"
public_key = "{pub}"
channel = "stable"
language = "en"
''',
        encoding="utf-8",
    )
    (src_dir / "CHANGELOG.md").write_text(
        f"# Changelog\n\n## {version}\n\n- Upgrade E2E build {version}\n",
        encoding="utf-8",
    )
    project = load_project(src_dir)
    prev = os.environ.get(PRIVATE_KEY_ENV)
    os.environ[PRIVATE_KEY_ENV] = priv
    try:
        build_fast(project, bundle_format="installer")
    finally:
        if prev is None:
            os.environ.pop(PRIVATE_KEY_ENV, None)
        else:
            os.environ[PRIVATE_KEY_ENV] = prev
    installer = src_dir / "dist" / "upd-e2e-setup.exe"
    feed_path = src_dir / "dist" / "update-windows-x64.json"
    feed = json.loads(feed_path.read_text(encoding="utf-8"))
    verify_manifest(feed, pub)
    return installer, feed_path


def main() -> int:
    priv, pub = generate_keypair()
    routes = _Routes()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            body = routes.files.get(self.path.split("?", 1)[0])
            if body is None:
                self.send_response(404)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Connection", "close")
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    work = Path(tempfile.mkdtemp(prefix="pywing-updater-e2e-")).resolve()
    tracked_pids: set[int] = set()

    try:
        print(f"[smoke] building v1.0.0 and v1.1.0 in {work}", flush=True)
        inst_v1, _ = _build_version(work / "src-1.0.0", "1.0.0", pub, port, priv)
        inst_v2, feed_v2 = _build_version(work / "src-1.1.0", "1.1.0", pub, port, priv)
        routes.files["/update-windows-x64.json"] = feed_v2.read_bytes()
        routes.files["/upd-e2e-setup.exe"] = inst_v2.read_bytes()

        install_dir = work / "installed"
        print("[smoke] installing v1.0.0 silently", flush=True)
        subprocess.run(
            [
                str(inst_v1),
                "/SP-",
                "/VERYSILENT",
                "/SUPPRESSMSGBOXES",
                "/NORESTART",
                f'/DIR={install_dir}',
            ],
            check=True,
            timeout=90,
        )
        exe_v1 = install_dir / "upd-e2e.exe"
        if not exe_v1.is_file():
            raise RuntimeError(f"v1.0.0 launcher missing after install: {exe_v1}")

        log_file = work / "e2e.log"
        env = {k: v for k, v in os.environ.items() if k not in {"PYWING_DEV", "PYWING_DEV_URL", "PYWING_UPDATE_PRIVATE_KEY"}}
        env.update(
            {
                "E2E_LOG": str(log_file),
                "PYWING_UPD_E2E_AUTO_INSTALL": "1",
                "PYWING_UPDATER_DATA_DIR": str(work / "updater-cache"),
            }
        )
        print("[smoke] launching installed v1.0.0", flush=True)
        proc = subprocess.Popen([str(exe_v1)], cwd=str(install_dir), env=env)
        tracked_pids.add(proc.pid)
        deadline = time.time() + 150

        seen_titles: set[str] = set()
        while time.time() < deadline:
            text = log_file.read_text(encoding="utf-8") if log_file.is_file() else ""
            for line in text.splitlines():
                if line.startswith("startup:"):
                    pid = int(line.rsplit(":", 1)[1])
                    tracked_pids.add(pid)
            seen_titles.update(_all_matching_titles(("Software Update", "UpdSmoke")))
            saw_old_title = "UpdSmoke 1.0.0" in seen_titles
            saw_update_window = "Software Update" in seen_titles
            saw_v1_1_window = "UpdSmoke 1.1.0" in seen_titles
            if "v1.1.0_running" in text and saw_v1_1_window and saw_update_window:
                break
            if (
                "drive_error" in text
                or "download:error" in text
                or "page_check_reached:error" in text
                or ("page_check_reached:up-to-date:" in text)
            ):
                break
            time.sleep(0.05)
        RESULT["observed_titles"] = sorted(seen_titles)

        # Give v1.1.0 its self-quit timer time to finish cleanly.
        deadline_exit = time.time() + 20
        while time.time() < deadline_exit:
            text = log_file.read_text(encoding="utf-8") if log_file.is_file() else ""
            for line in text.splitlines():
                if line.startswith("startup:"):
                    tracked_pids.add(int(line.rsplit(":", 1)[1]))
            running = [pid for pid in tracked_pids if _pid_alive(pid)]
            if not running and "v1.1.0_running" in text:
                break
            time.sleep(0.2)

        text = log_file.read_text(encoding="utf-8") if log_file.is_file() else ""
        RESULT.update(
            {
                "saw_old_title": saw_old_title,
                "saw_update_window_available": saw_update_window,
                "saw_v1_1_window": saw_v1_1_window,
                "log": text.splitlines(),
            }
        )
        new_info = json.loads(
            (install_dir / "app" / "updater-info.json").read_text(encoding="utf-8")
        )
        RESULT["installed_version_after"] = new_info["version"]
        cache_dir = work / "updater-cache"
        result_logs = list(cache_dir.rglob("install-result.log")) if cache_dir.exists() else []
        RESULT["install_exit_codes"] = [
            p.read_text(encoding="utf-8", errors="replace").strip() for p in result_logs
        ]

        expected_lines = (
            "page_info_ipc" in text
            and "page_check_ipc:True" in text
            and "page_check_reached:available:1.1.0" in text
            and "download:downloaded" in text
            and "install:installing" in text
            and "startup:1.1.0:" in text
            and "v1.1.0_running" in text
        )
        RESULT["passed"] = bool(
            expected_lines
            and saw_old_title
            and saw_update_window
            and saw_v1_1_window
            and new_info["version"] == "1.1.0"
            and any(code == "0" for code in RESULT["install_exit_codes"])
        )
        return 0 if RESULT["passed"] else 1
    except BaseException as exc:
        RESULT["exception"] = repr(exc)
        raise
    finally:
        log_path = work / "e2e.log"
        if log_path.is_file() and "log" not in RESULT:
            RESULT["log"] = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
        for pid in tracked_pids:
            try:
                if _pid_alive(pid):
                    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
            except Exception:
                pass
        if RESULT.get("passed"):
            shutil.rmtree(work, ignore_errors=True)
        else:
            print(f"[smoke] preserved diagnostics dir: {work}", flush=True)


def _pid_alive(pid: int) -> bool:
    import ctypes

    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(0x1000, False, int(pid))
    if not handle:
        return False
    try:
        code = ctypes.c_ulong(0)
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return False
        return code.value == 259  # STILL_ACTIVE
    finally:
        kernel32.CloseHandle(handle)


if __name__ == "__main__":
    code = main()
    print(json.dumps(RESULT, ensure_ascii=True))
    raise SystemExit(code)
