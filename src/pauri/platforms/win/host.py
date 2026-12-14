from __future__ import annotations

import json
import logging
import os
import queue
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import urlparse
from urllib.request import pathname2url

import win32con
import win32gui

from pauri.async_runtime import AsyncRuntime
from pauri.devprotocol import clear_dev_state, is_dev_mode, write_hwnd
from pauri.events import EMITTER
from pauri.platforms.win.dev import WM_PAURI_IPC_REPLY, WM_PAURI_RELOAD_UI
from pauri.menu import Menu, MenuItem
from pauri.platforms.win.native import Native
from pauri.platforms.win.native_menu import (
    build_menu_bar,
    build_popup_menu,
    popup_at_cursor,
)
from pauri.platforms.win.tray_icon import (
    WM_TRAYICON,
    add_tray_icon,
    remove_tray_icon,
)
from pauri.protocol import (
    PAURI_INDEX_URL,
    PAURI_ORIGIN,
    PAURI_SCHEME,
    guess_mime,
    is_pauri_url,
    map_pauri_uri,
    resolve_asset_root,
)
from pauri.platforms.win.window_controller import (
    OP_HIDE,
    OP_OPEN,
    OP_QUIT,
    OP_SHOW,
    WM_PAURI_WIN_OP,
    Win32WindowController,
)
from pauri.window import WindowOptions
from pauri.window_api import install_window_controller, reset_window_controller

if TYPE_CHECKING:
    from pauri.app import App

logger = logging.getLogger("pauri.win")

WM_WEBVIEW_READY = win32con.WM_APP + 1
SPLASH_TIMER_ID = 0x50

# PAURI_TRACE=1 logs wall-clock timestamps of startup phases. With
# PAURI_TRACE_OUT=<file> they are appended to that file instead of stdout,
# which also works for windowed (console-less) packaged apps.
_TRACE = os.environ.get("PAURI_TRACE") == "1"
_TRACE_OUT = os.environ.get("PAURI_TRACE_OUT")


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
        print(f"[pauri trace] {line}", flush=True)


def _bridge_source() -> str:
    path = Path(__file__).resolve().parents[2] / "assets" / "bridge.js"
    return path.read_text(encoding="utf-8")


def resolve_url(url: str, base_dir: Path) -> str:
    """Resolve app url to an absolute http(s)/pauri/file/about URI."""
    raw = url.strip()
    if not raw:
        return "about:blank"

    parsed = urlparse(raw)
    if parsed.scheme in {"http", "https", "about", "data", PAURI_SCHEME}:
        return raw
    if parsed.scheme == "file":
        return raw

    path = Path(raw)
    if not path.is_absolute():
        path = (base_dir / path).resolve()
    else:
        path = path.resolve()

    if path.is_file() and path.suffix.lower() in {".html", ".htm"}:
        try:
            asset_root = resolve_asset_root(base_dir)
            rel = path.resolve().relative_to(asset_root)
            return f"{PAURI_ORIGIN}/{rel.as_posix()}"
        except (FileNotFoundError, ValueError):
            pass

    if path.is_dir() and (path / "index.html").is_file():
        try:
            if path.resolve() == resolve_asset_root(base_dir):
                return PAURI_INDEX_URL
        except FileNotFoundError:
            pass

    if not path.exists():
        hint = ""
        if "dist-frontend" in str(path).replace("\\", "/"):
            hint = (
                " Run `pauri build` without --skip-frontend, or confirm "
                "dist-frontend was bundled into the exe."
            )
        raise FileNotFoundError(f"UI path does not exist: {path}.{hint}")

    return "file:" + pathname2url(str(path))


def _create_webview_environment(native: Native, user_data: Path) -> None:
    """Shared WebView2 environment, with the pauri:// custom scheme."""
    native.create_environment(user_data, PAURI_SCHEME, [PAURI_ORIGIN, "*"])


def _run_ui_on_current_thread(app: App) -> None:
    import pythoncom

    from pauri.platforms.win.loop import run_message_loop
    from pauri.platforms.win import gdiplus
    from pauri.platforms.win.splash_renderer import (
        SplashRenderer,
        splash_colors,
        start_animation_timer,
        stop_animation_timer,
    )
    from pauri.platforms.win.win32_window import (
        close_window,
        create_main_window,
        get_client_size,
        message_box_error,
        show_window,
    )

    pythoncom.CoInitialize()
    native = Native()
    gdi_token = 0
    if app.splash and (app.splash.image_path or app.splash.animation_path):
        gdi_token = gdiplus.startup()

    bridge_js = _bridge_source()
    user_data = Path(tempfile.gettempdir()) / "pauri" / "webview2"
    user_data.mkdir(parents=True, exist_ok=True)

    primary_url = resolve_url(app.options.url, app.base_dir)
    asset_root: Path | None = None
    try:
        asset_root = resolve_asset_root(app.base_dir)
    except FileNotFoundError:
        if is_pauri_url(primary_url):
            raise

    runtime = AsyncRuntime()
    runtime.start()
    # hwnd (None = broadcast to every window) -> message
    reply_queue: queue.SimpleQueue[tuple[int | None, dict[str, Any]]] = (
        queue.SimpleQueue()
    )

    # hwnd -> window state
    windows: dict[int, dict[str, Any]] = {}
    primary_hwnd = 0
    env_ready = False
    quitting = False
    menu_id_map: dict[int, MenuItem] = {}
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
        if not view:
            return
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
        if not target:
            # No window to wake yet; the queue is flushed once one exists.
            return
        try:
            win32gui.PostMessage(target, WM_PAURI_IPC_REPLY, 0, 0)
        except Exception:  # noqa: BLE001
            logger.exception("failed to wake UI for IPC reply")

    def sync_bounds(hwnd: int) -> None:
        state = windows.get(hwnd)
        if not state or not state.get("view"):
            return
        w, h = get_client_size(hwnd)
        native.set_bounds(state["view"], w, h)

    def inject_bridge(hwnd: int) -> None:
        state = windows.get(hwnd)
        if not state or not state.get("view"):
            return
        native.execute_script(state["view"], bridge_js)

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
        if asset_root is None:
            return
        try:
            uri = native.resource_uri(args)
            if not is_pauri_url(uri):
                return
            path = map_pauri_uri(uri, asset_root)
            if path is None or not path.is_file():
                native.respond_status(args, 404, "Not Found")
                return
            headers = (
                f"Content-Type: {guess_mime(path)}\n"
                "Access-Control-Allow-Origin: *\n"
                "Cache-Control: no-cache"
            )
            native.respond_file(args, path, 200, headers)
        except Exception:  # noqa: BLE001
            logger.exception("pauri:// resource failed")
            try:
                native.respond_status(args, 500, "Error")
            except Exception:  # noqa: BLE001
                pass

    def attach_webview(hwnd: int, view: int, options: WindowOptions) -> None:
        windows[hwnd]["view"] = view
        dispose_splash(hwnd)
        # Deliver anything queued before this window had a WebView.
        flush_ipc_replies()

        native.settings(
            view,
            devtools=bool(options.debug),
            context_menus=bool(options.debug),
        )
        if app.background_rgb is not None:
            try:
                native.set_background(view, app.background_rgb)
            except Exception:  # noqa: BLE001 — older runtimes lack Controller2
                logger.debug("DefaultBackgroundColor unsupported", exc_info=True)

        def on_web_message(raw: str) -> None:
            try:
                message = json.loads(raw)
                if isinstance(message, str):
                    message = json.loads(message)
                app.router.dispatch(
                    message,
                    runtime=runtime,
                    on_done=lambda payload, h=hwnd: queue_ipc_reply(h, payload),
                )
            except Exception:  # noqa: BLE001
                logger.exception("failed to handle web message")

        def on_navigation_completed() -> None:
            _trace("navigation-completed")
            inject_bridge(hwnd)

        native.on_web_message(view, on_web_message)
        native.on_navigation_completed(view, on_navigation_completed)
        native.add_init_script(view, bridge_js)

        if asset_root is not None:
            # MS docs use "<scheme>:*" (not "scheme://*").
            native.add_resource_filter(view, f"{PAURI_SCHEME}:*")
            native.on_resource_requested(view, on_web_resource_requested)

        sync_bounds(hwnd)
        native.set_visible(view, True)
        _trace("webview-visible")

        target_url = resolve_url(options.url, app.base_dir)
        try:
            native.navigate(view, target_url)
        except Exception as exc:  # noqa: BLE001
            logger.exception("navigation failed")
            message_box_error(
                "pauri",
                f"Failed to navigate to:\n{target_url}\n\n{exc}",
            )
            close_window(hwnd)

    def start_webview_for(hwnd: int) -> None:
        nonlocal env_ready
        state = windows.get(hwnd)
        if state is None:
            return
        options: WindowOptions = state["options"]
        try:
            if not env_ready:
                _trace("environment-create-begin")
                _create_webview_environment(native, user_data)
                env_ready = True
                _trace("environment-ready")
            view = native.create_webview(hwnd)
            _trace("controller-ready")
            attach_webview(hwnd, view, options)
        except Exception as exc:  # noqa: BLE001
            logger.exception("WebView2 initialization failed")
            message_box_error(
                "pauri",
                "WebView2 failed to start.\n\n"
                "Install the Microsoft Edge WebView2 Runtime (Evergreen):\n"
                "https://developer.microsoft.com/microsoft-edge/webview2/\n\n"
                f"Details:\n{exc}",
            )
            close_window(hwnd)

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
        view = state.get("view")
        if view:
            try:
                native.destroy(view)
            except Exception:  # noqa: BLE001
                logger.exception("controller close failed")
        state["view"] = None

    def show_primary() -> None:
        if primary_hwnd and win32gui.IsWindow(primary_hwnd):
            win32gui.ShowWindow(primary_hwnd, win32con.SW_SHOW)
            win32gui.ShowWindow(primary_hwnd, win32con.SW_RESTORE)
            try:
                win32gui.SetForegroundWindow(primary_hwnd)
            except Exception:  # noqa: BLE001 — Windows often denies focus steals
                logger.debug("SetForegroundWindow denied", exc_info=True)

    def hide_primary() -> None:
        if primary_hwnd and win32gui.IsWindow(primary_hwnd):
            win32gui.ShowWindow(primary_hwnd, win32con.SW_HIDE)

    def quit_app() -> None:
        nonlocal quitting
        quitting = True
        if app.tray is not None and primary_hwnd:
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

    def create_window(options: WindowOptions, *, primary: bool = False) -> int:
        nonlocal primary_hwnd, menu_id_map

        def wndproc(hwnd: int, msg: int, wparam: int, lparam: int) -> int:
            if msg == win32con.WM_PAINT and app.splash is not None:
                state = windows.get(hwnd)
                if state is not None and not state.get("view"):
                    # Until the WebView exists, only GDI can put pixels up.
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
                return 0

            if msg == WM_WEBVIEW_READY:
                start_webview_for(hwnd)
                return 0

            if msg == WM_PAURI_RELOAD_UI:
                reload_ui(None)
                return 0

            if msg == WM_PAURI_IPC_REPLY:
                flush_ipc_replies()
                return 0

            if msg == WM_PAURI_WIN_OP:
                op = int(wparam)
                if op == OP_SHOW:
                    show_primary()
                elif op == OP_HIDE:
                    hide_primary()
                elif op == OP_QUIT:
                    quit_app()
                elif op == OP_OPEN:
                    for opts in win_ctrl.take_open_requests():
                        create_window(opts, primary=False)
                return 0

            if msg == WM_TRAYICON and hwnd == primary_hwnd:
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
                    hide_primary()
                    return 0
                win32gui.DestroyWindow(hwnd)
                return 0

            if msg == win32con.WM_DESTROY:
                dispose_splash(hwnd)
                destroy_webview(hwnd)
                windows.pop(hwnd, None)
                if hwnd == primary_hwnd:
                    if app.tray is not None:
                        remove_tray_icon(hwnd)
                    if is_dev_mode():
                        project_root = Path(
                            os.environ.get("PAURI_PROJECT_ROOT") or Path.cwd()
                        )
                        clear_dev_state(project_root)
                    win_ctrl.unbind()
                if not windows:
                    win32gui.PostQuitMessage(0)
                return 0

            return win32gui.DefWindowProc(hwnd, msg, wparam, lparam)

        native = create_main_window(
            title=options.title,
            width=options.width,
            height=options.height,
            wndproc=wndproc,
        )
        hwnd = native.hwnd
        windows[hwnd] = {
            "view": None,
            "options": options,
            "primary": primary,
        }

        if primary:
            primary_hwnd = hwnd
            win_ctrl.bind(hwnd)
            if app.menu is not None:
                bar = build_menu_bar(app.menu, start_id=5000)
                menu_id_map.update(bar.id_map)
                win32gui.SetMenu(hwnd, bar.handle)
                win32gui.DrawMenuBar(hwnd)
            if app.tray is not None:
                tip = app.tray.tooltip or options.title
                add_tray_icon(
                    hwnd,
                    tooltip=tip,
                    icon_path=app.tray.icon,
                )

        show_window(hwnd)
        _trace("window-shown")
        if app.splash is not None and app.splash.animation_path is not None:
            start_animation_timer(hwnd, SPLASH_TIMER_ID, app.splash.frame_interval_ms)
        win32gui.PostMessage(hwnd, WM_WEBVIEW_READY, 0, 0)
        return hwnd

    EMITTER.set_transport(queue_ipc_reply)
    create_window(app.options, primary=True)
    if is_dev_mode() and primary_hwnd:
        project_root = Path(os.environ.get("PAURI_PROJECT_ROOT") or Path.cwd())
        write_hwnd(project_root, primary_hwnd)

    try:
        run_message_loop()
    finally:
        if app.tray is not None and primary_hwnd and win32gui.IsWindow(primary_hwnd):
            remove_tray_icon(primary_hwnd)
        win_ctrl.unbind()
        reset_window_controller()
        EMITTER.set_transport(None)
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

    thread = threading.Thread(target=thread_main, name="pauri-ui")
    thread.start()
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
