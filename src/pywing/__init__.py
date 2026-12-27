"""pywing: lightweight cross-platform Python desktop framework (native WebView + OS APIs)."""

from pywing.app import App
from pywing.command_context import (
    CancellationToken,
    CommandCancelledError,
    CommandContext,
    current_command_ctx,
)
from pywing.commands import command, middleware
from pywing.events import emit
from pywing.menu import Menu, MenuItem
from pywing.project import resources_path
from pywing.schema import schema
from pywing.splash import SplashOptions
from pywing.tray import TrayOptions
from pywing.typed_events import TypedEvent, typed_event
from pywing.window import WindowNotFoundError, WindowOptions
from pywing.window_api import get_window

__all__ = [
    "App",
    "CancellationToken",
    "CommandCancelledError",
    "CommandContext",
    "Menu",
    "MenuItem",
    "SplashOptions",
    "TrayOptions",
    "TypedEvent",
    "WindowNotFoundError",
    "WindowOptions",
    "command",
    "current_command_ctx",
    "emit",
    "middleware",
    "get_window",
    "resources_path",
    "schema",
    "typed_event",
    "__version__",
]
__version__ = "0.1.6"
