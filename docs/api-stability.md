# 0.1 API stability contract

[中文](/zh/api-stability)

::: tip 0.1 stability contract
This page defines the API boundary frozen at `0.1.0` (originally tracked in
[issue #19](https://github.com/r1cardohj/pywing/issues/19)). The compatibility
promise for Stable interfaces is in effect from final `0.1.0`; `0.0.x` releases
and `0.1.0rc1` were prereleases.
:::

pywing intentionally freezes a **small, useful core**. Advanced window,
multi-window, and platform-specific capabilities remain experimental until
their behavior and test coverage justify a compatibility promise.

## Stability levels

| Level | Compatibility rule |
| --- | --- |
| **Stable** | In `0.1.x`, no removal, renaming, required-parameter changes, return-shape changes, or incompatible default changes. New optional parameters and additive APIs are allowed. |
| **Experimental** | Usable, but may change in a minor release with release notes. Experimental contracts do not break in `0.1.x` patch releases. |
| **Internal** | May change at any time. Not supported for application or plugin authors. |

Error message text and human-readable CLI formatting are not stable contracts.
Machine-readable error codes and documented JSON schemas are. Security fixes
may tighten behavior when necessary, with an explicit release note.

## Naming and namespaces

- Public Python APIs use `snake_case`.
- Public TypeScript inputs and outputs use `camelCase`; the bridge adapts them
  to internal snake_case IPC fields.
- Application command names are non-empty strings. `plugin:`, `window_*`, and
  `__pywing_*` are reserved for framework use.
- `plugin:<plugin-name>|<command-name>` is the stable plugin command format.
- Runtime event names beginning with `pywing-` are reserved.

## Python API

### Application and resources

The stable application surface is:

```python
App(
    base_dir=...,
    debug=False,
    title=None,
    width=None,
    height=None,
    url=None,
    menu=None,
    plugins=None,
)
app.register_plugin(plugin)
app.run()
```

Also stable:

- `pywing.__version__`
- `pywing.Menu`, `MenuItem`, including separators, submenus, `show`/`hide`/`quit`
  actions, and zero-argument callbacks
- `pywing.resources_path()`
- `pywing.project.resolve_app_root()`
- `pywing.WindowNotFoundError`

`App(registry=...)`, `App.run(host_factory=...)`, `App.prepare()`, and mutable
attributes such as `app.router`, `app.registry`, and `app.options` are internal.

### Commands and events

Stable imports:

```python
from pywing import command, emit
```

Both `@command` and `@command(name="...")` support synchronous and asynchronous
handlers. Command arguments are objects bound to named Python parameters;
unknown or missing required arguments are errors. Results and event payloads
have a documented JSON data model; implicit string conversion is not part of
the stable contract.

```python
emit(event, payload=None, *, window=None) -> bool
```

Events are best-effort, non-persistent, and are not replayed. `emit()` returns
`False` when no host is attached or delivery fails. The `hwnd=` alias is not
part of the stable contract. Cross-thread global event ordering is not guaranteed.

`CommandRegistry.register()`, `get()`, and `names()` are stable for testing and
advanced application assembly. `get_global_registry()`, `prepare_command()`,
`call_command()`, and `run_command()` are internal.

### Current-window control

`pywing.get_window()` is stable. The stable `WindowController` methods are:

- `show`, `hide`, `close`, `focus`, `quit`
- `get_title`, `set_title`
- `get_bounds`, `set_bounds`
- `get_position`, `set_position`
- `get_size`, `set_size`
- `minimize`, `maximize`, `restore`
- `is_visible`, `is_focused`, `is_minimized`, `is_maximized`
- `set_fullscreen`, `is_fullscreen`

A window reference is `None` for the primary window, an integer window ID, or a
string label. IDs are opaque and valid only for the current application run;
they must not be treated as native handles or persisted.

Other window methods, including multi-window operations, monitors, runtime
theme/icon changes, decorations, resizability, always-on-top, centering, and
min/max sizes, are experimental.

### Plugins

Stable:

- `Plugin.name`, `commands()`, `on_startup()`, `on_window_ready()`, and
  `on_shutdown()`
- Startup abort when `on_startup()` returns `False`
- Reverse-order plugin shutdown
- `PluginContext.base_dir` and `PluginContext.services`
- The `dialogs`, `clipboard`, `notifications`, and `single_instance` services
- `NotSupportedError`
- `PluginNotFoundError`, `PluginCompatibilityError`, and `PluginFactoryError`
  from `pywing.plugins.config`
- The `pywing.plugins` entry-point group and `create(**options) -> Plugin`
  factory convention
- Built-in `clipboard`, `dialogs`, `notifications`, and `single_instance` plugins

`Plugin.on_startup()` stores `PluginContext.services` on the plugin. Overrides
that use `self.services` must call `super().on_startup(ctx)` first.
`PluginContext.app`, `PluginContext.registry`, `PluginManager`, and the `config`
and `global_shortcut` built-ins are experimental or internal as applicable.

### Python testing

Stable for application tests:

- `MockRuntime` as a context manager
- `invoke()`, `events`, `take_events()`, `clear_events()`, and `listen()`
- `InvokeError` and its exception message

Raw IPC envelopes, `replies`, `dispatch()`, `handle_message()`,
`host_factory()`, and the `mock_runtime()` convenience alias are experimental
or internal.

## TypeScript API

### Core

Stable exports from `@pywing/api`:

- `invoke`, `listen`, `isBridgeAvailable`, `whenBridgeReady`
- `InvokeError`
- `getCurrentWindow`
- `plugin`, `listPlugins`, `isPluginAvailable`
- `dialogs`, `clipboard`, `notifications`
- `plugins` as the aggregate namespace; its `globalShortcut` member remains
  experimental
- `Point`, `Size`, `Bounds`, `Theme`, `PywingEvent`, `Unlisten`
- `Plugin`, `PluginCommands`, `PluginHandle`
- `FileFilter`, `DialogOptions`, `DirectoryOptions`, `NotificationOptions`

For no-bundler applications, only the equivalent core `window.pywing.invoke`,
`listen`, and `plugin` surface is stable. The complete raw `PywingBridge`,
`WindowBridgeApi`, and `PluginsBridgeApi` structures are internal.

`listen()` returns an idempotent unsubscribe function. `whenBridgeReady()`
resolves immediately when a compatible bridge exists and rejects on timeout,
version incompatibility, or in an unsupported environment. The Python and npm
packages are released in lockstep: their normalized package versions must match
exactly, and the bridge protocol version must be supported. Compatibility is
checked before the first bridge command is sent.

### Current-window control

The stable `WindowHandle` methods mirror the stable Python surface:

- `show`, `hide`, `close`, `focus`
- `getTitle`, `setTitle`
- `getBounds`, `setBounds`
- `getPosition`, `setPosition`
- `getSize`, `setSize`
- `minimize`, `maximize`, `restore`
- `isVisible`, `isFocused`, `isMinimized`, `isMaximized`
- `setFullscreen`, `isFullscreen`

`openWindow`, `listWindows`, `WindowInfo`, `OpenWindowOptions`, `Monitor`,
`Rect`, advanced window chrome, and monitor methods are experimental. A future
stable multi-window contract requires a deliberate handle and targeting model.

### Errors

`invoke()` resolves with the command result and rejects with `InvokeError`.
The stable error shape is:

```ts
class InvokeError extends Error {
  code: string;
  details?: unknown;
}
```

Stable codes are `bridge_unavailable`, `command_not_found`, `invalid_arguments`,
`not_supported`, `version_mismatch`, `timeout`, and `internal_error`. Python
tracebacks are diagnostic data, not a production API contract, and are
omitted from IPC replies unless `App(debug=True)`. A
`version_mismatch` error includes the actual and expected package/protocol
versions in `details`; `timeout` means the bridge did not become ready, not that
the installed versions are incompatible.

### Frontend mocks

Stable exports from `@pywing/api/mocks`:

- `mockInvoke()` and `uninstallMockInvoke()`
- The returned `emit()` and `uninstall()` functions
- `MockInvokeHandler`, `MockInvokeHelpers`, `MockInvokeOptions`,
  `MockInvokeHandle`, and `shouldMockEvents`

`installMockInvoke` and `clearMocks` are compatibility aliases and are not part
of the stable contract.

## CLI and configuration

Stable command names and their primary options:

- `pyw init`
- `pyw new`
- `pyw dev`
- `pyw build`
- `pyw plugin new`
- `pyw plugin list`
- `pyw doctor`

Success exits with status 0 and failure with a nonzero status. Documented
`--json` schemas are stable; additive fields are allowed. Human-readable output
is not a parsing interface.

Stable `[app]` keys: `name`, `entry`, `title`, `width`, `height`, `url`, and
`bundle_id`.

Stable `[build]` keys: `output`, `frontend_dir`, `frontend_dist`, `dev_url`,
`before_dev_command`, `before_build_command`, `bundle`, `publisher`, `files`,
`extra_resources`, `sign`, `signing_identity`, `hardened_runtime`,
`entitlements`, `notarize`, and `notarize_keychain_profile`.

Stable bundle values are `dir`, `app`, `dmg`, `zip`, and `installer`, subject to
the documented platform matrix. `[plugins]`, `[plugins.<name>]`, `enabled`, and
`factory` are stable; other plugin keys belong to that plugin's own contract.

Legacy frontend keys under `[app]` and advanced fastbuild pruning, hooks,
post-processing, artifact naming, and bytecode options are experimental.

## Explicitly experimental or internal

- `WindowOptions`, `TrayOptions`, `SplashOptions`, and `AppWindowConfig`
- `App(close_to_tray=..., tray=..., splash=..., background=...)`
- Multi-window APIs, advanced window chrome, monitors, and `globalShortcut`
- Raw `window_*` and `__pywing_*` command names
- `IpcRouter`, `AsyncRuntime`, `PluginManager`, host factories, and platform
  backend implementations
- `frontend_url` and `PYWING_INDEX_URL` as top-level `pywing` exports; their
  internal module implementations remain usable by the framework

## Examples

The application template and primary Quickstart use only stable public APIs.
Examples that demonstrate experimental APIs are explicitly identified:

- `examples/hello`: tray, splash, background, and multi-window APIs
- `examples/window-demo`: multi-window, advanced window chrome, monitors, and splash
- `examples/monitor-demo`: monitor APIs and splash
- `examples/global-shortcut-demo`: `globalShortcut`
- `examples/plugin-demo`, `examples/plugins-demo`, `examples/react-demo`, and
  `examples/vue-demo`: experimental splash/background options in addition to
  their primary demonstrated APIs

These examples are supported demonstrations of their named features, but their
experimental portions are not compatibility examples for application authors.

## Contract tests

`tests/test_public_api_contract.py` and
`packages/api/test/public-api.test.mjs` guard the export inventory and its
stability classification. Behavioral conformance is completed by the dedicated
version, configuration, plugin, IPC, security, and end-to-end issues rather than
by this documentation issue alone.
