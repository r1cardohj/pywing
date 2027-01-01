from __future__ import annotations

import inspect
import subprocess
import sys

import pywing
from pywing.app import App
from pywing.commands import CommandRegistry
from pywing.platforms.base import WindowController
from pywing.plugins.base import Plugin, PluginContext
from pywing.plugins.config import (
    PluginCompatibilityError,
    PluginFactoryError,
    PluginNotFoundError,
)
from pywing.project import resolve_app_root
from pywing.testing import InvokeError, MockRuntime

STABLE_TOP_LEVEL = {
    "App",
    "Menu",
    "MenuItem",
    "WindowNotFoundError",
    "command",
    "emit",
    "get_window",
    "resources_path",
    "__version__",
}
EXPERIMENTAL_TOP_LEVEL = {
    "Binding",
    "Button",
    "CancellationToken",
    "Column",
    "CommandCancelledError",
    "CommandContext",
    "Content",
    "Element",
    "For",
    "Icon",
    "NativeView",
    "PointerEvent",
    "Row",
    "Scroll",
    "Show",
    "Signal",
    "SplashOptions",
    "Text",
    "TextInput",
    "Theme",
    "TrayOptions",
    "TypedEvent",
    "VirtualList",
    "WebView",
    "WindowOptions",
    "current_command_ctx",
    "middleware",
    "schema",
    "typed_event",
}


def test_top_level_exports_match_stability_contract() -> None:
    assert set(pywing.__all__) == STABLE_TOP_LEVEL | EXPERIMENTAL_TOP_LEVEL
    assert STABLE_TOP_LEVEL <= set(dir(pywing))
    # Importing a submodule can still place its module object on the package.
    # Only the declared export inventory is a supported public contract.
    assert "PYWING_INDEX_URL" not in dir(pywing)


def test_top_level_exports_load_lazily() -> None:
    code = (
        "import sys, pywing; "
        "assert 'pywing.app' not in sys.modules; "
        "assert 'pywing.menu' not in sys.modules; "
        "from pywing import Button; "
        "assert pywing.Button is Button; "
        "assert 'pywing.ui' in sys.modules"
    )
    subprocess.run([sys.executable, "-c", code], check=True, timeout=15)


def test_stable_app_surface_is_available() -> None:
    parameters = inspect.signature(App).parameters
    assert {
        "base_dir",
        "debug",
        "title",
        "width",
        "height",
        "url",
        "menu",
        "plugins",
    } <= parameters.keys()
    assert callable(App.register_plugin)
    assert callable(App.run)
    assert callable(resolve_app_root)


def test_stable_command_registry_surface() -> None:
    registry = CommandRegistry()
    registry.register("ping", lambda: "pong")
    assert registry.names() == ["ping"]
    assert registry.get("ping") is not None


def test_stable_current_window_methods_exist() -> None:
    stable_methods = {
        "show",
        "hide",
        "close",
        "focus",
        "quit",
        "get_title",
        "set_title",
        "get_bounds",
        "set_bounds",
        "get_position",
        "set_position",
        "get_size",
        "set_size",
        "minimize",
        "maximize",
        "restore",
        "is_visible",
        "is_focused",
        "is_minimized",
        "is_maximized",
        "set_fullscreen",
        "is_fullscreen",
    }
    assert stable_methods <= set(dir(WindowController))


def test_stable_plugin_and_testing_surfaces_exist() -> None:
    assert {
        "commands",
        "on_startup",
        "on_window_ready",
        "on_shutdown",
    } <= set(dir(Plugin))
    assert {"base_dir", "services"} <= set(PluginContext.__dataclass_fields__)
    assert {
        "invoke",
        "events",
        "take_events",
        "clear_events",
        "listen",
        "__enter__",
        "__exit__",
    } <= set(dir(MockRuntime))
    assert issubclass(PluginNotFoundError, ValueError)
    assert issubclass(PluginCompatibilityError, ValueError)
    assert issubclass(PluginFactoryError, RuntimeError)
    assert issubclass(InvokeError, RuntimeError)


def test_new_setting_components_live_only_in_pywing_ui() -> None:
    from pywing import ui

    new_components = {
        "Card", "Divider", "SettingRow", "SegmentedControl",
        "SearchField", "Sidebar", "Slider",
    }
    assert new_components <= set(ui.__all__)
    assert new_components.isdisjoint(set(pywing.__all__))
    for name in new_components:
        assert getattr(pywing, name, None) is None
