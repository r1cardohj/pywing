"""Load plugins registered in ``pywing.toml`` under ``[plugins]``.

Supported forms::

    [plugins]
    dialogs = true
    clipboard = true
    notifications = true
    github = true              # installed package's pywing.plugins entry point

    [plugins.single_instance]
    app_id = "com.example.app"
    activate = true

    [plugins.github]
    token = "ghp_..."          # name is resolved via entry point / convention

    [plugins.my_plugin]
    factory = "my_app.plugins:create_plugin"   # module:callable
    some_option = "value"

A package plugin can be installed from PyPI / Git / a local path and exposes an
entry point named after the plugin:

    [project.entry-points."pywing.plugins"]
    github = "pywing_plugin_github:create"

If entry point metadata is not available (for example in a frozen build),
``pywing_plugin_<name>:create`` is used as the fallback convention.

A plugin can be disabled with ``false`` or ``enabled = false``.
"""

from __future__ import annotations

import importlib
import importlib.metadata
import importlib.util
from typing import Any

from pywing.plugins.base import Plugin

ENTRY_POINT_GROUP = "pywing.plugins"

BUILTIN_PLUGINS: dict[str, tuple[str, str]] = {
    "dialogs": ("pywing.plugins.dialogs", "dialogs"),
    "clipboard": ("pywing.plugins.clipboard", "clipboard"),
    "notifications": ("pywing.plugins.notifications", "notifications"),
    "single_instance": ("pywing.plugins.single_instance", "single_instance"),
    "global_shortcut": (
        "pywing.plugins.global_shortcut",
        "global_shortcut",
    ),
}

BUILTIN_DESCRIPTIONS: dict[str, str] = {
    "dialogs": "Native file dialogs (open/save/pick directory)",
    "clipboard": "Clipboard text read/write",
    "notifications": "System notifications",
    "single_instance": "Single-instance lock and activation",
    "global_shortcut": "Global keyboard shortcut registration and events",
}


def _parse_factory(name: str, factory_spec: Any) -> tuple[str, str]:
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
    return module_name, attr


def _parse_entry(
    name: str, value: Any
) -> tuple[dict[str, Any], tuple[str, str] | None] | None:
    """Return (options, parsed factory) or None when the plugin is disabled."""
    if isinstance(value, bool):
        if not value:
            return None
        return {}, None
    if isinstance(value, dict):
        options = dict(value)
        enabled = options.pop("enabled", True)
        if not isinstance(enabled, bool):
            raise ValueError(f"[plugins.{name}] enabled must be a boolean")
        if not enabled:
            return None
        raw_factory = options.pop("factory", None)
        factory = (
            _parse_factory(name, raw_factory) if raw_factory is not None else None
        )
        return options, factory
    raise ValueError(f"[plugins.{name}] must be true, false, or a table of options")


def _convention_module_name(name: str) -> str:
    return "pywing_plugin_" + name.strip().lower().replace("-", "_")


def _entry_point_spec(name: str) -> tuple[str, str] | None:
    try:
        entry_points = importlib.metadata.entry_points(group=ENTRY_POINT_GROUP)
    except Exception:  # noqa: BLE001 — metadata lookup must not break startup
        return None
    for entry_point in entry_points:
        if getattr(entry_point, "name", None) != name:
            continue
        value = str(getattr(entry_point, "value", ""))
        module_name, sep, attr = value.partition(":")
        module_name = module_name.strip()
        attr = attr.strip()
        if not sep or not module_name or not attr:
            raise ValueError(
                f"plugin {name!r} has an invalid {ENTRY_POINT_GROUP} entry point: "
                f"{value!r}"
            )
        return module_name, attr
    return None


def _convention_plugin_spec(name: str) -> tuple[str, str] | None:
    module_name = _convention_module_name(name)
    try:
        spec = importlib.util.find_spec(module_name)
    except (ImportError, ModuleNotFoundError, ValueError):
        return None
    if spec is None:
        return None
    return module_name, "create"


def _installed_plugin_spec(name: str) -> tuple[str, str] | None:
    """Resolve an installed plugin package by entry point or module convention."""
    return _entry_point_spec(name) or _convention_plugin_spec(name)


def _missing_plugin_message(name: str) -> str:
    package_hint = "pywing-plugin-" + name.strip().lower().replace("_", "-")
    return (
        f"unknown plugin {name!r} in pywing.toml; plugin {name!r} is not installed "
        f"(no {ENTRY_POINT_GROUP!r} entry point or {_convention_module_name(name)!r} "
        f"module found). Built-in plugins are {', '.join(sorted(BUILTIN_PLUGINS))}; "
        f"install a package such as {package_hint}, or set "
        f'factory = "module:function" under [plugins.{name}]'
    )


def _resolve_spec(
    name: str, value: Any
) -> tuple[str, str, dict[str, Any]] | None:
    """Return (module, attribute, options) or None when the plugin is disabled."""
    parsed = _parse_entry(name, value)
    if parsed is None:
        return None
    options, factory = parsed
    if factory is not None:
        return factory[0], factory[1], options
    if name in BUILTIN_PLUGINS:
        module_name, attr = BUILTIN_PLUGINS[name]
        return module_name, attr, options
    resolved = _installed_plugin_spec(name)
    if resolved is not None:
        return resolved[0], resolved[1], options
    raise ValueError(_missing_plugin_message(name))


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
        parsed = _parse_entry(name, value)
        if parsed is None:
            continue
        options, factory = parsed
        is_package_plugin = factory is None and name not in BUILTIN_PLUGINS
        if factory is not None:
            module_name, attr = factory
        elif name in BUILTIN_PLUGINS:
            module_name, attr = BUILTIN_PLUGINS[name]
        else:
            resolved = _installed_plugin_spec(name)
            if resolved is not None:
                module_name, attr = resolved
            else:
                # Frozen builds may not expose importlib.metadata entry points
                # or support find_spec for compiled modules; the package
                # template convention still lets us import the plugin.
                module_name = _convention_module_name(name)
                attr = "create"
        try:
            module = importlib.import_module(module_name)
        except ImportError as exc:
            if is_package_plugin:
                raise ValueError(_missing_plugin_message(name)) from exc
            raise ImportError(
                f"cannot import plugin {name!r} from module {module_name!r}: {exc}"
            ) from exc
        factory_fn = getattr(module, attr, None)
        if factory_fn is None or not callable(factory_fn):
            if is_package_plugin:
                raise ValueError(
                    f'plugin "{name}" is not valid: {module_name}:{attr} is not callable'
                )
            raise ValueError(
                f"plugin {name!r}: {module_name}:{attr} is not callable"
            )
        try:
            instance = factory_fn(**options)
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
    "ENTRY_POINT_GROUP",
    "load_configured_plugins",
    "plugin_import_targets",
    "plugin_overview",
]
