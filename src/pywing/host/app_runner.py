"""Worker entry point and direct ``App.run()`` driver for the C++ native host."""

from __future__ import annotations

import ctypes as c
import logging
import os
import queue
import runpy
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pywing.automation_driver import (
    register_automation_driver,
    unregister_automation_driver,
)
from pywing.devprotocol import clear_dev_state, is_dev_mode, write_hwnd
from pywing.events import EMITTER
from pywing.host.backend import HostNativeBackend
from pywing.host.context import (
    PN_E_DEVICE_LOST,
    HostUiContext,
    load_host_library,
)
from pywing.host.native_children import NativeChildManager
from pywing.host.window_ops import (
    HostWindowController,
    set_client_size,
    set_window_title,
)
from pywing.platforms.capabilities import NotSupportedError
from pywing.project import load_project
from pywing.ui.automation import NativeAutomationDriver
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
            tuple[Callable[[], Any] | None, list[tuple[bool, Any]], threading.Event]
        ] = queue.Queue()
        self.context: HostUiContext | None = None
        self.backend: HostNativeBackend | None = None
        self.driver: NativeAutomationDriver | None = None
        self.controller: HostWindowController | None = None
        self._native_children: NativeChildManager | None = None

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

    def run(self) -> None:
        self.thread_id = threading.get_ident()
        try:
            self._run_inner()
        finally:
            self._cleanup()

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
            )
        if not self.app.plugins.startup(
            app=self.app,
            registry=self.app.registry,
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
                "secondary WebView windows are not supported in a native session; "
                "pass content=NativeView(...)"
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
            worked = native_worked > 0 or dispatched > 0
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
            list[tuple[bool, Any]],
            threading.Event,
        ],
    ) -> None:
        fn, box, done = item
        try:
            box.append((True, fn() if fn is not None else None))
        except BaseException as exc:  # noqa: BLE001 — propagate to poster thread
            box.append((False, exc))
        finally:
            done.set()

    def _cleanup(self) -> None:
        if self._cleaned:
            return
        self._cleaned = True
        self._stopping.set()

        def attempt(action: Callable[[], Any]) -> None:
            try:
                action()
            except Exception:  # noqa: BLE001 — teardown must continue
                logger.debug("native host cleanup step failed", exc_info=True)

        attempt(lambda: unregister_automation_driver(self.hwnd))
        if self._native_children is not None:
            attempt(self._native_children.close_all)
        if self.backend is not None:
            attempt(self.backend.destroy)
        if self._plugins_started:
            attempt(self.app.plugins.shutdown)
        attempt(lambda: reset_window_controller())
        attempt(lambda: EMITTER.set_transport(None))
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


def run_app(
    host_ptr: int,
    stop_ptr: int,
    app_root: str | Path,
    extra_args: list[str] | None = None,
) -> None:
    from pywing.content import WebView

    root = Path(app_root).resolve()
    os.chdir(root)
    os.environ["PYWING_PROJECT_ROOT"] = str(root)
    root_str = str(root)
    if root_str not in sys.path:
        sys.path.insert(0, root_str)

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
                and isinstance(value.content, (NativeView, WebView))
            ]
            if not candidates:
                return
            candidate = candidates[0]
            if isinstance(candidate.content, WebView):
                from pywing.host.webview_runner import run_webview_loop_for_app

                run_webview_loop_for_app(
                    candidate, int(host_ptr), int(stop_ptr or 0)
                )
            else:
                run_host_loop_for_app(
                    candidate, int(host_ptr), int(stop_ptr or 0)
                )
    finally:
        _WORKER_LOCAL.worker_mode = False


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
