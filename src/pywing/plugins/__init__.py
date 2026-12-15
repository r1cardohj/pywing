"""Built-in plugins."""

from __future__ import annotations

from pywing.plugins.base import Plugin, PluginContext, PluginManager
from pywing.plugins.clipboard import ClipboardPlugin, clipboard
from pywing.plugins.dialogs import DialogPlugin, dialogs
from pywing.plugins.notifications import NotificationPlugin, notifications
from pywing.plugins.single_instance import SingleInstancePlugin, single_instance

__all__ = [
    "ClipboardPlugin",
    "DialogPlugin",
    "NotificationPlugin",
    "Plugin",
    "PluginContext",
    "PluginManager",
    "SingleInstancePlugin",
    "clipboard",
    "dialogs",
    "notifications",
    "single_instance",
]
