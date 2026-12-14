"""Vite / npm frontend helpers for pyw apps."""

from __future__ import annotations

import os
import re
import shutil
import socket
import subprocess
import threading
import time
from pathlib import Path
from typing import Callable

from pyw.project import PywProject

LogFn = Callable[[str], None]


def npm_cmd() -> str:
    return "npm.cmd" if os.name == "nt" else "npm"


def ensure_node() -> None:
    has_npm = shutil.which("npm") or shutil.which("npm.cmd")
    if shutil.which("node") is None or not has_npm:
        raise RuntimeError(
            "Node.js/npm not found. Install Node.js, then re-run.\n"
            "https://nodejs.org/"
        )


def ensure_npm_install(project: PywProject, *, log: LogFn | None = None) -> None:
    say = log or (lambda m: print(m, flush=True))
    ensure_node()
    if not (project.root / "package.json").is_file():
        raise RuntimeError(f"no package.json in {project.root}")
    if (project.root / "node_modules").is_dir():
        return
    say("[pyw] npm install (first run)")
    try:
        subprocess.run([npm_cmd(), "install"], cwd=str(project.root), check=True)
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(
            f"npm install failed with exit code {exc.returncode}. "
            "Check Node.js/npm and network, then retry."
        ) from exc


def _port_open(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.25)
        try:
            sock.connect((host, port))
            return True
        except OSError:
            return False


def wait_http(url: str, *, timeout_s: float = 60.0) -> None:
    # Imported lazily: urllib.request pulls in ssl and ~9 MB of OpenSSL when
    # an app is packaged, and only dev-mode needs this probe.
    import urllib.error
    import urllib.request

    deadline = time.time() + timeout_s
    last_err = ""
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1.0) as resp:
                if 200 <= getattr(resp, "status", 200) < 500:
                    return
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            last_err = str(exc)
        time.sleep(0.2)
    raise TimeoutError(f"frontend not ready at {url}: {last_err}")


def _drain_stdout(proc: subprocess.Popen[bytes], log: LogFn) -> None:
    if proc.stdout is None:
        return
    for raw in iter(proc.stdout.readline, b""):
        text = raw.decode("utf-8", errors="replace").rstrip()
        if text:
            log(f"[vite] {text}")


def stop_process(proc: subprocess.Popen[bytes] | None) -> None:
    if proc is None or proc.poll() is not None:
        return
    if os.name == "nt":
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


def _run_shell(command: str, *, cwd: Path) -> None:
    try:
        if os.name == "nt":
            subprocess.run(command, cwd=str(cwd), check=True, shell=True)
        else:
            subprocess.run(["sh", "-lc", command], cwd=str(cwd), check=True)
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(
            f"frontend command failed (exit {exc.returncode}): {command}"
        ) from exc


def start_vite_dev(
    project: PywProject,
    *,
    log: LogFn | None = None,
) -> tuple[subprocess.Popen[bytes] | None, str]:
    """Start Vite and return ``(process|None, dev_url)``."""
    say = log or (lambda m: print(m, flush=True))
    ensure_npm_install(project, log=say)

    host = project.dev_host
    port = project.dev_port
    url = project.dev_url

    if _port_open(host, port):
        say(f"[pyw] reusing frontend at {url}")
        wait_http(url)
        return None, url

    env = os.environ.copy()
    env.setdefault("BROWSER", "none")

    creationflags = 0
    if os.name == "nt":
        creationflags = subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore[attr-defined]

    say(f"[pyw] starting Vite on {host}:{port}")
    proc = subprocess.Popen(
        [
            npm_cmd(),
            "run",
            "dev",
            "--",
            "--host",
            host,
            "--port",
            str(port),
            "--strictPort",
        ],
        cwd=str(project.root),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        creationflags=creationflags,
    )

    pattern = re.compile(r"Local:\s*(https?://\S+)", re.I)
    ready = False
    deadline = time.time() + 90.0
    assert proc.stdout is not None

    while time.time() < deadline:
        if proc.poll() is not None:
            leftover = proc.stdout.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Vite exited early:\n{leftover}")

        line = proc.stdout.readline()
        if line:
            text = line.decode("utf-8", errors="replace").rstrip()
            if text:
                say(f"[vite] {text}")
            match = pattern.search(text)
            if match:
                url = match.group(1).rstrip("/")
                ready = True
                break
        if _port_open(host, port):
            ready = True
            break

    if not ready:
        stop_process(proc)
        raise TimeoutError(f"Vite did not become ready at {project.dev_url}")

    threading.Thread(target=_drain_stdout, args=(proc, say), daemon=True).start()
    wait_http(url, timeout_s=30.0)
    say(f"[pyw] frontend ready: {url}")
    return proc, url


def build_frontend(project: PywProject, *, log: LogFn | None = None) -> Path:
    say = log or (lambda m: print(m, flush=True))
    ensure_npm_install(project, log=say)
    say(f"[pyw] {project.before_build_command}")
    _run_shell(project.before_build_command, cwd=project.root)
    out = project.frontend_dist
    if not (out / "index.html").is_file():
        raise RuntimeError(f"frontend build missing {out / 'index.html'}")
    say(f"[pyw] frontend dist: {out}")
    return out


def frontend_url(*, default: str | None = None) -> str:
    """Resolve URL for App: Vite in ``pyw dev``, else ``pyw://localhost/``."""
    if default is None:
        from pyw.protocol import PYW_INDEX_URL

        default = PYW_INDEX_URL
    return os.environ.get("PYW_DEV_URL") or default
