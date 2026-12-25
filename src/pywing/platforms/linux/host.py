"""GTK application host with WebKitGTK windows."""

from __future__ import annotations

import json
import logging
import os
import queue
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, WebKit2  # noqa: E402

from pywing.async_runtime import AsyncRuntime
from pywing.bridge import bridge_source as _bridge_source
from pywing.close_request import CloseRequestRegistry
from pywing.devprotocol import clear_dev_state, is_dev_mode
from pywing.events import EMITTER, EarlyEventBuffer, is_event_payload
from pywing.ipc import (
    cancel_all_for_app,
    cancel_window_for_app,
    tag_caller_window,
)
from pywing.menu import Menu, MenuItem, menu_display_label
from pywing.menu_api import (
    RuntimeMenuController,
    gtk_root_position,
    install_menu_controller,
    reset_menu_controller,
)
from pywing.platforms.linux.dev import ReloadServer
from pywing.platforms.linux.resources import PywingSchemeHandler
from pywing.platforms.linux.window_controller import LinuxWindowController
from pywing.protocol import is_pywing_url, resolve_asset_root
from pywing.security import (
    drop_untrusted_ipc,
    handle_new_window,
    policy_from_app,
    resolve_trusted_url,
)
from pywing.window import WindowNotFoundError, WindowOptions, normalize_theme
from pywing.window_api import (
    SELF_WINDOW,
    install_window_controller,
    reset_window_controller,
)

if TYPE_CHECKING:
    from pywing.app import App

logger = logging.getLogger("pywing.linux")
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


def _resolve_asset(path: Path, base_dir: Path) -> Path:
    path = path.expanduser()
    return path if path.is_absolute() else base_dir / path


def _load_pixbuf(path: Path, base_dir: Path, *, size: int | None = None):
    resolved = _resolve_asset(path, base_dir)
    try:
        if size is not None:
            return GdkPixbuf.Pixbuf.new_from_file_at_size(str(resolved), size, size)
        return GdkPixbuf.Pixbuf.new_from_file(str(resolved))
    except GLib.Error:
        logger.warning("image could not be loaded: %s", resolved)
        return None


def _rgba(rgb: tuple[int, int, int] | None) -> Gdk.RGBA:
    color = Gdk.RGBA()
    if rgb is None:
        color.parse("#ffffff")
    else:
        color.parse(f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}")
    return color


@dataclass
class WindowState:
    id: int
    options: WindowOptions
    window: Gtk.Window
    webview: WebKit2.WebView
    content: Gtk.Box
    splash: Gtk.Widget | None = None
    label: str = "main"
    theme: str = "system"
    always_on_top: bool = False
    decorations: bool = True
    resizable: bool = True
    fullscreen: bool = False
    minimized: bool = False
    maximized: bool = False
    focused: bool = False
    min_size: tuple[int, int] | None = None
    max_size: tuple[int, int] | None = None
    icon: str | None = None
    menu_bar: Gtk.MenuBar | None = None
    handlers: list[int] = field(default_factory=list)
    force_close: bool = False
    page_ready: bool = False


class MainThreadDispatcher:
    """Run Python callbacks on the GTK main loop from any thread."""

    def __init__(self) -> None:
        self._callbacks: queue.SimpleQueue = queue.SimpleQueue()

    def schedule(self, callback) -> None:
        self._callbacks.put(callback)
        GLib.idle_add(self._drain)

    def call(self, callback):
        if threading.current_thread() is threading.main_thread():
            return callback()
        box: dict[str, Any] = {}
        done = threading.Event()

        def task() -> None:
            try:
                box["value"] = callback()
            except BaseException as exc:  # noqa: BLE001 — re-raised on caller
                box["error"] = exc
            finally:
                done.set()

        self.schedule(task)
        done.wait()
        if "error" in box:
            raise box["error"]
        return box.get("value")

    def _drain(self) -> bool:
        while True:
            try:
                callback = self._callbacks.get_nowait()
            except queue.Empty:
                return False
            try:
                callback()
            except Exception:  # noqa: BLE001 — one callback must not stop GTK
                logger.exception("main-thread callback failed")
        return False


class LinuxHost:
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

    def _build_gtk_popup_menu(self, model: Menu, state: dict[str, Any]) -> Gtk.Menu:
        """Build a standalone Gtk.Menu recording selected leaf ids into state['picked']."""
        menu = Gtk.Menu()
        for entry in model.items:
            if entry is None:
                menu.append(Gtk.SeparatorMenuItem())
                continue
            label = menu_display_label(entry, separator="    ")
            if entry.submenu is not None:
                item = Gtk.MenuItem(label=label)
                item.set_submenu(self._build_gtk_popup_menu(entry.submenu, state))
            elif entry.checked:
                item = Gtk.CheckMenuItem(label=label)
                item.set_active(True)
            else:
                item = Gtk.MenuItem(label=label)
            item.set_sensitive(bool(entry.enabled))
            if entry.submenu is None:
                state["items"][entry.id] = item
                item.connect(
                    "activate",
                    lambda _widget, iid=entry.id: state.__setitem__("picked", iid),
                )
            menu.append(item)
        return menu

    def _popup_show_and_wait(
        self,
        model: Menu,
        x: float | None,
        y: float | None,
        on_show: Any = None,
        timeout: float = 60.0,
    ) -> str | None:
        """Show a GTK popup and block the caller (not the GTK main loop).

        GTK ``menu.popup`` is asynchronous; completion is signalled via
        ``selection-done``/``deactivate``/``destroy``. Setup errors are captured
        and re-raised immediately on the caller thread (never swallowed into a
        timeout wait). Worker callers wait on an Event while GTK's loop runs;
        main-thread callers run a bounded nested loop like ``Gtk.Dialog.run``.
        """
        main_ident = self._gtk_main_thread_ident or threading.get_ident()
        done = threading.Event()
        state: dict[str, Any] = {
            "picked": None,
            "items": {},
            "menu": None,
            "error": None,
        }

        def _finish() -> bool:
            done.set()
            return False

        def _on_done_signal(_menu_widget) -> bool:
            # Defer so item "activate" handlers finish recording picked id first.
            GLib.idle_add(_finish)
            return False

        def _on_destroy(_menu_widget) -> None:
            done.set()

        def _show_on_main() -> bool:
            try:
                menu_widget = self._build_gtk_popup_menu(model, state)
                state["menu"] = menu_widget
                menu_widget.connect("selection-done", _on_done_signal)
                menu_widget.connect("deactivate", _on_done_signal)
                menu_widget.connect("destroy", _on_destroy)
                menu_widget.show_all()  # show all menu items before popping up
                if x is not None and y is not None and self.primary_id in self.windows:
                    gtk_win = self.windows[self.primary_id].window
                    gdk_win = gtk_win.get_window()
                    ox, oy = 0, 0
                    if gdk_win is not None:
                        # PyGObject: get_origin() -> (ignored, x, y)
                        _ignored, ox, oy = gdk_win.get_origin()
                        ox, oy = int(ox), int(oy)
                    scale = gtk_win.get_scale_factor()
                    pos = gtk_root_position(x, y, ox, oy, scale)

                    def _place_menu(_menu, _x, _y, _user_data, _pos=pos):
                        # PyGObject MenuPositionFunc(menu, x, y, user_data)
                        # must return (x, y, push_in).
                        return _pos

                    menu_widget.popup(
                        None,
                        None,
                        _place_menu,
                        None,
                        3,
                        Gtk.get_current_event_time(),
                    )
                else:
                    menu_widget.popup(
                        None, None, None, None, 3, Gtk.get_current_event_time()
                    )
                if on_show is not None:
                    on_show(menu_widget, state)
            except BaseException as exc:  # noqa: BLE001 — surface immediately below
                state["error"] = exc
                done.set()
            return False

        if threading.get_ident() == main_ident:
            _show_on_main()
            deadline = time.monotonic() + timeout
            while not done.is_set() and time.monotonic() < deadline:
                Gtk.main_iteration_do(False)
                time.sleep(0.01)
        else:
            GLib.idle_add(_show_on_main)
            done.wait(timeout=timeout)
        if not done.is_set() and state["menu"] is not None:
            menu_widget = state["menu"]

            def _cleanup() -> bool:
                try:
                    menu_widget.popdown()
                    menu_widget.destroy()
                except Exception:
                    pass
                done.set()
                return False

            GLib.idle_add(_cleanup)
            done.set()
        if state["error"] is not None:
            raise state["error"]
        return state["picked"] if isinstance(state["picked"], str) else None

    def build_menu_bar(self, model: Menu) -> Gtk.MenuBar:
        bar = Gtk.MenuBar()
        for entry in model.items:
            if entry is None:
                continue
            item = self._menu_item(entry)
            bar.append(item)
        bar.show_all()
        return bar

    def _menu_item(self, entry: MenuItem) -> Gtk.MenuItem:
        if entry.submenu is not None:
            item = Gtk.MenuItem(label=menu_display_label(entry))
            submenu = Gtk.Menu()
            for child in entry.submenu.items:
                if child is None:
                    submenu.append(Gtk.SeparatorMenuItem())
                else:
                    submenu.append(self._menu_item(child))
            item.set_submenu(submenu)
            item.set_sensitive(bool(entry.enabled))
            return item

        label = menu_display_label(entry, separator="    ")
        if entry.checked:
            item = Gtk.CheckMenuItem(label=label)
            item.set_active(True)
        else:
            item = Gtk.MenuItem(label=label)
        item.set_sensitive(bool(entry.enabled))
        token = id(entry)
        self._menu_items[token] = entry
        self._menu_items_by_id[entry.id] = item
        item.connect("activate", lambda _i, t=token: self.run_menu_action(t))
        return item

    def install_tray(self) -> None:
        options = self.app.tray
        if options is None:
            return
        try:
            icon = Gtk.StatusIcon.new()
        except Exception:  # noqa: BLE001 — StatusIcon may be unavailable
            logger.warning("system tray is not available on this desktop; skipping")
            return
        icon.set_tooltip_text(options.tooltip or self.app.options.title)
        if options.icon:
            pixbuf = _load_pixbuf(Path(options.icon), self.app.base_dir, size=22)
            if pixbuf is not None:
                icon.set_from_pixbuf(pixbuf)
            else:
                icon.set_from_icon_name("application-x-executable")
        else:
            icon.set_from_icon_name("application-x-executable")
        icon.set_visible(True)
        menu_model = options.menu or Menu.tray_default()
        self._tray_menu = Gtk.Menu()
        for entry in menu_model.items:
            if entry is None:
                self._tray_menu.append(Gtk.SeparatorMenuItem())
            else:
                self._tray_menu.append(self._menu_item(entry))
        self._tray_menu.show_all()

        def on_activate(_icon) -> None:
            self.show_primary()

        def on_popup(_icon, button, activate_time) -> None:
            if self._tray_menu is None:
                return
            self._tray_menu.popup(
                None, None, Gtk.StatusIcon.position_menu, icon, button, activate_time
            )

        icon.connect("activate", on_activate)
        icon.connect("popup-menu", on_popup)
        self._status_icon = icon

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

    def run_menu_action(self, token: int) -> None:
        item = self._menu_items.get(token)
        if item is None:
            return
        action = item.action
        if action == "show":
            self.show_primary()
        elif action == "hide":
            self.hide_primary()
        elif action == "quit":
            self.quit_app()
        elif callable(action):
            try:
                action()
            except Exception:  # noqa: BLE001 — match other backend behavior
                logger.exception("menu action failed: %s", item.id)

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

    def show_primary(self) -> None:
        if self.primary_id in self.windows:
            self.show_window(None)

    def hide_primary(self) -> None:
        if self.primary_id in self.windows:
            self.hide_window(None)

    def open_window(self, options: WindowOptions) -> int:
        try:
            return self.create_window(options)
        except Exception:  # noqa: BLE001 — keep the original window alive
            logger.exception("failed to open Linux window")
            raise

    def _state(self, window=None) -> WindowState:
        if window is None:
            state = self.windows.get(self.primary_id)
            if state is None:
                raise WindowNotFoundError("no primary window")
            return state
        if isinstance(window, bool):
            raise TypeError("window must be a window id, label or None")
        if isinstance(window, int):
            state = self.windows.get(window)
            if state is None:
                raise WindowNotFoundError(f"no window with id {window}")
            return state
        if isinstance(window, str):
            for state in self.windows.values():
                if state.label == window:
                    return state
            raise WindowNotFoundError(f"no window with label {window!r}")
        raise TypeError("window must be a window id, label or None")

    def _bounds(self, state: WindowState) -> dict[str, int]:
        x, y = state.window.get_position()
        width, height = state.window.get_size()
        return {
            "x": int(x),
            "y": int(y),
            "width": int(width),
            "height": int(height),
        }

    def show_window(self, window=None) -> None:
        state = self._state(window)
        state.window.deiconify()
        state.window.present()
        state.minimized = False

    def hide_window(self, window=None) -> None:
        self._state(window).window.hide()

    def close_window(self, window=None, force: bool = False) -> None:
        state = self._state(window)
        if force:
            state.window.destroy()
            return
        # GTK gtk_window_close dispatches delete-event asynchronously; run our
        # close policy synchronously so programmatic close is intercepted too.
        if self._on_delete(state.id):
            return
        state.force_close = True
        try:
            state.window.close()
        except Exception:
            state.force_close = False
            raise

    def set_close_interception(self, enabled: bool, window=None) -> None:
        state = self._state(window)
        self._close_requests.set_js_enabled(state.id, bool(enabled))

    def resolve_close(self, request_id: str, allow: bool, window=None) -> None:
        state = self._state(window)
        if self._close_requests.resolve(state.id, str(request_id), bool(allow)) is True:
            self.close_window(state.id, force=True)

    def focus_window(self, window=None) -> None:
        self.show_window(window)

    def set_title(self, title: str, window=None) -> None:
        self._state(window).window.set_title(str(title))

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

    def get_title(self, window=None) -> str:
        return str(self._state(window).window.get_title() or "")

    def get_label(self, window=None) -> str:
        return self._state(window).label

    def get_bounds(self, window=None) -> dict[str, int]:
        return self._bounds(self._state(window))

    def set_bounds(
        self,
        *,
        x: int | None = None,
        y: int | None = None,
        width: int | None = None,
        height: int | None = None,
        window=None,
    ) -> None:
        state = self._state(window)
        current = self._bounds(state)
        new_x = current["x"] if x is None else int(x)
        new_y = current["y"] if y is None else int(y)
        new_width = current["width"] if width is None else max(1, int(width))
        new_height = current["height"] if height is None else max(1, int(height))
        state.window.resize(new_width, new_height)
        state.window.move(new_x, new_y)

    def get_position(self, window=None) -> dict[str, int]:
        bounds = self._bounds(self._state(window))
        return {"x": bounds["x"], "y": bounds["y"]}

    def set_position(self, x: int, y: int, window=None) -> None:
        self.set_bounds(x=int(x), y=int(y), window=window)

    def get_size(self, window=None) -> dict[str, int]:
        bounds = self._bounds(self._state(window))
        return {"width": bounds["width"], "height": bounds["height"]}

    def set_size(self, width: int, height: int, window=None) -> None:
        self.set_bounds(width=int(width), height=int(height), window=window)

    def center(self, *, window=None) -> None:
        state = self._state(window)
        state.window.set_position(Gtk.WindowPosition.CENTER)

    def set_min_size(self, width: int, height: int, window=None) -> None:
        state = self._state(window)
        w = max(0, int(width))
        h = max(0, int(height))
        state.min_size = (w, h) if (w or h) else None
        self._apply_geometry_hints(state)

    def set_max_size(self, width: int, height: int, window=None) -> None:
        state = self._state(window)
        w = max(0, int(width))
        h = max(0, int(height))
        state.max_size = (w, h) if (w or h) else None
        self._apply_geometry_hints(state)

    def _apply_geometry_hints(self, state: WindowState) -> None:
        geom = Gdk.Geometry()
        hints = Gdk.WindowHints(0)
        if state.min_size is not None:
            geom.min_width = state.min_size[0]
            geom.min_height = state.min_size[1]
            hints |= Gdk.WindowHints.MIN_SIZE
            state.window.set_size_request(
                state.min_size[0] or -1, state.min_size[1] or -1
            )
        if state.max_size is not None:
            if state.max_size[0]:
                geom.max_width = state.max_size[0]
            if state.max_size[1]:
                geom.max_height = state.max_size[1]
            hints |= Gdk.WindowHints.MAX_SIZE
        if hints:
            state.window.set_geometry_hints(None, geom, hints)

    @staticmethod
    def _size_dict(size: tuple[int, int] | None) -> dict[str, int]:
        if size is None:
            return {"width": 0, "height": 0}
        return {"width": int(size[0]), "height": int(size[1])}

    def get_min_size(self, window=None) -> dict[str, int]:
        return self._size_dict(self._state(window).min_size)

    def get_max_size(self, window=None) -> dict[str, int]:
        return self._size_dict(self._state(window).max_size)

    def minimize_window(self, window=None) -> None:
        state = self._state(window)
        state.window.iconify()
        state.minimized = True

    def maximize_window(self, window=None) -> None:
        state = self._state(window)
        if not state.fullscreen:
            state.window.maximize()
            state.maximized = True

    def restore_window(self, window=None) -> None:
        state = self._state(window)
        if state.fullscreen:
            self.set_fullscreen(False, window)
        state.window.deiconify()
        state.window.unmaximize()
        state.window.present()
        state.minimized = False
        state.maximized = False

    def is_minimized(self, window=None) -> bool:
        return bool(self._state(window).minimized)

    def is_maximized(self, window=None) -> bool:
        state = self._state(window)
        return bool(state.decorations and state.maximized and not state.fullscreen)

    def set_fullscreen(self, fullscreen: bool, window=None) -> None:
        state = self._state(window)
        desired = bool(fullscreen)
        if bool(state.fullscreen) == desired:
            return
        state.fullscreen = desired
        if desired:
            state.window.fullscreen()
        else:
            state.window.unfullscreen()

    def is_fullscreen(self, window=None) -> bool:
        return bool(self._state(window).fullscreen)

    def set_decorations(self, decorations: bool, window=None) -> None:
        state = self._state(window)
        state.decorations = bool(decorations)
        state.window.set_decorated(state.decorations)

    def has_decorations(self, window=None) -> bool:
        return bool(self._state(window).decorations)

    def set_resizable(self, resizable: bool, window=None) -> None:
        state = self._state(window)
        state.resizable = bool(resizable)
        state.window.set_resizable(state.resizable)

    def is_resizable(self, window=None) -> bool:
        return bool(self._state(window).resizable)

    def set_always_on_top(self, always_on_top: bool, window=None) -> None:
        state = self._state(window)
        state.always_on_top = bool(always_on_top)
        state.window.set_keep_above(state.always_on_top)

    def is_always_on_top(self, window=None) -> bool:
        return bool(self._state(window).always_on_top)

    def set_theme(self, theme: str, window=None) -> None:
        state = self._state(window)
        normalized = normalize_theme(theme)
        state.theme = normalized
        self._apply_theme(state.window, normalized)

    def get_theme(self, window=None) -> str:
        return self._state(window).theme

    @staticmethod
    def _apply_theme(window: Gtk.Window, theme: str) -> None:
        settings = Gtk.Settings.get_default()
        if settings is None:
            return
        if theme == "dark":
            settings.set_property("gtk-application-prefer-dark-theme", True)
        elif theme == "light":
            settings.set_property("gtk-application-prefer-dark-theme", False)
        # "system" leaves the desktop preference alone.

    def set_icon(self, icon, window=None) -> None:
        state = self._state(window)
        if icon is None:
            state.icon = None
            state.window.set_icon(None)
            return
        pixbuf = _load_pixbuf(Path(icon), self.app.base_dir)
        if pixbuf is None:
            raise ValueError(f"window icon could not be loaded: {icon}")
        state.window.set_icon(pixbuf)
        state.icon = str(icon)

    def is_focused(self, window=None) -> bool:
        return bool(self._state(window).focused)

    def is_visible(self, window=None) -> bool:
        return bool(self._state(window).window.get_visible())

    @staticmethod
    def _monitor_dict(monitor) -> dict[str, Any] | None:
        if monitor is None:
            return None
        geometry = monitor.get_geometry()
        try:
            work_area = monitor.get_workarea()
        except Exception:  # noqa: BLE001 — older GDK without workarea
            work_area = geometry
        name: str | None = None
        try:
            model = monitor.get_model()
            if model:
                name = str(model)
        except Exception:  # noqa: BLE001
            name = None
        return {
            "name": name,
            "position": {"x": int(geometry.x), "y": int(geometry.y)},
            "size": {"width": int(geometry.width), "height": int(geometry.height)},
            "work_area": {
                "position": {"x": int(work_area.x), "y": int(work_area.y)},
                "size": {
                    "width": int(work_area.width),
                    "height": int(work_area.height),
                },
            },
            "scale_factor": float(monitor.get_scale_factor()),
        }

    def current_monitor(self, window=None) -> dict[str, Any] | None:
        state = self._state(window)
        display = state.window.get_display() or Gdk.Display.get_default()
        gdk_window = state.window.get_window()
        if display is None or gdk_window is None:
            return None
        try:
            monitor = display.get_monitor_at_window(gdk_window)
        except Exception:  # noqa: BLE001 — monitor API missing/unsupported
            return None
        return self._monitor_dict(monitor)

    def primary_monitor(self) -> dict[str, Any] | None:
        display = Gdk.Display.get_default()
        if display is None:
            return None
        monitor = None
        try:
            monitor = display.get_primary_monitor()
        except Exception:  # noqa: BLE001 — fall back to the first monitor
            monitor = None
        if monitor is None and display.get_n_monitors() > 0:
            monitor = display.get_monitor(0)
        return self._monitor_dict(monitor)

    def available_monitors(self) -> list[dict[str, Any]]:
        display = Gdk.Display.get_default()
        if display is None:
            return []
        monitors: list[dict[str, Any]] = []
        for index in range(display.get_n_monitors()):
            item = self._monitor_dict(display.get_monitor(index))
            if item is not None:
                monitors.append(item)
        return monitors

    def _window_info(self, state: WindowState) -> dict[str, Any]:
        bounds = self._bounds(state)
        return {
            "id": state.id,
            "label": state.label,
            "title": str(state.window.get_title() or ""),
            "bounds": bounds,
            "visible": bool(state.window.get_visible()),
            "focused": bool(state.focused),
            "minimized": bool(state.minimized),
            "maximized": bool(
                state.decorations and state.maximized and not state.fullscreen
            ),
            "fullscreen": bool(state.fullscreen),
            "decorations": bool(state.decorations),
            "resizable": bool(state.resizable),
            "always_on_top": bool(state.always_on_top),
            "theme": state.theme,
            "min_size": self._size_dict(state.min_size),
            "max_size": self._size_dict(state.max_size),
            "icon": state.icon,
        }

    def window_info(self, window=None) -> dict[str, Any]:
        return self._window_info(self._state(window))

    def list_windows(self) -> list[dict[str, Any]]:
        return [self._window_info(state) for state in self.windows.values()]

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
