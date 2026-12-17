"""pywing: lightweight cross-platform Python desktop framework (native WebView + OS APIs)."""

from pywing.app import App
from pywing.commands import command
from pywing.events import emit
from pywing.frontend_url import frontend_url
from pywing.menu import Menu, MenuItem
from pywing.protocol import PYWING_INDEX_URL
from pywing.project import resources_path
from pywing.splash import SplashOptions
from pywing.tray import TrayOptions
from pywing.window import WindowNotFoundError, WindowOptions
from pywing.window_api import get_window

__all__ = [
    "App",
    "Menu",
    "MenuItem",
    "PYWING_INDEX_URL",
    "SplashOptions",
    "TrayOptions",
    "WindowNotFoundError",
    "WindowOptions",
    "command",
    "emit",
    "frontend_url",
    "get_window",
    "resources_path",
    "__version__",
]
__version__ = "0.0.5"
