"""pywing: lightweight Python desktop apps with web or native UI."""

from importlib import import_module

from pywing.startup_trace import trace as _trace

__version__ = "0.1.7"

_EXPORTS = {
    "App": ("pywing.app", "App"),
    "Binding": ("pywing.ui", "Binding"),
    "Button": ("pywing.ui", "Button"),
    "CancellationToken": ("pywing.command_context", "CancellationToken"),
    "Column": ("pywing.ui", "Column"),
    "CommandCancelledError": ("pywing.command_context", "CommandCancelledError"),
    "CommandContext": ("pywing.command_context", "CommandContext"),
    "Content": ("pywing.content", "Content"),
    "Element": ("pywing.ui", "Element"),
    "Icon": ("pywing.ui", "Icon"),
    "For": ("pywing.ui", "For"),
    "Menu": ("pywing.menu", "Menu"),
    "MenuItem": ("pywing.menu", "MenuItem"),
    "NativeView": ("pywing.ui", "NativeView"),
    "PointerEvent": ("pywing.ui", "PointerEvent"),
    "RadioGroup": ("pywing.ui", "RadioGroup"),
    "Router": ("pywing.ui", "Router"),
    "TextField": ("pywing.ui", "TextField"),
    "Row": ("pywing.ui", "Row"),
    "Scroll": ("pywing.ui", "Scroll"),
    "Show": ("pywing.ui", "Show"),
    "Signal": ("pywing.ui", "Signal"),
    "SplashOptions": ("pywing.splash", "SplashOptions"),
    "Text": ("pywing.ui", "Text"),
    "TextInput": ("pywing.ui", "TextInput"),
    "Theme": ("pywing.ui", "Theme"),
    "TrayOptions": ("pywing.tray", "TrayOptions"),
    "TypedEvent": ("pywing.typed_events", "TypedEvent"),
    "VirtualList": ("pywing.ui", "VirtualList"),
    "WebView": ("pywing.content", "WebView"),
    "WindowNotFoundError": ("pywing.window", "WindowNotFoundError"),
    "WindowOptions": ("pywing.window", "WindowOptions"),
    "command": ("pywing.commands", "command"),
    "current_command_ctx": ("pywing.command_context", "current_command_ctx"),
    "emit": ("pywing.events", "emit"),
    "get_window": ("pywing.window_api", "get_window"),
    "middleware": ("pywing.commands", "middleware"),
    "resources_path": ("pywing.project", "resources_path"),
    "schema": ("pywing.schema", "schema"),
    "typed_event": ("pywing.typed_events", "typed_event"),
    "user_data_dir": ("pywing.paths", "user_data_dir"),
}

__all__ = [*sorted(_EXPORTS), "__version__"]


def __getattr__(name: str):
    target = _EXPORTS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, attribute = target
    _trace(f"lazy-module-begin:{module_name}")
    value = getattr(import_module(module_name), attribute)
    _trace(f"lazy-module-end:{module_name}")
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
