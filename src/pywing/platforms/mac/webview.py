from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import TYPE_CHECKING, Any

from AppKit import NSBitmapImageRep

from pywing.events import is_event_payload
from pywing.ipc import cancel_window_for_app, tag_caller_window
from pywing.platforms.mac.appkit_common import WindowState, _trace
from pywing.security import drop_untrusted_ipc, handle_new_window, policy_from_app
from pywing.window_api import SELF_WINDOW

if TYPE_CHECKING:
    pass

logger = logging.getLogger("pywing.mac")


class WebViewMixin:
    def allow_navigation(self, url: str | None) -> bool:
            return policy_from_app(self.app).allow_toplevel_navigation(url)

    def open_external_if_http(self, url: str | None) -> None:
            handle_new_window(url)

    def on_web_message(self, window_id: int, raw, source_url: str | None = None) -> None:
            if drop_untrusted_ipc(source_url, policy_from_app(self.app)):
                return
            try:
                message = raw
                # The bridge sends a JSON string. Tolerate a double-encoded value too.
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
            except Exception:  # noqa: BLE001 — malformed JS messages must not kill AppKit
                logger.exception("failed to handle web message")

    def queue_message(self, window_id: int | None, payload: dict[str, Any]) -> None:
            if self._dispatcher is None:
                return
            self._dispatcher.schedule(lambda: self.deliver_message(window_id, payload))

    def _send_script(self, state: WindowState, script: str, window_id: int) -> None:
            if state.webview is None:
                return
            try:
                state.webview.evaluateJavaScript_completionHandler_(
                    script, self.javascript_completed
                )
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

    def navigation_started(self, window_id: int) -> None:
            cancel_window_for_app(self.app, window_id)
            state = self.windows.get(window_id)
            if state is not None:
                state.page_ready = False

    @staticmethod
    def javascript_completed(result, error) -> None:
            if error is not None:
                logger.error("WKWebView JavaScript delivery failed: %s", error)

    def navigation_finished(self, window_id: int) -> None:
            state = self.windows.get(window_id)
            if state is None:
                return
            if state.animator is not None:
                state.animator.stop()
                state.animator = None
            if state.window.contentView() is not state.webview:
                state.window.setContentView_(state.webview)
            current = None
            try:
                url = state.webview.URL()
                current = str(url.absoluteString()) if url is not None else None
            except Exception:  # noqa: BLE001
                current = None
            if policy_from_app(self.app).is_trusted_url(current):
                state.webview.evaluateJavaScript_completionHandler_(
                    self._bridge_js, self.javascript_completed
                )
            state.page_ready = True
            self._flush_early_events(window_id)
            _trace("navigation-completed")

    def execute_js(self, script: str, window=None) -> None:
            state = self._state(window)
            if state.webview is None:
                raise RuntimeError("execute_js is only supported for WebView windows")
            self._send_script(state, str(script), state.id)

    def screenshot(self, path, window=None) -> str:
            import AppKit

            state = self._state(window)
            out = Path(str(path)).expanduser().resolve()
            out.parent.mkdir(parents=True, exist_ok=True)
            if state.native_ui is not None:
                state.native_ui.context.capture_png(str(out))
                return str(out)
            tmp = Path(str(out) + ".partial")

            file_type = getattr(AppKit, "NSBitmapImageFileTypePNG", None)
            if file_type is None:
                file_type = AppKit.NSBitmapImageFileType.png

            def on_snapshot(image, error) -> None:
                try:
                    if image is None or error is not None:
                        logger.error("WKWebView snapshot failed: %s", error)
                        return
                    tiff = image.TIFFRepresentation()
                    if tiff is None:
                        return
                    rep = NSBitmapImageRep.alloc().initWithData_(tiff)
                    if rep is None:
                        return
                    png = rep.representationUsingType_properties_(file_type, None)
                    if png is None:
                        return
                    tmp.parent.mkdir(parents=True, exist_ok=True)
                    if png.writeToFile_atomically_(str(tmp), True):
                        os.replace(tmp, out)
                except Exception:  # noqa: BLE001 — error surfaces as screenshot timeout
                    logger.exception("failed to write macOS webview screenshot to %s", out)

            state.webview.takeSnapshotWithConfiguration_completionHandler_(None, on_snapshot)
            return str(out)
