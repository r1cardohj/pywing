# ruff: noqa: E402
from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pywing.events import is_event_payload
from pywing.ipc import cancel_window_for_app, tag_caller_window
from pywing.platforms.linux.gtk_common import Gdk, WebKit2, WindowState, _trace
from pywing.security import drop_untrusted_ipc, handle_new_window, policy_from_app
from pywing.window_api import SELF_WINDOW

if TYPE_CHECKING:
    pass

logger = logging.getLogger("pywing.linux")


class WebViewMixin:
    @staticmethod
    def _js_result_to_text(result) -> str:
            try:
                value = result.get_js_value()
                if value is None:
                    return ""
                return str(value.to_string())
            except Exception:  # noqa: BLE001
                try:
                    return str(result.to_string())
                except Exception:
                    return ""

    def _message_source(self, window_id: int, result) -> str | None:
            for attr in ("get_frame", "get_security_origin"):
                getter = getattr(result, attr, None)
                if getter is None:
                    continue
                try:
                    value = getter()
                except Exception:  # noqa: BLE001
                    continue
                if value is None:
                    continue
                uri = getattr(value, "get_uri", None)
                if callable(uri):
                    try:
                        text = uri()
                        if text:
                            return str(text)
                    except Exception:  # noqa: BLE001
                        pass
                text = str(value)
                if text and text != "None":
                    return text
            state = self.windows.get(window_id)
            if state is None:
                return None
            try:
                uri = state.webview.get_uri()
            except Exception:  # noqa: BLE001
                return None
            return str(uri) if uri else None

    def _on_decide_policy(self, window_id: int, webview, decision, decision_type) -> bool:
            policy = policy_from_app(self.app)
            if decision_type == WebKit2.PolicyDecisionType.NEW_WINDOW_ACTION:
                uri = self._policy_uri(decision)
                handle_new_window(uri)
                decision.ignore()
                return True
            if decision_type != WebKit2.PolicyDecisionType.NAVIGATION_ACTION:
                return False
            if not self._policy_is_main_frame(decision):
                decision.use()
                return True
            uri = self._policy_uri(decision)
            if policy.allow_toplevel_navigation(uri):
                decision.use()
                return True
            logger.warning("cancelled untrusted navigation")
            decision.ignore()
            return True

    @staticmethod
    def _policy_uri(decision) -> str | None:
            try:
                action = decision.get_navigation_action()
                request = action.get_request() if action is not None else None
                uri = request.get_uri() if request is not None else None
                return str(uri) if uri else None
            except Exception:  # noqa: BLE001
                return None

    @staticmethod
    def _policy_is_main_frame(decision) -> bool:
            checker = getattr(decision, "is_main_frame", None)
            if callable(checker):
                try:
                    return bool(checker())
                except Exception:  # noqa: BLE001
                    pass
            getter = getattr(decision, "get_frame_name", None)
            if callable(getter):
                try:
                    import warnings

                    with warnings.catch_warnings():
                        warnings.simplefilter("ignore", DeprecationWarning)
                        name = getter()
                except Exception:  # noqa: BLE001
                    name = None
                if name:
                    return False
            return True

    def _on_create(self, window_id: int, action):
            uri = None
            try:
                request = action.get_request()
                uri = request.get_uri() if request is not None else None
            except Exception:  # noqa: BLE001
                uri = None
            handle_new_window(str(uri) if uri else None)
            return None

    def on_web_message(self, window_id: int, raw, source_url: str | None = None) -> None:
            source = source_url if source_url is not None else self._message_source(window_id, None)
            if drop_untrusted_ipc(source, policy_from_app(self.app)):
                return
            try:
                message = raw
                for _ in range(2):
                    if isinstance(message, str):
                        message = json.loads(message)
                    else:
                        break
                if isinstance(message, dict):
                    args = message.get("args")
                    if isinstance(args, dict) and args.get("window") == SELF_WINDOW:
                        args = dict(args)
                        args["window"] = window_id
                        message = dict(message)
                        message["args"] = args
                self.app.router.dispatch(
                    tag_caller_window(message, window_id),
                    runtime=self.runtime,
                    on_done=lambda payload, target=window_id: self.queue_message(
                        target, payload
                    ),
                )
            except Exception:  # noqa: BLE001 — malformed JS messages must not kill GTK
                logger.exception("failed to handle web message")

    def queue_message(self, window_id: int | None, payload: dict[str, Any]) -> None:
            if self._dispatcher is None:
                return
            self._dispatcher.schedule(lambda: self.deliver_message(window_id, payload))

    def _send_script(self, state: WindowState, script: str, window_id: int) -> None:
            try:
                state.webview.evaluate_javascript(script, -1, None, None, None, None, None)
            except Exception:  # noqa: BLE001 — a closing window can race a reply
                logger.exception("failed to deliver message to window %s", window_id)

    def deliver_message(self, window_id: int | None, payload: dict[str, Any]) -> None:
            targets = [window_id] if window_id is not None else list(self.windows)
            wire = json.dumps(payload, default=str)
            script = (
                "if (window.__pywingReceive) "
                f"window.__pywingReceive(JSON.parse({json.dumps(wire)}));"
            )
            for target in targets:
                state = self.windows.get(target)
                if state is None:
                    continue
                if is_event_payload(payload) and not state.page_ready:
                    self._early_events.buffer(target, payload)
                    continue
                self._send_script(state, script, target)

    def _flush_early_events(self, window_id: int) -> None:
            state = self.windows.get(window_id)
            if state is None or not state.page_ready:
                return
            for payload in self._early_events.drain(window_id):
                wire = json.dumps(payload, default=str)
                script = (
                    "if (window.__pywingReceive) "
                    f"window.__pywingReceive(JSON.parse({json.dumps(wire)}));"
                )
                self._send_script(state, script, window_id)

    def _on_load_changed(self, window_id: int, event) -> None:
            if event == WebKit2.LoadEvent.STARTED:
                cancel_window_for_app(self.app, window_id)
                state = self.windows.get(window_id)
                if state is not None:
                    state.page_ready = False
                return
            if event != WebKit2.LoadEvent.FINISHED:
                return
            self.navigation_finished(window_id)

    def navigation_finished(self, window_id: int) -> None:
            state = self.windows.get(window_id)
            if state is None:
                return
            if state.splash is not None:
                state.content.remove(state.splash)
                state.splash = None
                state.webview.set_no_show_all(False)
                state.webview.show()
            # Re-inject bridge for navigations that replace the document without
            # re-running START scripts. Skip untrusted documents.
            current = None
            try:
                current = state.webview.get_uri()
            except Exception:  # noqa: BLE001
                current = None
            if policy_from_app(self.app).is_trusted_url(str(current) if current else None):
                try:
                    state.webview.evaluate_javascript(
                        self._bridge_js, -1, None, None, None, None, None
                    )
                except Exception:  # noqa: BLE001
                    logger.exception("failed to reinject bridge on window %s", window_id)
            state.page_ready = True
            self._flush_early_events(window_id)
            _trace("navigation-completed")

    def execute_js(self, script: str, window=None) -> None:
            state = self._state(window)
            self._send_script(state, str(script), state.id)

    def screenshot(self, path, window=None) -> str:
            # GDK window capture keeps dependencies pure PyGObject (PyCairo's
            # cairo.Surface foreign converter is not required on minimal installs).
            state = self._state(window)
            gdk_win = state.webview.get_window() or state.window.get_window()
            if gdk_win is None:
                raise RuntimeError("window GDK handle is not available yet")
            out = Path(str(path)).expanduser().resolve()
            out.parent.mkdir(parents=True, exist_ok=True)
            tmp = Path(str(out) + ".partial")
            width = max(1, int(gdk_win.get_width()))
            height = max(1, int(gdk_win.get_height()))
            pixbuf = Gdk.pixbuf_get_from_window(gdk_win, 0, 0, width, height)
            if pixbuf is None:
                raise RuntimeError("gdk_pixbuf_get_from_window returned None")
            pixbuf.savev(str(tmp), "png", [], [])
            os.replace(tmp, out)
            return str(out)
