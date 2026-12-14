"""pauri: Windows-first Python desktop framework (native WebView2, no CLR)."""

from pauri.app import App
from pauri.commands import command
from pauri.events import emit
from pauri.frontend import frontend_url
from pauri.menu import Menu, MenuItem
from pauri.protocol import PAURI_INDEX_URL
from pauri.splash import SplashOptions
from pauri.tray import TrayOptions
from pauri.window import WindowOptions
from pauri.window_api import get_window

__all__ = [
    "App",
    "Menu",
    "MenuItem",
    "PAURI_INDEX_URL",
    "SplashOptions",
    "TrayOptions",
    "WindowOptions",
    "command",
    "emit",
    "frontend_url",
    "get_window",
    "__version__",
]
__version__ = "0.1.0"
