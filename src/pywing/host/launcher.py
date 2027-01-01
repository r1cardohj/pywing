"""Locate/build the native ``pywing_host`` binary and run native ``pyw dev`` sessions."""

from __future__ import annotations

import contextlib
import os
import subprocess
import sys
import sysconfig
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from pywing.devprotocol import DEV_DIR_NAME, classify_change
from pywing.host import native_freshness

if TYPE_CHECKING:
    from pywing.project import PywingProject

_REPO_ROOT = Path(__file__).resolve().parents[3]


def repo_root() -> Path:
    return _REPO_ROOT


def _host_binary_name() -> str:
    return "pywing_host" if sys.platform == "darwin" else "pywing_host.exe"


def _packaged_host_exe() -> Path:
    platform_dir = "mac" if sys.platform == "darwin" else "win"
    return (
        Path(__file__).resolve().parent.parent
        / "platforms"
        / platform_dir
        / "bin"
        / _host_binary_name()
    )


def _built_host_exe() -> Path:
    return _REPO_ROOT / "native" / "build" / "host" / _host_binary_name()


def _build_script() -> Path:
    name = "build_host.sh" if sys.platform == "darwin" else "build_host.bat"
    return _REPO_ROOT / "scripts" / name


def host_exe_path() -> Path:
    packaged = _packaged_host_exe()
    built = _built_host_exe()
    if _build_script().is_file() and built.is_file():
        return built
    if packaged.is_file():
        return packaged
    return built if _build_script().is_file() else packaged


def _run_host_build_script(script: Path) -> None:
    cmd = (
        ["bash", str(script)]
        if sys.platform == "darwin"
        else ["cmd.exe", "/c", str(script)]
    )
    result = subprocess.run(cmd, cwd=str(_REPO_ROOT), check=False)
    if result.returncode != 0:
        script_label = script.relative_to(_REPO_ROOT).as_posix()
        raise RuntimeError(f"failed to build {_host_binary_name()} via {script_label} (exit {result.returncode})")


@contextlib.contextmanager
def _host_build_lock(repo: Path):
    lock_path = repo / "native" / "build" / "host" / ".build.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with open(lock_path, "a+b") as handle:
        handle.seek(0)
        handle.write(b"0")
        handle.flush()
        handle.seek(0)
        if os.name == "nt":
            import msvcrt

            deadline = time.monotonic() + 600.0
            while True:
                try:
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError as exc:
                    if time.monotonic() > deadline:
                        raise TimeoutError(f"timed out waiting for native build lock {lock_path}") from exc
                    time.sleep(0.2)
            try:
                yield
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def ensure_host_exe(*, build: bool = True) -> Path:
    script = _build_script()
    sources_present = bool(native_freshness.watched_sources(_REPO_ROOT))
    check_stamp = (
        script.is_file()
        and sources_present
        and os.environ.get("PYWING_HOST_SKIP_FRESHNESS") != "1"
    )
    if check_stamp:
        built = _built_host_exe()
        packaged = _packaged_host_exe()
        fresh, reason = native_freshness.binary_stamp_status(built, _REPO_ROOT)
        if fresh:
            return built
        pkg_fresh, _ = native_freshness.binary_stamp_status(packaged, _REPO_ROOT)
        if pkg_fresh:
            return packaged

        script_label = script.relative_to(_REPO_ROOT).as_posix()
        if not build:
            raise RuntimeError(
                f"{_host_binary_name()} is missing or stale (local: {reason}; packaged prebuilt also stale/missing). "
                f"Run {script_label} to rebuild, or run pyw dev with auto-rebuild enabled."
            )
        with _host_build_lock(_REPO_ROOT):
            # Re-check after acquiring the inter-process lock: another test/dev
            # process may have completed the rebuild while we waited.
            fresh_locked, _ = native_freshness.binary_stamp_status(built, _REPO_ROOT)
            if fresh_locked:
                return built
            pkg_fresh_locked, _ = native_freshness.binary_stamp_status(packaged, _REPO_ROOT)
            if pkg_fresh_locked:
                return packaged
            print(
                f"[pywing] native host is missing or stale; rebuilding via {script_label}...",
                flush=True,
            )
            _run_host_build_script(script)
        fresh_after, reason_after = native_freshness.binary_stamp_status(built, _REPO_ROOT)
        if not fresh_after:
            raise RuntimeError(
                f"native host build via {script_label} did not produce a current stamped binary: {reason_after}"
            )
        return built

    exe = host_exe_path()
    if exe.is_file():
        return exe
    script_label = script.relative_to(_REPO_ROOT).as_posix()
    if not build or not script.is_file():
        raise RuntimeError(
            f"{_host_binary_name()} not found at {exe}; the pywing wheel should "
            f"bundle it (reinstall pywing), or run {script_label} in a source "
            "checkout"
        )
    _run_host_build_script(script)
    exe = host_exe_path()
    if not exe.is_file():
        raise RuntimeError(f"failed to build {_host_binary_name()} via {script}")
    return exe


_WATCH_SUFFIXES = {
    ".py",
    ".html",
    ".htm",
    ".css",
    ".js",
    ".ts",
    ".tsx",
    ".jsx",
    ".vue",
    ".toml",
    ".json",
    ".svg",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".ico",
}
_IGNORE_DIR_NAMES = {
    ".git",
    ".venv",
    ".venv-uv",
    "venv",
    "dist",
    "dist-frontend",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "node_modules",
    ".smoke-webview2",
    DEV_DIR_NAME,
}


_CONTENT_EVENT_TYPES = {"created", "modified", "moved", "deleted"}


def _should_ignore(path: Path, root: Path) -> bool:
    try:
        rel = path.resolve().relative_to(root.resolve())
    except ValueError:
        return True
    if set(rel.parts) & _IGNORE_DIR_NAMES:
        return True
    suffix = path.suffix.lower()
    if suffix and suffix not in _WATCH_SUFFIXES:
        return True
    return False


def _path_key(path: Path) -> Path:
    return Path(os.path.normcase(os.path.abspath(path)))


def _file_stamp(path: Path) -> tuple[int, int] | None:
    try:
        stat = path.stat()
    except OSError:
        return None
    if not path.is_file():
        return None
    return (stat.st_mtime_ns, stat.st_size)


class _ChangeTracker:
    """Filter filesystem events down to real content changes.

    Windows can report attribute/access-time updates as ``modified`` events,
    which used to restart the Python process right after launch. Compare
    mtime/size against a baseline taken before the app starts instead.
    """

    def __init__(self, root: Path) -> None:
        self._root = root.resolve()
        self._stamps: dict[Path, tuple[int, int]] = {}
        self._prime()

    def _prime(self) -> None:
        for current, dirs, files in os.walk(self._root):
            dirs[:] = [d for d in dirs if d not in _IGNORE_DIR_NAMES]
            base = Path(current)
            for filename in files:
                path = base / filename
                if _should_ignore(path, self._root):
                    continue
                if classify_change(path, self._root) is None:
                    continue
                stamp = _file_stamp(path)
                if stamp is not None:
                    self._stamps[_path_key(path)] = stamp

    def accept(self, event_type: str, path: Path) -> bool:
        if event_type not in _CONTENT_EVENT_TYPES:
            return False
        key = _path_key(path)
        stamp = _file_stamp(path)
        if event_type == "created":
            if stamp is None:
                return False
            self._stamps[key] = stamp
            return True
        if event_type == "modified":
            if stamp is None:
                self._stamps.pop(key, None)
                return False
            if self._stamps.get(key) == stamp:
                return False
            self._stamps[key] = stamp
            return True
        # deleted / moved away: the source path no longer has a stamp.
        self._stamps.pop(key, None)
        return stamp is None


def _stop_process(proc: subprocess.Popen[bytes] | None) -> None:
    if proc is None or proc.poll() is not None:
        return
    if sys.platform == "win32":
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    else:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()



def native_host_env(
    project: PywingProject, dev_url: str | None = None
) -> dict[str, str]:
    env = os.environ.copy()
    env["PYWING_DEV"] = "1"
    env["PYWING_NATIVE_UI_WINDOW"] = "1" if project.is_native_ui else "0"
    env["PYWING_PROJECT_ROOT"] = str(project.root)
    # Embed the same CPython build that runs pyw, and make its site-packages
    # (including venvs outside project root) visible to the worker thread.
    env["PYWING_HOST_PYTHON_HOME"] = str(Path(sys.base_prefix))
    paths = sysconfig.get_paths()
    site_dirs: list[str] = []
    for key in ("purelib", "platlib"):
        value = paths.get(key)
        if value and value not in site_dirs and os.path.isdir(value):
            site_dirs.append(value)
    if site_dirs:
        env["PYWING_HOST_SITE_PACKAGES"] = os.pathsep.join(site_dirs)
    if dev_url:
        env["PYWING_DEV_URL"] = dev_url
    else:
        env.pop("PYWING_DEV_URL", None)
    existing = env.get("PYTHONPATH", "")
    root_str = str(project.root)
    env["PYTHONPATH"] = (
        root_str
        if not existing
        else os.pathsep.join([root_str, existing])
    )
    return env


def run_native_dev(
    project: PywingProject,
    *,
    reload: bool,
    log: Callable[[str], None] = print,
    on_python_change: Callable[[], None] | None = None,
) -> None:
    from pywing.devprotocol import clear_dev_state

    exe = ensure_host_exe()
    root = project.root.resolve()
    cmd = [str(exe), "--path", str(root)]

    def launch() -> subprocess.Popen[bytes]:
        clear_dev_state(root)
        return subprocess.Popen(
            cmd,
            cwd=str(root),
            env=native_host_env(project),
        )

    if not reload:
        proc = launch()
        try:
            while proc.poll() is None:
                try:
                    proc.wait(timeout=0.5)
                except subprocess.TimeoutExpired:
                    pass
        except KeyboardInterrupt:
            log("\n[pywing dev] stopping")
        finally:
            _stop_process(proc)
            clear_dev_state(root)
        return

    try:
        from watchdog.events import FileSystemEvent, FileSystemEventHandler
        from watchdog.observers import Observer
    except ImportError as exc:
        raise RuntimeError(
            "watchdog is required for hot reload. Install with: uv sync"
        ) from exc

    from pywing.devprotocol import classify_change

    state: dict[str, object] = {
        "proc": launch(),
        "timer": None,
        "stopping": False,
        "pending_reason": "",
        "restarting": False,
    }
    lock = threading.Lock()
    tracker = _ChangeTracker(root)

    def restart(reason: str) -> None:
        with lock:
            if state["stopping"]:
                return
            log(f"[pywing dev] restart native host ({reason})")
            state["restarting"] = True
            old = state["proc"]
            _stop_process(old if isinstance(old, subprocess.Popen) else None)
            state["proc"] = launch()
            state["restarting"] = False

    def flush_pending() -> None:
        with lock:
            reason = str(state["pending_reason"] or "change")
            state["pending_reason"] = ""
        if on_python_change is not None:
            try:
                on_python_change()
            except Exception as exc:  # noqa: BLE001 — keep dev loop running
                log(f"[pywing dev] python-change hook failed: {exc}")
        restart(reason)

    def schedule(reason: str) -> None:
        with lock:
            if state["stopping"]:
                return
            state["pending_reason"] = reason
            prev = state["timer"]
            if isinstance(prev, threading.Timer):
                prev.cancel()
            timer = threading.Timer(0.35, flush_pending)
            timer.daemon = True
            state["timer"] = timer
            timer.start()

    class Handler(FileSystemEventHandler):
        def on_any_event(self, event: FileSystemEvent) -> None:
            event_type = str(getattr(event, "event_type", ""))
            if event_type not in {"created", "modified", "moved", "deleted"}:
                return
            if getattr(event, "is_directory", False):
                return
            src = Path(str(event.src_path))
            if _should_ignore(src, root):
                return
            name = src.name
            if name.endswith("~") or (name.startswith(".") and name.endswith(".swp")):
                return
            if classify_change(src, root) != "python" and src.suffix.lower() not in {
                ".py",
                ".toml",
            }:
                return
            if not tracker.accept(event_type, src):
                return
            try:
                rel = src.relative_to(root)
            except ValueError:
                rel = src
            schedule(f"{event_type}: {rel}")

    log(f"[pywing dev] C++ host mode; Python changes restart {exe.name}")
    log(f"[pywing dev] watching {root}")
    observer = Observer()
    observer.schedule(Handler(), str(root), recursive=True)
    observer.start()

    try:
        while True:
            with lock:
                proc = state["proc"]
                restarting = bool(state["restarting"])
            if (
                isinstance(proc, subprocess.Popen)
                and proc.poll() is not None
                and not restarting
            ):
                log(f"[pywing dev] native host exited (code={proc.returncode})")
                break
            time.sleep(0.2)
    except KeyboardInterrupt:
        log("\n[pywing dev] stopping")
    finally:
        with lock:
            state["stopping"] = True
            timer = state["timer"]
            if isinstance(timer, threading.Timer):
                timer.cancel()
            _stop_process(state["proc"] if isinstance(state["proc"], subprocess.Popen) else None)
        clear_dev_state(root)
        observer.stop()
        observer.join(timeout=3)
