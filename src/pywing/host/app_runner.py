"""Worker entry point and direct ``App.run()`` driver for the C++ native host."""

from __future__ import annotations

import ctypes as c
import logging
import os
import queue
import runpy
import sys
import tempfile
import threading
import time
import traceback
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pywing.automation_driver import (
    register_automation_driver,
    unregister_automation_driver,
)
from pywing.devprotocol import clear_dev_state, dev_dir, is_dev_mode, write_hwnd
from pywing.host.backend import HostNativeBackend
from pywing.host.context import (
    PN_E_DEVICE_LOST,
    HostUiContext,
    load_host_library,
)
from pywing.host.native_children import NativeChildManager
from pywing.host.native_events import HostEventBridge
from pywing.host.window_ops import (
    HostWindowController,
    set_client_size,
    set_window_title,
)
from pywing.menu_api import reset_menu_controller
from pywing.platforms.capabilities import NotSupportedError
from pywing.project import load_project
from pywing.ui.automation import NativeAutomationDriver
from pywing.ui.dispatch import clear_ui_dispatcher, set_ui_dispatcher
from pywing.ui.native import NativeUiError, PnUiRect
from pywing.ui.view import NativeView
from pywing.window_api import install_window_controller, reset_window_controller

logger = logging.getLogger("pywing.host.app_runner")

_WORKER_LOCAL = threading.local()


def is_host_worker_thread() -> bool:
    return bool(getattr(_WORKER_LOCAL, "worker_mode", False))


def ensure_app_prepared(app: Any) -> None:
    if not getattr(app, "_pywing_host_prepared", False):
        app.prepare()
        app._pywing_host_prepared = True


def _window_controller_class() -> type[HostWindowController]:
    if sys.platform == "darwin":
        from pywing.host.mac_window_ops import MacHostWindowController

        return MacHostWindowController
    return HostWindowController


class _WorkerSession:
    def __init__(
        self,
        app: Any,
        host_ptr: int,
        stop_ptr: int = 0,
        *,
        dll: Any = None,
    ) -> None:
        self.app = app
        self.host_ptr = int(host_ptr)
        self.stop_ptr = int(stop_ptr or 0)
        self.dll = load_host_library(dll)
        self.hwnd = int(self.dll.pn_host_hwnd(self.host_ptr) or 0)
        self.thread_id: int | None = None
        self._stopping = threading.Event()
        self._cleaned = False
        self._plugins_started = False
        self._call_queue: queue.Queue[
            tuple[
                Callable[[], Any] | None,
                list[tuple[bool, Any]] | None,
                threading.Event | None,
            ]
        ] = queue.Queue()
        self.context: HostUiContext | None = None
        self.backend: HostNativeBackend | None = None
        self.driver: NativeAutomationDriver | None = None
        self.controller: HostWindowController | None = None
        self._native_children: NativeChildManager | None = None
        self._event_bridge: Any = None
        attach = getattr(self.app, "_attach_native_session", None)
        if callable(attach):
            attach(self)

    def post(self, fn: Callable[[], Any]) -> Any:
        if self.thread_id is not None and threading.get_ident() == self.thread_id:
            return fn()
        if self._stopping.is_set():
            raise RuntimeError("native host worker loop is stopping")
        done = threading.Event()
        box: list[tuple[bool, Any]] = []
        self._call_queue.put((fn, box, done))
        if not done.wait(20.0):
            raise TimeoutError("timed out waiting for native host worker thread")
        ok, value = box[0]
        if ok:
            return value
        raise value

    def post_async(self, fn: Callable[[], Any]) -> None:
        """Enqueue ``fn`` onto the worker loop without waiting for it."""
        if self._stopping.is_set():
            raise RuntimeError("native host worker loop is stopping")
        self._call_queue.put((fn, None, None))

    def run(self) -> None:
        self.thread_id = threading.get_ident()
        set_ui_dispatcher(self.post_async, self.thread_id, owner=self)
        try:
            self._run_inner()
        except Exception as exc:  # noqa: BLE001 — surface worker errors in-window
            self._handle_worker_failure(exc)
        finally:
            self._cleanup()

    def _handle_worker_failure(self, exc: Exception) -> None:
        root = Path(
            os.environ.get("PYWING_PROJECT_ROOT")
            or getattr(self.app, "base_dir", None)
            or Path.cwd()
        )
        title = str(getattr(getattr(self.app, "options", None), "title", "") or "pywing")
        try:
            present_worker_failure(
                self.dll,
                self.host_ptr,
                self.hwnd,
                exc,
                title,
                root,
                should_stop=lambda: self._stopping.is_set()
                or self._external_stop_requested(),
            )
        except Exception:  # noqa: BLE001 — never break worker teardown
            logger.exception("worker failure handler failed")

    def _run_inner(self) -> None:
        if not self.hwnd:
            raise RuntimeError("native host window handle is missing")
        self._wait_for_ui_loop()

        options = self.app.options
        if sys.platform == "darwin":
            self.dll.pn_host_window_set_title(
                self.host_ptr, str(options.title).encode("utf-8")
            )
            self.dll.pn_host_window_set_content_size(
                self.host_ptr, int(options.width), int(options.height)
            )
        else:
            set_window_title(self.hwnd, str(options.title))
            set_client_size(self.hwnd, int(options.width), int(options.height))

        self.context = HostUiContext(self.dll, self.host_ptr)
        self.controller = _window_controller_class()(
            self.hwnd,
            app=self.app,
            context=self.context,
            host_ptr=self.host_ptr,
            dll=self.dll,
            on_open=self._open_child_from_controller,
        )
        self._native_children = NativeChildManager(
            dll=self.dll,
            app=self.app,
            parent_host_ptr=self.host_ptr,
        )
        install_window_controller(self.controller)
        if getattr(options, "material", None):
            self.controller.set_material(options.material)
        if not options.decorations:
            self.controller.set_decorations(False)
        if not options.resizable:
            self.controller.set_resizable(False)
        if options.always_on_top:
            self.controller.set_always_on_top(True)
        if options.icon or sys.platform == "win32":
            try:
                self.controller.set_icon(options.icon)
            except Exception:  # noqa: BLE001
                logger.debug("primary window icon unsupported", exc_info=True)

        self.backend = HostNativeBackend(
            self.hwnd,
            self.app.content,
            host_ptr=self.host_ptr,
            context=self.context,
            post=self.post,
            dll=self.dll,
            attach=False,
        )
        self.backend.builder.attach(self.app.content)
        self.backend.paint()

        ensure_app_prepared(self.app)
        if sys.platform == "darwin":
            from pywing.host.mac_services import create_mac_host_services

            controller = self.controller
            services = create_mac_host_services(
                call_on_ui=self.post,
                resolve_window=controller.resolve_window,
                host_ptr=self.host_ptr,
                dll=self.dll,
                resolve_host_ptr=lambda hwnd: int(
                    controller.window_states.get(int(hwnd), {}).get("host_ptr")
                    or self.host_ptr
                ),
            )
        else:
            from pywing.host.services import create_host_services

            services = create_host_services(
                call_on_ui=self.post,
                resolve_window=self.controller.resolve_window,
                host_ptr=self.host_ptr,
                dll=self.dll,
            )
        self._event_bridge = HostEventBridge(
            app=self.app,
            controller=self.controller,
            dll=self.dll,
            host_ptr=self.host_ptr,
            hwnd=self.hwnd,
            services=services,
            post=self.post,
            builder=self.backend.builder,
        )
        try:
            self._event_bridge.attach()
        except Exception:  # noqa: BLE001 — bridge must not block window startup
            logger.exception("native host event bridge attach failed")
        if not self.app.plugins.startup(
            app=self.app,
            base_dir=self.app.base_dir,
            services=services,
        ):
            return
        self._plugins_started = True

        self.driver = NativeAutomationDriver(self.backend, self.post)
        register_automation_driver(self.hwnd, self.driver)
        self.app.plugins.window_ready(self.hwnd)

        if is_dev_mode():
            project_root = Path(
                os.environ.get("PYWING_PROJECT_ROOT") or Path.cwd()
            )
            write_hwnd(project_root, self.hwnd)

        self._loop()

    def _wait_for_ui_loop(self, timeout: float = 15.0) -> None:
        deadline = time.monotonic() + timeout
        rect = PnUiRect()
        while time.monotonic() < deadline:
            if self._stopping.is_set() or self.dll.pn_host_should_quit(
                self.host_ptr
            ):
                raise RuntimeError("native host window closed before UI loop start")
            status = self.dll.pn_host_node_bounds(
                self.host_ptr, 1, c.byref(rect)
            )
            if status != PN_E_DEVICE_LOST:
                return
            time.sleep(0.01)
        raise TimeoutError("timed out waiting for native host UI loop to start")

    def _external_stop_requested(self) -> bool:
        if self.stop_ptr:
            try:
                return c.c_int32.from_address(self.stop_ptr).value != 0
            except (ValueError, OSError):
                return False
        return False

    def _open_child_from_controller(self, kwargs: dict[str, Any]) -> int:
        content = kwargs.get("content")
        if content is None:
            raise NotSupportedError(
                "secondary native windows require content=NativeView(...)"
            )
        if not isinstance(content, NativeView):
            raise NotSupportedError(
                "secondary window content must be a NativeView"
            )
        return int(self.post(lambda: self._open_native_child_sync(kwargs, content)))

    def _open_native_child_sync(
        self, kwargs: dict[str, Any], content: NativeView
    ) -> int:
        if self._native_children is None or self.controller is None:
            raise RuntimeError("native child manager is not ready")
        return self._native_children.open_native(
            self.host_ptr,
            kwargs,
            content,
            self.controller,
            self.post,
            dll=self.dll,
        )

    def _loop(self) -> None:
        assert self.backend is not None
        while not self._stopping.is_set():
            if self._external_stop_requested():
                break
            if self.dll.pn_host_app_quitting():
                break
            native_worked = (
                self._native_children.pump() if self._native_children is not None else 0
            )
            has_native_children = (
                self._native_children.has_live()
                if self._native_children is not None
                else False
            )
            primary_quit = bool(self.dll.pn_host_should_quit(self.host_ptr))
            if sys.platform == "darwin":
                alive_fn = getattr(self.dll, "pn_host_window_is_alive", None)
                primary_alive = (
                    bool(alive_fn(int(self.hwnd)))
                    if alive_fn is not None
                    else not primary_quit
                )
            else:
                from pywing.host.window_ops import _IsWindow

                primary_alive = bool(_IsWindow(self.hwnd))
            if (primary_quit or not primary_alive) and not has_native_children:
                break
            dispatched = 0
            if primary_alive and not primary_quit:
                try:
                    dispatched = self.backend.drain_events()
                except NativeUiError:
                    if self.dll.pn_host_should_quit(self.host_ptr) and not has_native_children:
                        break
                    if not self._native_children or not self._native_children.has_live():
                        raise
            bridge_count = 0
            if self._event_bridge is not None:
                try:
                    bridge_count = self._event_bridge.drain()
                except Exception:  # noqa: BLE001
                    logger.debug("host event bridge drain failed", exc_info=True)
            worked = native_worked > 0 or dispatched > 0 or bridge_count > 0
            if self._drain_posted(max_items=200) > 0:
                worked = True
            if not worked:
                try:
                    item = self._call_queue.get(timeout=0.01)
                    self._execute_posted(item)
                    self._drain_posted(max_items=199)
                except queue.Empty:
                    pass

    def _drain_posted(self, max_items: int) -> int:
        processed = 0
        for _ in range(max_items):
            try:
                item = self._call_queue.get_nowait()
            except queue.Empty:
                break
            self._execute_posted(item)
            processed += 1
        return processed

    def _execute_posted(
        self,
        item: tuple[
            Callable[[], Any] | None,
            list[tuple[bool, Any]] | None,
            threading.Event | None,
        ],
    ) -> None:
        fn, box, done = item
        if done is None:
            try:
                if fn is not None:
                    fn()
            except Exception:  # noqa: BLE001 — keep UI worker loop alive
                logger.exception("async posted UI callback failed")
            return
        try:
            result = fn() if fn is not None else None
            if box is not None:
                box.append((True, result))
        except BaseException as exc:  # noqa: BLE001 — propagate to poster thread
            if box is not None:
                box.append((False, exc))
        finally:
            done.set()

    def _cleanup(self) -> None:
        if self._cleaned:
            return
        self._cleaned = True
        self._stopping.set()
        clear_ui_dispatcher(owner=self)
        detach = getattr(self.app, "_detach_native_session", None)
        if callable(detach):
            try:
                detach(self)
            except Exception:  # noqa: BLE001 — teardown must continue
                logger.debug("app session detach failed", exc_info=True)

        def attempt(action: Callable[[], Any]) -> None:
            try:
                action()
            except Exception:  # noqa: BLE001 — teardown must continue
                logger.debug("native host cleanup step failed", exc_info=True)

        attempt(lambda: unregister_automation_driver(self.hwnd))
        if self._native_children is not None:
            attempt(self._native_children.close_all)
        if self._event_bridge is not None:
            attempt(self._event_bridge.close)
        attempt(reset_menu_controller)
        if self.backend is not None:
            attempt(self.backend.destroy)
        if self._plugins_started:
            attempt(self.app.plugins.shutdown)
        attempt(lambda: reset_window_controller())
        if is_dev_mode():
            attempt(
                lambda: clear_dev_state(
                    Path(
                        os.environ.get("PYWING_PROJECT_ROOT")
                        or self.app.base_dir
                        or Path.cwd()
                    )
                )
            )
        if not self.dll.pn_host_should_quit(self.host_ptr):
            attempt(lambda: self.dll.pn_host_post_quit(self.host_ptr))
        if self.context is not None:
            attempt(self.context.destroy)


def _worker_error_log_path(root: Path) -> Path:
    if is_dev_mode():
        candidate_dir = dev_dir(root)
        name = "worker-error.log"
    else:
        candidate_dir = Path(tempfile.gettempdir()) / "pywing"
        name = f"worker-error-{os.getpid()}.log"
    candidate_dir.mkdir(parents=True, exist_ok=True)
    return candidate_dir / name


def write_worker_error_log(root: Path, title: str, trace_text: str) -> Path | None:
    try:
        path = _worker_error_log_path(root)
        header = (
            f"=== pywing native worker failure ({time.strftime('%Y-%m-%d %H:%M:%S')}) ===\n"
            f"window title: {title}\n\n"
        )
        with path.open("a", encoding="utf-8") as handle:
            handle.write(header + trace_text + "\n")
        return path
    except OSError:
        fallback = Path(tempfile.gettempdir()) / f"pywing-worker-error-{os.getpid()}.log"
        try:
            fallback.write_text(trace_text, encoding="utf-8")
            return fallback
        except OSError:
            return None


def build_worker_error_transaction(
    summary: str, trace_text: str, log_path: str, hint: str
) -> bytes:
    import pywing.ui.protocol as p

    tx = p.Transaction()
    next_node = [900_000]

    def new_node(kind: Any) -> int:
        next_node[0] += 1
        node_id = next_node[0]
        tx.create_node(node_id, kind)
        return node_id

    def add_text(text_value: str, color: str, size: float, weight: int | None = None) -> int:
        node_id = new_node(p.NodeKind.TEXT)
        tx.set_property(node_id, p.PROP_TEXT, text_value[:4000])
        tx.set_property(node_id, p.PROP_COLOR, p.color(color))
        tx.set_property(node_id, p.PROP_FONT_SIZE, float(size))
        tx.set_property(node_id, p.PROP_TEXT_WRAP, p.WRAP_WRAP)
        if weight is not None:
            tx.set_property(node_id, p.PROP_FONT_WEIGHT, int(weight))
        return node_id

    root_id = new_node(p.NodeKind.COLUMN)
    tx.set_property(root_id, p.PROP_WIDTH, p.length("fill"))
    tx.set_property(root_id, p.PROP_HEIGHT, p.length("fill"))
    tx.set_property(root_id, p.PROP_BACKGROUND, p.color("#f8f5f5"))
    tx.set_property(root_id, p.PROP_PADDING, p.insets((24.0, 20.0, 24.0, 24.0)))
    tx.set_property(root_id, p.PROP_GAP, 10.0)

    header = add_text("pywing native worker error", "#b00020", 17.0, 700)
    summary_node = add_text(summary[:800], "#1d1d1f", 13.0, 600)

    scroll_id = new_node(p.NodeKind.SCROLL)
    tx.set_property(scroll_id, p.PROP_WIDTH, p.length("fill"))
    tx.set_property(scroll_id, p.PROP_HEIGHT, p.length("fill"))
    tx.set_property(scroll_id, p.PROP_FLEX_GROW, 1.0)

    inner_col = new_node(p.NodeKind.COLUMN)
    tx.set_property(inner_col, p.PROP_WIDTH, p.length("fill"))
    tx.set_property(inner_col, p.PROP_GAP, 2.0)
    lines = trace_text.rstrip().splitlines()[-40:] or [summary[:800]]
    line_nodes = [
        add_text(line if line.strip() else " ", "#2d2d2d", 11.0)
        for line in lines
    ]
    for line_id in line_nodes:
        tx.set_property(line_id, p.PROP_LINE_HEIGHT, 15.0)
    tx.set_children(inner_col, line_nodes)
    tx.set_children(scroll_id, [inner_col])

    note = add_text(f"Full traceback: {log_path}\n{hint}", "#6e6e73", 11.0)
    tx.set_children(root_id, [header, summary_node, scroll_id, note])
    tx.set_root_child(root_id)
    return tx.finish()


def run_host_loop_for_app(
    app: Any,
    host_ptr: int,
    stop_ptr: int = 0,
    *,
    dll: Any = None,
) -> None:
    """Run an already-constructed native ``App`` on a worker Python thread."""
    if not isinstance(getattr(app, "content", None), NativeView):
        raise RuntimeError("C++ host runtime requires app content to be a NativeView")
    _WorkerSession(app, host_ptr, stop_ptr, dll=dll).run()


def run_for_current_app(app: Any) -> None:
    """Route ``App.run()`` for native content into the C++ host runtime."""
    if is_host_worker_thread():
        _WORKER_LOCAL.app_run_invoked = True
        run_host_loop_for_app(
            app,
            _WORKER_LOCAL.host_ptr,
            _WORKER_LOCAL.stop_ptr,
        )
        return
    run_direct_app(app)


def _render_worker_error_panel(
    dll: Any, host_ptr: int, hwnd: int, summary: str, trace_text: str, log_path: str, hint: str
) -> bool:
    apply_sync = getattr(dll, "pn_host_apply_sync", None)
    frame_sync = getattr(dll, "pn_host_frame_sync", None)
    if apply_sync is None or frame_sync is None or not host_ptr:
        return False
    data = build_worker_error_transaction(summary, trace_text, log_path, hint)
    buffer = c.create_string_buffer(data)
    apply_sync(host_ptr, buffer, len(data))
    frame_sync(host_ptr)
    redraw = getattr(dll, "pn_host_request_redraw", None)
    if redraw is not None:
        redraw(host_ptr)
    try:
        if sys.platform == "win32":
            user32 = c.windll.user32
            user32.ShowWindow(c.c_void_p(hwnd), 9)
            user32.InvalidateRect(c.c_void_p(hwnd), None, 0)
        else:
            from pywing.host.context import PN_HOST_WINDOW_FOCUS, PN_HOST_WINDOW_SHOW

            action = getattr(dll, "pn_host_window_action", None)
            if action is not None:
                action(host_ptr, PN_HOST_WINDOW_SHOW, 0)
                action(host_ptr, PN_HOST_WINDOW_FOCUS, 0)
    except Exception:  # noqa: BLE001
        pass
    return True


def _hold_host_window_open(
    dll: Any,
    host_ptr: int,
    hwnd: int,
    should_stop: Callable[[], bool] | None = None,
) -> None:
    should_quit = dll.pn_host_should_quit
    app_quitting = getattr(dll, "pn_host_app_quitting", None)
    while should_stop is None or not should_stop():
        if should_quit(host_ptr):
            break
        if app_quitting is not None and app_quitting():
            break
        try:
            if sys.platform == "win32":
                from pywing.host.window_ops import _IsWindow

                if not _IsWindow(hwnd):
                    break
            else:
                alive_fn = getattr(dll, "pn_host_window_is_alive", None)
                if alive_fn is not None and not alive_fn(hwnd):
                    break
        except Exception:  # noqa: BLE001
            break
        time.sleep(0.05)


def present_worker_failure(
    dll: Any,
    host_ptr: int,
    hwnd: int,
    exc: Exception,
    title: str,
    root: Path,
    should_stop: Callable[[], bool] | None = None,
) -> bool:
    try:
        trace_text = "".join(
            traceback.format_exception(type(exc), exc, exc.__traceback__)
        )
        banner = f"\n[pywing] native UI worker failed:\n{trace_text}\n"
        written = False
        for stream in (sys.stderr, sys.stdout):
            if written:
                break
            try:
                if stream is not None:
                    stream.write(banner)
                    stream.flush()
                    written = True
            except Exception:  # noqa: BLE001
                continue

        log_path = write_worker_error_log(root, title, trace_text)
        log_label = str(log_path) if log_path is not None else "<log write failed>"
        summary = f"{type(exc).__name__}: {exc}"
        hint = (
            "Close this window to exit; pyw dev will restart on Python file changes."
            if is_dev_mode()
            else "Close this window to exit."
        )
        shown = False
        try:
            shown = _render_worker_error_panel(
                dll, host_ptr, hwnd, summary, trace_text, log_label, hint
            )
        except Exception:  # noqa: BLE001
            logger.debug("failed to render worker error view", exc_info=True)

        if shown:
            os.environ["_PYWING_WORKER_RC"] = "1"
            _hold_host_window_open(dll, host_ptr, hwnd, should_stop)
            return True

        if sys.platform == "win32":
            try:
                user32 = c.windll.user32
                msg = f"{summary}\n\nFull traceback: {log_label}\n\nSee stderr for details."
                user32.MessageBoxW(
                    c.c_void_p(hwnd),
                    msg,
                    "pywing native worker error",
                    0x10 | 0x40000,
                )
            except Exception:  # noqa: BLE001
                pass
    except Exception:  # noqa: BLE001 — never break worker teardown
        logger.exception("worker failure handler failed")
    return False


def run_app(
    host_ptr: int,
    stop_ptr: int,
    app_root: str | Path,
    extra_args: list[str] | None = None,
) -> None:

    root = Path(app_root).resolve()
    previous_cwd = Path.cwd()
    os.chdir(root)
    os.environ["PYWING_PROJECT_ROOT"] = str(root)
    root_str = str(root)
    if root_str not in sys.path:
        sys.path.insert(0, root_str)

    try:
        try:
            project = load_project(root)
            entry = project.entry
            if not entry.is_file() and entry.with_suffix(".pyc").is_file():
                entry = entry.with_suffix(".pyc")
            entry_dir = str(entry.parent.resolve())
            if entry_dir not in sys.path:
                sys.path.insert(0, entry_dir)
            sys.argv = [str(entry), *(str(arg) for arg in (extra_args or ()))]

            _WORKER_LOCAL.worker_mode = True
            _WORKER_LOCAL.host_ptr = int(host_ptr)
            _WORKER_LOCAL.stop_ptr = int(stop_ptr or 0)
            _WORKER_LOCAL.app_run_invoked = False
            try:
                namespace = runpy.run_path(str(entry), run_name="__main__")
                if not _WORKER_LOCAL.app_run_invoked:
                    from pywing.app import App

                    candidates = [
                        value
                        for value in namespace.values()
                        if isinstance(value, App)
                        and isinstance(value.content, NativeView)
                    ]
                    if not candidates:
                        return
                    candidate = candidates[0]
                    run_host_loop_for_app(
                        candidate, int(host_ptr), int(stop_ptr or 0)
                    )
            finally:
                _WORKER_LOCAL.worker_mode = False
        except Exception as exc:
            if not _WORKER_LOCAL.app_run_invoked:
                library = load_host_library()
                hwnd = int(library.pn_host_hwnd(int(host_ptr)) or 0)
                present_worker_failure(library, int(host_ptr), hwnd, exc, root.name, root)
            raise
    finally:
        _WORKER_LOCAL.worker_mode = False
        try:
            os.chdir(previous_cwd)
        except OSError:
            pass


def run_direct_app(app: Any) -> None:
    """Run ``App.run()`` on Python's thread with a worker app thread."""
    library = load_host_library()
    project_root = (
        app.project.root if getattr(app, "project", None) is not None else app.base_dir
    )
    os.environ.setdefault("PYWING_PROJECT_ROOT", str(project_root))
    title = str(app.options.title or "pywing").encode("utf-8")
    host_ptr = int(
        library.pn_host_create_window(
            title,
            max(1, int(app.options.width)),
            max(1, int(app.options.height)),
            0.0,
        )
        or 0
    )
    if not host_ptr:
        raise NativeUiError("pn_host_create_window failed")

    stop = c.c_int32(0)
    errors: list[BaseException] = []

    def worker_main() -> None:
        try:
            run_host_loop_for_app(
                app, host_ptr, c.addressof(stop), dll=library
            )
        except BaseException as exc:  # noqa: BLE001 — surface to main thread
            errors.append(exc)
            try:
                library.pn_host_post_quit(host_ptr)
            except Exception:  # noqa: BLE001
                pass

    thread = threading.Thread(
        target=worker_main, name="pywing-native-app", daemon=True
    )
    thread.start()
    try:
        library.pn_host_run_loop(host_ptr)
    finally:
        stop.value = 1
        thread.join(timeout=15.0)
        library.pn_host_destroy(host_ptr)
        if not thread.is_alive():
            library.pn_host_free(host_ptr)

    if errors:
        raise errors[0]


def run_app_main(
    host_ptr: int,
    stop_ptr: int,
    app_root: str | Path,
) -> int:
    """Run ``run_app`` on a worker thread while the caller runs ``pn_host_run_loop``."""
    library = load_host_library()
    local_stop = c.c_int32(0)
    effective_stop = int(stop_ptr or c.addressof(local_stop))
    errors: list[BaseException] = []

    def worker_main() -> None:
        try:
            run_app(host_ptr, effective_stop, app_root)
        except BaseException as exc:  # noqa: BLE001 — surface to main thread
            errors.append(exc)
            library.pn_host_post_quit(host_ptr)

    thread = threading.Thread(
        target=worker_main, name="pywing-host-main-app", daemon=True
    )
    thread.start()
    try:
        rc = int(library.pn_host_run_loop(host_ptr))
    finally:
        local_stop.value = 1
        thread.join(timeout=15.0)
    if errors:
        raise errors[0]
    return rc
