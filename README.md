<p align="center">
  <img src="https://raw.githubusercontent.com/r1cardohj/pywing/master/docs/public/logo.svg" width="96" height="96" alt="pywing logo">
</p>

# pywing

[![CI](https://github.com/r1cardohj/pywing/actions/workflows/ci.yml/badge.svg?branch=master)](https://github.com/r1cardohj/pywing/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/pywing.svg)](https://pypi.org/project/pywing/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-blue.svg)](pyproject.toml)
[![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20macOS-lightgrey.svg)](#supported-platforms)

English | [中文](README.zh-CN.md)

pywing is a **pure native Python desktop UI framework for Windows and macOS**. A self-drawn C++ host (`pywing_host`) and native UI engine (`pywing_native`, Metal on macOS, DirectComposition/Win32 on Windows) render real native windows and widgets. Your UI and app logic are 100% Python: `App` renders a `NativeView` built from Python element trees.

The WebView runtime, HTML/JS frontend bridge, and `@command`/IPC layer have been **removed** — there is no Vite, no Node.js requirement for apps, and no `@pywing/api` npm package.

## Features

- **Self-drawn native UI** — C++ host embedding CPython, with hardware-accelerated native rendering and native window chrome.
- **Reactive pure-Python UI** — `NativeView(factory)` builds an `Element` tree; `Signal` and `Binding` update native widget properties directly.
- **Rich widget set in `pywing.ui`** — layouts, buttons, inputs, switches, sliders, selects, modals, toasts, tabs, sidebars, cards, virtual lists, and a stack-based `Router`.
- **Native desktop integration** — window and tray menus (`Menu` / `MenuItem`), system tray (`TrayOptions`), splash screens (`SplashOptions`), multi-window control via `get_window()`, and window background `material` (Liquid Glass / vibrancy on macOS, Acrylic/Mica on Windows).
- **Direct-call Python plugins** — `Plugin` lifecycle hooks plus direct Python method calls; built-ins for dialogs, clipboard, notifications, single-instance, global shortcuts, sandboxed filesystem, SQLite, and a signed updater with a native updater window.
- **Zero-toolchain packaging** — PyPI wheels bundle prebuilt native host and engine binaries with source-hash build stamps; `pyw build` (fastbuild) produces standalone bundles without a local C++ compiler.
- **Native automation & E2E tests** — `pyw automation` CLI and `pywing.testing.launch` drive real native widgets by refs, roles, text, or labels.

## Supported platforms

| Platform | Status | Renderer / notes |
| --- | --- | --- |
| Windows 10/11 (x64) | ✓ Supported | Win32 C++ host + DirectComposition native renderer; `pywing_host.exe` + `pywing_native.dll` |
| macOS 11+ (arm64 / x86_64) | ✓ Supported | AppKit C++ host + Metal native renderer; `pywing_host` + `pywing_native.dylib`; no pyobjc required at runtime |
| Linux | ✗ **Unsupported** | Placeholder package only (`pywing.platforms.linux` has `SUPPORTED = False` and `UNSUPPORTED.md`) |

**Linux is not supported.** `pywing.platforms.linux` is kept only as an explicit unsupported placeholder. `pyw dev` and `pyw build` on Linux fail with an error (`pywing native UI currently supports Windows and macOS (Linux is unsupported)`), and `App.run()` raises `NotSupportedError` there.

## Requirements

- **Python >= 3.12** (3.12+; Windows x64 or macOS arm64/x86_64).
- **uv** (recommended) or **pip** to install `pywing`.
- Apps do **not** need Node.js, npm, a frontend bundler, WebView2 SDK, or pyobjc.
- Building the C++ host/engine from source (only needed for source development, not normal app builds) requires MSVC on Windows (`scripts/build_host.bat`, `scripts/build_native.bat`) or Xcode Command Line Tools `clang++` on macOS (`scripts/build_host.sh`, `scripts/build_native.sh`).

## Quickstart

### 1. Install and scaffold

With `uv` (recommended):

```bash
uv tool install pywing        # or add to a project: uv add pywing
pyw new my-app
cd my-app
pyw dev
```

With pip:

```bash
python -m pip install pywing
pyw new my-app
cd my-app
pyw dev
```

To scaffold into the current directory instead, run `pyw init` (optional `--name TEXT`). Both commands generate a pure Python native project — no `package.json` or frontend build:

- `pywing.toml` (`ui = "native"`, entry `src-pywing/main.py`)
- `src-pywing/main.py` (a ready-to-run native counter with `Signal`, `Switch`, and `Slider`)
- `.gitignore` and version-matched agent skills in `.agents/skills/pywing-skills` and `.claude/skills/pywing-skills`

`pyw dev` runs the native C++ host and restarts the Python app when `.py` or `.toml` files change (`--no-reload` disables this). Pass `--path <dir>` to target a project elsewhere.

### 2. Minimal app in pure Python

Every app is a Python script calling `App(content=NativeView(factory)).run()`:

```python
from pywing import App, Button, Column, NativeView, Row, Signal, Text

count = Signal(0)


def build_counter():
    return Column(
        Text("Counter", font_size=28, font_weight=700),
        Text(count.map(lambda n: f"Count: {n}"), font_size=18, color="#2563eb"),
        Row(
            Button("Increment", on_click=lambda: count.update(lambda n: n + 1)),
            Button("Reset", on_click=lambda: count.set(0), background="#475569"),
            gap=12,
            align="center",
        ),
        gap=16,
        padding=32,
        align="center",
        justify="center",
        width="fill",
        height="fill",
    )


if __name__ == "__main__":
    App(
        title="My Counter",
        width=480,
        height=320,
        content=NativeView(build_counter),
        splash=False,
    ).run()
```

Save as `main.py` and run with `python main.py`, or point `pywing.toml` `[app].entry` at it and run `pyw dev`. If you omit `content`, `App()` creates a default empty `NativeView` (an empty `Column`), and `app.content` holds the configured `NativeView`.

## Core concepts

### `NativeView` and `pywing` vs `pywing.ui`

`NativeView(factory, theme=None)` wraps either a zero-arg callable returning an `Element` tree or an `Element` directly, plus an optional `Theme` (or `Signal`/`Binding` of `Theme`).

Top-level `pywing` exports **only** core primitives (`pywing.__all__` plus `__version__`):

`App`, `Binding`, `Button`, `Column`, `Element`, `For`, `Icon`, `Menu`, `MenuItem`, `NativeView`, `PointerEvent`, `Row`, `Scroll`, `Show`, `Signal`, `SplashOptions`, `Text`, `TextInput`, `Theme`, `TrayOptions`, `VirtualList`, `WindowNotFoundError`, `WindowOptions`, `emit`, `get_window`, `on`, `resources_path`.

New and composite widgets live **only** in `pywing.ui` (`from pywing.ui import Switch, Slider, ...`), including `TextField`, `Checkbox`, `RadioGroup`, `Switch`, `Slider`, `Select`, `ProgressBar`, `Image`, `RichText`, `Modal`, `Toast`, `Router`, `Tabs`, `Card`, `Divider`, `SettingRow`, `SegmentedControl`, `SearchField`, `Sidebar`, plus `KeyEvent` and `ScrollEvent`.

Top-level `pywing` does **not** export `command`, `middleware`, `TypedEvent`, `schema`, `WebView`, `Content`, `Card`, `Switch`, or `Slider`.

### `Signal`, `Binding`, and widget callbacks

`Signal(value)` holds a reactive value (`signal.value`, `signal.get()`, `signal.set(v)`, `signal.update(fn)`). Pass a `Signal` or `Binding` directly to widget properties (`Text`, `Button`, `visible`, `enabled`, etc.) for automatic native updates.

`signal.map(fn)` returns a `Binding` whose `.value` is the transformed value and whose `.subscribe(callback)` returns an unsubscribe function. Combine two signals/bindings with `pywing.ui.signal.combine(a, b, fn)`.

Interactive widgets take Python callbacks directly:

- `Button("Save", on_click=save)` (`on_click` is a zero-arg callable)
- `TextInput(text_signal, on_change=..., on_submit=..., placeholder="...")` (`TextInput` with a `Signal[str]` binds two-way)
- `Switch(enabled, label="Wi-Fi", on_change=...)` — `on_change` receives `bool`
- `Checkbox(checked_signal, label="Remember me", on_change=...)` — `on_change` receives `bool`
- `Slider(volume, min=0, max=100, on_change=...)` — `on_change` receives `float`
- `Select(options, value=choice_signal, on_change=...)` — options are values, `(value, label)` tuples, or `{"value", "label", "enabled"}` dicts
- `Column(..., on_click=..., on_key=..., on_pointer=...)` — `PointerEvent` has `x`, `y`, `button`, `modifiers`, `phase`; `KeyEvent` has `key` (int key code), `modifiers`, `repeat`

Conditional and collection structure widgets reconcile natively when signals change:

```python
from pywing.ui import For, VirtualList
from pywing import Show, Column, Text

# Rebuild/switch branches when `visible_signal` changes
Show(visible_signal, lambda: Text("Visible now"), lambda: Text("Hidden"))

# Keyed list reconciliation and native windowing for long lists
For(items_signal, key=lambda row: row["id"], child=lambda row: Text(row["title"]))
VirtualList(items_signal, item_height=32, child=lambda row: Text(row["title"]), height=240)
```

### Process-wide Python event bus

For decoupled notifications between Python components and plugins (for example global shortcuts or second-instance events), use the thread-safe synchronous `EventBus`:

```python
import pywing
from pywing.events import EventBus, off

unsubscribe = pywing.on("my-event", lambda payload: print("got", payload))
count = pywing.emit("my-event", {"n": 1})  # returns number of handlers notified
unsubscribe()                              # or: off("my-event", handler)

local_bus = EventBus()  # isolated bus instance
```

Callbacks receive a single `payload` argument; exceptions in one handler are logged and isolated from other subscribers.

### Menus, tray, splash, and window control

`Menu(items)` holds `MenuItem` entries (`None` inserts a separator). `MenuItem.action` can be `"show"`, `"hide"`, `"quit"`, or a zero-arg Python callable. `submenu=Menu(...)` nests submenus. `MenuItem.accelerator` is a **display-only** label hint (e.g. `"Ctrl+S"`), not a global or local key binding.

Pass `menu=Menu(...)` to `App` for the window menu bar, and `tray=True` or `tray=TrayOptions(tooltip=..., icon=..., menu=...)` for a tray icon (`TrayOptions.menu` defaults to Show / Hide / Quit). `close_to_tray=True` hides to the tray instead of quitting on window close and enables a tray icon automatically. `splash=True` (the default) shows a native startup splash, or pass `SplashOptions(text=..., subtitle=..., image=..., animation=..., animation_fps=...)` or `splash=False`.

Runtime menu helpers in `pywing.menu_api` (also exported from `pywing.menu`): `set_checked(item_id, checked)`, `set_enabled(item_id, enabled)`, and `popup_menu(items, x=None, y=None)` (returns the selected item id or `None`; `x`/`y` are optional client coordinates passed together).

`get_window()` returns the active native `WindowController`. Most methods accept `window=None` (primary window), a window `int` id (returned by `open`), or a window label `str` (`WindowNotFoundError` on unknown ids/labels):

- Lifecycle & focus: `show`, `hide`, `close(force=False)`, `focus`, `quit`, `minimize`, `maximize`, `restore`, `center`
- New windows: `win_id = get_window().open(label="settings", title="Settings", width=640, height=480, content=NativeView(build_settings))` — `open` takes `content` (`NativeView`) and window options, **not** `url=`
- Properties & geometry: `set_title`/`get_title`, `set_bounds(x=..., y=..., width=..., height=...)`, `get_bounds`, `set_position`, `get_position`, `set_size`, `get_size`, `set_min_size`, `set_max_size`, `set_theme`/`get_theme` (`"system"`, `"light"`, `"dark"`), `set_resizable`, `set_fullscreen`, `set_decorations`, `set_always_on_top`, `set_icon`
- Introspection & capture: `list_windows()`, `get_info()`, `get_label()`, `current_monitor()`, `primary_monitor()`, `available_monitors()`, `screenshot(path)` (saves native PNG)
- Close interception: `set_close_interception(True)` and `resolve_close(request_id, allow)`; close interception is also used by `close_to_tray`
- Window material: `get_window().set_material("glass")` on the native host controller (`"none"`/`None` disables)

Operations raise `RuntimeError` if called before `App.run()` installs a controller.

### Window background `material`

`material` can be set via `App(material=...)` or `pywing.toml` `[app].material` (and changed at runtime with `get_window().set_material(...)`). Accepted values: `"glass"`, `"glass-clear"`, `"vibrancy"` (or `None`/`"none"` for opaque default). Many apps leave backgrounds slightly translucent (e.g. `"#ffffffb8"`) so the blur shows through.

- **macOS:** `"glass"` and `"glass-clear"` use `NSGlassEffectView` (Liquid Glass, styles 0 and 1) on **macOS 26+**, falling back to `NSVisualEffectView` (`NSVisualEffectMaterialUnderWindowBackground`) on older macOS. `"vibrancy"` uses `NSVisualEffectView` with `NSVisualEffectMaterialSidebar`. The content view extends into the titlebar (`FullSizeContentView` with transparent titlebar).
- **Windows:** `"glass"` uses Acrylic blur behind with a medium tint (`0x60FFFFFF`), `"glass-clear"` uses low-tint Acrylic (`0x12FFFFFF`), and `"vibrancy"` requests the Mica system backdrop (`kBackdropMainWindow`) with an Acrylic fallback. On Windows `"glass"` and `"glass-clear"` use the Win32 accent policy rather than Mica.

See `examples/liquid-glass` for a full settings-window demo that switches materials live.

### Plugins: direct Python method calls

Plugins subclass `pywing.plugins.base.Plugin`:

```python
from pywing.plugins.base import Plugin

class GreeterPlugin(Plugin):
    name = "greeter"

    def on_startup(self, ctx) -> bool:   # ctx.app, ctx.base_dir, ctx.services
        # self.services (dialogs, clipboard, notifications, ...) is set here
        return True                    # return False to abort app startup

    def on_window_ready(self, window_id: int) -> None:
        pass

    def on_shutdown(self) -> None:
        pass

    def greet(self, name: str) -> str:
        return f"Hello, {name}!"
```

The base contract has **no `commands()` method** and there is **no `ctx.registry`** or IPC command routing. Call plugin methods directly from your Python code — keep a reference to the instance you pass to `App(plugins=[greeter])`, or find it via `app.plugins.plugins`:

```python
from pywing import App
from pywing.plugins.dialogs import DialogPlugin

dialogs = DialogPlugin()  # factory dialogs() also available
app = App(content=..., plugins=[dialogs])
# Inside a callback (after the app has started):
path = dialogs.open_file(title="Choose a file")
# Or by name among configured/registered plugins:
same = next(p for p in app.plugins.plugins if p.name == "dialogs")
```

`PluginManager` (`app.plugins`) enforces non-empty, unique plugin `name`s (no `:` or `|`), runs `on_startup` hooks in order before the window is created, `on_window_ready` once the UI context is ready, and `on_shutdown` in reverse order on exit. Register extra plugins with `app.register_plugin(p)` before `App.run()`.

#### Built-in plugins in `pywing.toml`

Enable built-ins in `[plugins]` as `name = true` (or `name = false` to disable) or `[plugins.name]` option tables (with optional `enabled = true/false` and `factory = "module:create"` for custom factories):

| Key | Factory / class | Options & Python methods |
| --- | --- | --- |
| `dialogs` | `DialogPlugin` / `dialogs()` | `open_file(...)`, `open_files(...)`, `save_file(...)`, `pick_directory(...)` |
| `clipboard` | `ClipboardPlugin` / `clipboard()` | `read_text()`, `write_text(text)` |
| `notifications` | `NotificationPlugin` / `notifications()` | `send(title, body="")` |
| `single_instance` | `SingleInstancePlugin` / `single_instance(...)` | `app_id`, `on_second_instance` callback, `activate` (`True` by default); emits `"second-instance"` |
| `global_shortcut` | `GlobalShortcutPlugin` / `global_shortcut(...)` | `shortcuts` list; `register(accelerator)`, `unregister(accelerator)`, `unregister_all()`, `is_registered(accelerator)`; emits `"global-shortcut"` |
| `fs` | `FsPlugin` / `fs(...)` | `roots` (required existing dirs), `read`/`write`/`create_dirs`/`delete` flags, `max_file_bytes`, `max_entries`; `read_text`, `write_text`, `read_dir`, `stat`, `exists`, `mkdir`, `delete` (experimental, sandboxed) |
| `updater` | `UpdaterPlugin` / `updater(...)` | `public_key`, `url` (feed URL), `channel`, `auto_check`, `check_interval_hours`, `timeout`, `language` (`cryptography` needed for signing) |
| `sqlite` | `SqlitePlugin` / `sqlite(...)` | `path` or `app_id`/`filename`, `foreign_keys`, `wal`; `query`, `query_one`, `scalar`, `execute`, `executemany`, `executescript`, `transaction`, `open`, `close` |

Third-party / local plugins in `pywing.toml`:

- `name = true` resolves an installed package via the `pywing.plugins` entry-point group, or the `pywing_plugin_<name>:create` module convention. Package metadata `Requires-Dist: pywing...` constraints are enforced when present.
- `[plugins.name]` with `factory = "plugins.name:create"` loads any local `module:function` factory (remaining keys are passed as keyword arguments to the factory).

Scaffold plugins with the CLI:

- `pyw plugin new my_tool` — creates `src-pywing/plugins/my_tool.py` (with `MyToolPlugin` and `create()`) and appends `[plugins.my_tool] factory = "plugins.my_tool:create"` to `pywing.toml`.
- `pyw plugin new my_tool --package` — creates a standalone pip-installable `pywing-plugin-my-tool` directory with `pyproject.toml` using `[project.entry-points."pywing.plugins"]`; `pip install -e .` it and add `my_tool = true` under `[plugins]`.
- `pyw plugin list [--json]` — lists built-ins and configured plugins.

#### Global shortcuts and single instance

```python
import pywing
from pywing.plugins.global_shortcut import GlobalShortcutPlugin
from pywing.plugins.single_instance import SingleInstancePlugin

gs = GlobalShortcutPlugin(shortcuts=["Ctrl+Shift+P"])
si = SingleInstancePlugin(on_second_instance=lambda payload: print("second launch", payload))

app = App(content=..., plugins=[gs, si])

# In callbacks, after startup:
gs.register("Ctrl+Alt+K")
pywing.on("global-shortcut", lambda payload: print("shortcut:", payload))
# payload carries accelerator state ("Pressed"/"Released") details
pywing.on("second-instance", lambda payload: print("activated by second instance", payload))
```

#### Updater (native window only)

`UpdaterPlugin` uses a **native `NativeView` updater window** on both Windows and macOS — there is no web updater page and no `pywing://` scheme.

```toml
[plugins.updater]
public_key = "..."   # from: pyw update-keygen
url = "https://github.com/OWNER/REPO/releases/latest/download/update-stable.json"
channel = "stable"
auto_check = false
```

Or pass `UpdaterPlugin(public_key=..., url=...)` directly to `App(plugins=[...])`. Keep a reference to the plugin and call Python methods:

```python
# Open the native updater window (reuses/focuses it if already open):
updater.open_window(auto_check=True)

# Or drive updates yourself from custom UI / menu callbacks:
state = updater.info()                 # current status dict
updater.check(user_initiated=True)     # fetch & verify feed
updater.download()                     # download installer/artifact
updater.install()                      # install & relaunch flow
updater.cancel_download()
updater.skip_version()
```

State snapshots (`updater.info()` / `_public_state()`) are pushed into the native window's Signals and also published on the Python event bus as `"updater-event"` (`pywing.on("updater-event", handler)`). Build installers/artifacts with `pyw build --bundle installer` (Windows, requires Inno Setup 6 `ISCC.exe`) or `pyw build --bundle dmg`/`zip`/`app` (macOS), sign update feeds with keys from `pyw update-keygen [--out-dir DIR]`, and publish to GitHub Releases atomically with `pyw update-publish` (`--repo OWNER/REPO`, `--dry-run`, `--draft`, `--prerelease`, etc.). Installed apps only auto-update from signed, verified release bundles.

### External URLs

Open links in the OS default browser with `pywing.shell`:

```python
from pywing.shell import open_external_url

ok = open_external_url("https://example.com")   # True on launch success
```

Only `http`, `https`, and `mailto` schemes are allowed; anything else returns `False`. The `pywing://` custom scheme handler, `protocol.py`, `security.py`, `SecurityPolicy`, and `[security].remote_origins` have been removed.

## `pywing.toml` configuration

`pywing.toml` is read by `pyw dev`, `pyw build`, `pyw doctor`, and `App(base_dir=...)` (to fill default `title`, `width`, `height`, `material`, and plugins). `ui` defaults to `"native"` and must be `"native"` (`ui = "web"` raises a configuration error). Unknown keys in `[app]` or `[build]` emit warnings.

### `[app]`

| Key | Default | Description |
| --- | --- | --- |
| `name` | project folder name | Application/package name |
| `entry` | `"src-pywing/main.py"` | Python entry script (relative to project root) |
| `title` | `[app].name` | Default window title (`App(title=...)` overrides) |
| `width` | `960` | Default window width (100–10000 px) |
| `height` | `640` | Default window height (100–10000 px) |
| `ui` | `"native"` | Must be `"native"` (only supported UI mode) |
| `material` | unset | Default window material (`"glass"`, `"glass-clear"`, `"vibrancy"`) |
| `bundle_id` | unset | macOS bundle identifier (`CFBundleIdentifier`) |

Removed keys that are no longer read: `url`, `frontend_dir`, `frontend_dist`, `dev_url`, `before_dev_command`, `before_build_command`, and the `[security]` table. `icon` is not an `[app]` field; set icons with `[build].icon` (bundled app icon) or `WindowOptions.icon` / `Menu` / `TrayOptions.icon` for runtime windows and tray.

### `[build]`

| Key | Default | Description |
| --- | --- | --- |
| `output` | `"dist"` | Output directory for bundles and fastbuild artifacts |
| `bundle` | `"dir"` | Bundle format: `"dir"`, `"app"`, `"dmg"`, `"zip"`, `"installer"` |
| `artifact_name` | project name | Base name for produced artifacts |
| `icon` | bundled default | App icon path |
| `files` | `()` | Extra files/globs copied into the bundle |
| `extra_resources` | `()` | Extra resource entries (available via `pywing.resources_path()`) |
| `include_packages` / `exclude_packages` | `()` | Python packages to force-include / exclude |
| `extras` | `()` | Extra package groups for fastbuild |
| `hookspath` / `runtime_hooks` | `()` | Extra PyInstaller-style hook paths and Python startup hooks |
| `precompile` | `true` | Precompile Python sources during packaging |
| `bytecode_only` | `true` | Ship `.pyc` bytecode only (no `.py` sources) when precompiling |
| `prune_stdlib` | `true` | Prune unused standard-library modules via static import graph |
| `include_stdlib` / `exclude_stdlib` | `()` | Force-include / force-exclude stdlib modules |
| `prune_pywin32` | `true` | Prune unused pywin32 modules on Windows |
| `after_pack` / `after_sign` | `()` | Hook commands after packing / after signing |
| `publisher` | unset | Company/publisher metadata for Windows exe and installer |
| `sign` | `true` | Enable macOS code signing |
| `signing_identity` | ad-hoc if unset | Identity string, e.g. `"Developer ID Application: Name (TEAMID)"` |
| `hardened_runtime` | `true` for named identity, else `false` | macOS hardened runtime |
| `entitlements` | unset | Path to macOS entitlements plist |
| `notarize` | `false` | Submit signed macOS bundles to Apple notarization |
| `notarize_keychain_profile` | unset | `notarytool` keychain profile name |

`[plugins]` holds plugin enable flags and option tables as described above. `pyw update-publish` also reads `[plugins.updater]` options (`url`, `public_key`, `version`, etc.) to resolve the release version and feed URLs.

## Packaging (`pyw build`)

`pyw build` packages your app with fastbuild into a pruned, standalone Python runtime plus your Python UI code and the C++ native host/engine. No local C++ toolchain or frontend build runs.

```bash
pyw build                              # uses [build].bundle (default: "dir")
pyw build --bundle app                 # macOS .app bundle
pyw build --bundle dmg                 # macOS disk image
pyw build --bundle zip                 # macOS or Windows zip archive
pyw build --bundle installer           # Windows Inno Setup installer (needs Inno Setup 6)
pyw build --console                    # attach console on Windows / macOS .app
pyw build --no-sign                    # skip macOS signing and notarization
```

Options:

- `--path DIRECTORY` — project directory containing `pywing.toml`.
- `--bundle [dir|app|dmg|zip|installer]` — overrides `[build].bundle`. `app` and `dmg` are macOS-only; `installer` is Windows-only; `dir` (portable folder) and `zip` work on both Windows and macOS.
- `--console / --no-console` — attach a console window (`no-console` by default; applies to Windows and macOS `.app` bundles).
- `--no-sign` — skips macOS code signing and notarization for `.app`/`.dmg`/`.zip`. With `sign = true` and no `signing_identity`, pywing uses ad-hoc signing on macOS. Passing `--no-sign` also disables notarization.
- `--skip-frontend` — **compatibility no-op** kept for scripts that still pass it; native apps never run a frontend build.

## CLI summary

- `pyw new NAME [--path DIR]` — create a subdirectory `NAME` (or inside `DIR`) with the pure native Python scaffold.
- `pyw init [--name TEXT]` — scaffold into the current directory (run from the target folder). Refuses conflicting files and merges `.gitignore`.
- `pyw dev [--path DIR] [--reload/--no-reload]` — run the C++ native host in dev mode with Python auto-restart on `.py`/`.toml` changes (`reload` on by default). Rebuilds stale/missing local host binaries in source checkouts.
- `pyw build ...` — fastbuild packaging (see above).
- `pyw plugin list [--path DIR] [--json]` / `pyw plugin new NAME [--package] [--path DIR]` — inspect or scaffold plugins.
- `pyw automation ...` — drive running native apps (see below).
- `pyw doctor [--path DIR] [--json]` — read-only checks for OS platform, Python/pip/uv, C++ native host (`pywing_host`/`pywing_host.exe`), native engine library (`pywing_native.dylib`/`pywing_native.dll`), local/prebuilt freshness stamps, build config, and plugin configuration. It does **not** check WebView2 Runtime, Node/npm, or Linux GTK packages.
- `pyw skills`, `pyw skills list`, `pyw skills get NAME` (e.g. `development`, `testing`, `automation`), `pyw skills install [PATH]` — list or print version-matched agent guides, or install the `pywing-skills` stub into `.agents` and `.claude` directories (`pyw new`/`pyw init` install it automatically).
- `pyw update-keygen [--out-dir DIR] [--force]` — generate an Ed25519 key pair (`pywing-update.key` / `pywing-update.pub`, default `~/.pywing/keys`).
- `pyw update-publish ...` — publish signed update manifests and installers to a GitHub Release atomically (`--repo`, `--tag`, `--version`, `--dist-dir`, `--platform`, `--draft`, `--prerelease`, `--dry-run`, `--token`, etc.).

`pyw types` and the `--ts`/`--js` scaffold flags have been **removed**.

## Native testing and automation

### Live CLI automation (`pyw automation`)

Automation runs through `AutomationPlugin`, enabled automatically under `pyw dev` (`PYWING_DEV=1`) or `PYWING_AUTOMATION=1` (also `App(plugins=[AutomationPlugin()])`); `PYWING_AUTOMATION=0` forces it off. Packaged apps only listen when explicitly opted in. It binds only to `127.0.0.1` with a per-launch random token and discovery files under `~/.pywing/automation/` (`PYWING_AUTOMATION_HOME` overrides).

Subcommands: `list [--json]`, `open` (attach `--session`), `windows`, `snapshot` (`-i/--interactive`, `--full`, `--json`), `click`, `press`, `fill SELECTOR TEXT...`, `key`, `type`, `text`, `screenshot OUT`, `close` (detach session). Most accept `--pid`, `--window`, `--session`, `--timeout`; action commands accept `--settle` to wait for UI settle and print the diff since the last snapshot. `close` detaches the automation session — the app keeps running (use `get_window().close()` inside the app or terminate a test-launched app to close it).

Selectors are **native**, not browser DOM/CSS selectors. The native automation driver resolves:

- Refs from `snapshot`: `@e1` (or `e1`)
- `role=<role>` (for example `role=button`)
- `text=<text>` (text/value match)
- Plain visible label text (e.g. `"Increment"`)

There is **no `eval` subcommand** (arbitrary JS evaluation is gone with the WebView runtime).

```bash
pyw automation list
pyw automation snapshot -i --pid <PID>
pyw automation click "Increment" --pid <PID> --settle
pyw automation screenshot /tmp/counter.png --pid <PID>
```

### Python E2E tests (`pywing.testing`)

`pywing.testing` exports `launch`, `E2ESession`, and `E2ETimeoutError` (`MockRuntime`, `InvokeError`, and `mock_runtime` are removed):

```python
from pywing.testing import launch

def test_counter_increments():
    with launch("examples/native-counter") as app:
        # target may be a project dir, pywing.toml, or entry .py script
        app.click("Increment")
        value = app.wait_for("Count", text="1", timeout=10.0)
        assert "1" in value
        app.screenshot("counter-after.png")
```

`launch(target=None, *, executable=None, manage_process=True, python=None, args=None, cwd=None, window=None, env=None, session="e2e", startup_timeout=45.0, command_timeout=20.0, screenshot_on_failure=True, screenshots_dir=None)` starts the app in an isolated child process with isolated `PYWING_AUTOMATION_HOME` (or launches a built `executable`). `E2ESession` methods include:

- `windows()`, `snapshot(interactive=False, full=False)`, `find_ref(text)` (returns the leading `@e...` ref of a matching line)
- `click(selector)`, `press(selector)`, `hover(...)`, `wheel(...)`, `drag(...)` (`settle=True` returns the UI diff string)
- `fill(selector, value)`, `key(*keys, selector=None)`, `type_text(text)`, `text(selector)`
- `wait_for(selector, text=None, timeout=10.0, poll=0.2)` — polls until text/value matches or raises `E2ETimeoutError`
- `screenshot(path)`, `logs_tail(max_chars=4000)`, `start()`, `close()`, plus `process`, `pid`, `temp_dir`, `log_path` properties

On test failure inside `with launch(...)`, failure context (snapshot and log tail notes) and a screenshot are captured automatically. Neither `eval` nor `wait_until` exists on `E2ESession`.

## Examples

All examples in this repository are pure native Python apps (`pyw dev examples/<name>` or `pyw dev --path examples/<name>`):

| Directory | Highlights |
| --- | --- |
| [`examples/native-counter`](examples/native-counter) | Minimal `Signal` + `Button` flex counter |
| [`examples/native-greeting`](examples/native-greeting) | Greeting app starter layout |
| [`examples/native-gallery`](examples/native-gallery) | Gallery of native widgets and layouts |
| [`examples/native-polls`](examples/native-polls) | Multi-page polls app (`pages.py`, `store.py`, `widgets.py`) |
| [`examples/native-primitives`](examples/native-primitives) | Native primitives, assets, and overlay tab |
| [`examples/native-showcase`](examples/native-showcase) | Broad showcase of `pywing.ui` components |
| [`examples/liquid-glass`](examples/liquid-glass) | macOS System Settings style window with live `material` switching (`glass`, `glass-clear`, `vibrancy`) |

The legacy `hello`, `react-demo`, `vue-demo`, `webview-host`, `window-demo`, `monitor-demo`, and `*-demo` WebView examples have been removed.

## Development from source

Clone the repository and use `uv` (or an editable venv):

```bash
uv sync
```

### Prebuilt native binaries and build stamps

`uv build` builds a **pure Python wheel** that bundles the prebuilt C++ host and native UI engine binaries:

- Windows: `pywing_host.exe` and `pywing_native.dll` (`src/pywing/platforms/win/bin/`)
- macOS: `pywing_host` and `pywing_native.dylib` (`src/pywing/platforms/mac/bin/`)

Native binaries embed a source-hash build stamp (`pywing-build:...`, written via `scripts/write_build_stamp.py` into `pywing_build_stamp.h`) computed from `native/include`, `native/ui`, `native/host`, `native/pywing_ui.cpp`, `native/pywing_native.cpp`, `src/pywing/ui/protocol.py`, and the native build scripts. At runtime `HostUiContext` checks binary protocol version and source stamps and raises `NativeUiError` with rebuild instructions on mismatch or stale binaries.

Verify or rebuild committed prebuilts with `scripts/native_prebuilt_check.py`:

```bash
python scripts/native_prebuilt_check.py verify   # strict source-stamp verification (used by CI)
python scripts/native_prebuilt_check.py build    # rebuild host + native UI shim via official scripts
```

`.github/workflows/native-prebuilt.yml` runs strict stamp verification on PRs touching native sources and supports `workflow_dispatch` with `commit_prebuilt=true` to build on Windows/macOS runners and commit refreshed binaries. `publish.yml` verifies prebuilt stamps before publishing wheels to PyPI (PyPI wheel only — npm publishing is gone).

### Rebuilding C++ binaries locally

```bash
# macOS (clang++ + Xcode Command Line Tools)
scripts/build_native.sh      # builds universal2 dylib (override ARCHS="arm64" for native arch only)
scripts/build_host.sh src/pywing/platforms/mac/bin/pywing_host

# Windows (run in "x64 Native Tools Command Prompt for VS", MSVC cl)
scripts\build_native.bat
scripts\build_host.bat
```

`pyw dev` auto-rebuilds missing or source-stale local `pywing_host` binaries in a source checkout, and `pyw doctor` reports local host and packaged prebuilt freshness.

### Running tests

```bash
# Python test suite (unit/integration tests under tests/)
python -m pytest -q

# Headless C++ native UI engine tests (compiles native/tests/ui_engine_test.cpp with c++/clang++/MSVC)
python scripts/test_native_engine.py
```

Python dev extras (`pytest`, `psutil`, `ruff`, `ty`, `cryptography`) are in the `dev` dependency group (`uv sync` installs them). Agent guides are bundled in `src/pywing/skills/` and served by `pyw skills`.

## Migration from 0.1.x

0.2.0 removes WebView rendering, `@command`/`invoke` IPC, `pyw types`, `@pywing/api`, `MockRuntime`, `pywing://` custom schemes, and Linux support, and introduces `NativeView` + `pywing.ui` widgets, direct Python plugin calls, and native-only packaging. See the step-by-step [0.2.0 migration guide and breaking changes](CHANGELOG.md#020---unreleased) in `CHANGELOG.md`.

## Documentation

- [Quickstart & native concepts](docs/index.md) (English) · [快速开始与原生概念](docs/zh/index.md)（中文）
- [API reference](docs/api.md) (English) · [API 参考](docs/zh/api.md)（中文）
- [Release notes & migration guide](CHANGELOG.md)
- Docs site source lives in [`docs/`](docs/) (`cd docs && npm install && npm run docs:build` or `npm run dev`). The docs site itself is built with VitePress; pywing apps do not use Vite or WebViews.
