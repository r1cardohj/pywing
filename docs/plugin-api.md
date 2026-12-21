# Plugin API reference

English | [中文](/zh/plugin-api)

This page is the plugin interface reference. For scaffolding, packaging, and
publishing, see [Writing plugins](/plugins). Stability labels follow the
[0.1 API stability contract](/api-stability).

## Base class

```python
from pywing.plugins.base import Plugin, PluginContext

class MyPlugin(Plugin):
    name = "my_plugin"

    def commands(self) -> dict:
        return {"ping": self.ping}

    def ping(self, value: str = "") -> str:
        return f"pong:{value}" if value else "pong"

def create(**options) -> Plugin:
    return MyPlugin(**options)
```

`name` must be a non-empty string and must not contain `:` or `|`. Commands
are registered as `plugin:<name>|<command>`.

`create(**options) -> Plugin` is the factory convention. Options come from
`[plugins.<name>]` after pywing consumes `enabled` and `factory`.

## Lifecycle hooks

| Hook | When | Stable behavior |
| --- | --- | --- |
| `on_startup(ctx)` | Before the first window is created | Return `False` to abort startup without creating a window. Plugins that already started are shut down in reverse order. |
| `on_window_ready(window_id)` | After a window WebView is attached and the bridge is injected | Exceptions are logged and do not break the window. |
| `on_shutdown()` | When the event loop exits | Called in reverse registration order. Exceptions do not skip remaining plugins. |

Hooks are optional. `Plugin.on_startup()` stores `ctx.services` on
`self._services`. If you override `on_startup()` and then use
`self.services`, call `super().on_startup(ctx)` first (or assign from
`ctx.services`). The 0.1 contract lists `PluginContext.services` as stable.

`PluginContext` fields:

| Field | Stability | Meaning |
| --- | --- | --- |
| `base_dir` | Stable | Project root |
| `services` | Stable | Platform capability services |
| `app` | Experimental | `App` instance |
| `registry` | Internal / experimental | Command registry |

`PluginManager` is internal.

## Platform services

`self.services` (after startup) exposes:

| Service | Methods | Stability |
| --- | --- | --- |
| `dialogs` | `open_file`, `open_files`, `save_file`, `pick_directory` | Stable |
| `clipboard` | `read_text`, `write_text` | Stable |
| `notifications` | `send` | Stable |
| `single_instance` | `acquire`, `release` | Stable |
| `global_shortcut` | register / unregister helpers | Experimental |

A service may be `None` when the backend cannot provide it. Raise
`pywing.platforms.capabilities.NotSupportedError` rather than importing OS
modules from plugin code.

## Configuration and resolution

```toml
[plugins]
clipboard = true
dialogs = false

[plugins.single_instance]
app_id = "com.example.app"
activate = true

[plugins.my_tool]
factory = "plugins.my_tool:create"
```

Resolution order for a configured name:

1. Explicit `factory = "module:attribute"`
2. Built-in plugin of that name
3. `pywing.plugins` entry point
4. `pywing_plugin_<name>:create` module convention

Development, `pyw plugin list`, `pyw doctor`, and fastbuild share this
resolution. Disabled plugins (`false` or `enabled = false`) are not loaded.

The plugin package's `pywing` requirement is its compatibility declaration.
When metadata is present, an incompatible range raises
`PluginCompatibilityError` before import. Missing metadata means unverified,
not incompatible.

| Error | Meaning |
| --- | --- |
| `PluginNotFoundError` | No builtin, entry point, convention module, or factory target |
| `PluginCompatibilityError` | Declared pywing range is invalid or excludes this version |
| `PluginFactoryError` | Factory missing, not callable, raised, or did not return a `Plugin` |
| `TypeError` | Options do not match the factory signature |
| `NotSupportedError` | Plugin or capability is unavailable on this platform |

These errors live in `pywing.plugins.config`, except `NotSupportedError`.

## Built-in plugins

Enable a builtin by name. Fresh scaffolds leave them unconfigured.

| Plugin | Frontend (`@pywing/api`) | Notes |
| --- | --- | --- |
| `dialogs` | `dialogs.openFile`, `openFiles`, `saveFile`, `pickDirectory` | Stable |
| `clipboard` | `clipboard.readText`, `writeText` | Stable |
| `notifications` | `notifications.send` | Stable |
| `single_instance` | event `second-instance` | Stable. Options: `app_id`, `activate` |
| `global_shortcut` | `plugins.globalShortcut` | Experimental |
| `config` | — | Experimental / internal |

```ts
import { clipboard, dialogs, notifications, whenBridgeReady } from "@pywing/api";

await whenBridgeReady();
await clipboard.writeText("copied");
const path = await dialogs.openFile({
  title: "Open",
  filters: [{ name: "Text", extensions: ["txt"] }],
});
await notifications.send({ title: "pywing", body: path ?? "cancelled" });
```

`FileFilter` is `{ name, extensions }`. `DialogOptions` accepts `title`,
`defaultPath`, and `filters`. `DirectoryOptions` accepts `title` and
`defaultPath`. `NotificationOptions` accepts `title` and `body`.
`notifications.send` also accepts a string body.

## Frontend helpers

```ts
import {
  plugin,
  listPlugins,
  isPluginAvailable,
  invoke,
} from "@pywing/api";

await invoke("plugin:my_tool|ping", { value: "hi" });

const myTool = plugin<{ ping(args?: { value?: string }): Promise<string> }>(
  "my_tool"
);
await myTool.ping({ value: "hi" });
await myTool.isAvailable();
await listPlugins();
await isPluginAvailable("my_tool");
```

`plugin(name)` returns a proxy whose methods invoke
`plugin:<name>|<command>`. `isAvailable()` reports whether that plugin is
loaded. `plugins` is the aggregate namespace; its `globalShortcut` member
stays experimental.

## Discovery commands

Use [`pyw plugin new`](/cli#pyw-plugin-new) and
[`pyw plugin list`](/cli#pyw-plugin-list). Package plugins declare:

```toml
[project.entry-points."pywing.plugins"]
github = "pywing_plugin_github:create"
```
