"""macOS host lifecycle: run loop, IPC bridge setup, reload and teardown."""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import TYPE_CHECKING

from AppKit import (
    NSApplication,
    NSApplicationActivationPolicyRegular,
    NSStatusBar,
)
from Foundation import NSThread

from pywing.devprotocol import clear_dev_state, is_dev_mode
from pywing.events import EMITTER
from pywing.ipc import cancel_all_for_app, cancel_window_for_app
from pywing.menu_api import (
    RuntimeMenuController,
    install_menu_controller,
    reset_menu_controller,
)
from pywing.platforms.mac.appkit_common import (
    ApplicationDelegate,
    MainThreadDispatcher,
    MenuActionHandler,
)
from pywing.platforms.mac.dev import ReloadServer
from pywing.platforms.mac.window_controller import MacWindowController
from pywing.protocol import is_pywing_url, resolve_asset_root
from pywing.security import policy_from_app, resolve_trusted_url
from pywing.window_api import install_window_controller, reset_window_controller

if TYPE_CHECKING:
    pass

logger = logging.getLogger("pywing.mac")


class MacRuntimeMixin:
    def run(self) -> None:
        if not NSThread.isMainThread():
            raise RuntimeError("App.run() must be called on the main thread on macOS")

        self._asset_root = None
        asset_error: FileNotFoundError | None = None
        try:
            self._asset_root = resolve_asset_root(
                self.app.base_dir, self.app.frontend_dist
            )
        except FileNotFoundError as exc:
            asset_error = exc
        policy = policy_from_app(self.app)
        self._primary_url = resolve_trusted_url(
            self.app.options.url,
            self.app.base_dir,
            asset_root=self._asset_root,
            policy=policy,
            what="app URL",
        )
        if self._asset_root is None:
            if is_pywing_url(self._primary_url) and asset_error is not None:
                raise asset_error

        self.runtime.start()
        self._dispatcher = MainThreadDispatcher.alloc().init()
        from pywing.platforms.mac.capabilities import create_mac_services

        services = create_mac_services(
            call_on_main=self._dispatcher.call,
            resolve_window=lambda ref: self._state(ref).window,
        )
        if not self.app.plugins.startup(
            app=self.app,
            registry=self.app.registry,
            base_dir=self.app.base_dir,
            services=services,
        ):
            self.app.plugins.shutdown()
            self.runtime.stop()
            return
        self._controller = MacWindowController(self._dispatcher.call)
        self._controller.bind(
            self,
            default_url=self._primary_url,
            default_debug=self.app.options.debug,
        )
        install_window_controller(self._controller)

        def _apply_checked(item_id: str, checked: bool) -> bool:
            item = self._menu_items_by_id.get(item_id)
            if item is None:
                return False
            item.setState_(1 if checked else 0)
            return True

        def _apply_enabled(item_id: str, enabled: bool) -> bool:
            item = self._menu_items_by_id.get(item_id)
            if item is None:
                return False
            item.setEnabled_(enabled)
            return True

        window_ctrl = self._controller
        install_menu_controller(
            RuntimeMenuController(
                run_on_ui=lambda fn: window_ctrl._submit(lambda _host: fn()),
                apply_checked=_apply_checked,
                apply_enabled=_apply_enabled,
                apply_popup=self._show_context_popup,
            )
        )
        EMITTER.set_transport(self.queue_message)

        ns_app = NSApplication.sharedApplication()
        ns_app.setActivationPolicy_(NSApplicationActivationPolicyRegular)
        self._app_delegate = ApplicationDelegate.alloc().initWithHost_(self)
        ns_app.setDelegate_(self._app_delegate)
        self._menu_handler = MenuActionHandler.alloc().initWithHost_(self)

        try:
            self.install_main_menu(ns_app)
            self.create_window(self.app.options, primary=True)
            self.install_tray()
            self.start_dev_reload()
            ns_app.finishLaunching()
            ns_app.activateIgnoringOtherApps_(True)
            self._running = True
            ns_app.run()
        finally:
            self._running = False
            self.shutdown()

    def start_dev_reload(self) -> None:
        if not is_dev_mode():
            return
        root = Path(os.environ.get("PYWING_PROJECT_ROOT") or Path.cwd())
        self._reload_server = ReloadServer(root, self.schedule_reload)
        try:
            self._reload_server.start()
        except OSError:
            logger.exception("dev reload socket could not be started")
            self._reload_server = None

    def schedule_reload(self) -> None:
        if self._dispatcher is not None:
            self._dispatcher.schedule(self.reload_ui)

    def reload_ui(self) -> None:
        for state in list(self.windows.values()):
            if state.webview is not None:
                state.webview.reload()

    def quit_app(self) -> None:
        self._quitting = True
        for state in list(self.windows.values()):
            try:
                state.window.close()
            except Exception:  # noqa: BLE001 — one stubborn window must not block quit
                logger.exception("failed to close window %s", state.id)
        # window_closed() normally stops the loop once the last window goes;
        # stop it here too so quit can never hang with no windows left.
        if self._running:
            self.stop_running_app()

    def _emit_close_request(self, window_id: int, label: str) -> bool:
        request_id = self._close_requests.begin(window_id)
        if request_id is None:
            return True
        sent = EMITTER.emit(
            "close-requested",
            {"windowId": window_id, "label": label, "requestId": request_id},
            window=window_id,
        )
        if not sent:
            self._close_requests.resolve(window_id, request_id, False)
            return False
        return True

    def window_should_close(self, window_id: int) -> bool:
        state = self.windows.get(window_id)
        if state is None:
            return True
        if state.force_close:
            state.force_close = False
            return True
        if self._quitting:
            return True
        if (
            window_id == self.primary_id
            and self.app.options.close_to_tray
            and self.app.tray is not None
        ):
            self.hide_primary()
            return False
        if (
            self._close_requests.is_js_enabled(window_id)
            and self._emit_close_request(window_id, state.label)
        ):
            return False
        return True

    def stop_running_app(self) -> None:
        from AppKit import NSEvent
        from Foundation import NSMakePoint

        ns_app = NSApplication.sharedApplication()
        ns_app.stop_(None)
        # stop() only takes effect after another event reaches the run loop.
        wake = NSEvent.otherEventWithType_location_modifierFlags_timestamp_windowNumber_context_subtype_data1_data2_(
            14,  # NSEventTypeApplicationDefined
            NSMakePoint(0, 0),
            0,
            0,
            0,
            None,
            0,
            0,
            0,
        )
        if wake is not None:
            ns_app.postEvent_atStart_(wake, True)

    def window_closed(self, window_id: int) -> None:
        cancel_window_for_app(self.app, window_id)
        self._close_requests.clear(window_id)
        self._early_events.discard(window_id)
        state = self.windows.pop(window_id, None)
        if state is None:
            return
        if state.animator is not None:
            state.animator.stop()
        if state.native_ui is not None:
            state.native_ui.destroy()
            state.native_ui = None
        state.window.setDelegate_(None)
        if state.webview is not None:
            state.webview.setNavigationDelegate_(None)
            state.webview.configuration().userContentController().removeScriptMessageHandlerForName_(
                "pywing"
            )
        if window_id == self.primary_id:
            self.primary_id = 0
        if not self.windows and self._running:
            self.stop_running_app()

    def shutdown(self) -> None:
        cancel_all_for_app(self.app)
        self.app.plugins.shutdown()
        EMITTER.set_transport(None)
        if self._reload_server is not None:
            self._reload_server.close()
            self._reload_server = None
        for state in list(self.windows.values()):
            try:
                state.force_close = True
                state.window.close()
            except Exception:  # noqa: BLE001
                logger.exception("window cleanup failed")
        self.windows.clear()
        if self._status_item is not None:
            NSStatusBar.systemStatusBar().removeStatusItem_(self._status_item)
            self._status_item = None
        if self._controller is not None:
            self._controller.unbind()
        # Replies from commands that finish after this point are dropped
        # instead of piling up on a run loop that no longer drains them.
        self._dispatcher = None
        NSApplication.sharedApplication().setDelegate_(None)
        self._app_delegate = None
        reset_window_controller()
        reset_menu_controller()
        self.runtime.stop()
        if is_dev_mode():
            root = Path(os.environ.get("PYWING_PROJECT_ROOT") or Path.cwd())
            clear_dev_state(root)
