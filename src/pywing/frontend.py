"""Vite / npm frontend helpers for pywing apps."""

from __future__ import annotations

import os
import re
import shlex
import shutil
import socket
import subprocess
import threading
import time
from pathlib import Path
from typing import Callable

from pywing.project import PywingProject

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


def ensure_npm_install(project: PywingProject, *, log: LogFn | None = None) -> None:
    say = log or (lambda m: print(m, flush=True))
    ensure_node()
    if not (project.root / "package.json").is_file():
        raise RuntimeError(f"no package.json in {project.root}")
    if (project.root / "node_modules").is_dir():
        return
    say("[pywing] npm install (first run)")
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


def _with_vite_bind_flags(command: str, *, host: str, port: int) -> str:
    """Ensure Vite bind flags: host, port, and strictPort (Tauri-like, no port hopping)."""
    cmd = command.strip()
    extras: list[str] = []
    if "--host" not in cmd:
        extras.append(f"--host {host}")
    if "--port" not in cmd:
        extras.append(f"--port {port}")
    # Always require strictPort so Vite fails instead of picking another port.
    if "--strictPort" not in cmd:
        extras.append("--strictPort")
    if not extras:
        return cmd
    if " -- " in cmd:
        return f"{cmd} {' '.join(extras)}"
    return f"{cmd} -- {' '.join(extras)}"


def _url_port(url: str) -> int | None:
    """Best-effort port from an http(s) URL (None if missing/unparseable)."""
    text = url.strip().rstrip("/")
    if "://" in text:
        text = text.split("://", 1)[1]
    # strip path
    text = text.split("/", 1)[0]
    # strip userinfo
    if "@" in text:
        text = text.rsplit("@", 1)[-1]
    # IPv6 in brackets: [::1]:5173
    if text.startswith("["):
        _, _, rest = text.partition("]")
        if rest.startswith(":"):
            try:
                return int(rest[1:])
            except ValueError:
                return None
        return None
    if ":" not in text:
        return None
    _, _, port_s = text.rpartition(":")
    try:
        return int(port_s)
    except ValueError:
        return None


def _port_busy_error(host: str, port: int, url: str) -> RuntimeError:
    return RuntimeError(
        f"dev_url port {port} on {host} is already in use (expected {url}). "
        "Stop the other process, or change [build] dev_url and vite "
        "server.port to match. pywing will not reuse an unknown server on "
        "that port (Tauri-like strictPort)."
    )


def _normalize_npm_command(command: str) -> str:
    """Rewrite a leading ``npm`` to ``npm.cmd`` on Windows."""
    if os.name != "nt":
        return command
    if command == "npm" or command.startswith("npm "):
        return npm_cmd() + command[3:]
    return command


def _popen_dev_command(
    command: str,
    *,
    cwd: Path,
    env: dict[str, str],
    creationflags: int,
) -> subprocess.Popen[bytes]:
    """Start ``before_dev_command`` with stdout captured (for Vite Local: parsing)."""
    cmd = _normalize_npm_command(command)
    if os.name == "nt":
        return subprocess.Popen(
            cmd,
            cwd=str(cwd),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            shell=True,
            creationflags=creationflags,
        )

    try:
        parts = shlex.split(cmd)
    except ValueError:
        parts = []
    if parts and parts[0] in {"npm", "npm.cmd"}:
        parts[0] = npm_cmd()
        return subprocess.Popen(
            parts,
            cwd=str(cwd),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
    return subprocess.Popen(
        ["sh", "-lc", cmd],
        cwd=str(cwd),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )


def start_vite_dev(
    project: PywingProject,
    *,
    log: LogFn | None = None,
) -> tuple[subprocess.Popen[bytes] | None, str]:
    """Start the frontend via ``before_dev_command`` and return ``(process|None, dev_url)``."""
    say = log or (lambda m: print(m, flush=True))
    if project.dev_url is None:
        raise RuntimeError("pywing.toml [build] dev_url is not configured")

    host = project.dev_host
    port = project.dev_port
    url = project.dev_url

    if _port_open(host, port):
        # Fail-closed when we own starting the frontend (Tauri-like): never
        # silently attach to a foreign process on the configured port.
        if project.before_dev_command:
            raise _port_busy_error(host, port, url)
        # External-only mode: no before_dev_command — connect to the given URL.
        say(f"[pywing] reusing frontend at {url}")
        wait_http(url)
        return None, url

    if not project.before_dev_command:
        raise RuntimeError(
            f"dev server at {url} is not reachable and "
            "[build] before_dev_command is empty"
        )

    if (project.root / "package.json").is_file():
        ensure_npm_install(project, log=say)

    env = os.environ.copy()
    env.setdefault("BROWSER", "none")

    creationflags = 0
    if os.name == "nt":
        creationflags = subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore[attr-defined]

    command = _with_vite_bind_flags(
        project.before_dev_command, host=host, port=port
    )
    say(f"[pywing] {command}")
    proc = _popen_dev_command(
        command,
        cwd=project.root,
        env=env,
        creationflags=creationflags,
    )

    pattern = re.compile(r"Local:\s*(https?://\S+)", re.I)
    ready = False
    deadline = time.time() + 90.0
    assert proc.stdout is not None

    while time.time() < deadline:
        if proc.poll() is not None:
            leftover = proc.stdout.read().decode("utf-8", errors="replace")
            lower = leftover.lower()
            if "port" in lower and (
                "already" in lower or "in use" in lower or "eaddrinuse" in lower
            ):
                raise _port_busy_error(host, port, url)
            raise RuntimeError(f"frontend exited early:\n{leftover}")

        line = proc.stdout.readline()
        if line:
            text = line.decode("utf-8", errors="replace").rstrip()
            if text:
                say(f"[vite] {text}")
            match = pattern.search(text)
            if match:
                reported = match.group(1).rstrip("/")
                reported_port = _url_port(reported)
                if reported_port is not None and reported_port != port:
                    stop_process(proc)
                    raise RuntimeError(
                        f"frontend bound to {reported} but pywing.toml "
                        f"expects {project.dev_url}. Enable vite "
                        "server.strictPort and keep ports in sync — "
                        "pywing will not follow a different port."
                    )
                url = reported
                ready = True
                break
        if _port_open(host, port):
            ready = True
            break

    if not ready:
        stop_process(proc)
        raise TimeoutError(f"frontend did not become ready at {project.dev_url}")

    threading.Thread(target=_drain_stdout, args=(proc, say), daemon=True).start()
    wait_http(url, timeout_s=30.0)
    say(f"[pywing] frontend ready: {url}")
    return proc, url


def build_frontend(project: PywingProject, *, log: LogFn | None = None) -> Path:
    say = log or (lambda m: print(m, flush=True))
    if not project.before_build_command:
        raise RuntimeError("pywing.toml [build] before_build_command is not configured")
    if (project.root / "package.json").is_file():
        ensure_npm_install(project, log=say)
    say(f"[pywing] {project.before_build_command}")
    _run_shell(project.before_build_command, cwd=project.root)
    out = project.frontend_dist
    if not (out / "index.html").is_file():
        raise RuntimeError(f"frontend build missing {out / 'index.html'}")
    say(f"[pywing] frontend dist: {out}")
    return out


def frontend_url(
    *,
    default: str | None = None,
    base_dir: str | Path | None = None,
) -> str:
    """Resolve URL for App: Vite in ``pywing dev``, else toml ``app.url``, else pywing://."""
    env = os.environ.get("PYWING_DEV_URL")
    if env:
        return env
    if default is not None:
        return default

    from pywing.project import try_load_project

    start = Path(base_dir) if base_dir is not None else None
    project = try_load_project(start)
    if project is not None:
        return project.url

    from pywing.protocol import PYWING_INDEX_URL

    return PYWING_INDEX_URL
