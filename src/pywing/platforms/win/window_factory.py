from __future__ import annotations

import ctypes
import logging
import os
from ctypes import wintypes
from pathlib import Path

import win32con
import win32gui

from pywing.menu import Menu
from pywing.platforms.win.dev import WM_PYWING_IPC_REPLY, WM_PYWING_RELOAD_UI
from pywing.platforms.win.dpi import WM_DPICHANGED, ensure_dpi_awareness
from pywing.platforms.win.window_controller import WM_PYWING_WIN_OP
from pywing.platforms.win.windows_host_common import (
    BACKGROUND_TIMER_ID,
    NATIVE_FRAME_TIMER_ID,
    SPLASH_TIMER_ID,
    WM_TRAYICON,
    WM_WEBVIEW_READY,
    _trace,
)
from pywing.startup_trace import trace as _startup_trace
from pywing.ui.view import NativeView
from pywing.window import WindowOptions, normalize_theme, window_content

logger = logging.getLogger("pywing.win")

WM_MOUSEHWHEEL = 0x020E

class WindowFactoryMixin:
    def create_window(self, options: WindowOptions, *, primary: bool = False) -> int:

        def wndproc(hwnd: int, msg: int, wparam: int, lparam: int) -> int:
            if msg == win32con.WM_GETMINMAXINFO:
                state = self.windows.get(hwnd)
                if state is not None and not state.get("fullscreen"):
                    self.apply_min_max_info(
                        lparam, state.get("min_size"), state.get("max_size")
                    )
                    return 0
                return win32gui.DefWindowProc(hwnd, msg, wparam, lparam)

            if msg == win32con.WM_PAINT:
                state = self.windows.get(hwnd)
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
                win32con.WM_MOUSEWHEEL,
                WM_MOUSEHWHEEL,
                win32con.WM_KEYDOWN,
                win32con.WM_KEYUP,
                win32con.WM_CHAR,
                win32con.WM_SETFOCUS,
                win32con.WM_KILLFOCUS,
                win32con.WM_SETCURSOR,
                getattr(win32con, "WM_MOUSELEAVE", 0x02A3),
            ):
                state = self.windows.get(hwnd)
                native_ui = state.get("native_ui") if state else None
                if native_ui is not None and native_ui.handle_message(msg, wparam, lparam):
                    if msg == win32con.WM_SETCURSOR:
                        return True
                    return 0

            if msg in (
                win32con.WM_IME_STARTCOMPOSITION,
                win32con.WM_IME_ENDCOMPOSITION,
                win32con.WM_IME_COMPOSITION,
                win32con.WM_IME_SETCONTEXT,
                win32con.WM_IME_CHAR,
            ):
                state = self.windows.get(hwnd)
                native_ui = state.get("native_ui") if state else None
                if native_ui is not None and native_ui.handle_ime_message(msg, wparam, lparam):
                    return 0

            if msg == win32con.WM_PAINT and self.app.splash is not None:
                state = self.windows.get(hwnd)
                if state is not None and state.get("primary") and not state.get("view"):
                    # Until the primary WebView exists, only GDI can put pixels up.
                    # Secondary windows never show the app-startup splash.
                    renderer = state.get("splash_renderer")
                    if renderer is None:
                        renderer = self.SplashRenderer(
                            self.app.splash,
                            options.title,
                            background=self.splash_bg,
                            foreground=self.splash_fg,
                        )
                        state["splash_renderer"] = renderer
                        _trace("first-visible")
                    renderer.paint(hwnd)
                    return 0

            if msg == win32con.WM_TIMER and wparam == NATIVE_FRAME_TIMER_ID:
                state = self.windows.get(hwnd)
                native_ui = state.get("native_ui") if state else None
                if native_ui is not None:
                    native_ui.on_frame_timer()
                    return 0
                return win32gui.DefWindowProc(hwnd, msg, wparam, lparam)

            if msg == win32con.WM_TIMER and wparam == SPLASH_TIMER_ID:
                state = self.windows.get(hwnd)
                renderer = state.get("splash_renderer") if state else None
                if renderer is not None and not state.get("view"):
                    renderer.advance()
                    win32gui.InvalidateRect(hwnd, None, False)
                return 0

            if msg == WM_DPICHANGED:
                state = self.windows.get(hwnd)
                native_ui = state.get("native_ui") if state else None
                if lparam:
                    suggested = ctypes.cast(
                        lparam, ctypes.POINTER(wintypes.RECT)
                    ).contents
                    win32gui.SetWindowPos(
                        hwnd,
                        0,
                        suggested.left,
                        suggested.top,
                        suggested.right - suggested.left,
                        suggested.bottom - suggested.top,
                        win32con.SWP_NOZORDER | win32con.SWP_NOACTIVATE,
                    )
                if native_ui is not None:
                    width, height = self.get_client_size(hwnd)
                    native_ui.resize(width, height)
                return 0

            if msg == win32con.WM_SIZE:
                self.sync_bounds(hwnd)
                state = self.windows.get(hwnd)
                native_ui = state.get("native_ui") if state else None
                if native_ui is not None:
                    width, height = self.get_client_size(hwnd)
                    native_ui.resize(width, height)
                if wparam == win32con.SIZE_MINIMIZED:
                    self.apply_background_mode(hwnd, True)
                elif win32gui.IsWindowVisible(hwnd):
                    self.apply_background_mode(hwnd, False)
                    self.ensure_webview(hwnd)
                return 0

            if msg == win32con.WM_TIMER and wparam == BACKGROUND_TIMER_ID:
                state = self.windows.get(hwnd)
                self.stop_animation_timer(hwnd, BACKGROUND_TIMER_ID)
                if state is not None:
                    state["background_timer"] = False
                    if state.get("background"):
                        self.destroy_webview(hwnd)
                return 0

            if msg == WM_WEBVIEW_READY:
                self.start_webview_for(hwnd)
                return 0

            if msg == WM_PYWING_RELOAD_UI:
                self.reload_ui(None)
                return 0

            if msg == WM_PYWING_IPC_REPLY:
                self.flush_ipc_replies()
                return 0

            if msg == WM_PYWING_WIN_OP:
                self.win_ctrl.drain()
                return 0

            if msg == WM_TRAYICON and hwnd == self.primary_hwnd:
                from pywing.platforms.win.native_menu import (
                    build_popup_menu,
                    popup_at_cursor,
                )

                # lParam low word is the mouse message.
                mouse = lparam & 0xFFFF
                if mouse == win32con.WM_LBUTTONUP:
                    self.show_primary()
                    return 0
                if mouse in {win32con.WM_RBUTTONUP, win32con.WM_CONTEXTMENU}:
                    model = self.tray_menu_model or Menu.tray_default()
                    native = build_popup_menu(model, start_id=8000)
                    try:
                        cmd = popup_at_cursor(hwnd, native)
                        if cmd and cmd in native.id_map:
                            self.run_menu_action(native.id_map[cmd])
                    finally:
                        native.destroy()
                    return 0

            if msg == win32con.WM_COMMAND:
                cmd = int(wparam) & 0xFFFF
                item = self.menu_id_map.get(cmd)
                if item is not None:
                    self.run_menu_action(item)
                    return 0

            if msg == win32con.WM_CLOSE:
                if (
                    hwnd == self.primary_hwnd
                    and self.app.options.close_to_tray
                    and self.app.tray is not None
                    and not self.quitting
                ):
                    self.hide_window_for(hwnd)
                    return 0
                if self.close_requests.is_js_enabled(hwnd) and self.emit_close_request(hwnd):
                    return 0
                win32gui.DestroyWindow(hwnd)
                return 0

            if msg == win32con.WM_DESTROY:
                if self.runtime is not None:
                    from pywing.ipc import cancel_window_for_app

                    cancel_window_for_app(self.app, hwnd)
                self.close_requests.clear(hwnd)
                self.dispose_splash(hwnd)
                state = self.windows.get(hwnd)
                if state and state.get("native_ui") is not None:
                    state["native_ui"].destroy()
                self.destroy_webview(hwnd)
                state = self.windows.pop(hwnd, None)
                self.early_events.discard(hwnd)
                if state is not None:
                    self.destroy_icon(state.pop("hicon", None))
                if hwnd == self.primary_hwnd:
                    from pywing.devprotocol import is_dev_mode
                    from pywing.platforms.win.tray_icon import remove_tray_icon

                    if self.app.tray is not None:
                        remove_tray_icon(hwnd)
                    if is_dev_mode():
                        from pywing.devprotocol import clear_dev_state

                        project_root = Path(
                            os.environ.get("PYWING_PROJECT_ROOT") or Path.cwd()
                        )
                        clear_dev_state(project_root)
                    self.primary_hwnd = 0
                    if self.windows:
                        remaining = next(iter(self.windows))
                        self.win_ctrl.bind(remaining, self.run_window_op)
                    else:
                        self.win_ctrl.unbind()
                if not self.windows:
                    win32gui.PostQuitMessage(0)
                return 0

            return win32gui.DefWindowProc(hwnd, msg, wparam, lparam)

        ensure_dpi_awareness()
        _startup_trace("win32-create-window-begin")
        native_window = self.create_main_window(
            title=options.title,
            width=options.width,
            height=options.height,
            wndproc=wndproc,
        )
        hwnd = native_window.hwnd
        _startup_trace("win32-window-created")
        existing_labels = {
            state.get("label") for state in self.windows.values() if state.get("label")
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
        self.windows[hwnd] = {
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
            self._apply_window_style(hwnd)
        if options.x is not None or options.y is not None:
            current = self.get_bounds(hwnd)
            self.set_bounds(
                hwnd,
                current["x"] if options.x is None else int(options.x),
                current["y"] if options.y is None else int(options.y),
                current["width"],
                current["height"],
            )
        if options.always_on_top:
            self.set_always_on_top(hwnd, True)
        if theme != "system":
            self._apply_window_theme(hwnd)
        if options.icon is not None:
            try:
                self._apply_window_icon(hwnd, options.icon)
            except ValueError:
                logger.warning("window icon could not be loaded: %s", options.icon)

        if primary:
            self.primary_hwnd = hwnd
            self.win_ctrl.bind(hwnd, self.run_window_op)
            if self.app.menu is not None:
                from pywing.platforms.win.native_menu import build_menu_bar

                bar = build_menu_bar(self.app.menu, start_id=5000)
                self.menu_bar_box["bar"] = bar
                self.menu_id_map.update(bar.id_map)
                win32gui.SetMenu(hwnd, bar.handle)
                win32gui.DrawMenuBar(hwnd)
            if self.app.tray is not None:
                from pywing.platforms.win.tray_icon import add_tray_icon

                tip = self.app.tray.tooltip or options.title
                add_tray_icon(
                    hwnd,
                    tooltip=tip,
                    icon_path=self.app.tray.icon,
                )

        content = window_content(options)
        if isinstance(content, NativeView):
            from pywing.platforms.win.ui_backend import NativeUiBackend

            width, height = self.get_client_size(hwnd)
            native_ui = NativeUiBackend(
                hwnd,
                content,
                dll=self.native.dll,
                width=width,
                height=height,
                post=lambda fn: self.win_ctrl._call("ui_call", fn=fn),
            )
            self.windows[hwnd]["native_ui"] = native_ui
            self.app.plugins.window_ready(hwnd)

        _startup_trace("win32-window-show-begin")
        self.show_window(hwnd)
        _startup_trace("win32-window-shown")
        if options.fullscreen:
            self._enter_fullscreen(hwnd)
        _trace("window-shown")
        if primary and self.app.splash is not None and self.app.splash.animation_path is not None:
            self.start_animation_timer(hwnd, SPLASH_TIMER_ID, self.app.splash.frame_interval_ms)
        self.ensure_webview(hwnd)
        return hwnd
