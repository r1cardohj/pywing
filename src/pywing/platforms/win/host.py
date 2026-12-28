from __future__ import annotations

import json
import logging
import os
import queue
import sys
import tempfile
import threading
import time
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

import win32con
import win32gui

from pywing.close_request import CloseRequestRegistry
from pywing.events import EMITTER, EarlyEventBuffer, is_event_payload
from pywing.menu import Menu, MenuItem
from pywing.menu_api import (
    RuntimeMenuController,
    install_menu_controller,
    reset_menu_controller,
)
from pywing.platforms.win.dev import WM_PYWING_IPC_REPLY, WM_PYWING_RELOAD_UI
from pywing.platforms.win.native import Native
from pywing.platforms.win.window_controller import (
    WM_PYWING_WIN_OP,
    Win32WindowController,
)
from pywing.startup_trace import trace as _startup_trace
from pywing.ui.view import NativeView
from pywing.window import (
    WindowNotFoundError,
    WindowOptions,
    normalize_theme,
    window_content,
)
from pywing.window_api import (
    SELF_WINDOW,
    install_window_controller,
    reset_window_controller,
)

if TYPE_CHECKING:
    from pywing.app import App
    from pywing.async_runtime import AsyncRuntime

logger = logging.getLogger("pywing.win")

WM_WEBVIEW_READY = win32con.WM_APP + 1
WM_TRAYICON = win32con.WM_APP + 20
SPLASH_TIMER_ID = 0x50
BACKGROUND_TIMER_ID = 0x51

# PYWING_TRACE=1 logs wall-clock timestamps of startup phases. With
# PYWING_TRACE_OUT=<file> they are appended to that file instead of stdout,
# which also works for windowed (console-less) packaged apps.
_TRACE = os.environ.get("PYWING_TRACE") == "1"
_TRACE_OUT = os.environ.get("PYWING_TRACE_OUT")


def _trace(label: str) -> None:
    if not _TRACE:
        return
    line = f"{time.time():.6f} {label}"
    if _TRACE_OUT:
        try:
            with open(_TRACE_OUT, "a", encoding="utf-8") as handle:
                handle.write(line + "\n")
        except OSError:
            pass
    else:
        print(f"[pywing trace] {line}", flush=True)


def _create_webview_environment(native: Native, user_data: Path) -> None:
    """Shared WebView2 environment, with the pywing:// custom scheme."""
    from pywing.protocol import PYWING_ORIGIN, PYWING_SCHEME

    native.create_environment(user_data, PYWING_SCHEME, [PYWING_ORIGIN])


def _run_ui_on_current_thread(app: App) -> None:
    _startup_trace("host-ui-begin")
    import pythoncom

    from pywing.platforms.win import gdiplus
    from pywing.platforms.win.loop import run_message_loop
    from pywing.platforms.win.splash_renderer import (
        SplashRenderer,
        splash_colors,
        start_animation_timer,
        stop_animation_timer,
    )
    from pywing.platforms.win.win32_window import (
        apply_min_max_info,
        apply_window_icon,
        center_window,
        create_main_window,
        desired_style,
        destroy_icon,
        destroy_window,
        get_bounds,
        get_client_size,
        get_style,
        is_zoomed,
        load_window_icon,
        message_box_error,
        monitor_bounds,
        set_always_on_top,
        set_bounds,
        set_dark_mode,
        set_style,
        show_window,
        system_prefers_dark,
    )

    pythoncom.CoInitialize()
    _startup_trace("host-com-initialized")
    native = Native()
    _startup_trace("host-native-shim-loaded")
    gdi_token = 0
    if app.splash and (app.splash.image_path or app.splash.animation_path):
        gdi_token = gdiplus.startup()

    bridge_js: str | None = None
    user_data = Path(tempfile.gettempdir()) / "pywing" / "webview2"

    def bridge_code() -> str:
        nonlocal bridge_js
        if bridge_js is None:
            from pywing.bridge import bridge_source

            bridge_js = bridge_source()
        return bridge_js

    primary_native = isinstance(window_content(app.options), NativeView)
    asset_root: Path | None = None
    asset_error: FileNotFoundError | None = None
    policy = None
    primary_url = "about:blank"
    if not primary_native:
        from pywing.protocol import is_pywing_url, resolve_asset_root
        from pywing.security import policy_from_app, resolve_trusted_url

        policy = policy_from_app(app)
        try:
            asset_root = resolve_asset_root(app.base_dir, app.frontend_dist)
        except FileNotFoundError as exc:
            asset_error = exc
        primary_url = resolve_trusted_url(
            app.options.url,
            app.base_dir,
            asset_root=asset_root,
            policy=policy,
            what="app URL",
        )
        if asset_root is None and is_pywing_url(primary_url) and asset_error is not None:
            raise asset_error

    def web_policy():
        nonlocal policy
        if policy is None:
            from pywing.security import policy_from_app

            policy = policy_from_app(app)
        return policy

    runtime: AsyncRuntime | None = None

    def ensure_runtime() -> AsyncRuntime:
        nonlocal runtime
        if runtime is None:
            from pywing.async_runtime import AsyncRuntime

            runtime = AsyncRuntime()
            runtime.start()
            _startup_trace("host-async-runtime-started")
        return runtime

    if not primary_native:
        ensure_runtime()
    # hwnd (None = broadcast to every window) -> message
    reply_queue: queue.SimpleQueue[tuple[int | None, dict[str, Any]]] = (
        queue.SimpleQueue()
    )

    # hwnd -> window state
    windows: dict[int, dict[str, Any]] = {}
    early_events = EarlyEventBuffer()
    close_requests = CloseRequestRegistry()
    primary_hwnd = 0
    env_ready = False
    background_destroy_ms = (
        None
        if app.background_destroy_after is None
        else max(1, min(round(app.background_destroy_after * 1000), 0xFFFFFFFE))
    )
    quitting = False
    menu_id_map: dict[int, MenuItem] = {}
    menu_bar_box: dict[str, Any] = {}
    tray_menu_model: Menu | None = (
        app.tray.menu if app.tray is not None else None
    )
    win_ctrl = Win32WindowController()
    install_window_controller(win_ctrl)
    win_ctrl.configure(default_url=primary_url, default_debug=app.options.debug)
    splash_bg, splash_fg = splash_colors(app.background_rgb)

    def post_response(hwnd: int, payload: dict[str, Any]) -> None:
        state = windows.get(hwnd)
        if not state:
            return
        view = state.get("view")
        if is_event_payload(payload) and (not view or not state.get("page_ready")):
            early_events.buffer(hwnd, payload)
            return
        if not view:
            return
        native.post_message(view, json.dumps(payload, default=str))

    def flush_early_events(hwnd: int) -> None:
        state = windows.get(hwnd)
        view = state.get("view") if state else None
        if not state or not view:
            return
        for payload in early_events.drain(hwnd):
            native.post_message(view, json.dumps(payload, default=str))

    def flush_ipc_replies() -> None:
        while True:
            try:
                hwnd, payload = reply_queue.get_nowait()
            except queue.Empty:
                break
            # Broadcast fan-out happens here, on the UI thread, so emitters
            # never iterate the window map while windows come and go.
            targets = [hwnd] if hwnd is not None else list(windows)
            for target in targets:
                try:
                    post_response(target, payload)
                except Exception:  # noqa: BLE001
                    logger.exception("failed to post IPC reply")

    def queue_ipc_reply(hwnd: int | None, payload: dict[str, Any]) -> None:
        reply_queue.put((hwnd, payload))
        target = primary_hwnd or hwnd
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

    def sync_bounds(hwnd: int) -> None:
        state = windows.get(hwnd)
        if not state or not state.get("view"):
            return
        w, h = get_client_size(hwnd)
        native.set_bounds(state["view"], w, h)

    def cancel_background_destroy(hwnd: int) -> None:
        state = windows.get(hwnd)
        if not state or not state.pop("background_timer", False):
            return
        stop_animation_timer(hwnd, BACKGROUND_TIMER_ID)

    def release_environment_if_unused() -> None:
        nonlocal env_ready
        if not env_ready or any(
            state.get("view") or state.get("webview_starting")
            for state in windows.values()
        ):
            return
        if native.destroy_environment():
            env_ready = False

    def schedule_background_destroy(hwnd: int) -> None:
        state = windows.get(hwnd)
        if (
            background_destroy_ms is None
            or not state
            or not state.get("background")
            or not state.get("view")
            or state.get("background_timer")
        ):
            return
        start_animation_timer(hwnd, BACKGROUND_TIMER_ID, background_destroy_ms)
        state["background_timer"] = True

    def apply_background_mode(hwnd: int, background: bool) -> None:
        state = windows.get(hwnd)
        if not state:
            return
        state["background"] = background
        if state.get("native_ui") is not None:
            return
        if not background:
            cancel_background_destroy(hwnd)
        view = state.get("view")
        if view and state.get("view_background") != background:
            try:
                native.set_background_mode(view, background)
            except Exception:  # noqa: BLE001 — visibility is the minimum fallback
                logger.exception("failed to update WebView2 background mode")
                try:
                    native.set_visible(view, not background)
                except Exception:  # noqa: BLE001
                    logger.exception("failed to update WebView2 visibility")
            state["view_background"] = background
        if background:
            schedule_background_destroy(hwnd)

    def ensure_webview(hwnd: int) -> None:
        state = windows.get(hwnd)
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

    def inject_bridge(hwnd: int) -> None:
        state = windows.get(hwnd)
        if not state or not state.get("view"):
            return
        current = native.document_uri(state["view"])
        if not web_policy().is_trusted_url(current):
            return
        native.execute_script(state["view"], bridge_code())

    def reload_ui(hwnd: int | None = None) -> None:
        targets = [hwnd] if hwnd else list(windows)
        for wh in targets:
            state = windows.get(wh or 0)
            if not state or not state.get("view"):
                continue
            try:
                native.reload(state["view"])
            except Exception:  # noqa: BLE001
                logger.exception("dev: WebView reload failed")

    def on_web_resource_requested(args: int) -> None:
        from pywing.protocol import (
            PYWING_CORS_ORIGIN,
            guess_mime,
            is_pywing_url,
            map_pywing_uri,
        )

        if asset_root is None:
            return
        try:
            uri = native.resource_uri(args)
            if not is_pywing_url(uri):
                return
            path = map_pywing_uri(uri, asset_root)
            if path is None or not path.is_file():
                native.respond_status(args, 404, "Not Found")
                return
            headers = (
                f"Content-Type: {guess_mime(path)}\n"
                f"Access-Control-Allow-Origin: {PYWING_CORS_ORIGIN}\n"
                "Cache-Control: no-cache"
            )
            native.respond_file(args, path, 200, headers)
        except Exception:  # noqa: BLE001
            logger.exception("pywing:// resource failed")
            try:
                native.respond_status(args, 500, "Error")
            except Exception:  # noqa: BLE001
                pass

    def attach_webview(hwnd: int, view: int, options: WindowOptions) -> None:
        from pywing.protocol import PYWING_SCHEME
        from pywing.security import (
            drop_untrusted_ipc,
            handle_new_window,
            resolve_trusted_url,
        )

        policy = web_policy()
        windows[hwnd]["view"] = view
        dispose_splash(hwnd)
        # Deliver anything queued before this window had a WebView.
        flush_ipc_replies()

        native.settings(
            view,
            devtools=bool(options.debug),
            context_menus=bool(options.debug),
        )
        # WebView2 couples browser accelerators with F12 / Ctrl+Shift+I DevTools
        # shortcuts: disabling accelerators blocks those keys too. Keep them
        # enabled in debug mode so DevTools stays reachable by keyboard.
        native.set_browser_accelerator_keys(
            view,
            True if options.debug else bool(options.browser_accelerator_keys),
        )
        if app.background_rgb is not None:
            try:
                native.set_background(view, app.background_rgb)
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

                app.router.dispatch(
                    tag_caller_window(message, hwnd),
                    runtime=ensure_runtime(),
                    on_done=lambda payload, h=hwnd: queue_ipc_reply(h, payload),
                )
            except Exception:  # noqa: BLE001
                logger.exception("failed to handle web message")

        def on_navigation_completed() -> None:
            _trace("navigation-completed")
            inject_bridge(hwnd)
            state = windows.get(hwnd)
            if state is not None:
                state["page_ready"] = True
            flush_early_events(hwnd)

        def on_navigation_starting(uri: str) -> bool:
            allowed = policy.allow_toplevel_navigation(uri)
            if not allowed:
                logger.warning("cancelled untrusted navigation")
            else:
                if runtime is not None:
                    from pywing.ipc import cancel_window_for_app

                    cancel_window_for_app(app, hwnd)
                state = windows.get(hwnd)
                if state is not None:
                    state["page_ready"] = False
            return allowed

        def on_new_window(uri: str) -> None:
            handle_new_window(uri)

        native.on_web_message(view, on_web_message)
        native.on_navigation_starting(view, on_navigation_starting)
        native.on_new_window(view, on_new_window)
        native.on_navigation_completed(view, on_navigation_completed)
        native.add_init_script(view, bridge_code())

        if asset_root is not None:
            # MS docs use "<scheme>:*" (not "scheme://*").
            native.add_resource_filter(view, f"{PYWING_SCHEME}:*")
            native.on_resource_requested(view, on_web_resource_requested)

        sync_bounds(hwnd)
        native.set_visible(view, True)
        _trace("webview-visible")

        target_url = resolve_trusted_url(
            options.url,
            app.base_dir,
            asset_root=asset_root,
            policy=policy,
            what="window URL",
        )
        try:
            native.navigate(view, target_url)
        except Exception as exc:  # noqa: BLE001
            logger.exception("navigation failed")
            message_box_error(
                "pywing",
                f"Failed to navigate to:\n{target_url}\n\n{exc}",
            )
            destroy_window(hwnd)
        else:
            app.plugins.window_ready(hwnd)
            if (
                windows[hwnd].get("background")
                or not win32gui.IsWindowVisible(hwnd)
                or win32gui.IsIconic(hwnd)
            ):
                apply_background_mode(hwnd, True)

    def start_webview_for(hwnd: int) -> None:
        nonlocal env_ready
        state = windows.get(hwnd)
        if state is None:
            return
        state["webview_queued"] = False
        if state.get("view"):
            apply_background_mode(hwnd, bool(state.get("background")))
            return
        if state.get("webview_starting") or state.get("background"):
            return
        state["webview_starting"] = True
        options: WindowOptions = state["options"]
        try:
            if not env_ready:
                _trace("environment-create-begin")
                user_data.mkdir(parents=True, exist_ok=True)
                _create_webview_environment(native, user_data)
                env_ready = True
                _trace("environment-ready")
            view = native.create_webview(hwnd)
            _trace("controller-ready")
            if hwnd not in windows:
                native.destroy(view)
                return
            attach_webview(hwnd, view, options)
        except Exception as exc:  # noqa: BLE001
            logger.exception("WebView2 initialization failed")
            message_box_error(
                "pywing",
                "WebView2 failed to start.\n\n"
                "Install the Microsoft Edge WebView2 Runtime (Evergreen):\n"
                "https://developer.microsoft.com/microsoft-edge/webview2/\n\n"
                f"Details:\n{exc}",
            )
            destroy_window(hwnd)
        finally:
            state["webview_starting"] = False

    def dispose_splash(hwnd: int) -> None:
        state = windows.get(hwnd)
        if state is None:
            return
        try:
            stop_animation_timer(hwnd, SPLASH_TIMER_ID)
        except Exception:  # noqa: BLE001
            pass
        renderer = state.pop("splash_renderer", None)
        if renderer is not None:
            renderer.dispose()

    def destroy_webview(hwnd: int) -> None:
        state = windows.get(hwnd)
        if not state:
            return
        cancel_background_destroy(hwnd)
        view = state.get("view")
        if view:
            try:
                native.destroy(view)
            except Exception:  # noqa: BLE001
                logger.exception("controller close failed")
        state["view"] = None
        state["view_background"] = False
        state["page_ready"] = False
        release_environment_if_unused()

    def show_window_for(hwnd: int) -> None:
        apply_background_mode(hwnd, False)
        win32gui.ShowWindow(hwnd, win32con.SW_SHOW)
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        ensure_webview(hwnd)
        try:
            win32gui.SetForegroundWindow(hwnd)
        except Exception:  # noqa: BLE001 — Windows often denies focus steals
            logger.debug("SetForegroundWindow denied", exc_info=True)

    def hide_window_for(hwnd: int) -> None:
        win32gui.ShowWindow(hwnd, win32con.SW_HIDE)
        apply_background_mode(hwnd, True)

    def show_primary() -> None:
        if primary_hwnd and win32gui.IsWindow(primary_hwnd):
            show_window_for(primary_hwnd)

    def hide_primary() -> None:
        if primary_hwnd and win32gui.IsWindow(primary_hwnd):
            hide_window_for(primary_hwnd)

    def destroy_now(hwnd: int) -> None:
        if win32gui.IsWindow(hwnd):
            close_requests.clear(hwnd)
            destroy_window(hwnd)

    def quit_app() -> None:
        nonlocal quitting
        quitting = True
        if app.tray is not None and primary_hwnd:
            from pywing.platforms.win.tray_icon import remove_tray_icon

            remove_tray_icon(primary_hwnd)
        for hwnd in list(windows):
            if win32gui.IsWindow(hwnd):
                win32gui.DestroyWindow(hwnd)

    def run_menu_action(item: MenuItem) -> None:
        action = item.action
        if action == "show":
            show_primary()
        elif action == "hide":
            hide_primary()
        elif action == "quit":
            quit_app()
        elif callable(action):
            try:
                action()
            except Exception:  # noqa: BLE001
                logger.exception("menu action failed: %s", item.id)

    def _menu_item_location(item_id: str) -> tuple[int, int] | None:
        bar = menu_bar_box.get("bar")
        if bar is None:
            return None
        return bar.item_locations.get(item_id)

    def _apply_menu_checked(item_id: str, checked: bool) -> bool:
        # Runs on the UI thread via win_ctrl.
        loc = _menu_item_location(item_id)
        if loc is None:
            return False
        hmenu, cmd = loc
        flag = win32con.MF_CHECKED if checked else win32con.MF_UNCHECKED
        win32gui.CheckMenuItem(hmenu, cmd, win32con.MF_BYCOMMAND | flag)
        item = menu_id_map.get(cmd)
        if item is not None:
            menu_id_map[cmd] = replace(item, checked=checked)
        if primary_hwnd and win32gui.IsWindow(primary_hwnd):
            win32gui.DrawMenuBar(primary_hwnd)
        return True

    def _apply_menu_enabled(item_id: str, enabled: bool) -> bool:
        loc = _menu_item_location(item_id)
        if loc is None:
            return False
        hmenu, cmd = loc
        flag = win32con.MF_ENABLED if enabled else win32con.MF_GRAYED
        win32gui.EnableMenuItem(hmenu, cmd, win32con.MF_BYCOMMAND | flag)
        item = menu_id_map.get(cmd)
        if item is not None:
            menu_id_map[cmd] = replace(item, enabled=enabled)
        if primary_hwnd and win32gui.IsWindow(primary_hwnd):
            win32gui.DrawMenuBar(primary_hwnd)
        return True

    def _apply_popup(model: Any, x: float | None, y: float | None) -> str | None:
        from pywing.platforms.win.native_menu import (
            build_popup_menu,
            client_css_to_screen,
            popup_at,
        )

        # Runs on the UI thread via win_ctrl; TrackPopupMenu is modal on that thread.
        if not primary_hwnd or not win32gui.IsWindow(primary_hwnd):
            raise RuntimeError("window is not available (App not running?)")
        screen_x = screen_y = None
        if x is not None and y is not None:
            screen_x, screen_y = client_css_to_screen(primary_hwnd, x, y)
        native = build_popup_menu(model, start_id=7000)
        try:
            cmd = popup_at(primary_hwnd, native, x=screen_x, y=screen_y)
            picked = native.id_map.get(cmd) if cmd else None
            return picked.id if picked is not None else None
        finally:
            native.destroy()

    install_menu_controller(
        RuntimeMenuController(
            run_on_ui=lambda fn: win_ctrl._call("ui_call", fn=fn),
            apply_checked=_apply_menu_checked,
            apply_enabled=_apply_menu_enabled,
            apply_popup=_apply_popup,
        )
    )

    def resolve_window(ref=None) -> int:
        if ref is None:
            if primary_hwnd and primary_hwnd in windows and win32gui.IsWindow(primary_hwnd):
                return primary_hwnd
            raise WindowNotFoundError("no primary window")
        if isinstance(ref, bool):
            raise TypeError("window must be a window id, label or None")
        if isinstance(ref, int):
            if ref in windows and win32gui.IsWindow(ref):
                return ref
            raise WindowNotFoundError(f"no window with id {ref}")
        if isinstance(ref, str):
            for hwnd, state in windows.items():
                if state.get("label") == ref:
                    return hwnd
            raise WindowNotFoundError(f"no window with label {ref!r}")
        raise TypeError("window must be a window id, label or None")

    def _size_dict(size: tuple[int, int] | None) -> dict[str, int]:
        if size is None:
            return {"width": 0, "height": 0}
        return {"width": int(size[0]), "height": int(size[1])}

    def _apply_window_style(hwnd: int) -> None:
        state = windows.get(hwnd)
        if state is None:
            return
        set_style(
            hwnd,
            desired_style(
                bool(state.get("decorations", True)),
                bool(state.get("resizable", True)),
                bool(state.get("fullscreen", False)),
            ),
        )

    def _apply_window_theme(hwnd: int) -> None:
        state = windows.get(hwnd)
        if state is None:
            return
        theme = normalize_theme(state.get("theme", "system"))
        dark = theme == "dark" or (theme == "system" and system_prefers_dark())
        set_dark_mode(hwnd, dark)

    def _enter_fullscreen(hwnd: int) -> None:
        state = windows.get(hwnd)
        if state is None or state.get("fullscreen"):
            return
        state["saved_bounds"] = get_bounds(hwnd)
        state["saved_style"] = get_style(hwnd)
        state["fullscreen"] = True
        _apply_window_style(hwnd)
        monitor = monitor_bounds(hwnd)
        set_bounds(hwnd, monitor["x"], monitor["y"], monitor["width"], monitor["height"])

    def _exit_fullscreen(hwnd: int) -> None:
        state = windows.get(hwnd)
        if state is None or not state.get("fullscreen"):
            return
        state["fullscreen"] = False
        _apply_window_style(hwnd)
        saved = state.pop("saved_bounds", None)
        state.pop("saved_style", None)
        if saved is not None:
            set_bounds(hwnd, saved["x"], saved["y"], saved["width"], saved["height"])

    def _apply_window_icon(hwnd: int, icon) -> None:
        state = windows[hwnd]
        old = state.pop("hicon", None)
        if icon is None:
            try:
                apply_window_icon(hwnd, 0)
            except Exception:  # noqa: BLE001
                pass
            destroy_icon(old)
            state["icon"] = None
            return
        icon_path = Path(icon).expanduser()
        if not icon_path.is_absolute():
            icon_path = app.base_dir / icon_path
        try:
            hicon = load_window_icon(icon_path)
        except Exception as exc:  # noqa: BLE001
            raise ValueError(f"window icon could not be loaded: {icon}") from exc
        apply_window_icon(hwnd, hicon)
        destroy_icon(old)
        state["hicon"] = hicon
        state["icon"] = str(icon)

    def window_info(hwnd: int) -> dict[str, Any]:
        state = windows[hwnd]
        bounds = get_bounds(hwnd)
        return {
            "id": hwnd,
            "label": state.get("label"),
            "title": win32gui.GetWindowText(hwnd),
            "bounds": bounds,
            "visible": bool(win32gui.IsWindowVisible(hwnd)),
            "focused": win32gui.GetForegroundWindow() == hwnd,
            "minimized": bool(win32gui.IsIconic(hwnd)),
            "maximized": is_zoomed(hwnd),
            "fullscreen": bool(state.get("fullscreen", False)),
            "decorations": bool(state.get("decorations", True)),
            "resizable": bool(state.get("resizable", True)),
            "always_on_top": bool(state.get("always_on_top", False)),
            "theme": state.get("theme", "system"),
            "min_size": _size_dict(state.get("min_size")),
            "max_size": _size_dict(state.get("max_size")),
            "icon": state.get("icon"),
        }

    def emit_close_request(hwnd: int) -> bool:
        request_id = close_requests.begin(hwnd)
        if request_id is None:
            return True
        state = windows.get(hwnd) or {}
        sent = EMITTER.emit(
            "close-requested",
            {
                "windowId": hwnd,
                "label": state.get("label", ""),
                "requestId": request_id,
            },
            window=hwnd,
        )
        if not sent:
            close_requests.resolve(hwnd, request_id, False)
            return False
        return True

    def run_window_op(op: str, payload: dict[str, Any]) -> Any:
        if op == "ui_call":
            return payload["fn"]()
        if op == "open":
            return create_window(payload["options"], primary=False)
        if op == "list":
            return [window_info(h) for h in list(windows) if win32gui.IsWindow(h)]
        if op == "quit":
            quit_app()
            return None
        if op == "primary_monitor":
            from pywing.platforms.win import monitors as win32_monitors

            return win32_monitors.primary_monitor()
        if op == "available_monitors":
            from pywing.platforms.win import monitors as win32_monitors

            return win32_monitors.available_monitors()
        hwnd = resolve_window(payload.get("window"))
        state = windows[hwnd]
        if op == "set_close_interception":
            close_requests.set_js_enabled(hwnd, bool(payload.get("enabled")))
            return None
        if op == "resolve_close":
            allow = close_requests.resolve(
                hwnd, str(payload.get("request_id", "")), bool(payload.get("allow"))
            )
            if allow is True:
                destroy_now(hwnd)
            return None
        if op == "current_monitor":
            from pywing.platforms.win import monitors as win32_monitors

            return win32_monitors.current_monitor(hwnd)
        if op == "execute_js":
            view = state.get("view")
            if not view:
                raise RuntimeError("window webview is not ready")
            native.execute_script(view, str(payload.get("script") or ""))
            return None
        if op == "screenshot":
            view = state.get("view")
            if not view:
                raise RuntimeError("window webview is not ready")
            native.capture_preview(view, str(payload["path"]))
            return str(payload["path"])
        if op == "show":
            show_window_for(hwnd)
        elif op == "hide":
            hide_window_for(hwnd)
        elif op == "close":
            if payload.get("force"):
                destroy_now(hwnd)
            else:
                win32gui.SendMessage(hwnd, win32con.WM_CLOSE, 0, 0)
        elif op == "focus":
            show_window_for(hwnd)
        elif op == "get_info":
            return window_info(hwnd)
        elif op == "get_label":
            return state.get("label", "")
        elif op == "set_title":
            win32gui.SetWindowText(hwnd, str(payload.get("title", "")))
        elif op == "get_title":
            return win32gui.GetWindowText(hwnd)
        elif op == "get_bounds":
            return get_bounds(hwnd)
        elif op == "set_bounds":
            current = get_bounds(hwnd)
            x = current["x"] if payload.get("x") is None else int(payload["x"])
            y = current["y"] if payload.get("y") is None else int(payload["y"])
            width = (
                current["width"]
                if payload.get("width") is None
                else max(1, int(payload["width"]))
            )
            height = (
                current["height"]
                if payload.get("height") is None
                else max(1, int(payload["height"]))
            )
            set_bounds(hwnd, x, y, width, height)
        elif op == "get_position":
            bounds = get_bounds(hwnd)
            return {"x": bounds["x"], "y": bounds["y"]}
        elif op == "set_position":
            current = get_bounds(hwnd)
            set_bounds(
                hwnd,
                int(payload["x"]),
                int(payload["y"]),
                current["width"],
                current["height"],
            )
        elif op == "get_size":
            bounds = get_bounds(hwnd)
            return {"width": bounds["width"], "height": bounds["height"]}
        elif op == "set_size":
            current = get_bounds(hwnd)
            set_bounds(
                hwnd,
                current["x"],
                current["y"],
                max(1, int(payload["width"])),
                max(1, int(payload["height"])),
            )
        elif op == "center":
            center_window(hwnd)
        elif op == "set_min_size":
            w = max(0, int(payload["width"]))
            h = max(0, int(payload["height"]))
            state["min_size"] = (w, h) if (w or h) else None
        elif op == "set_max_size":
            w = max(0, int(payload["width"]))
            h = max(0, int(payload["height"]))
            state["max_size"] = (w, h) if (w or h) else None
        elif op == "get_min_size":
            return _size_dict(state.get("min_size"))
        elif op == "get_max_size":
            return _size_dict(state.get("max_size"))
        elif op == "minimize":
            win32gui.ShowWindow(hwnd, win32con.SW_MINIMIZE)
            apply_background_mode(hwnd, True)
        elif op == "maximize":
            if not state.get("fullscreen"):
                apply_background_mode(hwnd, False)
                win32gui.ShowWindow(hwnd, win32con.SW_MAXIMIZE)
                ensure_webview(hwnd)
        elif op == "restore":
            if state.get("fullscreen"):
                _exit_fullscreen(hwnd)
            apply_background_mode(hwnd, False)
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
            ensure_webview(hwnd)
        elif op == "is_minimized":
            return bool(win32gui.IsIconic(hwnd))
        elif op == "is_maximized":
            return is_zoomed(hwnd) and not state.get("fullscreen", False)
        elif op == "set_fullscreen":
            if bool(payload.get("fullscreen")):
                _enter_fullscreen(hwnd)
            else:
                _exit_fullscreen(hwnd)
        elif op == "is_fullscreen":
            return bool(state.get("fullscreen", False))
        elif op == "set_decorations":
            state["decorations"] = bool(payload.get("decorations"))
            if not state.get("fullscreen"):
                _apply_window_style(hwnd)
        elif op == "has_decorations":
            return bool(state.get("decorations", True))
        elif op == "set_resizable":
            state["resizable"] = bool(payload.get("resizable"))
            if not state.get("fullscreen"):
                _apply_window_style(hwnd)
        elif op == "is_resizable":
            return bool(state.get("resizable", True))
        elif op == "set_always_on_top":
            state["always_on_top"] = bool(payload.get("always_on_top"))
            set_always_on_top(hwnd, state["always_on_top"])
        elif op == "is_always_on_top":
            return bool(state.get("always_on_top", False))
        elif op == "set_theme":
            state["theme"] = normalize_theme(payload.get("theme"))
            _apply_window_theme(hwnd)
        elif op == "get_theme":
            return state.get("theme", "system")
        elif op == "set_icon":
            _apply_window_icon(hwnd, payload.get("icon"))
        elif op == "is_focused":
            return win32gui.GetForegroundWindow() == hwnd
        elif op == "is_visible":
            return bool(win32gui.IsWindowVisible(hwnd))
        else:
            raise ValueError(f"unknown window operation: {op}")
        return None

    def create_window(options: WindowOptions, *, primary: bool = False) -> int:
        nonlocal primary_hwnd, menu_id_map

        def wndproc(hwnd: int, msg: int, wparam: int, lparam: int) -> int:
            nonlocal primary_hwnd
            if msg == win32con.WM_GETMINMAXINFO:
                state = windows.get(hwnd)
                if state is not None and not state.get("fullscreen"):
                    apply_min_max_info(
                        lparam, state.get("min_size"), state.get("max_size")
                    )
                    return 0
                return win32gui.DefWindowProc(hwnd, msg, wparam, lparam)

            if msg == win32con.WM_PAINT:
                state = windows.get(hwnd)
                native_ui = state.get("native_ui") if state else None
                if native_ui is not None:
                    _hdc, paint_struct = win32gui.BeginPaint(hwnd)
                    try:
                        native_ui.paint()
                    finally:
                        win32gui.EndPaint(hwnd, paint_struct)
                    return 0

            if msg in (
                win32con.WM_MOUSEMOVE,
                win32con.WM_LBUTTONDOWN,
                win32con.WM_LBUTTONUP,
                win32con.WM_CAPTURECHANGED,
                win32con.WM_KEYDOWN,
                win32con.WM_KEYUP,
                win32con.WM_CHAR,
            ):
                state = windows.get(hwnd)
                native_ui = state.get("native_ui") if state else None
                if native_ui is not None and native_ui.handle_message(msg, wparam, lparam):
                    return 0

            if msg in (
                win32con.WM_IME_STARTCOMPOSITION,
                win32con.WM_IME_ENDCOMPOSITION,
                win32con.WM_IME_COMPOSITION,
                win32con.WM_IME_SETCONTEXT,
                win32con.WM_IME_CHAR,
            ):
                state = windows.get(hwnd)
                native_ui = state.get("native_ui") if state else None
                if native_ui is not None and native_ui.handle_ime_message(msg, wparam, lparam):
                    return 0

            if msg == win32con.WM_PAINT and app.splash is not None:
                state = windows.get(hwnd)
                if state is not None and state.get("primary") and not state.get("view"):
                    # Until the primary WebView exists, only GDI can put pixels up.
                    # Secondary windows never show the app-startup splash.
                    renderer = state.get("splash_renderer")
                    if renderer is None:
                        renderer = SplashRenderer(
                            app.splash,
                            options.title,
                            background=splash_bg,
                            foreground=splash_fg,
                        )
                        state["splash_renderer"] = renderer
                        _trace("first-visible")
                    renderer.paint(hwnd)
                    return 0

            if msg == win32con.WM_TIMER and wparam == SPLASH_TIMER_ID:
                state = windows.get(hwnd)
                renderer = state.get("splash_renderer") if state else None
                if renderer is not None and not state.get("view"):
                    renderer.advance()
                    win32gui.InvalidateRect(hwnd, None, False)
                return 0

            if msg == win32con.WM_SIZE:
                sync_bounds(hwnd)
                state = windows.get(hwnd)
                native_ui = state.get("native_ui") if state else None
                if native_ui is not None:
                    width, height = get_client_size(hwnd)
                    native_ui.resize(width, height)
                if wparam == win32con.SIZE_MINIMIZED:
                    apply_background_mode(hwnd, True)
                elif win32gui.IsWindowVisible(hwnd):
                    apply_background_mode(hwnd, False)
                    ensure_webview(hwnd)
                return 0

            if msg == win32con.WM_TIMER and wparam == BACKGROUND_TIMER_ID:
                state = windows.get(hwnd)
                stop_animation_timer(hwnd, BACKGROUND_TIMER_ID)
                if state is not None:
                    state["background_timer"] = False
                    if state.get("background"):
                        destroy_webview(hwnd)
                return 0

            if msg == WM_WEBVIEW_READY:
                start_webview_for(hwnd)
                return 0

            if msg == WM_PYWING_RELOAD_UI:
                reload_ui(None)
                return 0

            if msg == WM_PYWING_IPC_REPLY:
                flush_ipc_replies()
                return 0

            if msg == WM_PYWING_WIN_OP:
                win_ctrl.drain()
                return 0

            if msg == WM_TRAYICON and hwnd == primary_hwnd:
                from pywing.platforms.win.native_menu import (
                    build_popup_menu,
                    popup_at_cursor,
                )

                # lParam low word is the mouse message.
                mouse = lparam & 0xFFFF
                if mouse == win32con.WM_LBUTTONUP:
                    show_primary()
                    return 0
                if mouse in {win32con.WM_RBUTTONUP, win32con.WM_CONTEXTMENU}:
                    model = tray_menu_model or Menu.tray_default()
                    native = build_popup_menu(model, start_id=8000)
                    try:
                        cmd = popup_at_cursor(hwnd, native)
                        if cmd and cmd in native.id_map:
                            run_menu_action(native.id_map[cmd])
                    finally:
                        native.destroy()
                    return 0

            if msg == win32con.WM_COMMAND:
                cmd = int(wparam) & 0xFFFF
                item = menu_id_map.get(cmd)
                if item is not None:
                    run_menu_action(item)
                    return 0

            if msg == win32con.WM_CLOSE:
                if (
                    hwnd == primary_hwnd
                    and app.options.close_to_tray
                    and app.tray is not None
                    and not quitting
                ):
                    hide_window_for(hwnd)
                    return 0
                if close_requests.is_js_enabled(hwnd) and emit_close_request(hwnd):
                    return 0
                win32gui.DestroyWindow(hwnd)
                return 0

            if msg == win32con.WM_DESTROY:
                if runtime is not None:
                    from pywing.ipc import cancel_window_for_app

                    cancel_window_for_app(app, hwnd)
                close_requests.clear(hwnd)
                dispose_splash(hwnd)
                state = windows.get(hwnd)
                if state and state.get("native_ui") is not None:
                    state["native_ui"].destroy()
                destroy_webview(hwnd)
                state = windows.pop(hwnd, None)
                early_events.discard(hwnd)
                if state is not None:
                    destroy_icon(state.pop("hicon", None))
                if hwnd == primary_hwnd:
                    from pywing.devprotocol import is_dev_mode
                    from pywing.platforms.win.tray_icon import remove_tray_icon

                    if app.tray is not None:
                        remove_tray_icon(hwnd)
                    if is_dev_mode():
                        from pywing.devprotocol import clear_dev_state

                        project_root = Path(
                            os.environ.get("PYWING_PROJECT_ROOT") or Path.cwd()
                        )
                        clear_dev_state(project_root)
                    primary_hwnd = 0
                    if windows:
                        remaining = next(iter(windows))
                        win_ctrl.bind(remaining, run_window_op)
                    else:
                        win_ctrl.unbind()
                if not windows:
                    win32gui.PostQuitMessage(0)
                return 0

            return win32gui.DefWindowProc(hwnd, msg, wparam, lparam)

        _startup_trace("win32-create-window-begin")
        native_window = create_main_window(
            title=options.title,
            width=options.width,
            height=options.height,
            wndproc=wndproc,
        )
        hwnd = native_window.hwnd
        _startup_trace("win32-window-created")
        existing_labels = {
            state.get("label") for state in windows.values() if state.get("label")
        }
        if options.label:
            if options.label in existing_labels:
                win32gui.DestroyWindow(hwnd)
                raise ValueError(f"window label already in use: {options.label!r}")
            label = options.label
        elif primary and "main" not in existing_labels:
            label = "main"
        else:
            index = 1
            while f"window-{index}" in existing_labels:
                index += 1
            label = f"window-{index}"
        theme = normalize_theme(options.theme)
        min_w = 0 if options.min_width is None else max(0, int(options.min_width))
        min_h = 0 if options.min_height is None else max(0, int(options.min_height))
        max_w = 0 if options.max_width is None else max(0, int(options.max_width))
        max_h = 0 if options.max_height is None else max(0, int(options.max_height))
        windows[hwnd] = {
            "view": None,
            "native_ui": None,
            "page_ready": False,
            "background": False,
            "view_background": False,
            "background_timer": False,
            "webview_starting": False,
            "webview_queued": False,
            "options": options,
            "primary": primary,
            "label": label,
            "theme": theme,
            "always_on_top": bool(options.always_on_top),
            "decorations": bool(options.decorations),
            "resizable": bool(options.resizable),
            "fullscreen": False,
            "min_size": (min_w, min_h) if (min_w or min_h) else None,
            "max_size": (max_w, max_h) if (max_w or max_h) else None,
            "icon": None,
            "hicon": None,
        }
        if not options.decorations or not options.resizable:
            _apply_window_style(hwnd)
        if options.x is not None or options.y is not None:
            current = get_bounds(hwnd)
            set_bounds(
                hwnd,
                current["x"] if options.x is None else int(options.x),
                current["y"] if options.y is None else int(options.y),
                current["width"],
                current["height"],
            )
        if options.always_on_top:
            set_always_on_top(hwnd, True)
        if theme != "system":
            _apply_window_theme(hwnd)
        if options.icon is not None:
            try:
                _apply_window_icon(hwnd, options.icon)
            except ValueError:
                logger.warning("window icon could not be loaded: %s", options.icon)

        if primary:
            primary_hwnd = hwnd
            win_ctrl.bind(hwnd, run_window_op)
            if app.menu is not None:
                from pywing.platforms.win.native_menu import build_menu_bar

                bar = build_menu_bar(app.menu, start_id=5000)
                menu_bar_box["bar"] = bar
                menu_id_map.update(bar.id_map)
                win32gui.SetMenu(hwnd, bar.handle)
                win32gui.DrawMenuBar(hwnd)
            if app.tray is not None:
                from pywing.platforms.win.tray_icon import add_tray_icon

                tip = app.tray.tooltip or options.title
                add_tray_icon(
                    hwnd,
                    tooltip=tip,
                    icon_path=app.tray.icon,
                )

        content = window_content(options)
        if isinstance(content, NativeView):
            from pywing.platforms.win.ui_backend import NativeUiBackend

            width, height = get_client_size(hwnd)
            native_ui = NativeUiBackend(
                hwnd,
                content,
                dll=native.dll,
                width=width,
                height=height,
                post=lambda fn: win_ctrl._call("ui_call", fn=fn),
            )
            windows[hwnd]["native_ui"] = native_ui
            app.plugins.window_ready(hwnd)

        _startup_trace("win32-window-show-begin")
        show_window(hwnd)
        _startup_trace("win32-window-shown")
        if options.fullscreen:
            _enter_fullscreen(hwnd)
        _trace("window-shown")
        if primary and app.splash is not None and app.splash.animation_path is not None:
            start_animation_timer(hwnd, SPLASH_TIMER_ID, app.splash.frame_interval_ms)
        ensure_webview(hwnd)
        return hwnd

    from pywing.platforms.win.capabilities import create_windows_services

    services = create_windows_services(
        call_on_ui=lambda fn: win_ctrl._call("ui_call", fn=fn),
        resolve_window=resolve_window,
    )
    _startup_trace("host-plugins-startup-begin")
    if not app.plugins.startup(
        app=app,
        registry=app.registry,
        base_dir=app.base_dir,
        services=services,
    ):
        app.plugins.shutdown()
        if runtime is not None:
            runtime.stop()
        gdiplus.shutdown(gdi_token)
        pythoncom.CoUninitialize()
        return

    _startup_trace("host-plugins-startup-complete")
    EMITTER.set_transport(queue_ipc_reply)
    _startup_trace("host-primary-window-begin")
    create_window(app.options, primary=True)
    _startup_trace("host-primary-window-complete")
    from pywing.devprotocol import is_dev_mode

    if is_dev_mode() and primary_hwnd:
        from pywing.devprotocol import write_hwnd

        project_root = Path(os.environ.get("PYWING_PROJECT_ROOT") or Path.cwd())
        write_hwnd(project_root, primary_hwnd)

    try:
        run_message_loop()
    finally:
        app.plugins.shutdown()
        if app.tray is not None and primary_hwnd and win32gui.IsWindow(primary_hwnd):
            from pywing.platforms.win.tray_icon import remove_tray_icon

            remove_tray_icon(primary_hwnd)
        win_ctrl.unbind()
        reset_window_controller()
        reset_menu_controller()
        EMITTER.set_transport(None)
        if runtime is not None:
            from pywing.ipc import cancel_all_for_app

            cancel_all_for_app(app)
            runtime.stop()
        gdiplus.shutdown(gdi_token)
        pythoncom.CoUninitialize()


def run_windows_app(app: App) -> None:
    """Run the UI on a dedicated Python STA thread (no CLR involved)."""
    if not hasattr(sys, "coinit_flags"):
        sys.coinit_flags = 2  # COINIT_APARTMENTTHREADED, required by WebView2

    error_box: list[BaseException] = []
    done = threading.Event()

    def thread_main() -> None:
        try:
            _run_ui_on_current_thread(app)
        except BaseException as exc:  # noqa: BLE001 — surface to caller thread
            error_box.append(exc)
            logger.exception("UI thread crashed")
        finally:
            done.set()

    thread = threading.Thread(target=thread_main, name="pywing-ui")
    thread.start()
    _startup_trace("host-ui-thread-started")
    _startup_trace("host-wait-ui-thread")
    done.wait()
    thread.join()

    if error_box:
        raise RuntimeError(f"Win32 UI failed: {error_box[0]}") from error_box[0]


class WindowsHost:
    """Windows backend: Win32 windows plus the native WebView2 COM shim."""

    def __init__(self, app: App) -> None:
        self.app = app

    def run(self) -> None:
        run_windows_app(self.app)
