"""Render templates for standalone pywing plugin packages.

A plugin repository contains two artifacts:

- a Python backend package (entry point group ``pywing.plugins``)
- a plain Python ``Plugin`` subclass with public methods called from app code
"""

from __future__ import annotations

from pathlib import Path


def normalize_package_input(raw: str) -> tuple[str, str, str]:
    """Return ``(plugin_name, dist_name, module_name)`` for a user input name.

    Accepts ``my-tool``, ``my_tool``, ``pywing-plugin-my-tool``, and
    ``pywing_plugin_my_tool``.
    """
    text = raw.strip().lower()
    if text.startswith("pywing-plugin-"):
        text = text[len("pywing-plugin-") :]
    elif text.startswith("pywing_plugin_"):
        text = text[len("pywing_plugin_") :]
    slug = text.replace("_", "-")
    plugin_name = slug.replace("-", "_")
    if (
        not plugin_name
        or not plugin_name.isascii()
        or not plugin_name[0].isalpha()
        or not all(ch.isalnum() or ch == "_" for ch in plugin_name)
    ):
        raise ValueError(
            f"invalid plugin name {raw!r}: use letters, digits and underscores "
            "(hyphens are converted to underscores)"
        )
    dist_name = f"pywing-plugin-{slug}"
    module_name = f"pywing_plugin_{plugin_name}"
    return plugin_name, dist_name, module_name


def _readme(plugin_name: str, dist_name: str, module_name: str) -> str:
    return f"""# {dist_name}

Pure Python plugin package for pywing.

## Install and register

```powershell
uv pip install -e .
```

In `pywing.toml`:

```toml
[plugins]
{plugin_name} = true
```

## Use from Python

Import the plugin class from `{module_name}` and pass an instance to
`App(plugins=[...])` (or load it via `[plugins]` config), then call its Python
methods directly on the plugin instance, e.g. `plugin.ping("hi")`.
"""


def render_plugin_package(raw_name: str) -> dict[str, str]:
    """Return relative-path -> file-content mapping for a plugin repository."""
    plugin_name, dist_name, module_name = normalize_package_input(raw_name)
    class_name = (
        "".join(part.capitalize() for part in plugin_name.split("_") if part)
        + "Plugin"
    )

    pyproject = f"""\
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "{dist_name}"
version = "0.1.0"
description = "A pywing plugin package."
readme = "README.md"
requires-python = ">=3.12"
license = "MIT"
dependencies = [
  "pywing>=0.2.0,<0.3",
]

[project.entry-points."pywing.plugins"]
{plugin_name} = "{module_name}:create"

[tool.hatch.build.targets.wheel]
packages = ["src/{module_name}"]
"""

    init_py = f'''"""pywing plugin package: {plugin_name}."""

from __future__ import annotations

from pywing.plugins.base import Plugin, PluginContext


class {class_name}(Plugin):
    name = "{plugin_name}"

    def on_startup(self, ctx: PluginContext) -> bool | None:
        super().on_startup(ctx)
        return True

    def ping(self, value: str = "") -> str:
        """Example method; call directly from Python app code."""
        return f"pong:{{value}}" if value else "pong"


def create() -> Plugin:
    """Factory registered by the pywing.plugins entry point."""
    return {class_name}()
'''

    return {
        ".gitignore": (
            "__pycache__/\n"
            "*.py[cod]\n"
            "*.egg-info/\n"
            ".venv/\n"
            "dist/\n"
            "build/\n"
            ".pytest_cache/\n"
            "node_modules/\n"
        ),
        "README.md": _readme(
            plugin_name=plugin_name,
            dist_name=dist_name,
            module_name=module_name,
        ),
        "pyproject.toml": pyproject,
        f"src/{module_name}/__init__.py": init_py,
    }


def write_plugin_package(
    raw_name: str, parent: Path
) -> tuple[Path, str, str, str]:
    """Create the package directory and files; return (root, plugin, dist, module)."""
    plugin_name, dist_name, module_name = normalize_package_input(raw_name)
    target = (parent / dist_name).resolve()
    if target.exists():
        raise FileExistsError(f"already exists: {target}")
    files = render_plugin_package(raw_name)
    for rel, content in files.items():
        path = target / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    return target, plugin_name, dist_name, module_name
