# ruff: noqa: E402
from __future__ import annotations

import logging
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pywing.menu import Menu, MenuItem, menu_display_label
from pywing.menu_api import gtk_root_position
from pywing.platforms.linux.gtk_common import GLib, Gtk, _load_pixbuf

if TYPE_CHECKING:
    pass

logger = logging.getLogger("pywing.linux")


class MenuTrayMixin:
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
