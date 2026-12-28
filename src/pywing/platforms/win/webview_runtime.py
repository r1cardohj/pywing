from __future__ import annotations

import json
import logging
import queue
from typing import Any

import win32gui

from pywing.events import is_event_payload
from pywing.platforms.win.dev import WM_PYWING_IPC_REPLY
from pywing.platforms.win.windows_host_common import (
    BACKGROUND_TIMER_ID,
    SPLASH_TIMER_ID,
    WM_WEBVIEW_READY,
    _create_webview_environment,
    _trace,
)
from pywing.ui.view import NativeView
from pywing.window import WindowOptions, window_content
from pywing.window_api import SELF_WINDOW

logger = logging.getLogger("pywing.win")

class WebViewRuntimeMixin:
    def post_response(self, hwnd: int, payload: dict[str, Any]) -> None:
        state = self.windows.get(hwnd)
        if not state:
            return
        view = state.get("view")
        if is_event_payload(payload) and (not view or not state.get("page_ready")):
            self.early_events.buffer(hwnd, payload)
            return
        if not view:
            return
        self.native.post_message(view, json.dumps(payload, default=str))

    def flush_early_events(self, hwnd: int) -> None:
        state = self.windows.get(hwnd)
        view = state.get("view") if state else None
        if not state or not view:
            return
        for payload in self.early_events.drain(hwnd):
            self.native.post_message(view, json.dumps(payload, default=str))

    def flush_ipc_replies(self) -> None:
        while True:
            try:
                hwnd, payload = self.reply_queue.get_nowait()
            except queue.Empty:
                break
            # Broadcast fan-out happens here, on the UI thread, so emitters
            # never iterate the window map while windows come and go.
            targets = [hwnd] if hwnd is not None else list(self.windows)
            for target in targets:
                try:
                    self.post_response(target, payload)
                except Exception:  # noqa: BLE001
                    logger.exception("failed to post IPC reply")

    def queue_ipc_reply(self, hwnd: int | None, payload: dict[str, Any]) -> None:
        self.reply_queue.put((hwnd, payload))
        target = self.primary_hwnd or hwnd
        if not target or not win32gui.IsWindow(target):
            return
        try:
            win32gui.PostMessage(target, WM_PYWING_IPC_REPLY, 0, 0)
        except win32gui.error:
            # The window may close between IsWindow and PostMessage (e.g. a
            # command or close decision that destroys its own window).
            pass
        except Exception:  # noqa: BLE001
            logger.exception("failed to wake UI for IPC reply")

    def cancel_background_destroy(self, hwnd: int) -> None:
        state = self.windows.get(hwnd)
        if not state or not state.pop("background_timer", False):
            return
        self.stop_animation_timer(hwnd, BACKGROUND_TIMER_ID)

    def release_environment_if_unused(self) -> None:
        if not self.env_ready or any(
            state.get("view") or state.get("webview_starting")
            for state in self.windows.values()
        ):
            return
        if self.native.destroy_environment():
            self.env_ready = False

    def schedule_background_destroy(self, hwnd: int) -> None:
        state = self.windows.get(hwnd)
        if (
            self.background_destroy_ms is None
            or not state
            or not state.get("background")
            or not state.get("view")
            or state.get("background_timer")
        ):
            return
        self.start_animation_timer(hwnd, BACKGROUND_TIMER_ID, self.background_destroy_ms)
        state["background_timer"] = True

    def apply_background_mode(self, hwnd: int, background: bool) -> None:
        state = self.windows.get(hwnd)
        if not state:
            return
        state["background"] = background
        if state.get("native_ui") is not None:
            return
        if not background:
            self.cancel_background_destroy(hwnd)
        view = state.get("view")
        if view and state.get("view_background") != background:
            try:
                self.native.set_background_mode(view, background)
            except Exception:  # noqa: BLE001 — visibility is the minimum fallback
                logger.exception("failed to update WebView2 background mode")
                try:
                    self.native.set_visible(view, not background)
                except Exception:  # noqa: BLE001
                    logger.exception("failed to update WebView2 visibility")
            state["view_background"] = background
        if background:
            self.schedule_background_destroy(hwnd)

    def ensure_webview(self, hwnd: int) -> None:
        state = self.windows.get(hwnd)
        if (
            state
            and not state.get("view")
            and not state.get("background")
            and state.get("native_ui") is None
            and not isinstance(window_content(state["options"]), NativeView)
            and not state.get("webview_starting")
            and not state.get("webview_queued")
        ):
            state["webview_queued"] = True
            win32gui.PostMessage(hwnd, WM_WEBVIEW_READY, 0, 0)

    def inject_bridge(self, hwnd: int) -> None:
        state = self.windows.get(hwnd)
        if not state or not state.get("view"):
            return
        current = self.native.document_uri(state["view"])
        if not self.web_policy().is_trusted_url(current):
            return
        self.native.execute_script(state["view"], self.bridge_code())

    def reload_ui(self, hwnd: int | None = None) -> None:
        targets = [hwnd] if hwnd else list(self.windows)
        for wh in targets:
            state = self.windows.get(wh or 0)
            if not state or not state.get("view"):
                continue
            try:
                self.native.reload(state["view"])
            except Exception:  # noqa: BLE001
                logger.exception("dev: WebView reload failed")

    def on_web_resource_requested(self, args: int) -> None:
        from pywing.protocol import (
            PYWING_CORS_ORIGIN,
            guess_mime,
            is_pywing_url,
            map_pywing_uri,
        )

        if self.asset_root is None:
            return
        try:
            uri = self.native.resource_uri(args)
            if not is_pywing_url(uri):
                return
            path = map_pywing_uri(uri, self.asset_root)
            if path is None or not path.is_file():
                self.native.respond_status(args, 404, "Not Found")
                return
            headers = (
                f"Content-Type: {guess_mime(path)}\n"
                f"Access-Control-Allow-Origin: {PYWING_CORS_ORIGIN}\n"
                "Cache-Control: no-cache"
            )
            self.native.respond_file(args, path, 200, headers)
        except Exception:  # noqa: BLE001
            logger.exception("pywing:// resource failed")
            try:
                self.native.respond_status(args, 500, "Error")
            except Exception:  # noqa: BLE001
                pass

    def attach_webview(self, hwnd: int, view: int, options: WindowOptions) -> None:
        from pywing.protocol import PYWING_SCHEME
        from pywing.security import (
            drop_untrusted_ipc,
            handle_new_window,
            resolve_trusted_url,
        )

        policy = self.web_policy()
        self.windows[hwnd]["view"] = view
        self.dispose_splash(hwnd)
        # Deliver anything queued before this window had a WebView.
        self.flush_ipc_replies()

        self.native.settings(
            view,
            devtools=bool(options.debug),
            context_menus=bool(options.debug),
        )
        # WebView2 couples browser accelerators with F12 / Ctrl+Shift+I DevTools
        # shortcuts: disabling accelerators blocks those keys too. Keep them
        # enabled in debug mode so DevTools stays reachable by keyboard.
        self.native.set_browser_accelerator_keys(
            view,
            True if options.debug else bool(options.browser_accelerator_keys),
        )
        if self.app.background_rgb is not None:
            try:
                self.native.set_background(view, self.app.background_rgb)
            except Exception:  # noqa: BLE001 — older runtimes lack Controller2
                logger.debug("DefaultBackgroundColor unsupported", exc_info=True)

        def on_web_message(raw: str, source: str) -> None:
            if drop_untrusted_ipc(source, policy):
                return
            try:
                message = json.loads(raw)
                if isinstance(message, str):
                    message = json.loads(message)
                if isinstance(message, dict):
                    args = message.get("args")
                    if isinstance(args, dict) and args.get("window") == SELF_WINDOW:
                        args = dict(args)
                        args["window"] = hwnd
                        message = dict(message)
                        message["args"] = args
                from pywing.ipc import tag_caller_window

                self.app.router.dispatch(
                    tag_caller_window(message, hwnd),
                    runtime=self.ensure_runtime(),
                    on_done=lambda payload, h=hwnd: self.queue_ipc_reply(h, payload),
                )
            except Exception:  # noqa: BLE001
                logger.exception("failed to handle web message")

        def on_navigation_completed() -> None:
            _trace("navigation-completed")
            self.inject_bridge(hwnd)
            state = self.windows.get(hwnd)
            if state is not None:
                state["page_ready"] = True
            self.flush_early_events(hwnd)

        def on_navigation_starting(uri: str) -> bool:
            allowed = policy.allow_toplevel_navigation(uri)
            if not allowed:
                logger.warning("cancelled untrusted navigation")
            else:
                if self.runtime is not None:
                    from pywing.ipc import cancel_window_for_app

                    cancel_window_for_app(self.app, hwnd)
                state = self.windows.get(hwnd)
                if state is not None:
                    state["page_ready"] = False
            return allowed

        def on_new_window(uri: str) -> None:
            handle_new_window(uri)

        self.native.on_web_message(view, on_web_message)
        self.native.on_navigation_starting(view, on_navigation_starting)
        self.native.on_new_window(view, on_new_window)
        self.native.on_navigation_completed(view, on_navigation_completed)
        self.native.add_init_script(view, self.bridge_code())

        if self.asset_root is not None:
            # MS docs use "<scheme>:*" (not "scheme://*").
            self.native.add_resource_filter(view, f"{PYWING_SCHEME}:*")
            self.native.on_resource_requested(view, self.on_web_resource_requested)

        self.sync_bounds(hwnd)
        self.native.set_visible(view, True)
        _trace("webview-visible")

        target_url = resolve_trusted_url(
            options.url,
            self.app.base_dir,
            asset_root=self.asset_root,
            policy=policy,
            what="window URL",
        )
        try:
            self.native.navigate(view, target_url)
        except Exception as exc:  # noqa: BLE001
            logger.exception("navigation failed")
            self.message_box_error(
                "pywing",
                f"Failed to navigate to:\n{target_url}\n\n{exc}",
            )
            self.destroy_window(hwnd)
        else:
            self.app.plugins.window_ready(hwnd)
            if (
                self.windows[hwnd].get("background")
                or not win32gui.IsWindowVisible(hwnd)
                or win32gui.IsIconic(hwnd)
            ):
                self.apply_background_mode(hwnd, True)

    def start_webview_for(self, hwnd: int) -> None:
        state = self.windows.get(hwnd)
        if state is None:
            return
        state["webview_queued"] = False
        if state.get("view"):
            self.apply_background_mode(hwnd, bool(state.get("background")))
            return
        if state.get("webview_starting") or state.get("background"):
            return
        state["webview_starting"] = True
        options: WindowOptions = state["options"]
        try:
            if not self.env_ready:
                _trace("environment-create-begin")
                self.user_data.mkdir(parents=True, exist_ok=True)
                _create_webview_environment(self.native, self.user_data)
                self.env_ready = True
                _trace("environment-ready")
            view = self.native.create_webview(hwnd)
            _trace("controller-ready")
            if hwnd not in self.windows:
                self.native.destroy(view)
                return
            self.attach_webview(hwnd, view, options)
        except Exception as exc:  # noqa: BLE001
            logger.exception("WebView2 initialization failed")
            self.message_box_error(
                "pywing",
                "WebView2 failed to start.\n\n"
                "Install the Microsoft Edge WebView2 Runtime (Evergreen):\n"
                "https://developer.microsoft.com/microsoft-edge/webview2/\n\n"
                f"Details:\n{exc}",
            )
            self.destroy_window(hwnd)
        finally:
            state["webview_starting"] = False

    def dispose_splash(self, hwnd: int) -> None:
        state = self.windows.get(hwnd)
        if state is None:
            return
        try:
            self.stop_animation_timer(hwnd, SPLASH_TIMER_ID)
        except Exception:  # noqa: BLE001
            pass
        renderer = state.pop("splash_renderer", None)
        if renderer is not None:
            renderer.dispose()

    def destroy_webview(self, hwnd: int) -> None:
        state = self.windows.get(hwnd)
        if not state:
            return
        self.cancel_background_destroy(hwnd)
        view = state.get("view")
        if view:
            try:
                self.native.destroy(view)
            except Exception:  # noqa: BLE001
                logger.exception("controller close failed")
        state["view"] = None
        state["view_background"] = False
        state["page_ready"] = False
        self.release_environment_if_unused()
