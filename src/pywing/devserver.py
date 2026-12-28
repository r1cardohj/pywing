from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Callable, TypedDict

from pywing.devprotocol import (
    DEV_DIR_NAME,
    classify_change,
    clear_dev_state,
    request_ui_reload,
)
from pywing.frontend import start_vite_dev
from pywing.frontend import stop_process as stop_frontend
from pywing.project import PywingProject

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


class _ReloadState(TypedDict):
    proc: subprocess.Popen[bytes] | None
    timer: threading.Timer | None
    stopping: bool
    pending_kind: str | None
    pending_reason: str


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


def _start_app(
    project: PywingProject,
    *,
    dev_url: str | None = None,
) -> subprocess.Popen[bytes]:
    clear_dev_state(project.root)
    env = os.environ.copy()
    env["PYWING_DEV"] = "1"
    env["PYWING_PROJECT_ROOT"] = str(project.root)
    if dev_url:
        env["PYWING_DEV_URL"] = dev_url
    pythonpath = str(project.root)
    existing = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = (
        pythonpath if not existing else os.pathsep.join([pythonpath, existing])
    )

    creationflags = 0
    if sys.platform == "win32":
        creationflags = subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore[attr-defined]

    return subprocess.Popen(
        [sys.executable, str(project.entry)],
        cwd=str(project.root),
        env=env,
        creationflags=creationflags,
    )


def run_with_reload(
    project: PywingProject,
    *,
    debounce_s: float = 0.35,
    log: Callable[[str], None] | None = None,
    on_python_change: Callable[[], None] | None = None,
) -> None:
    """Dev loop: Vite for frontend HMR; restart Python on backend changes."""
    try:
        from watchdog.events import FileSystemEvent, FileSystemEventHandler
        from watchdog.observers import Observer
    except ImportError as exc:
        raise RuntimeError(
            "watchdog is required for hot reload. Install with: uv sync"
        ) from exc

    say = log or (lambda msg: print(msg, flush=True))
    root = project.root.resolve()
    use_vite = project.uses_dev_server

    vite_proc: subprocess.Popen[bytes] | None = None
    dev_url: str | None = None
    if use_vite:
        vite_proc, dev_url = start_vite_dev(project, log=say)
        say("[pywing dev] frontend dev server HMR; python changes restart the app")
    elif project.is_native_ui:
        say("[pywing dev] native UI mode; Python changes restart the app")
    else:
        say("[pywing dev] static frontend mode")

    lock = threading.Lock()
    state: _ReloadState = {
        "proc": None,
        "timer": None,
        "stopping": False,
        "pending_kind": None,
        "pending_reason": "",
    }

    def restart(reason: str) -> None:
        with lock:
            if state["stopping"]:
                return
            old: subprocess.Popen[bytes] | None = state["proc"]
            say(f"[pywing dev] restart python ({reason})")
            _stop_process(old)
            state["proc"] = _start_app(project, dev_url=dev_url)

    def soft_reload_ui(reason: str) -> None:
        # With Vite, the page already hot-updates; only soft-reload for static mode.
        if use_vite:
            say(f"[pywing dev] frontend change ({reason}) — dev server HMR")
            return
        say(f"[pywing dev] hot reload ui ({reason})")
        if not request_ui_reload(root):
            say("[pywing dev] ui reload signal failed; falling back to process restart")
            restart(reason)

    def flush_pending() -> None:
        with lock:
            kind = state["pending_kind"]
            reason = str(state["pending_reason"] or "")
            state["pending_kind"] = None
            state["pending_reason"] = ""
        if kind == "python":
            if on_python_change is not None:
                try:
                    on_python_change()
                except Exception as exc:  # noqa: BLE001 — dev loop must survive codegen errors
                    say(f"[pywing dev] python-change hook failed: {exc}")
            restart(reason)
        elif kind == "ui":
            soft_reload_ui(reason)

    def schedule(kind: str, reason: str) -> None:
        with lock:
            if state["stopping"]:
                return
            prev = state["pending_kind"]
            if prev == "python" or kind == "python":
                state["pending_kind"] = "python"
            else:
                state["pending_kind"] = "ui"
            state["pending_reason"] = reason

            timer: threading.Timer | None = state["timer"]
            if timer is not None:
                timer.cancel()
            new_timer = threading.Timer(debounce_s, flush_pending)
            new_timer.daemon = True
            state["timer"] = new_timer
            new_timer.start()

    tracker = _ChangeTracker(root)

    class Handler(FileSystemEventHandler):
        def on_any_event(self, event: FileSystemEvent) -> None:
            event_type = str(getattr(event, "event_type", ""))
            if event_type not in _CONTENT_EVENT_TYPES:
                return
            if getattr(event, "is_directory", False):
                return
            src = Path(str(event.src_path))
            if _should_ignore(src, root):
                return
            name = src.name
            if name.endswith("~") or (name.startswith(".") and name.endswith(".swp")):
                return
            kind = classify_change(src, root)
            if kind is None:
                return
            # While Vite runs, ignore noisy frontend watchers for process control.
            if use_vite and kind == "ui":
                return
            if not tracker.accept(event_type, src):
                return
            try:
                rel = src.relative_to(root)
            except ValueError:
                rel = src
            schedule(kind, f"{event_type}: {rel}")

    say(f"[pywing dev] watching {root}")
    handler = Handler()
    observer = Observer()
    observer.schedule(handler, str(root), recursive=True)
    observer.start()
    restart("initial start")
    say(
        "[pywing dev] app launched - edit src/ for HMR or src-pywing/ to "
        "restart Python; Ctrl+C to stop"
    )

    try:
        while True:
            proc: subprocess.Popen[bytes] | None = state["proc"]  # type: ignore[assignment]
            if proc is not None and proc.poll() is not None:
                say(f"[pywing dev] app exited (code={proc.returncode})")
                break
            time.sleep(0.25)
    except KeyboardInterrupt:
        say("\n[pywing dev] stopping")
    finally:
        with lock:
            state["stopping"] = True
            timer = state["timer"]
            if isinstance(timer, threading.Timer):
                timer.cancel()
            _stop_process(state["proc"])  # type: ignore[arg-type]
        stop_frontend(vite_proc)
        clear_dev_state(root)
        observer.stop()
        observer.join(timeout=3)
