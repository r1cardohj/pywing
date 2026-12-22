# Writing pywing plugins

A pywing plugin is a Python class derived from `pywing.plugins.base.Plugin`,
with optional frontend code that calls its commands through `@pywing/api`.
The interface reference is the [Plugin API](/plugin-api).

There are two ways to create one:

| Use case | Command | Output |
|---|---|---|
| Plugin used only by one app | `pyw plugin new my-tool` | `src-pywing/plugins/my_tool.py` + app config entry |
| Reusable / publishable plugin | `pyw plugin new my-tool --package` | `pywing-plugin-my-tool/` repo with a Python backend package + `js/` npm frontend package |

## Quick start: a distributable plugin package

```bash
pyw plugin new github --package
cd pywing-plugin-github
python -m pip install -e .   # Python backend; uv pip install -e . also works
cd js
npm install
npm run build                # TypeScript frontend package
```

The generated repository looks like this:

```text
pywing-plugin-github/
  pyproject.toml
  README.md
  .gitignore
  src/pywing_plugin_github/
    __init__.py
  js/
    package.json
    tsconfig.json
    src/index.ts
```

The Python backend is published to PyPI; the `js/` directory is a standard
TypeScript npm package that depends on `@pywing/api` and is published to npm.
The generated npm package name is `pywing-plugin-github`; rename it (for example
to your own npm scope) before publishing if you prefer.

`pyproject.toml` declares the plugin entry point:

```toml
[project]
name = "pywing-plugin-github"
version = "0.1.0"
requires-python = ">=3.12"
dependencies = ["pywing>=0.1.0rc1,<0.2"]

[project.entry-points."pywing.plugins"]
github = "pywing_plugin_github:create"
```

Install the package in the **same Python environment that runs `pyw` and builds the
app**, then enable it by name in the app's `pywing.toml`:

```toml
[plugins]
github = true
```

pywing resolves the installed package through the `pywing.plugins` entry point
named `github` (falling back to the `pywing_plugin_github:create` module convention
when entry point metadata is unavailable in a frozen build). No `factory` path is
needed.

### Compatibility declaration

The `pywing` dependency is also the plugin's compatibility declaration. When
package metadata is available, development mode, `pyw plugin list`, and fastbuild
all enforce the same specifier. An incompatible declaration raises
`PluginCompatibilityError` before the plugin is imported.

A missing declaration means compatibility is unverified, not incompatible; this
also keeps convention-based frozen builds without distribution metadata usable.
Local `factory = "module:function"` plugins do not have package compatibility
metadata.

### Resolution failures

Plugin loading uses distinct error categories:

- `PluginNotFoundError`: no entry point or convention module is installed, or a
  resolved package module is missing.
- `PluginCompatibilityError`: the declared pywing range is invalid or excludes
  the running version.
- `PluginFactoryError`: the factory cannot be imported, is not callable, raises
  an exception, or does not return a `Plugin` instance.
- `TypeError`: the configured options do not match the factory signature.
- `NotSupportedError`: the plugin or its required capability is unavailable on
  the current platform.

Options in a table are passed as keyword arguments to the factory:

```toml
[plugins.github]
token = "ghp_..."
enabled = true
```

`enabled` is consumed by pywing; all other keys go to `create(**options)`.

`pyw build` resolves the plugin module and automatically collects it into the
fastbuild bundle.

Install the frontend package in the app and import the typed bindings:

```bash
npm install pywing-plugin-github
```

```ts
import { ping } from "pywing-plugin-github";

await ping("hi");
```

A complete working example (plugin repo with Python backend + `js/` npm frontend,
plus an app using options and events) lives in
[`examples/package-plugin-demo`](https://github.com/r1cardohj/pywing/tree/master/examples/package-plugin-demo).

## Plugin contract

A minimal plugin:

```python
from __future__ import annotations

from typing import Any

from pywing.events import emit
from pywing.plugins.base import Plugin, PluginContext


class GithubPlugin(Plugin):
    name = "github"

    def __init__(self, token: str | None = None) -> None:
        super().__init__()
        self.token = token

    def commands(self) -> dict[str, Any]:
        return {"ping": self.ping, "fetch_repo": self.fetch_repo}

    def on_startup(self, ctx: PluginContext) -> bool | None:
        super().on_startup(ctx)  # stores ctx.services on self.services
        return True

    def on_window_ready(self, window_id: int) -> None:
        emit("github-ready", {"window": window_id})

    def on_shutdown(self) -> None:
        pass

    def ping(self, value: str = "") -> str:
        return f"pong:{value}" if value else "pong"

    async def fetch_repo(self, repo: str) -> dict[str, Any]:
        emit("github-progress", {"repo": repo, "step": 1})
        return {"repo": repo, "ok": True}


def create() -> Plugin:
    return GithubPlugin()
```

### Commands

- `commands()` maps short command names to callables. They are registered as
  `plugin:<plugin-name>|<command>`.
- Command arguments arrive as keyword arguments from the frontend. Return values
  must be JSON-serializable. Exceptions are returned to the frontend as rejected
  promises.
- Both synchronous and `async def` callables are supported.

### Lifecycle hooks

| Hook | When it runs | Notes |
|---|---|---|
| `on_startup(ctx)` | Before the first window is created | Call `super().on_startup(ctx)` before using `self.services`. Return `False` to abort startup cleanly without creating a window. |
| `on_window_ready(window_id)` | After a window's WebView is attached and the bridge is injected | Exceptions are logged and do not break the window. |
| `on_shutdown()` | When the app event loop exits | Clean up resources; called in reverse plugin order. |

`PluginContext` provides:

```python
ctx.app        # the App instance
ctx.registry   # command registry
ctx.base_dir   # project root directory
ctx.services   # platform capability services
```

### Platform services

`self.services` contains the active platform's implementations of:

- `dialogs`: `open_file`, `open_files`, `save_file`, `pick_directory`
- `clipboard`: `read_text`, `write_text`
- `notifications`: `send`
- `single_instance`: `acquire`, `release`

A service may be `None` on platforms that cannot provide it. Raise or let
`pywing.platforms.capabilities.NotSupportedError` surface rather than crashing the
app. Public plugin code should stay platform-neutral and avoid OS-specific imports
(`win32*`, `AppKit`, `gi`, etc.).

### Events

Emit events from Python:

```python
from pywing.events import emit

emit("github-progress", {"repo": "r1cardohj/pywing", "step": 1})
```

Receive them in the frontend:

```ts
import { listen } from "@pywing/api";

const unlisten = listen<{ repo: string; step: number }>(
  "github-progress",
  ({ payload }) => console.log(payload)
);
```

`listen` returns an idempotent unsubscribe function. Clean it up in component
unmount / effect cleanup.

## Frontend integration

`@pywing/api` is the base frontend API package. New apps created with `pyw new`
already depend on it.

A plugin's `js/` npm package is a normal TypeScript package that calls
`@pywing/api` internally and exports typed functions:

```ts
// js/src/index.ts of the plugin
import { invoke } from "@pywing/api";

export function ping(value: string = ""): Promise<string> {
  return invoke("plugin:github|ping", { value });
}
```

App code imports from the npm package directly:

```ts
import { ping } from "pywing-plugin-github";

await ping("hi");
```

TypeScript types, versioning, tree-shaking and bundling all work through standard
npm tooling; there are no generated files or wrappers to copy.

If a plugin does not ship a frontend package, you can still call it through the
generic proxy with your own interface:

```ts
import { invoke, plugin } from "@pywing/api";

const pong = await invoke<string>("plugin:github|ping", { value: "hi" });

interface GithubCommands {
  ping(args?: { value?: string }): Promise<string>;
}
const github = plugin<GithubCommands>("github");
await github.ping({ value: "hi" });
```

Static apps without a bundler can continue using the injected global
`window.pywing.invoke(...)` / `window.pywing.plugin("github")`.

## Local app plugins

For a plugin that lives inside one app, omit `--package`:

```bash
pyw plugin new my-tool
```

This creates:

```text
src-pywing/plugins/my_tool.py
src/plugins/my_tool.js        # or .ts with --ts / when tsconfig.json exists
```

TypeScript wrappers import `invoke` from `@pywing/api` (same as package plugins).
New apps from `pyw new` / `pyw init` already depend on that package; they no longer
ship a `pywing.d.ts` ambient bridge file.

and appends to `pywing.toml`:

```toml
[plugins.my_tool]
factory = "plugins.my_tool:create"
```

Use local plugins for app-specific logic. Use `--package` when you want to
version, install with pip/uv, or publish the plugin.

## Configuration reference

```toml
# Built-in plugin enabled / disabled, and installed plugin packages
[plugins]
clipboard = true
dialogs = false
github = true

# Built-in plugin with options
[plugins.single_instance]
app_id = "com.example.app"
activate = true

# Installed plugin package with options
[plugins.github]
token = "..."

# App-local plugin or explicit factory
[plugins.my_tool]
factory = "plugins.my_tool:create"
```

A plugin can also be disabled with `enabled = false`; disabled plugins are not
loaded and are excluded from `pyw build`. Use `factory` only for app-local
plugins or when you need to point at a specific module manually; installed
packages are resolved by name.

### Built-in global shortcuts

The bundled `global_shortcut` plugin registers OS-level keyboard shortcuts:

```toml
[plugins.global_shortcut]
enabled = true
# optional shortcuts registered when the first window is ready:
# shortcuts = ["CommandOrControl+Shift+Space"]
```

```ts
import { plugins, whenBridgeReady } from "@pywing/api";

await whenBridgeReady();
await plugins.globalShortcut.register(
  "CommandOrControl+Shift+Space",
  (event) => {
    // event: { shortcut: string, id: number, state: "Pressed" | "Released" }
    if (event.state === "Pressed") {
      console.log(event.shortcut, event.id);
    }
  }
);
await plugins.globalShortcut.register(["Ctrl+Alt+K", "Ctrl+Alt+L"], (event) => {
  console.log(event.shortcut, event.state);
});
await plugins.globalShortcut.isRegistered("CommandOrControl+Shift+Space");
await plugins.globalShortcut.unregister("CommandOrControl+Shift+Space");
await plugins.globalShortcut.unregisterAll();
```

`register` accepts a single shortcut or an array and returns `Promise<void>` when
the shortcut is registered; the handler is scoped to that registration and
receives `Pressed` and `Released` states. The raw `global-shortcut` event is also
available through `listen("global-shortcut", ...)` with the same payload.

Accelerators support `Ctrl`/`Control`, `Alt`/`Option`, `Shift`,
`Command`/`Cmd`/`Super`/`Win`/`Meta`, and `CommandOrControl`/`CmdOrCtrl`, plus
letters, digits, `F1`–`F24` and common named keys (`Space`, `Enter`, `Tab`,
`Escape`, arrows, `PageUp`, `PageDown`, etc.). Linux global shortcuts require
X11. Pure Wayland reports `NotSupportedError`; an X11/XWayland path is
best-effort rather than native Wayland support. See the
[Linux Preview matrix](/linux-preview#x11-wayland-and-global-shortcuts).

## Testing and publishing

1. Install the backend package in editable mode:
   ```bash
   python -m pip install -e ./pywing-plugin-github
   ```
2. Build the frontend package:
   ```bash
   cd ./pywing-plugin-github/js
   npm install
   npm run build
   ```
3. In the test app, install the frontend package from the local folder (or use
   `npm link`) and register the backend in `pywing.toml`.
4. Run `pyw dev` and exercise commands/events from the frontend.
5. Run `pyw build` and verify the plugin works in the packaged app.

Publish the Python backend:

```bash
python -m build
twine upload dist/*
# optional: uv build && uv publish
```

Publish the npm frontend:

```bash
cd js
npm publish --access public
```

Keep the `[project.entry-points."pywing.plugins"]` table in `pyproject.toml`; it is
how pywing tooling discovers the plugin name and backend factory. Keep the
frontend TypeScript package under `js/` so it remains an independent npm artifact.
