"""pyw: Windows-first Python desktop framework (native WebView2, no CLR)."""

from pyw.app import App
from pyw.commands import command
from pyw.events import emit
from pyw.frontend import frontend_url
from pyw.menu import Menu, MenuItem
from pyw.protocol import PYW_INDEX_URL
from pyw.splash import SplashOptions
from pyw.tray import TrayOptions
from pyw.window import WindowNotFoundError, WindowOptions
from pyw.window_api import get_window

__all__ = [
    "App",
    "Menu",
    "MenuItem",
    "PYW_INDEX_URL",
    "SplashOptions",
    "TrayOptions",
    "WindowNotFoundError",
    "WindowOptions",
    "command",
    "emit",
    "frontend_url",
    "get_window",
    "__version__",
]
__version__ = "0.1.0"
