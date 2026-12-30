"""Resolve and load plugins configured in ``pywing.toml``.

Package plugins resolve through the ``pywing.plugins`` entry-point group, then
through the ``pywing_plugin_<name>:create`` module convention. Package metadata
may declare a compatible pywing range with ``Requires-Dist: pywing...``; when
present, that declaration is enforced consistently by development, inspection,
and fastbuild resolution.
"""

from __future__ import annotations

import importlib
import importlib.metadata
import importlib.util
import inspect
import sys
from dataclasses import dataclass, field
from typing import Any

from packaging.requirements import InvalidRequirement, Requirement
from packaging.utils import canonicalize_name

from pywing import __version__ as PYWING_VERSION
from pywing.platforms.capabilities import NotSupportedError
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
    "fs": ("pywing.plugins.fs", "fs"),
    "updater": ("pywing.plugins.updater", "updater"),
    "sqlite": ("pywing.plugins.sqlite", "sqlite"),
}

BUILTIN_DESCRIPTIONS: dict[str, str] = {
    "dialogs": "Native file dialogs (open/save/pick directory)",
    "clipboard": "Clipboard text read/write",
    "notifications": "System notifications",
    "single_instance": "Single-instance lock and activation",
    "global_shortcut": "Global keyboard shortcut registration and events",
    "fs": "Opt-in sandboxed text file access within configured roots (experimental)",
    "updater": "Signed update feed and updater integration (experimental)",
    "sqlite": "Optional SQLite database access (stdlib sqlite3, bundled only when enabled)",
}


class PluginNotFoundError(ValueError):
    """No installed package or module can satisfy a configured plugin."""


class PluginCompatibilityError(ValueError):
    """A plugin's declared pywing requirement excludes the running version."""


class PluginFactoryError(RuntimeError):
    """A resolved plugin factory cannot be imported or called successfully."""


@dataclass(frozen=True)
class _PluginSpec:
    name: str
    module: str
    attribute: str
    options: dict[str, Any]
    source: str
    distribution: Any = field(default=None, compare=False, repr=False)

    @property
    def location(self) -> str:
        return f"{self.module}:{self.attribute}"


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


def _package_name_hint(name: str) -> str:
    return "pywing-plugin-" + name.strip().lower().replace("_", "-")


def _distribution_name(dist: Any) -> str:
    try:
        metadata = dist.metadata
    except Exception:  # noqa: BLE001 — incomplete metadata in frozen builds
        metadata = None
    if metadata is not None:
        try:
            name = metadata.get("Name")
        except Exception:  # noqa: BLE001
            name = None
        if name:
            return str(name)
    return str(getattr(dist, "name", "") or "unknown distribution")


def _entry_point_spec(name: str) -> tuple[str, str, Any | None] | None:
    try:
        entry_points = importlib.metadata.entry_points(group=ENTRY_POINT_GROUP)
    except Exception:  # noqa: BLE001 — metadata may be absent in frozen builds
        return None
    for entry_point in entry_points:
        if getattr(entry_point, "name", None) != name:
            continue
        value = str(getattr(entry_point, "value", ""))
        module_name, sep, attr = value.partition(":")
        module_name = module_name.strip()
        attr = attr.strip()
        if not sep or not module_name or not attr:
            raise PluginFactoryError(
                f"plugin {name!r} has an invalid {ENTRY_POINT_GROUP} entry point: "
                f"{value!r}"
            )
        return module_name, attr, getattr(entry_point, "dist", None)
    return None


def _distribution_for_module(module_name: str, plugin_name: str) -> Any | None:
    try:
        mapping = importlib.metadata.packages_distributions()
    except Exception:  # noqa: BLE001 — optional metadata
        mapping = {}
    for dist_name in mapping.get(module_name, ()):
        try:
            return importlib.metadata.distribution(dist_name)
        except importlib.metadata.PackageNotFoundError:
            continue
    try:
        return importlib.metadata.distribution(_package_name_hint(plugin_name))
    except importlib.metadata.PackageNotFoundError:
        return None
    except Exception:  # noqa: BLE001 — optional metadata
        return None


def _convention_plugin_spec(name: str) -> tuple[str, str, Any | None] | None:
    module_name = _convention_module_name(name)
    try:
        spec = importlib.util.find_spec(module_name)
    except (ImportError, ModuleNotFoundError, ValueError):
        return None
    if spec is None:
        return None
    return module_name, "create", _distribution_for_module(module_name, name)


def _installed_plugin_spec(name: str) -> tuple[str, str, Any | None, str] | None:
    """Resolve an installed package by entry point or module convention."""
    entry_point = _entry_point_spec(name)
    if entry_point is not None:
        module, attr, dist = entry_point
        return module, attr, dist, "entry_point"
    convention = _convention_plugin_spec(name)
    if convention is not None:
        module, attr, dist = convention
        return module, attr, dist, "convention"
    return None


def _missing_plugin_message(name: str) -> str:
    return (
        f"unknown plugin {name!r} in pywing.toml; plugin {name!r} is not installed "
        f"(no {ENTRY_POINT_GROUP!r} entry point or {_convention_module_name(name)!r} "
        f"module found). Built-in plugins are {', '.join(sorted(BUILTIN_PLUGINS))}; "
        f"install a package such as {_package_name_hint(name)}, or set "
        f'factory = "module:function" under [plugins.{name}]'
    )


def _check_compatibility(name: str, dist: Any | None) -> None:
    """Enforce Requires-Dist declarations for pywing when metadata is present."""
    if dist is None:
        return
    try:
        requirements = list(dist.requires or ())
    except Exception:  # noqa: BLE001 — incomplete metadata is not incompatibility
        return
    for raw in requirements:
        try:
            requirement = Requirement(str(raw))
        except InvalidRequirement as exc:
            # Do not reject unrelated broken metadata from another dependency.
            raw_lower = str(raw).strip().lower()
            if raw_lower.startswith("pywing") and not raw_lower.startswith(
                ("pywing-", "pywing_")
            ):
                raise PluginCompatibilityError(
                    f"plugin {name!r} has an invalid pywing compatibility "
                    f"declaration {raw!r}: {exc}"
                ) from exc
            continue
        if canonicalize_name(requirement.name) != "pywing":
            continue
        if requirement.marker is not None and not requirement.marker.evaluate():
            continue
        if not requirement.specifier:
            continue
        if not requirement.specifier.contains(PYWING_VERSION, prereleases=True):
            raise PluginCompatibilityError(
                f"plugin {name!r} from {_distribution_name(dist)} requires "
                f"'pywing{requirement.specifier}', but pywing {PYWING_VERSION} "
                "is installed. Install a compatible plugin version or change "
                "the pywing version."
            )


def _resolve_plugin(name: str, value: Any) -> _PluginSpec | None:
    """Return the single resolution result shared by load, inspect, and build."""
    parsed = _parse_entry(name, value)
    if parsed is None:
        return None
    options, factory = parsed
    if factory is not None:
        return _PluginSpec(name, factory[0], factory[1], options, "factory")
    if name in BUILTIN_PLUGINS:
        module_name, attr = BUILTIN_PLUGINS[name]
        return _PluginSpec(name, module_name, attr, options, "builtin")
    resolved = _installed_plugin_spec(name)
    if resolved is None:
        raise PluginNotFoundError(_missing_plugin_message(name))
    module_name, attr, dist, source = resolved
    _check_compatibility(name, dist)
    return _PluginSpec(name, module_name, attr, options, source, dist)


def plugin_import_targets(plugins_config: dict[str, Any] | None) -> list[str]:
    """Modules that must be importable for a config; used by ``pyw build``."""
    targets: list[str] = []
    for name, value in (plugins_config or {}).items():
        if not isinstance(name, str):
            raise ValueError("[plugins] keys must be plugin names")
        spec = _resolve_plugin(name, value)
        if spec is None:
            continue
        if spec.module not in targets:
            targets.append(spec.module)
    return targets


def plugin_build_requirements(plugins_config: dict[str, Any] | None) -> list[str]:
    """Third-party requirements needed only when specific built-in plugins are enabled."""
    requirements: list[str] = []
    for name, value in (plugins_config or {}).items():
        parsed = _parse_entry(name, value)
        if parsed is None:
            continue
        _opts, factory = parsed
        if factory is not None or name not in BUILTIN_PLUGINS:
            continue
        if name == "updater":
            req = "cryptography>=43"
            if req not in requirements:
                requirements.append(req)
    return requirements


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
        spec = _resolve_plugin(name, value)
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
        kind = (
            "builtin"
            if factory is None and name in BUILTIN_PLUGINS
            else "custom"
        )
        configured[name] = {
            "name": name,
            "kind": kind,
            "enabled": enabled,
            "configured": True,
            "options": options,
            "factory": factory,
            "module": spec.module if spec is not None else None,
            "resolution": spec.source if spec is not None else None,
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
                    "resolution": "builtin",
                    "description": BUILTIN_DESCRIPTIONS[name],
                }
            )
    for name in raw:
        if name in configured:
            rows.append(configured[name])
    return rows


def _call_factory(spec: _PluginSpec, factory_fn: Any) -> Plugin:
    try:
        signature = inspect.signature(factory_fn)
    except (TypeError, ValueError):
        signature = None
    if signature is not None:
        try:
            signature.bind(**spec.options)
        except TypeError as exc:
            raise TypeError(
                f"invalid options for plugin {spec.name!r} at {spec.location}: {exc}"
            ) from exc
    try:
        instance = factory_fn(**spec.options)
    except NotSupportedError as exc:
        raise NotSupportedError(
            f"plugin {spec.name!r} is not supported on {sys.platform}: {exc}"
        ) from exc
    except TypeError as exc:
        if signature is None:
            raise TypeError(
                f"invalid options for plugin {spec.name!r} at {spec.location}: {exc}"
            ) from exc
        raise PluginFactoryError(
            f"plugin {spec.name!r} factory {spec.location} failed: {exc}"
        ) from exc
    except Exception as exc:  # noqa: BLE001 — preserve a distinct failure category
        raise PluginFactoryError(
            f"plugin {spec.name!r} factory {spec.location} failed: {exc}"
        ) from exc
    if not isinstance(instance, Plugin):
        raise PluginFactoryError(
            f"plugin {spec.name!r} factory {spec.location} must return a "
            "Plugin instance"
        )
    return instance


def load_configured_plugins(
    plugins_config: dict[str, Any] | None,
) -> list[Plugin]:
    """Resolve and instantiate plugins listed in ``pywing.toml``."""
    if not plugins_config:
        return []
    if not isinstance(plugins_config, dict):
        raise ValueError("pywing.toml [plugins] must be a table")

    plugins: list[Plugin] = []
    for name, value in plugins_config.items():
        spec = _resolve_plugin(name, value)
        if spec is None:
            continue
        try:
            module = importlib.import_module(spec.module)
        except NotSupportedError as exc:
            raise NotSupportedError(
                f"plugin {name!r} is not supported on {sys.platform}: {exc}"
            ) from exc
        except ModuleNotFoundError as exc:
            if spec.source in {"entry_point", "convention"} and exc.name == spec.module:
                raise PluginNotFoundError(
                    f"plugin {name!r} resolved to {spec.location} via {spec.source}, "
                    "but its module is unavailable. Reinstall the plugin package."
                ) from exc
            raise PluginFactoryError(
                f"plugin {name!r} factory {spec.location} could not be imported: "
                f"{exc}"
            ) from exc
        except Exception as exc:  # noqa: BLE001 — module initialization failed
            raise PluginFactoryError(
                f"plugin {name!r} factory {spec.location} could not be imported: "
                f"{exc}"
            ) from exc
        factory_fn = getattr(module, spec.attribute, None)
        if factory_fn is None or not callable(factory_fn):
            raise PluginFactoryError(
                f"plugin {name!r} factory {spec.location} is not callable"
            )
        plugins.append(_call_factory(spec, factory_fn))
    return plugins


__all__ = [
    "BUILTIN_DESCRIPTIONS",
    "BUILTIN_PLUGINS",
    "ENTRY_POINT_GROUP",
    "PluginCompatibilityError",
    "PluginFactoryError",
    "PluginNotFoundError",
    "load_configured_plugins",
    "plugin_build_requirements",
    "plugin_import_targets",
    "plugin_overview",
]
