"""Real-window end-to-end testing for pywing apps built on the automation bridge.

Usage in pytest (or plain Python)::

    from pywing.testing import launch

    def test_greet():
        with launch("src-pywing/main.py") as app:
            app.fill("input#name", "Ada")
            app.click("button#go", settle=True)
            assert app.text("#greeting") == "Hello, Ada!"
"""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import sysconfig
import tempfile
import time
import uuid
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from pywing.automation_client import (
    AutomationClientError,
    list_instances,
    send_request,
)
from pywing.project import load_project

__all__ = ["E2ESession", "E2ETimeoutError", "launch"]


class E2ETimeoutError(TimeoutError):
    """Raised when an E2E wait or app startup exceeds its deadline."""


def _window_arg(value: str | int | None) -> str | int | None:
    if isinstance(value, str):
        s = value.strip()
        if s and s.lstrip("-").isdigit():
            return int(s)
        return value
    return value


def _is_loopback_http_url(url: str) -> bool:
    from urllib.parse import urlsplit

    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    return parts.scheme in {"http", "https"} and parts.hostname in {
        "127.0.0.1",
        "localhost",
        "::1",
    }


class E2ESession:
    """A running WebView or Native UI app driven through AutomationPlugin.

    Construct via :func:`launch` and use as a context manager (starts in
    ``__enter__`` and closes the app in ``__exit__``), or call ``start()`` /
    ``close()`` directly.
    """

    def __init__(
        self,
        target: str | Path | None = None,
        *,
        executable: str | Path | None = None,
        manage_process: bool = True,
        python: str | Path | None = None,
        args: Sequence[str] | None = None,
        cwd: str | Path | None = None,
        url: str | None = None,
        window: int | str | None = None,
        env: Mapping[str, str] | None = None,
        session: str = "e2e",
        startup_timeout: float = 45.0,
        command_timeout: float = 20.0,
        screenshot_on_failure: bool = True,
        screenshots_dir: str | Path | None = None,
    ) -> None:
        if (target is None) == (executable is None):
            raise ValueError("pass exactly one of target (script/dir/toml) or executable=")
        self._target = Path(target) if target is not None else None
        # abspath (not resolve) so a venv's python symlink keeps its pyvenv.cfg.
        self._executable = (
            Path(os.path.abspath(str(Path(executable).expanduser())))
            if executable is not None
            else None
        )
        self._manage_process = bool(manage_process)
        self._python = str(python) if python is not None else sys.executable
        self._args = list(args or ())
        self._cwd = Path(cwd).resolve() if cwd is not None else None
        self._url = url
        self._default_window: int | str | None = _window_arg(window)
        self._env = dict(env or {})
        self._session_name = session
        self._startup_timeout = float(startup_timeout)
        self._command_timeout = float(command_timeout)
        self._screenshot_on_failure = bool(screenshot_on_failure)
        self._screenshots_dir = (
            Path(screenshots_dir).resolve() if screenshots_dir is not None else None
        )

        self._work_dir: Path | None = None
        self._runtime_dir: Path | None = None
        self._log_path: Path | None = None
        self._log_file: Any = None
        self._proc: subprocess.Popen[bytes] | None = None
        self._instance: dict[str, Any] | None = None
        self._last_window: int | str | None = None
        self._started = False
        self._closed = False

    def __enter__(self) -> E2ESession:
        return self.start()

    def __exit__(self, exc_type, exc, tb) -> None:
        if exc is not None:
            self._capture_failure_context(exc)
        self.close()

    @property
    def process(self) -> subprocess.Popen[bytes]:
        if self._proc is None:
            raise RuntimeError("session has not been started")
        return self._proc

    @property
    def pid(self) -> int:
        if self._instance is not None:
            return int(self._instance["pid"])
        return self.process.pid

    @property
    def temp_dir(self) -> Path:
        """Per-session work dir (runtime discovery + app.log).

        Removed automatically on close() when manage_process=True; left on
        disk when manage_process=False so a still-running app keeps its files.
        """
        if self._work_dir is None:
            raise RuntimeError("session has not been started")
        return self._work_dir

    @property
    def log_path(self) -> Path:
        if self._log_path is None:
            raise RuntimeError("session has not been started")
        return self._log_path

    @property
    def runtime_dir(self) -> Path:
        if self._runtime_dir is None:
            raise RuntimeError("session has not been started")
        return self._runtime_dir

    def start(self) -> E2ESession:
        if self._started:
            return self
        if self._url is not None and not _is_loopback_http_url(self._url):
            raise ValueError(
                f"launch(url=...) only accepts loopback http(s) URLs (e.g. http://127.0.0.1:5173), got {self._url!r}"
            )

        if self._executable is not None:
            if not self._executable.is_file():
                raise FileNotFoundError(f"executable not found: {self._executable}")
            cmd = [str(self._executable), *self._args]
            default_cwd = self._executable.parent
        else:
            assert self._target is not None
            target = self._target.expanduser().resolve()
            if target.is_dir() or target.name == "pywing.toml":
                project_root = target if target.is_dir() else target.parent
                project = load_project(project_root)
                entry = project.entry
                default_cwd = project.root
            elif target.is_file():
                entry = target
                default_cwd = target.parent
            else:
                raise FileNotFoundError(
                    f"pywing entry script or app directory not found: {target}"
                )
            cmd = [self._python, str(entry), *self._args]
        workdir = self._cwd or default_cwd

        work_dir = Path(tempfile.mkdtemp(prefix="pywing-e2e-")).resolve()
        runtime_dir = work_dir / "runtime"
        runtime_dir.mkdir(parents=True, exist_ok=True)
        log_path = work_dir / "app.log"
        log_file = open(log_path, "wb")  # noqa: SIM115 — closed in close()

        child_env = dict(os.environ)
        child_env.update(self._env)
        child_env.setdefault("PYWING_HOST_PYTHON_HOME", str(Path(sys.base_prefix)))
        paths = sysconfig.get_paths()
        site_dirs: list[str] = []
        for key in ("purelib", "platlib"):
            value = paths.get(key)
            if value and value not in site_dirs and os.path.isdir(value):
                site_dirs.append(value)
        if site_dirs:
            child_env.setdefault("PYWING_HOST_SITE_PACKAGES", os.pathsep.join(site_dirs))
        pywing_src = str(Path(__file__).resolve().parents[1])
        existing_pp = child_env.get("PYTHONPATH", "")
        child_env["PYTHONPATH"] = (
            pywing_src if not existing_pp else os.pathsep.join([pywing_src, existing_pp])
        )
        child_env["PYWING_AUTOMATION"] = "1"
        child_env["PYWING_AUTOMATION_HOME"] = str(runtime_dir)
        child_env.setdefault("PYTHONUNBUFFERED", "1")
        child_env.setdefault("PYTHONIOENCODING", "utf-8")
        if self._url is not None:
            child_env["PYWING_DEV_URL"] = self._url

        popen_kwargs: dict[str, Any] = {
            "cwd": str(workdir),
            "env": child_env,
            "stdout": log_file,
            "stderr": subprocess.STDOUT,
        }
        if os.name != "nt":
            popen_kwargs["start_new_session"] = True

        try:
            proc = subprocess.Popen(cmd, **popen_kwargs)
        except Exception:
            log_file.close()
            shutil.rmtree(work_dir, ignore_errors=True)
            raise

        self._work_dir = work_dir
        self._runtime_dir = runtime_dir
        self._log_path = log_path
        self._log_file = log_file
        self._proc = proc

        try:
            self._wait_until_ready(self._startup_timeout)
        except Exception:
            if proc.poll() is None:
                self._wait_or_terminate(proc)
            self.close()
            raise

        self._started = True
        return self

    def _wait_until_ready(self, timeout_s: float) -> None:
        assert self._runtime_dir is not None
        deadline = time.monotonic() + timeout_s
        last_err = ""
        while time.monotonic() < deadline:
            if self._proc is not None and self._proc.poll() is not None:
                raise RuntimeError(
                    f"app exited with code {self._proc.returncode} before becoming ready.\n"
                    f"--- app.log tail ---\n{self.logs_tail(4000)}"
                )
            instances = list_instances(root=self._runtime_dir, timeout=0.3)
            if instances:
                inst = instances[0]
                remaining = max(1.0, deadline - time.monotonic())
                snap_timeout = min(10.0, remaining)
                try:
                    send_request(
                        inst,
                        "snapshot",
                        {
                            "window": self._default_window,
                            "session": self._session_name,
                            "timeout": snap_timeout,
                        },
                        timeout=snap_timeout + 3.0,
                    )
                    self._instance = inst
                    return
                except AutomationClientError as exc:
                    last_err = str(exc)
            time.sleep(0.25)
        raise E2ETimeoutError(
            f"app did not become ready for automation within {timeout_s:.1f}s "
            f"(last error: {last_err or 'no discovery record yet'}).\n"
            f"--- app.log tail ---\n{self.logs_tail(4000)}"
        )

    def _require_instance(self) -> dict[str, Any]:
        if self._closed:
            raise RuntimeError("E2E session is already closed")
        if self._proc is None or self._instance is None:
            raise RuntimeError("E2E session has not been started")
        if self._proc.poll() is not None:
            raise RuntimeError(
                f"app process exited unexpectedly with code {self._proc.returncode}.\n"
                f"--- app.log tail ---\n{self.logs_tail(3000)}"
            )
        return self._instance

    def _call(
        self, method: str, params: dict[str, Any] | None = None, *, timeout: float | None = None
    ) -> Any:
        inst = self._require_instance()
        raw_params = dict(params or {})
        p: dict[str, Any] = {
            k: v for k, v in raw_params.items() if not (k == "window" and v is None)
        }
        p.setdefault("session", self._session_name)
        if method != "windows":
            w = p.get("window", self._default_window)
            p["window"] = self._default_window if w is None else _window_arg(w)
            self._last_window = p["window"]
        budget = float(timeout if timeout is not None else self._command_timeout)
        p.setdefault("timeout", budget)
        try:
            return send_request(inst, method, p, timeout=budget + 5.0)
        except AutomationClientError as exc:
            if self._proc is not None and self._proc.poll() is not None:
                raise RuntimeError(
                    f"app exited during {method!r} (code {self._proc.returncode}).\n"
                    f"--- app.log tail ---\n{self.logs_tail(3000)}"
                ) from exc
            raise

    def logs_tail(self, max_chars: int = 4000) -> str:
        if self._log_path is None or not self._log_path.is_file():
            return ""
        data = self._log_path.read_bytes()
        return data[-max_chars:].decode("utf-8", errors="replace")

    def windows(self) -> list[dict[str, Any]]:
        return list(self._call("windows") or [])

    def snapshot(
        self, *, interactive: bool = False, full: bool = False, window: int | str | None = None
    ) -> str:
        result = self._call(
            "snapshot",
            {"interactive": interactive, "full": full, "window": _window_arg(window)},
        )
        return str(result.get("text") or "")

    def find_ref(
        self,
        text: str,
        *,
        interactive: bool = False,
        window: int | str | None = None,
    ) -> str:
        tree = self.snapshot(interactive=interactive, window=window)
        for line in tree.splitlines():
            stripped = line.strip()
            if text in stripped:
                return stripped.split(" ", 1)[0]
        raise AssertionError(
            f"no element line containing {text!r} found in snapshot:\n{tree}"
        )

    def _action(
        self,
        method: str,
        params: dict[str, Any],
        *,
        settle: bool,
        window: int | str | None,
        timeout: float | None,
    ) -> str:
        payload = dict(params)
        payload["settle"] = bool(settle)
        payload["window"] = _window_arg(window)
        result = self._call(method, payload, timeout=timeout)
        return str(result.get("diff") or "") if settle else ""

    def click(
        self, selector: str, *, settle: bool = True, window: int | str | None = None, timeout: float | None = None
    ) -> str:
        return self._action("click", {"selector": selector}, settle=settle, window=window, timeout=timeout)

    def press(
        self, selector: str, *, settle: bool = True, window: int | str | None = None, timeout: float | None = None
    ) -> str:
        return self._action("press", {"selector": selector}, settle=settle, window=window, timeout=timeout)

    def hover(
        self, selector: str | None = None, *, settle: bool = True, window: int | str | None = None, timeout: float | None = None
    ) -> str:
        return self._action("hover", {"selector": selector or ""}, settle=settle, window=window, timeout=timeout)

    def wheel(
        self, selector: str | None = None, *, dx: float = 0.0, dy: float = -120.0,
        settle: bool = True, window: int | str | None = None, timeout: float | None = None,
    ) -> str:
        return self._action(
            "wheel", {"selector": selector or "", "dx": dx, "dy": dy},
            settle=settle, window=window, timeout=timeout,
        )

    def drag(
        self, selector: str, *, dx: float = 80.0, dy: float = 0.0,
        settle: bool = True, window: int | str | None = None, timeout: float | None = None,
    ) -> str:
        return self._action(
            "drag", {"selector": selector, "dx": dx, "dy": dy},
            settle=settle, window=window, timeout=timeout,
        )

    def fill(
        self, selector: str, value: str, *, settle: bool = True, window: int | str | None = None, timeout: float | None = None
    ) -> str:
        return self._action(
            "fill", {"selector": selector, "value": str(value)}, settle=settle, window=window, timeout=timeout
        )

    def key(
        self,
        *keys: str,
        selector: str | None = None,
        settle: bool = True,
        window: int | str | None = None,
        timeout: float | None = None,
    ) -> str:
        params: dict[str, Any] = {"keys": list(keys)}
        if selector is not None:
            params["selector"] = selector
        return self._action("key", params, settle=settle, window=window, timeout=timeout)

    def type_text(
        self, text: str, *, settle: bool = True, window: int | str | None = None, timeout: float | None = None
    ) -> str:
        return self._action("type", {"text": str(text)}, settle=settle, window=window, timeout=timeout)

    def text(
        self, selector: str, *, window: int | str | None = None, timeout: float | None = None
    ) -> str:
        result = self._call(
            "text",
            {"selector": selector, "window": _window_arg(window)},
            timeout=timeout,
        )
        return str(result.get("value") or "")

    def eval(
        self, expr: str, *, window: int | str | None = None, timeout: float | None = None
    ) -> Any:
        result = self._call(
            "eval",
            {"expr": str(expr), "window": _window_arg(window), "settle": False},
            timeout=timeout,
        )
        return result.get("result")

    def wait_until(
        self,
        expr: str,
        *,
        timeout: float = 10.0,
        poll: float = 0.2,
        window: int | str | None = None,
    ) -> Any:
        deadline = time.monotonic() + float(timeout)
        last_value: Any = None
        while True:
            remaining = deadline - time.monotonic()
            attempt_timeout = max(1.0, min(4.0, remaining))
            try:
                last_value = self.eval(expr, window=window, timeout=attempt_timeout)
            except AutomationClientError as exc:
                # A script can land in a pre-navigation context and get wiped;
                # treat transport/script timeouts as retryable until deadline.
                if time.monotonic() >= deadline:
                    raise E2ETimeoutError(
                        f"wait_until({expr!r}) timed out after {timeout}s ({exc})"
                    ) from exc
                time.sleep(min(float(poll), 0.5))
                continue
            if last_value:
                return last_value
            if time.monotonic() >= deadline:
                raise E2ETimeoutError(
                    f"wait_until({expr!r}) timed out after {timeout}s (last value: {last_value!r})"
                )
            time.sleep(min(float(poll), 0.5))

    def wait_for(
        self,
        selector: str,
        *,
        text: str | None = None,
        timeout: float = 10.0,
        poll: float = 0.2,
        window: int | str | None = None,
    ) -> str:
        deadline = time.monotonic() + float(timeout)
        last_error = ""
        while True:
            attempt_timeout = max(1.0, min(3.0, deadline - time.monotonic()))
            try:
                value = self.text(selector, window=window, timeout=attempt_timeout)
                if text is None or text in value:
                    return value
                last_error = f"current text was {value!r}"
            except AutomationClientError as exc:
                last_error = str(exc)
            if time.monotonic() >= deadline:
                raise E2ETimeoutError(
                    f"wait_for({selector!r}, text={text!r}) timed out after {timeout}s: {last_error}"
                )
            time.sleep(min(float(poll), 0.5))

    def screenshot(self, path: str | Path, *, window: int | str | None = None) -> Path:
        out = Path(path).expanduser().resolve()
        result = self._call(
            "screenshot",
            {"path": str(out), "window": _window_arg(window)},
        )
        return Path(str(result["path"]))

    def _capture_failure_context(self, exc: BaseException) -> None:
        notes: list[str] = []
        if self._instance is not None and self._proc is not None and self._proc.poll() is None:
            target_window = self._last_window if self._last_window is not None else self._default_window
            try:
                tree = self.snapshot(window=target_window)
                notes.append(
                    f"Last UI snapshot (window={target_window}):\n"
                    + (tree[:3000] or "(empty snapshot)")
                )
            except Exception as snap_exc:  # noqa: BLE001 — never mask original failure
                notes.append(f"(snapshot failed during teardown: {snap_exc})")

            if self._screenshot_on_failure:
                try:
                    out_dir = self._screenshots_dir or (Path.cwd() / "test-results")
                    out_dir.mkdir(parents=True, exist_ok=True)
                    stamp = time.strftime("%Y%m%d-%H%M%S")
                    target = out_dir / f"e2e-failure-{stamp}-{uuid.uuid4().hex[:6]}.png"
                    self.screenshot(target, window=target_window)
                    notes.append(f"Failure screenshot: {target}")
                except Exception as shot_exc:  # noqa: BLE001
                    notes.append(f"(failure screenshot unavailable: {shot_exc})")

        log_tail = self.logs_tail(3000)
        if log_tail.strip():
            notes.append("app.log tail:\n" + log_tail)
        for note in notes:
            try:
                exc.add_note(note)
            except Exception:  # noqa: BLE001
                pass

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True

        if not self._manage_process:
            # Detach only: leave the process running (caller verifies self-exit),
            # and leave work_dir/app.log/discovery intact for the live process.
            if self._log_file is not None:
                try:
                    self._log_file.close()
                except Exception:  # noqa: BLE001
                    pass
                self._log_file = None
            return

        proc = self._proc
        if proc is not None:
            try:
                if proc.poll() is None and os.name == "nt":
                    # Graceful WM_CLOSE to native windows so on_shutdown hooks run.
                    try:
                        import ctypes

                        user32 = ctypes.WinDLL("user32", use_last_error=True)
                        user32.PostMessageW.argtypes = [
                            ctypes.c_void_p,
                            ctypes.c_uint32,
                            ctypes.c_size_t,
                            ctypes.c_ssize_t,
                        ]
                        user32.PostMessageW.restype = ctypes.c_bool
                        inst = self._instance
                        if inst is not None:
                            wins = send_request(inst, "windows", {}, timeout=2.0) or []
                            for w in wins:
                                hwnd = int(w.get("id") or 0)
                                if hwnd:
                                    user32.PostMessageW(ctypes.c_void_p(hwnd), 0x0010, 0, 0)
                    except Exception:  # noqa: BLE001
                        pass
                self._wait_or_terminate(proc)
            except Exception:  # noqa: BLE001 — cleanup must not throw over test errors
                pass

        if self._log_file is not None:
            try:
                self._log_file.close()
            except Exception:  # noqa: BLE001
                pass
            self._log_file = None

        if self._work_dir is not None:
            shutil.rmtree(self._work_dir, ignore_errors=True)

    @staticmethod
    def _wait_or_terminate(proc: subprocess.Popen[bytes]) -> None:
        if os.name == "nt":
            try:
                proc.wait(timeout=1.5)
                return
            except subprocess.TimeoutExpired:
                proc.terminate()
        else:
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
            except Exception:  # noqa: BLE001
                proc.terminate()
        try:
            proc.wait(timeout=3.0)
        except subprocess.TimeoutExpired:
            proc.kill()
            try:
                proc.wait(timeout=3.0)
            except subprocess.TimeoutExpired:
                pass


def launch(
    target: str | Path | None = None,
    *,
    executable: str | Path | None = None,
    manage_process: bool = True,
    python: str | Path | None = None,
    args: Sequence[str] | None = None,
    cwd: str | Path | None = None,
    url: str | None = None,
    window: int | str | None = None,
    env: Mapping[str, str] | None = None,
    session: str = "e2e",
    startup_timeout: float = 45.0,
    command_timeout: float = 20.0,
    screenshot_on_failure: bool = True,
    screenshots_dir: str | Path | None = None,
) -> E2ESession:
    """Launch a real pywing app for end-to-end tests.

    Pass exactly one of ``target`` (Python entry script like
    ``"src-pywing/main.py"``, app directory, or ``pywing.toml``) or ``executable``
    (a built binary, e.g. a fastbuild ``dir`` bundle executable). Pass ``url``
    to point at a running loopback dev server (sets ``PYWING_DEV_URL``).

    With ``manage_process=True`` (default), closing the session terminates the
    app if it is still running and removes temp discovery/log files. With
    ``manage_process=False``, closing only detaches (the process keeps running
    so tests can assert it exits on its own and leaves no residual processes);
    ``temp_dir`` stays on disk until the caller removes it.

    Returns an :class:`E2ESession` for use as ``with launch(...) as app:``.

    Native UI projects work through the same session methods: ``fill``,
    ``click``, ``press``, ``key``, ``type_text``, ``text``, ``snapshot``,
    ``wait_for``, ``windows`` and ``screenshot``. Native selectors can be refs,
    ``role=...``, ``text=...`` or label text. ``eval`` and ``wait_until`` remain
    WebView-only because they evaluate JavaScript. Native projects should set
    ``[app] ui = "native"`` so Vite and frontend assets are not required.
    """
    return E2ESession(
        target,
        executable=executable,
        manage_process=manage_process,
        python=python,
        args=args,
        cwd=cwd,
        url=url,
        window=window,
        env=env,
        session=session,
        startup_timeout=startup_timeout,
        command_timeout=command_timeout,
        screenshot_on_failure=screenshot_on_failure,
        screenshots_dir=screenshots_dir,
    )
