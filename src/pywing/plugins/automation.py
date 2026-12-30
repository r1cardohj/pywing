"""In-process automation bridge for agents and external test drivers.

Listens on 127.0.0.1 with a random per-launch token and writes a discovery
record under ``~/.pywing/automation/<pid>.json``. Enabled automatically under
``pyw dev`` (``PYWING_DEV=1``) or explicitly via ``PYWING_AUTOMATION=1`` (or by
passing ``AutomationPlugin()`` to ``App(plugins=[...])``). Packaged apps do
not listen unless explicitly opted in.

Page scripts run through ``WindowController.execute_js`` and reply through the
existing plugin IPC command ``plugin:automation|__reply``, so no extra native
IPC channel is needed.
"""

from __future__ import annotations

import atexit
import hmac
import json
import logging
import os
import secrets
import socket
import threading
import time
import uuid
from functools import lru_cache
from pathlib import Path
from typing import Any

from pywing.automation_driver import get_automation_driver
from pywing.plugins.base import Plugin, PluginContext
from pywing.window_api import get_window

logger = logging.getLogger("pywing.automation")

PROBE_JS_PATH = Path(__file__).resolve().parent / "automation_probe.js"
DEFAULT_RUNTIME_SUBPATH = (".pywing", "automation")
AUTOMATION_REPLY_COMMAND = "plugin:automation|__reply"


class AutomationError(RuntimeError):
    """Raised inside the app when an automation request cannot complete."""


@lru_cache(maxsize=1)
def _probe_source() -> str:
    return PROBE_JS_PATH.read_text(encoding="utf-8")


def default_runtime_dir() -> Path:
    configured = os.environ.get("PYWING_AUTOMATION_HOME", "").strip()
    if configured:
        return Path(configured).expanduser().resolve()
    return Path.home().joinpath(*DEFAULT_RUNTIME_SUBPATH)


def automation_requested() -> bool:
    """Whether App should auto-attach an AutomationPlugin from environment."""
    raw = os.environ.get("PYWING_AUTOMATION", "").strip().lower()
    if raw in {"0", "false", "off", "no"}:
        return False
    if raw:
        return True
    return os.environ.get("PYWING_DEV") == "1"


def format_tree(entries: list[dict[str, Any]]) -> str:
    return "\n".join(
        "  " * int(entry.get("indent") or 0) + str(entry.get("line") or "")
        for entry in entries
    )


def compute_diff(old_lines: dict[str, str], new_entries: list[dict[str, Any]]) -> str:
    new_map = {str(e["ref"]): str(e["line"]) for e in new_entries}
    lines: list[str] = []
    for ref, old_line in old_lines.items():
        if ref not in new_map or new_map[ref] != old_line:
            lines.append(f"- {old_line}")
    for entry in new_entries:
        ref = str(entry["ref"])
        line = str(entry["line"])
        if ref not in old_lines or old_lines[ref] != line:
            lines.append(f"+ {line}")
    return "\n".join(lines)


def is_ref_selector(selector: str) -> bool:
    s = (selector or "").strip().lower()
    return (s.startswith("@e") or s.startswith("e")) and s.lstrip("@e").isdigit()


class AutomationPlugin(Plugin):
    name = "automation"

    def __init__(
        self,
        *,
        runtime_dir: str | Path | None = None,
        host: str = "127.0.0.1",
        port: int = 0,
    ) -> None:
        super().__init__()
        self._runtime_dir = Path(runtime_dir) if runtime_dir is not None else None
        self._host = host
        self._requested_port = int(port)
        self._token = secrets.token_hex(32)
        self._ctx: PluginContext | None = None
        self._server: socket.socket | None = None
        self._accept_thread: threading.Thread | None = None
        self._running = threading.Event()
        self._discovery_path: Path | None = None

        self._pending: dict[str, dict[str, Any]] = {}
        self._pending_lock = threading.Lock()

        self._state_lock = threading.RLock()
        self._session_locks: dict[str, threading.Lock] = {}
        self._snapshots: dict[tuple[str, int], dict[str, str]] = {}
        self._snapshot_opts: dict[tuple[str, int], dict[str, bool]] = {}
        self._ref_windows: dict[str, dict[str, int]] = {}

    def commands(self) -> dict[str, Any]:
        return {"__reply": self._handle_reply}

    @property
    def port(self) -> int:
        if self._server is None:
            raise AutomationError("automation server is not running")
        return int(self._server.getsockname()[1])

    def on_startup(self, ctx: PluginContext) -> bool:
        super().on_startup(ctx)
        self._ctx = ctx
        runtime_dir = (
            self._runtime_dir if self._runtime_dir is not None else default_runtime_dir()
        ).expanduser().resolve()
        runtime_dir.mkdir(parents=True, exist_ok=True)
        self._runtime_dir = runtime_dir
        if os.name != "nt":
            try:
                os.chmod(runtime_dir, 0o700)
            except OSError:
                logger.debug("could not chmod automation runtime dir", exc_info=True)

        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 0)
        server.bind((self._host, self._requested_port))
        server.listen(32)
        server.settimeout(0.5)
        self._server = server
        self._running.set()

        self._accept_thread = threading.Thread(
            target=self._accept_loop,
            name="pywing-automation-accept",
            daemon=True,
        )
        self._accept_thread.start()

        discovery = {
            "pid": os.getpid(),
            "port": self.port,
            "token": self._token,
            "host": self._host,
            "cwd": str(Path.cwd()),
            "executable": os.path.abspath(os.sys.executable),
            "started": time.time(),
            "app_title": getattr(getattr(ctx.app, "options", None), "title", None),
        }
        self._discovery_path = runtime_dir / f"{os.getpid()}.json"
        self._write_json_atomic(self._discovery_path, discovery)
        atexit.register(self._remove_discovery)
        logger.debug("automation listening on %s:%s", self._host, self.port)
        return True

    def on_shutdown(self) -> None:
        self._running.clear()
        server = self._server
        self._server = None
        if server is not None:
            try:
                server.close()
            except OSError:
                pass
        self._remove_discovery()
        with self._pending_lock:
            pending = list(self._pending.values())
            self._pending.clear()
        for entry in pending:
            entry["reply"] = {"ok": False, "error": "app is shutting down"}
            entry["event"].set()

    def _remove_discovery(self) -> None:
        path = self._discovery_path
        if path is not None:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass

    @staticmethod
    def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
        tmp = path.with_name(path.name + f".{uuid.uuid4().hex}.tmp")
        tmp.write_text(json.dumps(payload), encoding="utf-8")
        if os.name != "nt":
            try:
                os.chmod(tmp, 0o600)
            except OSError:
                pass
        os.replace(tmp, path)

    def _accept_loop(self) -> None:
        server = self._server
        if server is None:
            return
        while self._running.is_set():
            try:
                conn, _addr = server.accept()
            except socket.timeout:
                continue
            except OSError:
                if not self._running.is_set():
                    return
                continue
            thread = threading.Thread(
                target=self._serve_connection,
                args=(conn,),
                name="pywing-automation-conn",
                daemon=True,
            )
            thread.start()

    def _serve_connection(self, conn: socket.socket) -> None:
        msg_id: Any = None
        try:
            conn.settimeout(65.0)
            buf = bytearray()
            while len(buf) < 16 * 1024 * 1024:
                chunk = conn.recv(65536)
                if not chunk:
                    break
                buf.extend(chunk)
                if b"\n" in chunk:
                    break
            if not buf:
                return
            line = bytes(buf).split(b"\n", 1)[0]
            msg = json.loads(line.decode("utf-8"))
            if not isinstance(msg, dict):
                self._send_reply(conn, None, False, error="request must be a JSON object")
                return
            msg_id = msg.get("id")
            token = str(msg.get("token") or "")
            if not hmac.compare_digest(token, self._token):
                self._send_reply(conn, msg_id, False, error="unauthorized")
                return
            method = str(msg.get("method") or "")
            params = msg.get("params") or {}
            if not isinstance(params, dict):
                raise AutomationError("params must be an object")

            session = str(params.get("session") or "default")
            lock = self._lock_for_session(session, serialize=method != "ping")
            if lock is not None:
                with lock:
                    result = self._handle_request(method, params)
            else:
                result = self._handle_request(method, params)
            self._send_reply(conn, msg_id, True, result=result)
        except Exception as exc:  # noqa: BLE001 — report any failure to the client
            try:
                self._send_reply(
                    conn,
                    msg_id,
                    False,
                    error=str(exc) or type(exc).__name__,
                    error_type=type(exc).__name__,
                )
            except Exception:  # noqa: BLE001
                logger.debug("failed to send automation error reply", exc_info=True)
        finally:
            try:
                conn.close()
            except OSError:
                pass

    @staticmethod
    def _send_reply(
        conn: socket.socket,
        msg_id: Any,
        ok: bool,
        *,
        result: Any = None,
        error: str | None = None,
        error_type: str | None = None,
    ) -> None:
        payload: dict[str, Any] = {"id": msg_id, "ok": ok}
        if ok:
            payload["result"] = result
        else:
            payload["error"] = error or "automation request failed"
            if error_type:
                payload["error_type"] = error_type
        wire = (json.dumps(payload, default=str) + "\n").encode("utf-8")
        conn.sendall(wire)

    def _lock_for_session(self, session: str, *, serialize: bool) -> threading.Lock | None:
        if not serialize:
            return None
        with self._state_lock:
            lock = self._session_locks.get(session)
            if lock is None:
                lock = threading.Lock()
                self._session_locks[session] = lock
            return lock

    def _handle_request(self, method: str, params: dict[str, Any]) -> Any:
        if method == "ping":
            windows = self._list_windows_safe()
            app_title = None
            if self._ctx is not None:
                app_title = getattr(getattr(self._ctx.app, "options", None), "title", None)
            return {"pid": os.getpid(), "title": app_title, "windows": windows}
        if method == "windows":
            return self._list_windows_safe()
        if method == "snapshot":
            return self._do_snapshot(params)
        if method == "screenshot":
            return self._do_screenshot(params)
        if method in {
            "click", "press", "fill", "key", "type", "eval", "text",
            "hover", "wheel", "drag",
        }:
            return self._do_action(method, params)
        raise AutomationError(f"unknown automation method: {method!r}")

    def _list_windows_safe(self) -> list[dict[str, Any]]:
        try:
            return list(get_window().list_windows())
        except Exception:  # noqa: BLE001
            logger.debug("list_windows failed", exc_info=True)
            return []

    def _window_info(self, window_ref: Any = None) -> dict[str, Any]:
        info = get_window().get_info(window=window_ref)
        return dict(info or {})

    def _session_from(self, params: dict[str, Any]) -> str:
        return str(params.get("session") or "default")

    def _remember_refs(self, session: str, entries: list[dict[str, Any]], wid: int) -> None:
        with self._state_lock:
            ref_map = self._ref_windows.setdefault(session, {})
            for entry in entries:
                ref_map[str(entry["ref"])] = wid
            if len(ref_map) > 10000:
                keep = {str(e["ref"]) for e in entries}
                self._ref_windows[session] = {
                    k: v for k, v in ref_map.items() if k in keep
                }

    def _do_snapshot(self, params: dict[str, Any]) -> dict[str, Any]:
        session = self._session_from(params)
        info = self._window_info(params.get("window"))
        wid = int(info["id"])
        interactive = bool(params.get("interactive"))
        full = bool(params.get("full"))
        driver = get_automation_driver(wid)
        if driver is not None:
            snap = driver.snapshot(
                session, interactive=interactive, full=full
            )
            entries = list(snap.get("entries") or [])
            with self._state_lock:
                self._snapshots[(session, wid)] = {
                    str(e["ref"]): str(e["line"]) for e in entries
                }
                self._snapshot_opts[(session, wid)] = {
                    "interactive": interactive,
                    "full": full,
                }
            self._remember_refs(session, entries, wid)
            return {
                "text": format_tree(entries),
                "entries": entries,
                "title": "",
                "url": "",
                "window": wid,
            }
        snap = self._run_in_page(
            wid,
            {
                "action": "snapshot",
                "interactive": interactive,
                "full": full,
            },
            timeout_s=float(params.get("timeout") or 15.0),
        )
        entries = list(snap.get("entries") or [])
        with self._state_lock:
            self._snapshots[(session, wid)] = {
                str(e["ref"]): str(e["line"]) for e in entries
            }
            self._snapshot_opts[(session, wid)] = {
                "interactive": interactive,
                "full": full,
            }
        self._remember_refs(session, entries, wid)
        return {
            "text": format_tree(entries),
            "entries": entries,
            "title": snap.get("title", ""),
            "url": snap.get("url", ""),
            "window": wid,
        }

    def _do_screenshot(self, params: dict[str, Any]) -> dict[str, Any]:
        info = self._window_info(params.get("window"))
        wid = int(info["id"])
        out = Path(str(params["path"])).expanduser().resolve()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.unlink(missing_ok=True)
        partial = Path(str(out) + ".partial")
        partial.unlink(missing_ok=True)

        driver = get_automation_driver(wid)
        if driver is not None:
            driver.screenshot(str(out))
            return {
                "path": str(out),
                "size": out.stat().st_size if out.is_file() else 0,
                "window": wid,
            }
        get_window().screenshot(str(out), window=wid)
        timeout_s = max(1.0, float(params.get("timeout") or 15.0))
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            if out.is_file() and out.stat().st_size > 0:
                return {
                    "path": str(out),
                    "size": out.stat().st_size,
                    "window": wid,
                }
            time.sleep(0.04)
        partial.unlink(missing_ok=True)
        raise TimeoutError(f"webview screenshot timed out after {timeout_s:.1f}s")

    def _do_action(self, action: str, params: dict[str, Any]) -> dict[str, Any]:
        session = self._session_from(params)
        settle = bool(params.get("settle")) and action != "text"
        timeout_s = max(1.0, float(params.get("timeout") or 15.0))
        timeout_ms = int(max(0.0, float(params.get("settle_timeout_ms") or 8000)))

        selector = str(params.get("selector") or "")
        wid: int
        if selector and is_ref_selector(selector):
            with self._state_lock:
                ref_wid = self._ref_windows.get(session, {}).get(self._canon_ref(selector))
            if ref_wid is not None:
                wid = ref_wid
            else:
                wid = int(self._window_info(params.get("window"))["id"])
        else:
            wid = int(self._window_info(params.get("window"))["id"])

        with self._state_lock:
            opts = self._snapshot_opts.get((session, wid), {})
        interactive = bool(params.get("interactive", opts.get("interactive", False)))
        full = bool(params.get("full", opts.get("full", False)))

        page_req: dict[str, Any] = {
            "action": action,
            "settle": settle,
            "timeoutMs": timeout_ms,
            "interactive": interactive,
            "full": full,
        }
        if action in {"click", "press"}:
            page_req["selector"] = selector
        elif action == "fill":
            page_req["selector"] = selector
            page_req["value"] = str(params.get("value") or "")
        elif action == "key":
            page_req["keys"] = params.get("keys")
            page_req["selector"] = selector or None
        elif action == "type":
            page_req["text"] = str(params.get("text") or "")
        elif action == "text":
            page_req["selector"] = selector
            page_req["settle"] = False
        elif action == "eval":
            page_req["expr"] = str(params.get("expr") or "")
        elif action == "hover":
            page_req["selector"] = selector or None
        elif action == "wheel":
            page_req["selector"] = selector or None
            page_req["dx"] = float(params.get("dx", 0.0))
            page_req["dy"] = float(params.get("dy", -120.0))
        elif action == "drag":
            page_req["selector"] = selector
            page_req["dx"] = float(params.get("dx", 80.0))
            page_req["dy"] = float(params.get("dy", 0.0))

        driver = get_automation_driver(wid)
        if driver is not None:
            result = driver.action(action, session=session, params=page_req)
        elif action in {"hover", "wheel", "drag"}:
            raise AutomationError(f"{action} is only supported on native UI windows")
        else:
            result = self._run_in_page(wid, page_req, timeout_s=timeout_s)
        payload: dict[str, Any] = {"ok": True, "window": wid}
        if action == "text":
            return {"value": result.get("value", ""), "window": wid}
        if "result" in result and action == "eval":
            payload["result"] = result.get("result")
        if settle and "entries" in result:
            entries = list(result.get("entries") or [])
            with self._state_lock:
                old_lines = self._snapshots.get((session, wid))
                baseline = (
                    {str(e["ref"]): str(e["line"]) for e in entries}
                    if old_lines is None
                    else old_lines
                )
                diff = compute_diff(baseline, entries)
                self._snapshots[(session, wid)] = {
                    str(e["ref"]): str(e["line"]) for e in entries
                }
            self._remember_refs(session, entries, wid)
            payload["diff"] = diff
            payload["entries"] = entries
            payload["settled"] = result.get("settled")
        return payload

    @staticmethod
    def _canon_ref(selector: str) -> str:
        s = selector.strip().lower()
        return s if s.startswith("@") else "@" + s

    def _run_in_page(
        self, window_id: int, page_req: dict[str, Any], *, timeout_s: float
    ) -> dict[str, Any]:
        request_id = uuid.uuid4().hex
        event = threading.Event()
        entry: dict[str, Any] = {"event": event, "reply": None}
        with self._pending_lock:
            self._pending[request_id] = entry

        script = self._build_script(request_id, page_req)
        try:
            get_window().execute_js(script, window=window_id)
        except Exception:
            with self._pending_lock:
                self._pending.pop(request_id, None)
            raise

        if not event.wait(timeout_s):
            with self._pending_lock:
                self._pending.pop(request_id, None)
            raise TimeoutError(
                f"automation request timed out after {timeout_s:.1f}s "
                "(page may still be loading or window closed)"
            )
        reply = entry.get("reply") or {}
        if not reply.get("ok"):
            raise AutomationError(str(reply.get("error") or "automation page script failed"))
        result = reply.get("result")
        return result if isinstance(result, dict) else {}

    @staticmethod
    def _build_script(request_id: str, page_req: dict[str, Any]) -> str:
        payload_json = json.dumps(page_req)
        req_id_json = json.dumps(request_id)
        cmd_json = json.dumps(AUTOMATION_REPLY_COMMAND)
        return (
            "(() => {\n"
            + _probe_source()
            + "\n"
            + f"const __params = {payload_json};\n"
            + f"const __reqId = {req_id_json};\n"
            + f"const __cmd = {cmd_json};\n"
            + "const __reply = (ok, result, error) => {\n"
            + "  const send = () => {\n"
            + "    try {\n"
            + "      if (window.pywing && typeof window.pywing.invoke === 'function') {\n"
            + "        window.pywing.invoke(__cmd, {\n"
            + "          request_id: __reqId, ok: ok, result: result ?? null, error: error ?? null, window: '__self__'\n"
            + "        }).catch(() => {});\n"
            + "        return true;\n"
            + "      }\n"
            + "    } catch (_) {}\n"
            + "    return false;\n"
            + "  };\n"
            + "  if (!send()) {\n"
            + "    const start = Date.now();\n"
            + "    const timer = setInterval(() => {\n"
            + "      if (send() || Date.now() - start > 10000) clearInterval(timer);\n"
            + "    }, 50);\n"
            + "  }\n"
            + "};\n"
            + "window.__pywingAutomation.run(__params)\n"
            + "  .then(r => __reply(true, r, null))\n"
            + "  .catch(e => __reply(false, null, String((e && e.message) || e)));\n"
            + "})();"
        )

    def _handle_reply(
        self,
        request_id: str,
        ok: bool = True,
        result: Any = None,
        error: str | None = None,
        window: Any = None,
    ) -> dict[str, bool]:
        with self._pending_lock:
            entry = self._pending.pop(str(request_id), None)
        if entry is not None:
            entry["reply"] = {"ok": bool(ok), "result": result, "error": error}
            entry["event"].set()
        return {"ok": True}


__all__ = [
    "AutomationPlugin",
    "automation_requested",
    "compute_diff",
    "default_runtime_dir",
    "format_tree",
]
