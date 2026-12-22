"""Render templates for standalone pywing plugin packages.

A plugin repository contains two artifacts:

- a Python backend package (entry point group ``pywing.plugins``)
- an optional ``js/`` TypeScript frontend package depending on ``@pywing/api``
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


def _readme(
    *, plugin_name: str, dist_name: str, module_name: str
) -> str:
    return f"""# {dist_name}

A distributable [pywing](https://github.com/r1cardohj/pywing) plugin package
exposing the `{plugin_name}` plugin.

Plugin development guide:
https://github.com/r1cardohj/pywing/blob/master/docs/plugins.md

## Layout

```text
pyproject.toml                  # Python backend package
src/{module_name}/
  __init__.py
js/                             # optional npm frontend package
  package.json
  tsconfig.json
  src/index.ts
```

## Backend

Install the package in editable mode into the Python environment used by your
pywing app:

```powershell
uv pip install -e .
# or: python -m pip install -e .
```

Register it in the app's `pywing.toml` by name (or with options):

```toml
[plugins]
{plugin_name} = true
```

```toml
[plugins.{plugin_name}]
example_option = "value"
```

pywing resolves the installed package through the `pywing.plugins` entry point
declared in `pyproject.toml` (with `{module_name}:create` as the convention
fallback in frozen builds). `pyw build` automatically collects `{module_name}`
into the fastbuild bundle.

The `pywing>=0.1.0rc1,<0.2` dependency in `pyproject.toml` is also the plugin's
compatibility declaration. Development, `pyw plugin list`, and fastbuild enforce
it when package metadata is available. A missing declaration means compatibility
is unverified, not that the plugin is incompatible.

## Frontend package

`js/` is a standard TypeScript npm package that calls the plugin through
`@pywing/api`:

```powershell
cd js
npm install
npm run build
```

The generated package name is `{dist_name}`; rename it (for example to your own
npm scope) before publishing if needed. In a pywing app:

```powershell
npm install {dist_name}
```

```ts
import {{ ping }} from "{dist_name}";

await ping("hi");
```

The app also needs `@pywing/api` (new `pyw new` apps already depend on it).

## Build and publish

Python package:

```powershell
uv build
uv publish
```

Or with twine:

```powershell
python -m build
twine upload dist/*
```

Frontend package:

```powershell
cd js
npm publish --access public
```

Keep the `pywing.plugins` entry point in `pyproject.toml`; it declares the
plugin name and backend factory for pywing tooling.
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
  "pywing>=0.1.0rc1,<0.2",
]

[project.entry-points."pywing.plugins"]
{plugin_name} = "{module_name}:create"

[tool.hatch.build.targets.wheel]
packages = ["src/{module_name}"]
"""

    init_py = f'''"""pywing plugin package: {plugin_name}."""

from __future__ import annotations

from typing import Any

from pywing.plugins.base import Plugin, PluginContext


class {class_name}(Plugin):
    name = "{plugin_name}"

    def commands(self) -> dict[str, Any]:
        return {{"ping": self.ping}}

    def on_startup(self, ctx: PluginContext) -> bool | None:
        super().on_startup(ctx)
        return True

    def ping(self, value: str = "") -> str:
        """Example command; call from JS via plugin:{plugin_name}|ping."""
        return f"pong:{{value}}" if value else "pong"


def create() -> Plugin:
    """Factory registered by the pywing.plugins entry point."""
    return {class_name}()
'''

    js_package_json = f"""\
{{
  "name": "{dist_name}",
  "version": "0.1.0",
  "description": "Frontend bindings for the {plugin_name} pywing plugin.",
  "license": "MIT",
  "type": "module",
  "sideEffects": false,
  "main": "./dist/index.js",
  "module": "./dist/index.js",
  "types": "./dist/index.d.ts",
  "exports": {{
    ".": {{
      "types": "./dist/index.d.ts",
      "import": "./dist/index.js"
    }}
  }},
  "files": [
    "dist"
  ],
  "scripts": {{
    "build": "tsc -p tsconfig.json",
    "typecheck": "tsc -p tsconfig.json --noEmit",
    "prepack": "npm run build"
  }},
  "peerDependencies": {{
    "@pywing/api": ">=0.1.0-rc.1"
  }},
  "devDependencies": {{
    "@pywing/api": "0.1.0-rc.1",
    "typescript": "^5.7.2"
  }}
}}
"""

    js_tsconfig = """\
{
  "compilerOptions": {
    "target": "ES2020",
    "module": "ESNext",
    "moduleResolution": "Bundler",
    "lib": ["ES2020", "DOM"],
    "strict": true,
    "declaration": true,
    "outDir": "dist",
    "rootDir": "src",
    "isolatedModules": true,
    "skipLibCheck": true
  },
  "include": ["src/**/*.ts"]
}
"""

    frontend_index_ts = f'''// Frontend bindings for the "{plugin_name}" pywing plugin.
import {{ invoke }} from "@pywing/api";

/**
 * Example command exposed by the {plugin_name} plugin.
 * Equivalent to window.pywing.plugin("{plugin_name}").ping({{ value }}).
 */
export function ping(value: string = ""): Promise<string> {{
  return invoke<string>("plugin:{plugin_name}|ping", {{ value }});
}}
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
        "js/package.json": js_package_json,
        "js/tsconfig.json": js_tsconfig,
        "js/src/index.ts": frontend_index_ts,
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
