# ruff: noqa: E402
from __future__ import annotations

import logging
import os
import threading
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pywing.async_runtime import AsyncRuntime
from pywing.bridge import bridge_source as _bridge_source
from pywing.close_request import CloseRequestRegistry
from pywing.devprotocol import clear_dev_state, is_dev_mode
from pywing.events import EMITTER, EarlyEventBuffer
from pywing.ipc import cancel_all_for_app, cancel_window_for_app
from pywing.menu import MenuItem
from pywing.menu_api import (
    RuntimeMenuController,
    install_menu_controller,
    reset_menu_controller,
)
from pywing.platforms.linux.dev import ReloadServer
from pywing.platforms.linux.gtk_common import _TRACE as _TRACE
from pywing.platforms.linux.gtk_common import _TRACE_OUT as _TRACE_OUT
from pywing.platforms.linux.gtk_common import Gdk as Gdk
from pywing.platforms.linux.gtk_common import GLib as GLib
from pywing.platforms.linux.gtk_common import Gtk as Gtk
from pywing.platforms.linux.gtk_common import (
    MainThreadDispatcher as MainThreadDispatcher,
)
from pywing.platforms.linux.gtk_common import WebKit2 as WebKit2
from pywing.platforms.linux.gtk_common import WindowState as WindowState
from pywing.platforms.linux.gtk_common import _load_pixbuf as _load_pixbuf
from pywing.platforms.linux.gtk_common import _resolve_asset as _resolve_asset
from pywing.platforms.linux.gtk_common import _rgba as _rgba
from pywing.platforms.linux.gtk_common import _trace as _trace
from pywing.platforms.linux.resources import PywingSchemeHandler
from pywing.platforms.linux.window_controller import LinuxWindowController
from pywing.protocol import is_pywing_url, resolve_asset_root
from pywing.security import policy_from_app, resolve_trusted_url
from pywing.window import WindowOptions, normalize_theme
from pywing.window_api import install_window_controller, reset_window_controller

if TYPE_CHECKING:
    from pywing.app import App

from pywing.platforms.linux.menus_tray import MenuTrayMixin
from pywing.platforms.linux.webview import WebViewMixin
from pywing.platforms.linux.window_ops import WindowOpsMixin

logger = logging.getLogger("pywing.linux")


class LinuxHost(MenuTrayMixin, WebViewMixin, WindowOpsMixin):
    """Native Linux host using GTK 3 + WebKitGTK."""

    def __init__(self, app: App) -> None:
            self.app = app
            self.runtime = AsyncRuntime()
            self.windows: dict[int, WindowState] = {}
            self._early_events = EarlyEventBuffer()
            self._close_requests = CloseRequestRegistry()
            self.primary_id = 0
            self._next_id = 1
            self._primary_url = "about:blank"
            self._asset_root: Path | None = None
            self._scheme_handler: PywingSchemeHandler | None = None
            self._dispatcher: MainThreadDispatcher | None = None
            self._controller: LinuxWindowController | None = None
            self._menu_items: dict[int, MenuItem] = {}
            self._menu_items_by_id: dict[str, Any] = {}
            self._status_icon: Gtk.StatusIcon | None = None
            self._tray_menu: Gtk.Menu | None = None
            self._reload_server: ReloadServer | None = None
            self._quitting = False
            self._running = False
            self._bridge_js = ""
            self._gtk_ready = False
            self._gtk_main_thread_ident: int | None = None

    def run(self) -> None:
            if not Gtk.init_check(None)[0]:
                raise RuntimeError(
                    "GTK could not be initialized (is DISPLAY / WAYLAND_DISPLAY set?)"
                )
            self._gtk_ready = True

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
            self._dispatcher = MainThreadDispatcher()
            from pywing.platforms.linux.capabilities import create_linux_services

            services = create_linux_services(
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
            self._controller = LinuxWindowController(self._dispatcher.call)
            self._controller.bind(
                self,
                default_url=self._primary_url,
                default_debug=self.app.options.debug,
            )
            install_window_controller(self._controller)

            def _apply_checked(item_id: str, checked: bool) -> bool:
                item = self._menu_items_by_id.get(item_id)
                if item is None or not isinstance(item, Gtk.CheckMenuItem):
                    return False
                item.set_active(checked)
                return True

            def _apply_enabled(item_id: str, enabled: bool) -> bool:
                item = self._menu_items_by_id.get(item_id)
                if item is None:
                    return False
                item.set_sensitive(enabled)
                return True

            window_ctrl = self._controller
            main_thread_ident = threading.get_ident()
            self._gtk_main_thread_ident = main_thread_ident
            install_menu_controller(
                RuntimeMenuController(
                    run_on_ui=lambda fn: window_ctrl._submit(lambda _host: fn()),
                    apply_checked=_apply_checked,
                    apply_enabled=_apply_enabled,
                    apply_popup=self._popup_show_and_wait,
                    run_popup=lambda fn: fn(),
                )
            )
            EMITTER.set_transport(self.queue_message)
            self._bridge_js = _bridge_source()

            if self._asset_root is not None:
                self._scheme_handler = PywingSchemeHandler(self._asset_root)
                try:
                    self._scheme_handler.register(WebKit2.WebContext.get_default())
                except GLib.Error as error:
                    logger.warning("pywing:// scheme registration failed: %s", error)

            try:
                self.create_window(self.app.options, primary=True)
                self.install_tray()
                self.start_dev_reload()
                self._running = True
                _trace("gtk-main")
                Gtk.main()
            finally:
                self._running = False
                self.shutdown()

    def create_window(self, options: WindowOptions, *, primary: bool = False) -> int:
            window_id = self._next_id
            self._next_id += 1
            label = options.label or ("main" if primary else f"window-{window_id}")
            if any(state.label == label for state in self.windows.values()):
                raise ValueError(f"window label already in use: {label!r}")

            width = max(200, int(options.width))
            height = max(120, int(options.height))
            theme = normalize_theme(options.theme)
            decorations = bool(options.decorations)
            resizable = bool(options.resizable)
            always_on_top = bool(options.always_on_top)

            window = Gtk.Window(type=Gtk.WindowType.TOPLEVEL)
            window.set_title(options.title)
            window.set_default_size(width, height)
            window.set_decorated(decorations)
            window.set_resizable(resizable)
            window.set_keep_above(always_on_top)
            if self.app.background_rgb is not None:
                css = Gtk.CssProvider()
                r, g, b = self.app.background_rgb
                css.load_from_data(
                    f"window {{ background-color: #{r:02x}{g:02x}{b:02x}; }}".encode()
                )
                style = window.get_style_context()
                style.add_provider(css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

            if options.x is not None or options.y is not None:
                # GTK move uses top-left screen coordinates.
                x = 0 if options.x is None else int(options.x)
                y = 0 if options.y is None else int(options.y)
                window.move(x, y)
            else:
                window.set_position(Gtk.WindowPosition.CENTER)

            min_w = 0 if options.min_width is None else max(0, int(options.min_width))
            min_h = 0 if options.min_height is None else max(0, int(options.min_height))
            min_size = (min_w, min_h) if (min_w or min_h) else None
            if min_size is not None:
                window.set_size_request(min_w or -1, min_h or -1)

            max_w = 0 if options.max_width is None else max(0, int(options.max_width))
            max_h = 0 if options.max_height is None else max(0, int(options.max_height))
            max_size = (max_w, max_h) if (max_w or max_h) else None
            # GDK geometry hints for max size.
            if max_size is not None:
                geom = Gdk.Geometry()
                hints = Gdk.WindowHints(0)
                if max_w:
                    geom.max_width = max_w
                    hints |= Gdk.WindowHints.MAX_SIZE
                if max_h:
                    geom.max_height = max_h
                    hints |= Gdk.WindowHints.MAX_SIZE
                if min_size is not None:
                    geom.min_width = min_w
                    geom.min_height = min_h
                    hints |= Gdk.WindowHints.MIN_SIZE
                window.set_geometry_hints(None, geom, hints)
            elif min_size is not None:
                geom = Gdk.Geometry()
                geom.min_width = min_w
                geom.min_height = min_h
                window.set_geometry_hints(None, geom, Gdk.WindowHints.MIN_SIZE)

            icon_name = None
            if options.icon is not None:
                pixbuf = _load_pixbuf(Path(options.icon), self.app.base_dir)
                if pixbuf is not None:
                    window.set_icon(pixbuf)
                    icon_name = str(options.icon)

            self._apply_theme(window, theme)

            manager = WebKit2.UserContentManager()
            manager.register_script_message_handler("pywing")
            bridge = WebKit2.UserScript.new(
                self._bridge_js,
                WebKit2.UserContentInjectedFrames.ALL_FRAMES,
                WebKit2.UserScriptInjectionTime.START,
                None,
                None,
            )
            manager.add_script(bridge)

            webview = WebKit2.WebView.new_with_user_content_manager(manager)
            settings = webview.get_settings()
            settings.set_enable_developer_extras(bool(options.debug))
            settings.set_javascript_can_access_clipboard(True)
            if self.app.background_rgb is not None:
                try:
                    webview.set_background_color(_rgba(self.app.background_rgb))
                except Exception:  # noqa: BLE001 — optional WebKitGTK capability
                    pass

            content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            menu_bar = None
            if primary and self.app.menu is not None:
                menu_bar = self.build_menu_bar(self.app.menu)
                content.pack_start(menu_bar, False, False, 0)

            splash_widget = None
            if self.app.splash is not None and primary:
                splash_widget = self.create_splash(options)
                content.pack_start(splash_widget, True, True, 0)
                # Keep the webview alive but hidden until navigation finishes.
                webview.set_no_show_all(True)
                content.pack_start(webview, True, True, 0)
            else:
                content.pack_start(webview, True, True, 0)

            window.add(content)

            state = WindowState(
                id=window_id,
                options=options,
                window=window,
                webview=webview,
                content=content,
                splash=splash_widget,
                label=label,
                theme=theme,
                always_on_top=always_on_top,
                decorations=decorations,
                resizable=resizable,
                min_size=min_size,
                max_size=max_size,
                icon=icon_name,
                menu_bar=menu_bar,
            )
            self.windows[window_id] = state
            if primary:
                self.primary_id = window_id

            manager.connect(
                "script-message-received::pywing",
                lambda _mgr, result, wid=window_id: self.on_web_message(
                    wid,
                    self._js_result_to_text(result),
                    self._message_source(wid, result),
                ),
            )
            state.handlers.append(
                webview.connect(
                    "load-changed",
                    lambda _wv, event, wid=window_id: self._on_load_changed(wid, event),
                )
            )
            state.handlers.append(
                webview.connect(
                    "decide-policy",
                    lambda wv, decision, decision_type, wid=window_id: self._on_decide_policy(
                        wid, wv, decision, decision_type
                    ),
                )
            )
            state.handlers.append(
                webview.connect(
                    "create",
                    lambda _wv, action, wid=window_id: self._on_create(wid, action),
                )
            )
            state.handlers.append(
                window.connect(
                    "delete-event",
                    lambda _w, _e, wid=window_id: self._on_delete(wid),
                )
            )
            state.handlers.append(
                window.connect(
                    "destroy",
                    lambda _w, wid=window_id: self.window_closed(wid),
                )
            )
            state.handlers.append(
                window.connect(
                    "window-state-event",
                    lambda _w, event, wid=window_id: self._on_window_state(wid, event),
                )
            )
            state.handlers.append(
                window.connect(
                    "focus-in-event",
                    lambda _w, _e, wid=window_id: self._set_focused(wid, True),
                )
            )
            state.handlers.append(
                window.connect(
                    "focus-out-event",
                    lambda _w, _e, wid=window_id: self._set_focused(wid, False),
                )
            )

            window.show_all()
            if splash_widget is not None:
                webview.hide()
            if options.fullscreen:
                state.fullscreen = True
                window.fullscreen()
            _trace("window-shown")

            target_url = resolve_trusted_url(
                options.url,
                self.app.base_dir,
                asset_root=self._asset_root,
                policy=policy_from_app(self.app),
                what="window URL",
            )
            if target_url == "about:blank":
                webview.load_html("", None)
            else:
                webview.load_uri(target_url)
            _trace("webview-visible")
            self.app.plugins.window_ready(window_id)
            return window_id

    def create_splash(self, options: WindowOptions) -> Gtk.Widget:
            """Build a simple splash overlay (static image + text)."""
            splash = self.app.splash
            assert splash is not None
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
            box.set_valign(Gtk.Align.CENTER)
            box.set_halign(Gtk.Align.CENTER)
            box.set_margin_top(40)
            box.set_margin_bottom(40)
            box.set_margin_start(40)
            box.set_margin_end(40)

            image_path = splash.image_path or splash.animation_path
            if image_path is not None:
                pixbuf = _load_pixbuf(Path(image_path), self.app.base_dir, size=96)
                if pixbuf is not None:
                    image = Gtk.Image.new_from_pixbuf(pixbuf)
                    box.pack_start(image, False, False, 0)

            rgb = self.app.background_rgb or (255, 255, 255)
            luminance = (0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]) / 255
            fg = "#111111" if luminance > 0.55 else "#f5f5f5"

            title = Gtk.Label(label=splash.text or options.title)
            title.set_markup(
                f'<span size="xx-large" weight="bold" foreground="{fg}">'
                f"{GLib.markup_escape_text(splash.text or options.title)}</span>"
            )
            box.pack_start(title, False, False, 0)

            if splash.subtitle:
                subtitle = Gtk.Label()
                subtitle.set_markup(
                    f'<span size="small" foreground="{fg}">'
                    f"{GLib.markup_escape_text(splash.subtitle)}</span>"
                )
                box.pack_start(subtitle, False, False, 0)
            return box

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
                state.webview.reload()

    def quit_app(self) -> None:
            self._quitting = True
            for state in list(self.windows.values()):
                try:
                    state.window.destroy()
                except Exception:  # noqa: BLE001 — one stubborn window must not block quit
                    logger.exception("failed to close window %s", state.id)
            if self._running:
                Gtk.main_quit()

    def _on_delete(self, window_id: int) -> bool:
            state = self.windows.get(window_id)
            if state is not None and state.force_close:
                state.force_close = False
                return False
            if (
                window_id == self.primary_id
                and self.app.options.close_to_tray
                and self.app.tray is not None
                and self._status_icon is not None
                and not self._quitting
            ):
                self.hide_primary()
                return True  # stop the default destroy
            if self._close_requests.is_js_enabled(window_id):
                request_id = self._close_requests.begin(window_id)
                if request_id is None:
                    return True
                sent = EMITTER.emit(
                    "close-requested",
                    {
                        "windowId": window_id,
                        "label": state.label if state is not None else "",
                        "requestId": request_id,
                    },
                    window=window_id,
                )
                if sent:
                    return True
                self._close_requests.resolve(window_id, request_id, False)
            return False

    def _on_window_state(self, window_id: int, event) -> bool:
            state = self.windows.get(window_id)
            if state is None:
                return False
            mask = event.changed_mask
            new_state = event.new_window_state
            if mask & Gdk.WindowState.ICONIFIED:
                state.minimized = bool(new_state & Gdk.WindowState.ICONIFIED)
            if mask & Gdk.WindowState.MAXIMIZED:
                state.maximized = bool(new_state & Gdk.WindowState.MAXIMIZED)
            if mask & Gdk.WindowState.FULLSCREEN:
                state.fullscreen = bool(new_state & Gdk.WindowState.FULLSCREEN)
            return False

    def _set_focused(self, window_id: int, focused: bool) -> bool:
            state = self.windows.get(window_id)
            if state is not None:
                state.focused = bool(focused)
            return False

    def window_closed(self, window_id: int) -> None:
            cancel_window_for_app(self.app, window_id)
            self._close_requests.clear(window_id)
            self._early_events.discard(window_id)
            state = self.windows.pop(window_id, None)
            if state is None:
                return
            if window_id == self.primary_id:
                self.primary_id = 0
            if not self.windows and self._running:
                Gtk.main_quit()

    def shutdown(self) -> None:
            cancel_all_for_app(self.app)
            self.app.plugins.shutdown()
            EMITTER.set_transport(None)
            if self._reload_server is not None:
                self._reload_server.close()
                self._reload_server = None
            for state in list(self.windows.values()):
                try:
                    state.window.destroy()
                except Exception:  # noqa: BLE001
                    logger.exception("window cleanup failed")
            self.windows.clear()
            if self._status_icon is not None:
                self._status_icon.set_visible(False)
                self._status_icon = None
            self._tray_menu = None
            if self._controller is not None:
                self._controller.unbind()
            self._dispatcher = None
            reset_window_controller()
            reset_menu_controller()
            self.runtime.stop()
            if is_dev_mode():
                root = Path(os.environ.get("PYWING_PROJECT_ROOT") or Path.cwd())
                clear_dev_state(root)
