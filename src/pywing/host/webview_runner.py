"""Worker runtime and direct ``App.run()`` driver for WebView on ``pywing_host``."""

from __future__ import annotations

import ctypes as c
import json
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

from pywing.async_runtime import AsyncRuntime
from pywing.bridge import bridge_source
from pywing.content import WebView
from pywing.devprotocol import (
    clear_dev_state,
    is_dev_mode,
    reload_marker_path,
    write_hwnd,
)
from pywing.events import EMITTER
from pywing.host.context import (
    PN_HOST_CLOSE_REQUESTED,
    PN_HOST_HOTKEY,
    PN_HOST_MENU_COMMAND,
    PN_HOST_TRAY_ICON,
    PN_HOST_WEB_MESSAGE,
    PN_HOST_WEB_NAVIGATION_COMPLETED,
    PN_HOST_WEB_NAVIGATION_STARTING,
    PN_HOST_WEB_NEW_WINDOW,
    PN_HOST_WEB_RESOURCE_REQUESTED,
    PN_HOST_WINDOW_CLOSED,
    bind_webview_host_abi,
    load_host_library,
)
from pywing.host.menus import (
    client_css_to_screen,
    find_menu_item_ids,
    menu_bar_to_host_json,
    popup_menu_to_host_json,
)
from pywing.host.native_children import NativeChildManager
from pywing.host.webview_backend import HostWebviewBackend, WebHostEvent
from pywing.host.window_ops import (
    HostWindowController,
    set_client_size,
    set_window_title,
)
from pywing.ipc import (
    cancel_all_for_app,
    cancel_window_for_app,
    tag_caller_window,
)
from pywing.menu import Menu, MenuItem
from pywing.menu_api import (
    RuntimeMenuController,
    install_menu_controller,
    reset_menu_controller,
)
from pywing.platforms.capabilities import NotSupportedError
from pywing.project import load_project
from pywing.protocol import (
    PYWING_CORS_ORIGIN,
    PYWING_ORIGIN,
    PYWING_SCHEME,
    guess_mime,
    is_pywing_url,
    map_pywing_uri,
    resolve_asset_root,
)
from pywing.security import (
    drop_untrusted_ipc,
    handle_new_window,
    policy_from_app,
    resolve_trusted_url,
)
from pywing.ui.native import NativeUiError
from pywing.window import normalize_theme
from pywing.window_api import (
    SELF_WINDOW,
    install_window_controller,
    reset_window_controller,
)

logger = logging.getLogger("pywing.host.webview_runner")


def _window_controller_class() -> type[HostWindowController]:
    if sys.platform == "darwin":
        from pywing.host.mac_window_ops import MacHostWindowController

        return MacHostWindowController
    return HostWindowController


class _WebViewSession:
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
        self.dll = bind_webview_host_abi(load_host_library(dll))
        self.hwnd = int(self.dll.pn_host_hwnd(self.host_ptr) or 0)
        self.thread_id: int | None = None
        self._stopping = threading.Event()
        self._cleaned = False
        self._plugins_started = False
        self._call_queue: queue.Queue[Any] = queue.Queue()
        self.runtime: AsyncRuntime | None = None
        self.backend = HostWebviewBackend(
            self.hwnd,
            host_ptr=self.host_ptr,
            dll=self.dll,
            bridge_js=bridge_source(),
        )
        self.controller: HostWindowController | None = None
        self.services: Any = None
        self.policy = policy_from_app(app)
        self.asset_root: Path | None = None
        self.asset_error: FileNotFoundError | None = None
        self.target_url = "about:blank"
        self._background = False
        self._background_deadline: float | None = None
        self._last_window_background: bool | None = None
        self._menu_overrides: dict[str, dict[str, bool]] = {}
        self._menu_cmd_map: dict[int, MenuItem] = {}
        self._menu_ids: set[str] = set()
        self._win_seq = 0
        self._native_children = NativeChildManager(
            dll=self.dll,
            app=self.app,
            parent_host_ptr=self.host_ptr,
            label_factory=self._next_window_label,
        )
        self._tray_added = False
        self._last_reload_check = 0.0
        self.background_destroy_after = app.background_destroy_after

    def post(self, fn: Callable[[], Any]) -> Any:
        if self.thread_id is not None and threading.get_ident() == self.thread_id:
            return fn()
        if self._stopping.is_set():
            raise RuntimeError("webview host worker loop is stopping")
        done = threading.Event()
        box: list[tuple[bool, Any]] = []
        self._call_queue.put((fn, box, done))
        if not done.wait(20.0):
            raise TimeoutError("timed out waiting for webview host worker thread")
        ok, value = box[0]
        if ok:
            return value
        raise value

    def ensure_runtime(self) -> AsyncRuntime:
        if self.runtime is None:
            self.runtime = AsyncRuntime()
            self.runtime.start()
        return self.runtime

    def bridge_code(self) -> str:
        return self.backend.bridge_js

    def web_policy(self):
        return self.policy

    def run(self) -> None:
        self.thread_id = threading.get_ident()
        try:
            self._run_inner()
        finally:
            self._cleanup()

    def _run_inner(self) -> None:
        if not self.hwnd:
            raise RuntimeError("webview host window handle is missing")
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

        self._resolve_target_url()
        self.controller = _window_controller_class()(
            self.hwnd,
            app=self.app,
            host_ptr=self.host_ptr,
            dll=self.dll,
            webview=self.backend,
            on_background=self._on_controller_background,
            on_open=self._open_child_from_controller,
        )
        self.controller.window_states[self.hwnd]["url"] = self.target_url
        install_window_controller(self.controller)
        if getattr(options, "material", None):
            self.controller.set_material(options.material)
        if not options.decorations:
            self.controller.set_decorations(False)
        if not options.resizable:
            self.controller.set_resizable(False)
        if options.always_on_top:
            self.controller.set_always_on_top(True)
        if options.fullscreen:
            self.controller.set_fullscreen(True)
        if options.x is not None or options.y is not None:
            self.controller.set_bounds(x=options.x, y=options.y)
        if options.icon or sys.platform == "win32":
            try:
                self.controller.set_icon(options.icon)
            except Exception:  # noqa: BLE001
                logger.debug("primary window icon unsupported", exc_info=True)

        if not getattr(self.app, "_pywing_host_prepared", False):
            self.app.prepare()
            self.app._pywing_host_prepared = True

        self._init_menus_and_tray()
        if self.controller._close_to_tray_enabled(self.hwnd):
            self.dll.pn_host_set_close_interception(self.host_ptr, 1)
        if self.app.splash is not None:
            title = self.app.splash.text or str(options.title)
            subtitle = self.app.splash.subtitle or ""
            self.dll.pn_host_splash_start(
                self.host_ptr,
                str(title).encode("utf-8"),
                str(subtitle).encode("utf-8"),
            )

        if sys.platform == "darwin":
            from pywing.host.mac_services import create_mac_host_services

            controller = self.controller
            self.services = create_mac_host_services(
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

            self.services = create_host_services(
                call_on_ui=self.post,
                resolve_window=self.controller.resolve_window,
                host_ptr=self.host_ptr,
                dll=self.dll,
            )
        self.ensure_runtime()
        EMITTER.set_transport(self.queue_ipc_reply)

        if not self.app.plugins.startup(
            app=self.app,
            registry=self.app.registry,
            base_dir=self.app.base_dir,
            services=self.services,
        ):
            self.app.plugins.shutdown()
            return
        self._plugins_started = True

        self.backend.on_event = self._handle_web_event
        initial_background = bool(
            self.app.background_destroy_after is not None
        )
        self._create_webview(background_mode=initial_background)
        initially_background = bool(
            self._is_iconic(self.hwnd) or not self._is_window_visible(self.hwnd)
        )
        self._last_window_background = initially_background
        self.apply_background_mode(initially_background)
        if self.app.background_rgb is not None and self.backend.is_created:
            try:
                self.backend.set_background(self.app.background_rgb)
            except Exception:  # noqa: BLE001
                logger.debug("WebView background color unsupported", exc_info=True)

        self.app.plugins.window_ready(self.hwnd)
        if is_dev_mode():
            project_root = Path(
                os.environ.get("PYWING_PROJECT_ROOT") or Path.cwd()
            )
            write_hwnd(project_root, self.hwnd)

        self._loop()

    def _resolve_target_url(self) -> None:
        try:
            self.asset_root = resolve_asset_root(
                self.app.base_dir, self.app.frontend_dist
            )
        except FileNotFoundError as exc:
            self.asset_error = exc
            self.asset_root = None
        self.target_url = resolve_trusted_url(
            self.app.options.url or "about:blank",
            self.app.base_dir,
            asset_root=self.asset_root,
            policy=self.policy,
            what="app URL",
        )
        if (
            self.asset_root is None
            and is_pywing_url(self.target_url)
            and self.asset_error is not None
        ):
            raise self.asset_error

    def _create_webview(self, *, background_mode: bool = False) -> None:
        options = self.app.options
        url = self.target_url
        if is_pywing_url(url) and self.asset_root is None:
            url = options.url
        self.backend.create(
            url,
            devtools=bool(options.debug),
            context_menus=bool(options.debug),
            bridge_js=self.bridge_code(),
            scheme=PYWING_SCHEME,
            origin=PYWING_ORIGIN,
            background_mode=bool(background_mode),
        )
        accel_status = int(
            self.dll.pn_host_webview_set_browser_accelerator_keys(
                self.host_ptr,
                1 if (options.debug or options.browser_accelerator_keys) else 0,
            )
        )
        if accel_status < 0:
            logger.debug("browser accelerator setting unsupported: %s", accel_status)
        self.page_ready = False
        if not background_mode:
            self.backend.set_visible(True)

    @property
    def page_ready(self) -> bool:
        return self.backend.page_ready

    @page_ready.setter
    def page_ready(self, value: bool) -> None:
        self.backend.page_ready = bool(value)

    def _wait_for_ui_loop(self, timeout: float = 15.0) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self._stopping.is_set() or self.dll.pn_host_should_quit(
                self.host_ptr
            ):
                raise RuntimeError(
                    "webview host window closed before UI loop start"
                )
            if sys.platform == "darwin":
                alive_fn = getattr(self.dll, "pn_host_window_is_alive", None)
                if alive_fn is not None and alive_fn(int(self.hwnd)):
                    return
                time.sleep(0.01)
                continue
            out = c.c_void_p()
            status = int(
                self.dll.pn_host_snapshot_json(
                    self.host_ptr, 0, c.byref(out)
                )
            )
            if out.value:
                self.dll.pn_host_free_string(self.host_ptr, out)
            if status >= 0:
                return
            time.sleep(0.01)
        raise TimeoutError("timed out waiting for webview host UI loop to start")

    def _init_menus_and_tray(self) -> None:
        menu = self.app.menu
        self._menu_ids = find_menu_item_ids(menu) if menu is not None else set()
        install_menu_controller(
            RuntimeMenuController(
                run_on_ui=self.post,
                apply_checked=self._apply_menu_checked,
                apply_enabled=self._apply_menu_enabled,
                apply_popup=self._apply_popup,
                run_popup=self.post,
            )
        )
        if menu is not None:
            self._apply_menu_bar()
        if self.app.tray is not None or self.app.options.close_to_tray:
            tray = self.app.tray
            tooltip = (tray.tooltip if tray is not None else "") or str(
                self.app.options.title
            )
            icon_path = tray.icon if tray is not None else None
            if icon_path is None and sys.platform == "win32":
                from pywing.fastbuild.winapp import default_windows_icon

                default_icon = default_windows_icon()
                if default_icon.is_file():
                    icon_path = default_icon
            icon_str = ""
            if icon_path is not None:
                p = Path(icon_path).expanduser()
                if not p.is_absolute():
                    p = self.app.base_dir / p
                icon_str = str(p)
            status = self.dll.pn_host_tray_add(
                self.host_ptr,
                str(tooltip)[:127].encode("utf-8"),
                icon_str.encode("utf-8"),
            )
            if status >= 0:
                self._tray_added = True

    def _apply_menu_bar(self) -> None:
        menu = self.app.menu
        if menu is None:
            return
        payload, cmd_map = menu_bar_to_host_json(
            menu, start_id=100, overrides=self._menu_overrides
        )
        status = self.dll.pn_host_menu_bar_set(
            self.host_ptr, json.dumps(payload).encode("utf-8")
        )
        if status < 0:
            raise RuntimeError(f"menu bar update failed: status {status}")
        self._menu_cmd_map = cmd_map

    def _cmd_for_item_id(self, item_id: str) -> int | None:
        for cmd, item in self._menu_cmd_map.items():
            if getattr(item, "id", None) == item_id and getattr(item, "submenu", None) is None:
                return int(cmd)
        return None

    def _apply_menu_checked(self, item_id: str, checked: bool) -> bool:
        if item_id not in self._menu_ids:
            return False
        self._menu_overrides.setdefault(item_id, {})["checked"] = bool(checked)
        cmd = self._cmd_for_item_id(item_id)
        if cmd is not None and int(
            self.dll.pn_host_menu_item_state(
                self.host_ptr, cmd, 1, 1 if checked else 0, 0, 0
            )
        ) >= 0:
            return True
        self._apply_menu_bar()
        return True

    def _apply_menu_enabled(self, item_id: str, enabled: bool) -> bool:
        if item_id not in self._menu_ids:
            return False
        self._menu_overrides.setdefault(item_id, {})["enabled"] = bool(enabled)
        cmd = self._cmd_for_item_id(item_id)
        if cmd is not None and int(
            self.dll.pn_host_menu_item_state(
                self.host_ptr, cmd, 0, 0, 1, 1 if enabled else 0
            )
        ) >= 0:
            return True
        self._apply_menu_bar()
        return True

    def _apply_popup(
        self, model: Any, x: float | None, y: float | None
    ) -> str | None:
        menu_model = model if isinstance(model, Menu) else None
        if menu_model is None:
            return None
        payload, cmd_map = popup_menu_to_host_json(menu_model, start_id=7000)
        use_pos = 1 if (x is not None and y is not None) else 0
        sx, sy = (
            client_css_to_screen(self.hwnd, float(x or 0), float(y or 0))
            if use_pos
            else (0, 0)
        )
        cmd = int(
            self.dll.pn_host_menu_popup(
                self.host_ptr,
                json.dumps(payload).encode("utf-8"),
                use_pos,
                int(sx),
                int(sy),
            )
            or 0
        )
        item = cmd_map.get(cmd) if cmd else None
        return item.id if item is not None else None

    def _run_menu_action(self, item: MenuItem) -> None:
        action = item.action
        controller = self.controller
        if controller is None:
            return
        if action == "show":
            controller.show()
        elif action == "hide":
            controller.hide()
        elif action == "quit":
            self.dll.pn_host_post_quit(self.host_ptr)
        elif callable(action):
            try:
                action()
            except Exception:  # noqa: BLE001
                logger.exception("menu action failed: %s", item.id)

    def _popup_tray_menu(self) -> None:
        tray_menu = (
            self.app.tray.menu
            if self.app.tray is not None and self.app.tray.menu is not None
            else Menu.tray_default()
        )
        payload, cmd_map = popup_menu_to_host_json(tray_menu, start_id=8000)
        cmd = int(
            self.dll.pn_host_menu_popup_at_cursor(
                self.host_ptr, json.dumps(payload).encode("utf-8")
            )
            or 0
        )
        item = cmd_map.get(cmd) if cmd else None
        if item is not None:
            self._run_menu_action(item)

    def _wmap(self) -> dict[int, dict[str, Any]]:
        if self.controller is not None:
            return self.controller.window_states
        return {}

    def _backend_for(self, hwnd: int | None) -> HostWebviewBackend | None:
        if hwnd is None or int(hwnd) == self.hwnd:
            return self.backend
        st = self._wmap().get(int(hwnd))
        if st is not None:
            return st.get("webview")
        return None

    def post_response(self, hwnd: int | None, payload: dict[str, Any]) -> None:
        if hwnd is None:
            targets = [st.get("webview") for st in list(self._wmap().values())]
            targets = [b for b in targets if b is not None]
            if not targets:
                targets = [self.backend]
            for backend in targets:
                try:
                    backend.post_response(payload)
                except Exception:  # noqa: BLE001 — broadcast best-effort
                    logger.debug("broadcast event delivery failed", exc_info=True)
            return
        backend = self._backend_for(int(hwnd))
        if backend is not None:
            backend.post_response(payload)

    def flush_early_events(self) -> None:
        self.backend.flush_early_events()

    def queue_ipc_reply(self, hwnd: int | None, payload: dict[str, Any]) -> None:
        self.post_response(hwnd, payload)

    def inject_bridge(
        self, uri: str | None = None, *, backend: HostWebviewBackend | None = None
    ) -> None:
        target = backend or self.backend
        current = uri if uri is not None else target.document_uri()
        if self.policy.is_trusted_url(current):
            target.execute_script(self.bridge_code())

    def reload_ui(self, hwnd: int | None = None) -> None:
        backend = self._backend_for(self.hwnd if hwnd is None else int(hwnd))
        if backend is None or not backend.is_created:
            return
        try:
            backend.reload()
        except Exception:  # noqa: BLE001
            logger.exception("dev: WebView reload failed")

    def _resource_reply(self, host_ptr: int, uri: str, request_id: int) -> None:
        status = 0
        headers = ""
        file_path = ""
        try:
            if is_pywing_url(uri):
                root = self.asset_root or Path(self.app.base_dir)
                path = map_pywing_uri(uri, root)
                if path is None or not path.is_file():
                    status = 404
                else:
                    status = 200
                    headers = (
                        f"Content-Type: {guess_mime(path)}\n"
                        f"Access-Control-Allow-Origin: {PYWING_CORS_ORIGIN}\n"
                        "Cache-Control: no-cache"
                    )
                    file_path = str(path)
        except Exception:  # noqa: BLE001
            logger.exception("pywing:// resource failed")
            status = 500
            headers = ""
            file_path = ""
        self.dll.pn_host_webview_complete_resource(
            host_ptr,
            int(request_id),
            int(status),
            headers.encode("utf-8"),
            file_path.encode("utf-8"),
        )

    def on_web_resource_requested(self, uri: str, request_id: int) -> None:
        self._resource_reply(self.host_ptr, uri, request_id)

    def _handle_web_event(self, event: WebHostEvent) -> None:
        etype = event.type
        win = int(event.window or self.hwnd)
        st = self._wmap().get(win)
        host_ptr = int((st or {}).get("host_ptr") or self.host_ptr)
        backend = (st or {}).get("webview") or (
            self.backend if win == self.hwnd else None
        )

        if etype == PN_HOST_WEB_RESOURCE_REQUESTED:
            if event.request_id:
                self._resource_reply(host_ptr, event.text, event.request_id)
            return
        if etype == PN_HOST_WEB_NAVIGATION_STARTING:
            uri = event.text
            try:
                allowed = bool(self.policy.allow_toplevel_navigation(uri))
            except Exception:  # noqa: BLE001
                allowed = False
            if event.request_id:
                self.dll.pn_host_webview_complete_navigation(
                    host_ptr, int(event.request_id), 1 if allowed else 0
                )
            if not allowed:
                logger.warning("cancelled untrusted navigation: %s", uri)
                cancel_window_for_app(self.app, win)
            elif backend is not None:
                backend.page_ready = False
            return
        if etype == PN_HOST_CLOSE_REQUESTED:
            self._on_close_requested(win)
            return
        if etype == PN_HOST_WINDOW_CLOSED:
            self._on_window_closed(win)
            return
        if backend is None and etype in (
            PN_HOST_WEB_MESSAGE,
            PN_HOST_WEB_NAVIGATION_COMPLETED,
        ):
            return
        if etype == PN_HOST_WEB_MESSAGE:
            self._on_web_message(event.text, event.source, hwnd=win)
        elif etype == PN_HOST_WEB_NAVIGATION_COMPLETED:
            self._on_navigation_completed(event.text, hwnd=win)
        elif etype == PN_HOST_WEB_NEW_WINDOW:
            handle_new_window(event.text)
        elif etype == PN_HOST_TRAY_ICON:
            self._on_tray_icon(int(event.text or "0"))
        elif etype == PN_HOST_HOTKEY:
            self._on_hotkey(int(event.text or "0"))
        elif etype == PN_HOST_MENU_COMMAND:
            item = self._menu_cmd_map.get(int(event.text or "0"))
            if item is not None:
                self._run_menu_action(item)

    def _on_web_message(
        self, raw: str, source: str | None, *, hwnd: int | None = None
    ) -> None:
        if drop_untrusted_ipc(source, self.policy):
            return
        target_hwnd = self.hwnd if hwnd is None else int(hwnd)
        try:
            message = json.loads(raw)
            if isinstance(message, str):
                message = json.loads(message)
            if not isinstance(message, dict):
                raise ValueError("IPC message must be a JSON object")
            args = message.get("args")
            if isinstance(args, dict) and args.get("window") == SELF_WINDOW:
                args = dict(args)
                args["window"] = target_hwnd
                message = dict(message)
                message["args"] = args
            self.app.router.dispatch(
                tag_caller_window(message, target_hwnd),
                runtime=self.ensure_runtime(),
                on_done=lambda payload, h=target_hwnd: self.queue_ipc_reply(
                    h, payload
                ),
            )
        except Exception:  # noqa: BLE001
            logger.exception("failed to handle web message")

    def _on_navigation_completed(
        self, uri: str, *, hwnd: int | None = None
    ) -> None:
        target_hwnd = self.hwnd if hwnd is None else int(hwnd)
        backend = self._backend_for(target_hwnd)
        if backend is None:
            return
        backend.page_ready = False
        try:
            self.inject_bridge(uri or None, backend=backend)
        except Exception:  # noqa: BLE001
            logger.exception("failed to inject pywing bridge")
        backend.page_ready = True
        backend.flush_early_events()

    def _emit_close_request(self, hwnd: int) -> bool:
        controller = self.controller
        if controller is None:
            return False
        request_id = controller.close_requests.begin(hwnd)
        if request_id is None:
            return True
        label = ""
        try:
            label = controller.get_label(window=hwnd)
        except Exception:  # noqa: BLE001
            pass
        sent = EMITTER.emit(
            "close-requested",
            {
                "windowId": hwnd,
                "label": label,
                "requestId": request_id,
            },
            window=hwnd,
        )
        if not sent:
            controller.close_requests.resolve(hwnd, request_id, False)
            return False
        return True

    def _is_window(self, hwnd: int) -> bool:
        if sys.platform == "darwin":
            fn = getattr(self.dll, "pn_host_window_is_alive", None)
            if fn is not None:
                return bool(fn(int(hwnd)))
        from pywing.host.window_ops import _IsWindow

        return bool(_IsWindow(hwnd))

    def _is_iconic(self, hwnd: int) -> bool:
        if sys.platform == "darwin":
            from pywing.host.mac_window_ops import is_iconic

            return is_iconic(hwnd, dll=self.dll)
        from pywing.host.window_ops import _IsIconic

        return bool(_IsIconic(hwnd))

    def _is_window_visible(self, hwnd: int) -> bool:
        if sys.platform == "darwin":
            from pywing.host.mac_window_ops import is_window_visible

            return is_window_visible(hwnd, dll=self.dll)
        from pywing.host.window_ops import _IsWindowVisible

        return bool(_IsWindowVisible(hwnd))

    def _on_close_requested(self, hwnd: int) -> None:
        controller = self.controller
        if controller is None:
            return
        if hwnd not in self._wmap() and not self._is_window(hwnd):
            return
        if (
            controller._close_to_tray_enabled(hwnd)
            and not self.dll.pn_host_app_quitting()
            and not self.dll.pn_host_should_quit(self.host_ptr)
        ):
            controller.close_requests.clear(hwnd)
            controller.hide(window=hwnd)
            return
        if not controller.close_requests.is_js_enabled(hwnd):
            controller.close(window=hwnd, force=True)
            return
        if not self._emit_close_request(hwnd):
            controller.close(window=hwnd, force=True)

    def _next_window_label(self) -> str:
        labels = {
            st.get("label") for st in self._wmap().values()
        }
        while True:
            self._win_seq += 1
            candidate = f"window-{self._win_seq}"
            if candidate not in labels:
                return candidate

    def _open_child_from_controller(self, kwargs: dict[str, Any]) -> int:
        if kwargs.get("content") is not None:
            return self._open_native_child_from_controller(kwargs)
        clean = {k: v for k, v in kwargs.items() if k != "content"}
        return int(self.post(lambda: self._open_child_sync(clean)))

    def _open_native_child_from_controller(self, kwargs: dict[str, Any]) -> int:
        from pywing.ui.view import NativeView

        content = kwargs.get("content")
        if not isinstance(content, NativeView):
            raise NotSupportedError(
                "secondary window content must be a NativeView"
            )
        controller = self.controller
        if controller is None:
            raise RuntimeError("window controller is not ready")
        return int(
            self.post(
                lambda: self._native_children.open_native(
                    self.host_ptr,
                    kwargs,
                    content,
                    controller,
                    self.post,
                    dll=self.dll,
                )
            )
        )

    def _open_child_sync(self, kwargs: dict[str, Any]) -> int:
        options = self.app.options
        label = kwargs.get("label") or self._next_window_label()
        title = str(kwargs.get("title") or "pywing")
        width = max(1, int(kwargs.get("width") or 720))
        height = max(1, int(kwargs.get("height") or 480))

        parent_ptr = self.host_ptr
        if not self._wmap().get(self.hwnd, {}).get("webview"):
            for hwnd, st in self._wmap().items():
                if hwnd != self.hwnd and st.get("webview"):
                    parent_ptr = int(st.get("host_ptr") or self.host_ptr)
                    break

        child_host_ptr = int(
            self.dll.pn_host_create_child_window(
                parent_ptr, title.encode("utf-8"), width, height
            )
            or 0
        )
        if not child_host_ptr:
            raise NativeUiError("pn_host_create_child_window failed")
        child_hwnd = int(self.dll.pn_host_hwnd(child_host_ptr) or 0)
        if not child_hwnd:
            self.dll.pn_host_destroy(child_host_ptr)
            self.dll.pn_host_free(child_host_ptr)
            raise NativeUiError("child host window handle is missing")
        if sys.platform == "darwin":
            from pywing.host.mac_window_ops import register_window_handle

            register_window_handle(child_hwnd, child_host_ptr, self.dll)

        raw_url = kwargs.get("url") or self.target_url
        try:
            resolved_url = resolve_trusted_url(
                raw_url,
                self.app.base_dir,
                asset_root=self.asset_root,
                policy=self.policy,
                what="window URL",
            )
        except Exception:
            self.dll.pn_host_destroy(child_host_ptr)
            self.dll.pn_host_free(child_host_ptr)
            raise

        child_backend = HostWebviewBackend(
            child_hwnd,
            host_ptr=child_host_ptr,
            dll=self.dll,
            bridge_js=self.backend.bridge_js,
        )
        min_w, min_h = kwargs.get("min_width"), kwargs.get("min_height")
        max_w, max_h = kwargs.get("max_width"), kwargs.get("max_height")
        icon = kwargs.get("icon")
        st = {
            "label": str(label),
            "host_ptr": child_host_ptr,
            "webview": child_backend,
            "url": resolved_url,
            "min_size": (
                (max(0, int(min_w or 0)), max(0, int(min_h or 0)))
                if (min_w is not None or min_h is not None)
                else None
            ),
            "max_size": (
                (max(0, int(max_w or 0)), max(0, int(max_h or 0)))
                if (max_w is not None or max_h is not None)
                else None
            ),
            "theme": normalize_theme(kwargs.get("theme") or "system"),
            "icon": str(icon) if icon is not None else None,
            "fullscreen": bool(kwargs.get("fullscreen", False)),
            "decorations": bool(kwargs.get("decorations", True)),
            "resizable": bool(kwargs.get("resizable", True)),
            "saved_bounds": None,
        }
        self._wmap()[child_hwnd] = st

        controller = self.controller
        assert controller is not None
        try:
            controller.set_decorations(st["decorations"], window=child_hwnd)
            controller.set_resizable(st["resizable"], window=child_hwnd)
            if kwargs.get("always_on_top"):
                controller.set_always_on_top(True, window=child_hwnd)
            if st["fullscreen"]:
                controller.set_fullscreen(True, window=child_hwnd)
            if kwargs.get("x") is not None or kwargs.get("y") is not None:
                controller.set_bounds(
                    x=kwargs.get("x"), y=kwargs.get("y"), window=child_hwnd
                )
            if st["icon"]:
                controller.set_icon(st["icon"], window=child_hwnd)
            if sys.platform == "darwin":
                if st["min_size"] is not None:
                    controller.set_min_size(*st["min_size"], window=child_hwnd)
                if st["max_size"] is not None:
                    controller.set_max_size(*st["max_size"], window=child_hwnd)
                controller.set_theme(st["theme"], window=child_hwnd)
        except Exception:  # noqa: BLE001
            logger.exception("failed to apply child window style options")

        debug = (
            bool(options.debug)
            if kwargs.get("debug") is None
            else bool(kwargs.get("debug"))
        )
        try:
            child_backend.create(
                resolved_url,
                devtools=debug,
                context_menus=debug,
                bridge_js=self.bridge_code(),
                scheme=PYWING_SCHEME,
                origin=PYWING_ORIGIN,
                background_mode=False,
            )
            child_backend.set_visible(True)
            self.dll.pn_host_webview_set_browser_accelerator_keys(
                child_host_ptr,
                1 if (debug or options.browser_accelerator_keys) else 0,
            )
            if self.app.background_rgb is not None:
                child_backend.set_background(self.app.background_rgb)
        except Exception:
            try:
                child_backend.destroy()
            except Exception:  # noqa: BLE001
                pass
            self._wmap().pop(child_hwnd, None)
            try:
                self.dll.pn_host_webview_close(child_host_ptr)
            except Exception:  # noqa: BLE001
                pass
            if sys.platform == "darwin":
                from pywing.host.mac_window_ops import (
                    close_window_handle,
                    unregister_window_handle,
                )

                close_window_handle(child_hwnd, force=True, dll=self.dll)
                unregister_window_handle(child_hwnd)
            else:
                from pywing.host.window_ops import WM_CLOSE, _PostMessageW

                _PostMessageW(child_hwnd, WM_CLOSE, 1, 0)
            raise

        self.app.plugins.window_ready(child_hwnd)
        return child_hwnd

    def _on_window_closed(self, hwnd: int) -> None:
        if sys.platform == "darwin":
            from pywing.host.mac_window_ops import unregister_window_handle

            unregister_window_handle(hwnd)
        if self._native_children.owns(hwnd):
            self._native_children.close_cleanup(hwnd)
            return
        wmap = self._wmap()
        st = wmap.pop(hwnd, None)
        controller = self.controller
        if controller is not None:
            controller.close_requests.clear(hwnd)
        cancel_window_for_app(self.app, hwnd)
        if st is None:
            return
        backend = st.get("webview")
        if backend is not None:
            try:
                if hwnd == self.hwnd:
                    backend.close()
                else:
                    backend.destroy()
            except Exception:  # noqa: BLE001
                logger.debug("child webview close failed", exc_info=True)
        # Child PnHost structs are owned and freed by C++ on WM_NCDESTROY.
        if hwnd == self.hwnd and self._tray_added:
            try:
                self.dll.pn_host_tray_remove(self.host_ptr)
            except Exception:  # noqa: BLE001
                pass
            self._tray_added = False

    def _on_tray_icon(self, mouse_msg: int) -> None:
        if self.controller is None:
            return
        if mouse_msg == 0x0202:  # WM_LBUTTONUP
            self.controller.show()
        elif mouse_msg in {0x0205, 0x007B}:  # WM_RBUTTONUP / WM_CONTEXTMENU
            self._popup_tray_menu()

    def _on_hotkey(self, hotkey_id: int) -> None:
        service = getattr(self.services, "global_shortcut", None)
        if service is not None:
            service.handle_hotkey_event(hotkey_id)

    def _on_controller_background(self, background: bool) -> None:
        self.post(lambda: self.apply_background_mode(background))

    def cancel_background_destroy(self) -> None:
        self._background_deadline = None

    def apply_background_mode(self, background: bool) -> None:
        background = bool(background)
        self._background = background
        if background:
            if (
                self.background_destroy_after is not None
                and self._background_deadline is None
            ):
                self._background_deadline = (
                    time.monotonic() + max(0.0, float(self.background_destroy_after))
                )
        else:
            self.cancel_background_destroy()
            if (
                not self.backend.is_created
                and self._is_window(self.hwnd)
                and not self.dll.pn_host_app_quitting()
            ):
                self._create_webview(background_mode=False)
                self.page_ready = False

        if not self._is_window(self.hwnd):
            return
        if self.backend.is_created and self.backend.view_background != background:
            try:
                self.backend.set_background_mode(background)
            except Exception:  # noqa: BLE001
                logger.debug("WebView background mode update skipped", exc_info=True)
                try:
                    if self._is_window(self.hwnd):
                        self.backend.set_visible(not background)
                except Exception:  # noqa: BLE001
                    logger.debug("WebView visibility fallback skipped", exc_info=True)
            self.backend.view_background = background
        elif background and self.backend.is_created:
            try:
                self.backend.set_visible(False)
            except Exception:  # noqa: BLE001
                pass

    def _poll_window_state(self) -> None:
        for hwnd in list(self._wmap()):
            if not self._is_window(hwnd):
                self._on_window_closed(hwnd)
        if self._is_window(self.hwnd):
            minimized_or_hidden = bool(
                self._is_iconic(self.hwnd) or not self._is_window_visible(self.hwnd)
            )
            if minimized_or_hidden != self._last_window_background:
                self._last_window_background = minimized_or_hidden
                self.apply_background_mode(minimized_or_hidden)
        if (
            self._background
            and self._background_deadline is not None
            and time.monotonic() >= self._background_deadline
            and self.backend.is_created
        ):
            self._background_deadline = None
            try:
                self.backend.close()
            except Exception:  # noqa: BLE001
                logger.exception("background WebView destroy failed")
        if self.services is not None:
            shortcut = self.services.global_shortcut
            if shortcut is not None and shortcut.has_pressed:
                shortcut.poll_released()

    def _check_reload_marker(self) -> None:
        now = time.monotonic()
        if now - self._last_reload_check < 0.2:
            return
        self._last_reload_check = now
        root = Path(os.environ.get("PYWING_PROJECT_ROOT") or self.app.base_dir)
        marker = reload_marker_path(root)
        if marker.exists():
            try:
                marker.unlink(missing_ok=True)
            except OSError:
                pass
            self.reload_ui(self.hwnd)

    def _external_stop_requested(self) -> bool:
        if self.stop_ptr:
            try:
                return c.c_int32.from_address(self.stop_ptr).value != 0
            except (ValueError, OSError):
                return False
        return False

    def _loop(self) -> None:
        last_poll = 0.0
        while not self._stopping.is_set():
            if self._external_stop_requested():
                break
            if self.dll.pn_host_app_quitting():
                break
            native_worked = self._native_children.pump()
            alive = any(self._is_window(h) for h in list(self._wmap()))
            if not alive:
                break
            try:
                worked = self.backend.drain_events() > 0
            except NativeUiError:
                if self.dll.pn_host_app_quitting():
                    break
                raise
            if self._drain_posted(max_items=200) > 0 or native_worked:
                worked = True
            now = time.monotonic()
            if now - last_poll >= 0.05:
                self._poll_window_state()
                self._check_reload_marker()
                last_poll = now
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

    @staticmethod
    def _execute_posted(item: Any) -> None:
        fn, box, done = item
        try:
            box.append((True, fn() if fn is not None else None))
        except BaseException as exc:  # noqa: BLE001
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
            except Exception:  # noqa: BLE001
                logger.debug("webview host cleanup step failed", exc_info=True)

        attempt(self._native_children.close_all)
        wmap = self._wmap()
        for hwnd in list(wmap):
            if hwnd != self.hwnd:
                wmap.pop(hwnd, None)

        attempt(lambda: self.dll.pn_host_post_quit(self.host_ptr))

        attempt(lambda: reset_window_controller())
        attempt(lambda: reset_menu_controller())
        attempt(lambda: EMITTER.set_transport(None))
        attempt(lambda: cancel_all_for_app(self.app))
        if self._plugins_started:
            attempt(self.app.plugins.shutdown)
        attempt(lambda: self.dll.pn_host_tray_remove(self.host_ptr))
        self._tray_added = False
        if self.services is not None and self.services.global_shortcut is not None:
            attempt(self.services.global_shortcut.unregister_all)
        if self.runtime is not None:
            attempt(self.runtime.stop)
        attempt(self.backend.destroy)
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
        if not self.dll.pn_host_app_quitting():
            attempt(lambda: self.dll.pn_host_post_quit(self.host_ptr))


def run_webview_loop_for_app(
    app: Any,
    host_ptr: int,
    stop_ptr: int = 0,
    *,
    dll: Any = None,
) -> None:
    if not isinstance(getattr(app, "content", None), WebView):
        raise RuntimeError("WebView host runtime requires WebView app content")
    _WebViewSession(app, host_ptr, stop_ptr, dll=dll).run()


def run_for_current_app(app: Any) -> None:
    from pywing.host.app_runner import _WORKER_LOCAL, is_host_worker_thread

    if is_host_worker_thread():
        _WORKER_LOCAL.app_run_invoked = True
        run_webview_loop_for_app(
            app,
            _WORKER_LOCAL.host_ptr,
            _WORKER_LOCAL.stop_ptr,
        )
        return
    run_direct_webview_app(app)


def _prepare_project_entry(app_root: str | Path) -> tuple[Path, Path]:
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
    sys.argv = [str(entry)]
    return root, entry


def run_webview_app(host_ptr: int, stop_ptr: int, app_root: str | Path) -> None:
    from pywing.app import App
    from pywing.host.app_runner import _WORKER_LOCAL

    _root, entry = _prepare_project_entry(app_root)
    _WORKER_LOCAL.worker_mode = True
    _WORKER_LOCAL.host_ptr = int(host_ptr)
    _WORKER_LOCAL.stop_ptr = int(stop_ptr or 0)
    _WORKER_LOCAL.app_run_invoked = False
    try:
        namespace = runpy.run_path(str(entry), run_name="__main__")
        if not _WORKER_LOCAL.app_run_invoked:
            candidates = [
                value
                for value in namespace.values()
                if isinstance(value, App)
                and isinstance(value.content, WebView)
            ]
            if not candidates:
                raise RuntimeError(
                    f"webview entry script did not run or define a WebView App: {entry}"
                )
            run_webview_loop_for_app(
                candidates[0], int(host_ptr), int(stop_ptr or 0)
            )
    finally:
        _WORKER_LOCAL.worker_mode = False


def run_direct_webview_app(app: Any) -> None:
    library = bind_webview_host_abi(load_host_library())
    project_root = (
        app.project.root
        if getattr(app, "project", None) is not None and app.project is not None
        else app.base_dir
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
            run_webview_loop_for_app(
                app, host_ptr, c.addressof(stop), dll=library
            )
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)
            try:
                library.pn_host_post_quit(host_ptr)
            except Exception:  # noqa: BLE001
                pass

    thread = threading.Thread(
        target=worker_main, name="pywing-webview-app", daemon=True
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


__all__ = [
    "run_direct_webview_app",
    "run_for_current_app",
    "run_webview_app",
    "run_webview_loop_for_app",
]
