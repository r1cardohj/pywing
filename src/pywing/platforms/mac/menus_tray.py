from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from AppKit import (
    NSAboutPanelOptionApplicationName,
    NSApplication,
    NSEvent,
    NSEventModifierFlagCommand,
    NSEventModifierFlagOption,
    NSMenu,
    NSMenuItem,
    NSStatusBar,
    NSVariableStatusItemLength,
)
from Foundation import NSMakePoint

from pywing.menu import Menu, MenuItem
from pywing.menu_api import ns_view_location
from pywing.platforms.mac.appkit_common import _tray_image

if TYPE_CHECKING:
    pass

logger = logging.getLogger("pywing.mac")


class MenuTrayMixin:
    def install_main_menu(self, ns_app) -> None:
            title = self.app.options.title
            model = self.app.menu
            if model is None:
                # An empty app entry; augment_app_menu fills in the standard items.
                model = Menu((MenuItem("app", title, submenu=Menu(())),))
            main_menu = self.build_menu(model, title="")
            entries = list(model.items)
            pairs = [
                (index, entry, main_menu.itemAtIndex_(index))
                for index, entry in enumerate(entries)
            ]

            # AppKit draws the first menu as the application menu. Apps written
            # against the Windows menu bar often list "Window" first, so move an
            # explicit "app" entry to the front and give it the standard items.
            app_index, app_item = self._find_menu_item(pairs, "app")
            if app_item is None:
                app_item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
                    title, None, ""
                )
                app_item.setSubmenu_(NSMenu.alloc().initWithTitle_(title))
                main_menu.insertItem_atIndex_(app_item, 0)
            elif app_index != 0:
                main_menu.removeItemAtIndex_(app_index)
                main_menu.insertItem_atIndex_(app_item, 0)
            self.augment_app_menu(app_item.submenu(), title)

            if not any(entry is not None and entry.id == "edit" for entry in model.items):
                edit = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
                    "Edit", None, ""
                )
                edit.setSubmenu_(self.build_edit_menu())
                # Right after the application menu.
                main_menu.insertItem_atIndex_(edit, 1)

            _, window_item = self._find_menu_item(pairs, "window")
            if window_item is None:
                window_menu = self.build_window_menu()
                window_item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
                    "Window", None, ""
                )
                window_item.setSubmenu_(window_menu)
                main_menu.addItem_(window_item)
            else:
                window_menu = window_item.submenu()
                self.augment_window_menu(window_menu)
            ns_app.setWindowsMenu_(window_menu)
            ns_app.setMainMenu_(main_menu)

    @staticmethod
    def _find_menu_item(pairs, name: str):
            for position, entry, item in pairs:
                if entry is None or item.submenu() is None:
                    continue
                if entry.id == name or (entry.label or "").lower() == name:
                    return position, item
            return None, None

    @staticmethod
    def _responder_item(title: str, selector: str, key: str = "", modifiers=None):
            """Menu item with no target: AppKit walks the responder chain.

            That reaches the focused web view for editing and the key window or
            NSApplication for window and app actions.
            """
            item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
                title, selector, key
            )
            if modifiers is not None:
                item.setKeyEquivalentModifierMask_(modifiers)
            return item

    def _action_menu_item(self, entry: MenuItem):
            item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
                entry.label, None, ""
            )
            item.setEnabled_(bool(entry.enabled))
            if entry.checked:
                item.setState_(1)  # NSControlStateValueOn
            token = id(entry)
            self._menu_items[token] = entry
            item.setRepresentedObject_(str(token))
            self._menu_items_by_id[entry.id] = item
            item.setTarget_(self._menu_handler)
            item.setAction_("runMenuItem:")
            if entry.action == "quit":
                item.setKeyEquivalent_("q")
            return item

    def augment_app_menu(self, menu, title: str) -> None:
            """Prepend About/Hide and make sure the app menu can always Quit."""
            about = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
                f"About {title}", "showAbout:", ""
            )
            about.setTarget_(self._menu_handler)
            standard = (
                about,
                NSMenuItem.separatorItem(),
                self._responder_item(f"Hide {title}", "hide:", "h"),
                self._responder_item(
                    "Hide Others",
                    "hideOtherApplications:",
                    "h",
                    NSEventModifierFlagCommand | NSEventModifierFlagOption,
                ),
                self._responder_item("Show All", "unhideAllApplications:", ""),
                NSMenuItem.separatorItem(),
            )
            for index, item in enumerate(standard):
                menu.insertItem_atIndex_(item, index)
            if any(self._menu_action(item) == "quit" for item in menu.itemArray()):
                return
            last = menu.itemAtIndex_(menu.numberOfItems() - 1)
            if last is not None and not last.isSeparatorItem():
                menu.addItem_(NSMenuItem.separatorItem())
            quit_entry = MenuItem("quit", f"Quit {title}", action="quit")
            menu.addItem_(self._action_menu_item(quit_entry))

    def _menu_action(self, item):
            """The model action of a menu item built by build_menu, if any."""
            if item.target() is not self._menu_handler:
                return None
            try:
                token = int(str(item.representedObject()))
            except (TypeError, ValueError):
                return None
            entry = self._menu_items.get(token)
            return None if entry is None else entry.action

    def build_window_menu(self):
            """Standard window menu; AppKit appends the open window list."""
            window = NSMenu.alloc().initWithTitle_("Window")
            window.addItem_(self._responder_item("Minimize", "performMiniaturize:", "m"))
            window.addItem_(self._responder_item("Zoom", "performZoom:", ""))
            window.addItem_(NSMenuItem.separatorItem())
            window.addItem_(self._responder_item("Close Window", "performClose:", "w"))
            return window

    def augment_window_menu(self, menu) -> None:
            """Add Cmd-M / Cmd-W to a custom Window menu unless already bound."""
            keys = {
                item.keyEquivalent()
                for item in menu.itemArray()
                if not item.isSeparatorItem() and item.keyEquivalent()
            }
            additions = []
            if "m" not in keys:
                additions.append(
                    self._responder_item("Minimize", "performMiniaturize:", "m")
                )
            if "w" not in keys:
                additions.append(
                    self._responder_item("Close Window", "performClose:", "w")
                )
            if not additions:
                return
            if menu.numberOfItems():
                last = menu.itemAtIndex_(menu.numberOfItems() - 1)
                if last is not None and not last.isSeparatorItem():
                    menu.addItem_(NSMenuItem.separatorItem())
            for item in additions:
                menu.addItem_(item)

    def show_about(self) -> None:
            NSApplication.sharedApplication().orderFrontStandardAboutPanelWithOptions_(
                {NSAboutPanelOptionApplicationName: self.app.options.title}
            )

    def build_edit_menu(self):
            """Standard Edit menu: macOS routes the clipboard shortcuts through it.

            A WKWebView implements copy:/paste:/selectAll: and friends but never
            sees Cmd-C, Cmd-V, Cmd-X, Cmd-A or Cmd-Z unless the main menu has
            items with those key equivalents. An app that defines its own
            top-level menu with the id "edit" keeps it.
            """
            edit = NSMenu.alloc().initWithTitle_("Edit")
            for label, selector, key in (
                ("Undo", "undo:", "z"),
                ("Redo", "redo:", "Z"),
                (None, None, None),
                ("Cut", "cut:", "x"),
                ("Copy", "copy:", "c"),
                ("Paste", "paste:", "v"),
                ("Select All", "selectAll:", "a"),
            ):
                if label is None:
                    edit.addItem_(NSMenuItem.separatorItem())
                    continue
                edit.addItem_(self._responder_item(label, selector, key))
            return edit

    def _build_popup_ns_menu(self, model: Menu):
            """Build a standalone NSMenu for popup: no action selectors, tagged ids."""
            ns_menu = NSMenu.alloc().initWithTitle_("")
            ns_menu.setAutoenablesItems_(False)
            for entry in model.items:
                if entry is None:
                    ns_menu.addItem_(NSMenuItem.separatorItem())
                    continue
                item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
                    entry.label, None, ""
                )
                item.setEnabled_(bool(entry.enabled))
                if entry.checked:
                    item.setState_(1)
                if entry.submenu is not None:
                    item.setSubmenu_(self._build_popup_ns_menu(entry.submenu))
                else:
                    item.setRepresentedObject_(entry.id)
                ns_menu.addItem_(item)
            return ns_menu

    def _show_context_popup(self, model: Menu, x: float | None, y: float | None) -> str | None:
            # Runs on the AppKit main thread via _controller._submit. popUpMenuPositioningItem
            # is modal and returns the selected NSMenuItem (or None) without sending its action.
            state = self.windows.get(self.primary_id)
            if state is None or state.webview is None:
                raise RuntimeError("primary window is not available")
            ns_menu = self._build_popup_ns_menu(model)
            if x is not None and y is not None:
                view = state.webview
                lx, ly = ns_view_location(
                    x, y, float(view.bounds().size.height), bool(view.isFlipped())
                )
                point = NSMakePoint(lx, ly)
                anchor_view = view
            else:
                point = NSEvent.mouseLocation()
                anchor_view = None
            selected = ns_menu.popUpMenuPositioningItem_atLocation_inView_(
                None, point, anchor_view
            )
            if selected is None:
                return None
            rep = selected.representedObject()
            return str(rep) if rep is not None else None

    def build_menu(self, model: Menu, *, title: str):
            native = NSMenu.alloc().initWithTitle_(title)
            for entry in model.items:
                if entry is None:
                    native.addItem_(NSMenuItem.separatorItem())
                    continue
                if entry.submenu is not None:
                    item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
                        entry.label, None, ""
                    )
                    item.setEnabled_(bool(entry.enabled))
                    item.setSubmenu_(self.build_menu(entry.submenu, title=entry.label))
                else:
                    item = self._action_menu_item(entry)
                native.addItem_(item)
            return native

    def install_tray(self) -> None:
            options = self.app.tray
            if options is None:
                return
            status_item = NSStatusBar.systemStatusBar().statusItemWithLength_(
                NSVariableStatusItemLength
            )
            button = status_item.button()
            image = _tray_image(options.icon, self.app.base_dir)
            if image is not None:
                button.setImage_(image)
            else:
                button.setTitle_(self.app.options.title)
            button.setToolTip_(options.tooltip or self.app.options.title)
            status_item.setMenu_(self.build_menu(options.menu or Menu.tray_default(), title=""))
            self._status_item = status_item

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
