"""Client helpers for talking to running pywing AutomationPlugin instances."""

from __future__ import annotations

import json
import os
import re
import socket
import time
from pathlib import Path
from typing import Any

from pywing.plugins.automation import default_runtime_dir

MAX_REPLY_BYTES = 32 * 1024 * 1024
SESSION_NAME_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")


class AutomationClientError(RuntimeError):
    """Raised when an automation instance or request cannot be completed."""


def runtime_dir() -> Path:
    return default_runtime_dir()


def parse_duration_seconds(text: str | float | int) -> float:
    if isinstance(text, (int, float)):
        value = float(text)
    else:
        s = str(text).strip().lower()
        if s.endswith("ms"):
            value = float(s[:-2]) / 1000.0
        elif s.endswith("s"):
            value = float(s[:-1])
        else:
            value = float(s)
    if value <= 0:
        raise ValueError(f"timeout must be positive, got {text!r}")
    return value


def _recv_line(sock: socket.socket, limit: int = MAX_REPLY_BYTES) -> bytes:
    buf = bytearray()
    while len(buf) < limit:
        chunk = sock.recv(65536)
        if not chunk:
            break
        buf.extend(chunk)
        if b"\n" in chunk:
            break
    if not buf:
        raise AutomationClientError("automation connection closed before a reply arrived")
    return bytes(buf).split(b"\n", 1)[0]


def send_request(
    instance: dict[str, Any],
    method: str,
    params: dict[str, Any] | None = None,
    *,
    timeout: float = 30.0,
) -> Any:
    import uuid

    host = str(instance.get("host") or "127.0.0.1")
    port = int(instance["port"])
    payload = {
        "id": uuid.uuid4().hex,
        "token": str(instance.get("token") or ""),
        "method": method,
        "params": params or {},
    }
    wire = (json.dumps(payload) + "\n").encode("utf-8")
    try:
        with socket.create_connection((host, port), timeout=min(timeout, 5.0)) as sock:
            sock.settimeout(timeout)
            sock.sendall(wire)
            raw = _recv_line(sock)
    except socket.timeout as exc:
        raise AutomationClientError(
            f"automation request {method!r} timed out after {timeout:.1f}s"
        ) from exc
    except OSError as exc:
        raise AutomationClientError(
            f"cannot connect to automation instance on port {port} (pid {instance.get('pid')}): {exc}"
        ) from exc

    try:
        reply = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise AutomationClientError("invalid JSON reply from automation instance") from exc
    if not isinstance(reply, dict) or not reply.get("ok"):
        err = reply.get("error") if isinstance(reply, dict) else None
        raise AutomationClientError(str(err or "automation request failed"))
    return reply.get("result")


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes

        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        handle = kernel32.OpenProcess(0x1000, False, int(pid))
        if not handle:
            return False
        kernel32.CloseHandle(handle)
        return True
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def list_instances(*, timeout: float = 0.4, root: Path | None = None) -> list[dict[str, Any]]:
    root = root if root is not None else runtime_dir()
    if not root.is_dir():
        return []
    instances: list[dict[str, Any]] = []
    for path in sorted(root.glob("*.json")):
        if not path.stem.isdigit():
            continue
        try:
            info = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(info, dict) or not info.get("port") or not info.get("token"):
            continue
        pid = int(info.get("pid") or 0)
        try:
            pong = send_request(info, "ping", {}, timeout=timeout)
        except AutomationClientError:
            if not _pid_alive(pid):
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    pass
            continue
        merged = dict(info)
        merged["title"] = pong.get("title")
        merged["windows"] = pong.get("windows") or []
        instances.append(merged)
    instances.sort(key=lambda i: int(i.get("pid") or 0))
    return instances


def _validate_session(session: str) -> str:
    if not SESSION_NAME_RE.match(session or ""):
        raise AutomationClientError(
            f"invalid session name {session!r}: use letters, digits, '.', '_' or '-' (max 64)"
        )
    return session


def _session_path(session: str, root: Path | None = None) -> Path:
    _validate_session(session)
    base = root if root is not None else runtime_dir()
    return base / "sessions" / f"{session}.json"


def load_session(session: str, root: Path | None = None) -> dict[str, Any]:
    path = _session_path(session, root)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def save_session(session: str, data: dict[str, Any], root: Path | None = None) -> None:
    path = _session_path(session, root)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data), encoding="utf-8")
    os.replace(tmp, path)


def clear_session(session: str, root: Path | None = None) -> bool:
    path = _session_path(session, root)
    if path.is_file():
        path.unlink(missing_ok=True)
        return True
    return False


def resolve_instance(
    *,
    pid: int | None = None,
    session: str = "default",
    timeout: float = 0.8,
) -> dict[str, Any]:
    instances = list_instances(timeout=min(timeout, 0.6))
    if pid is not None:
        for inst in instances:
            if int(inst["pid"]) == int(pid):
                return inst
        raise AutomationClientError(
            f"no reachable automation instance with pid {pid} "
            "(is it running with pyw dev, PYWING_AUTOMATION=1, or AutomationPlugin?)"
        )

    sess = load_session(session)
    sess_pid = sess.get("pid")
    if isinstance(sess_pid, int):
        for inst in instances:
            if int(inst["pid"]) == sess_pid:
                return inst

    env_pid = os.environ.get("PYWING_AUTOMATION_PID", "").strip()
    if env_pid.isdigit():
        for inst in instances:
            if int(inst["pid"]) == int(env_pid):
                return inst

    if len(instances) == 1:
        return instances[0]
    if not instances:
        raise AutomationClientError(
            "no running pywing automation instances found; run `pyw dev` "
            "(automation is enabled in dev) or start the app with PYWING_AUTOMATION=1"
        )
    pids = ", ".join(str(i["pid"]) for i in instances)
    raise AutomationClientError(
        f"multiple pywing automation instances running (pids: {pids}); "
        "pass --pid <pid> or attach a session with `pyw automation open --pid <pid>`"
    )


def resolve_window_ref(windows: list[dict[str, Any]], ref: Any) -> int:
    if ref is None or ref == "":
        for w in windows:
            if w.get("focused"):
                return int(w["id"])
        if windows:
            return int(windows[0]["id"])
        raise AutomationClientError("instance has no open windows")
    if isinstance(ref, str):
        s = ref.strip()
        if s.lstrip("-").isdigit():
            ref = int(s)
        else:
            for w in windows:
                if w.get("label") == s:
                    return int(w["id"])
            available = ", ".join(f"{w.get('id')}({w.get('label')})" for w in windows)
            raise AutomationClientError(
                f"no window with label {ref!r}; open windows: {available or '(none)'}"
            )
    for w in windows:
        if int(w.get("id") or 0) == int(ref):
            return int(w["id"])
    available = ", ".join(f"{w.get('id')}({w.get('label')})" for w in windows)
    raise AutomationClientError(
        f"no window with id {ref}; open windows: {available or '(none)'}"
    )


def format_windows_text(windows: list[dict[str, Any]], *, current: int | None = None) -> str:
    if not windows:
        return "(no open windows)"
    lines = []
    for w in windows:
        wid = w.get("id")
        marker = "*" if current is not None and wid == current else " "
        b = w.get("bounds") or {}
        size = f"{b.get('width', '?')}x{b.get('height', '?')}" if b else ""
        flags = []
        if w.get("focused"):
            flags.append("focused")
        if not w.get("visible", True):
            flags.append("hidden")
        flag_text = (" " + " ".join(flags)) if flags else ""
        label = w.get("label") or ""
        label_text = f" label={label}" if label else ""
        lines.append(
            f"{marker} id={wid}{label_text} {json.dumps(w.get('title') or '', ensure_ascii=False)} {size}{flag_text}".rstrip()
        )
    return "\n".join(lines)


def format_started(ts: Any) -> str:
    if not isinstance(ts, (int, float)):
        return ""
    return time.strftime("%H:%M:%S", time.localtime(ts))
