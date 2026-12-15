"""Load plugins registered in ``pywing.toml`` under ``[plugins]``.

Supported forms::

    [plugins]
    dialogs = true
    clipboard = true
    notifications = true

    [plugins.single_instance]
    app_id = "com.example.app"
    activate = true

    [plugins.my_plugin]
    factory = "my_app.plugins:create_plugin"   # module:callable
    some_option = "value"

A plugin can be disabled with ``false`` or ``enabled = false``.
"""

from __future__ import annotations

import importlib
from typing import Any

from pywing.plugins.base import Plugin

BUILTIN_PLUGINS: dict[str, tuple[str, str]] = {
    "dialogs": ("pywing.plugins.dialogs", "dialogs"),
    "clipboard": ("pywing.plugins.clipboard", "clipboard"),
    "notifications": ("pywing.plugins.notifications", "notifications"),
    "single_instance": ("pywing.plugins.single_instance", "single_instance"),
}

BUILTIN_DESCRIPTIONS: dict[str, str] = {
    "dialogs": "Native file dialogs (open/save/pick directory)",
    "clipboard": "Clipboard text read/write",
    "notifications": "System notifications",
    "single_instance": "Single-instance lock and activation",
}


def _resolve_spec(
    name: str, value: Any
) -> tuple[str, str, dict[str, Any]] | None:
    """Return (module, attribute, options) or None when the plugin is disabled."""
    if isinstance(value, bool):
        if not value:
            return None
        options: dict[str, Any] = {}
    elif isinstance(value, dict):
        options = dict(value)
        enabled = options.pop("enabled", True)
        if not isinstance(enabled, bool):
            raise ValueError(f"[plugins.{name}] enabled must be a boolean")
        if not enabled:
            return None
    else:
        raise ValueError(
            f"[plugins.{name}] must be true, false, or a table of options"
        )

    factory_spec = options.pop("factory", None)
    if factory_spec is not None:
        if not isinstance(factory_spec, str):
            raise ValueError(
                f'[plugins.{name}] factory must be a "module:attribute" string'
            )
        module_name, sep, attr = factory_spec.partition(":")
        module_name = module_name.strip()
        attr = attr.strip()
        if not sep or not module_name or not attr:
            raise ValueError(
                f'[plugins.{name}] factory must be a "module:attribute" string'
            )
        return module_name, attr, options

    if name not in BUILTIN_PLUGINS:
        raise ValueError(
            f"unknown plugin {name!r} in pywing.toml; built-in plugins are "
            f"{', '.join(sorted(BUILTIN_PLUGINS))}, or set "
            f'factory = "module:function"'
        )
    module_name, attr = BUILTIN_PLUGINS[name]
    return module_name, attr, options


def plugin_import_targets(plugins_config: dict[str, Any] | None) -> list[str]:
    """Modules that must be importable for a config; used by ``pyw build``."""
    targets: list[str] = []
    for name, value in (plugins_config or {}).items():
        if not isinstance(name, str):
            raise ValueError("[plugins] keys must be plugin names")
        spec = _resolve_spec(name, value)
        if spec is None:
            continue
        module_name = spec[0]
        if module_name not in targets:
            targets.append(module_name)
    return targets


def plugin_overview(
    plugins_config: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    """Describe built-in and configured plugins without importing plugin modules."""
    raw = plugins_config or {}
    if not isinstance(raw, dict):
        raise ValueError("pywing.toml [plugins] must be a table")

    configured: dict[str, dict[str, Any]] = {}
    for name, value in raw.items():
        if not isinstance(name, str):
            raise ValueError("[plugins] keys must be plugin names")
        spec = _resolve_spec(name, value)
        options: dict[str, Any] = {}
        factory: str | None = None
        if isinstance(value, bool):
            enabled = value
        else:
            assert isinstance(value, dict)
            options = dict(value)
            enabled = bool(options.pop("enabled", True))
            raw_factory = options.pop("factory", None)
            if raw_factory is not None:
                factory = str(raw_factory)
        if factory is not None:
            kind = "custom"
            module = spec[0] if spec is not None else None
        elif name in BUILTIN_PLUGINS:
            kind = "builtin"
            module = BUILTIN_PLUGINS[name][0]
        else:
            kind = "custom"
            module = spec[0] if spec is not None else None
        configured[name] = {
            "name": name,
            "kind": kind,
            "enabled": enabled,
            "configured": True,
            "options": options,
            "factory": factory,
            "module": module,
            "description": BUILTIN_DESCRIPTIONS.get(name, ""),
        }

    rows: list[dict[str, Any]] = []
    for name in sorted(BUILTIN_PLUGINS):
        if name in configured:
            rows.append(configured.pop(name))
        else:
            rows.append(
                {
                    "name": name,
                    "kind": "builtin",
                    "enabled": False,
                    "configured": False,
                    "options": {},
                    "factory": None,
                    "module": BUILTIN_PLUGINS[name][0],
                    "description": BUILTIN_DESCRIPTIONS[name],
                }
            )
    for name in raw:
        if name in configured:
            rows.append(configured[name])
    return rows


def load_configured_plugins(
    plugins_config: dict[str, Any] | None,
) -> list[Plugin]:
    """Instantiate plugins listed in ``pywing.toml``."""
    if not plugins_config:
        return []
    if not isinstance(plugins_config, dict):
        raise ValueError("pywing.toml [plugins] must be a table")

    plugins: list[Plugin] = []
    for name, value in plugins_config.items():
        spec = _resolve_spec(name, value)
        if spec is None:
            continue
        module_name, attr, options = spec
        try:
            module = importlib.import_module(module_name)
        except ImportError as exc:
            raise ImportError(
                f"cannot import plugin {name!r} from module {module_name!r}: {exc}"
            ) from exc
        factory = getattr(module, attr, None)
        if factory is None or not callable(factory):
            raise ValueError(
                f"plugin {name!r}: {module_name}:{attr} is not callable"
            )
        try:
            instance = factory(**options)
        except TypeError as exc:
            raise TypeError(f"invalid options for plugin {name!r}: {exc}") from exc
        if not isinstance(instance, Plugin):
            raise TypeError(
                f"plugin {name!r}: {module_name}:{attr} must return a Plugin instance"
            )
        plugins.append(instance)
    return plugins


__all__ = [
    "BUILTIN_DESCRIPTIONS",
    "BUILTIN_PLUGINS",
    "load_configured_plugins",
    "plugin_import_targets",
    "plugin_overview",
]
