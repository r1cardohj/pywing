# Quickstart

[English](/) | [中文](/zh/) · [API reference](/api)

pywing is a **pure native Python desktop UI framework for Windows and macOS**. Apps render self-drawn native widgets through a C++ host (`pywing_host`) and native UI engine (`pywing_native`, Metal on macOS and DirectComposition/Win32 on Windows). You write Python for both the interface (`NativeView` and `pywing.ui` elements) and the application logic (`App`).

There is **no WebView runtime**, no HTML/JS frontend bridge, and no `@command`/IPC layer. `@pywing/api`, `bridge.js`, `pyw types`, and the `pywing://` custom scheme have been removed. (The pywing documentation website itself is built with VitePress, which is unrelated to how pywing apps render.)

## Supported platforms

| Platform | Status | Notes |
| --- | --- | --- |
| Windows 10/11 (x64) | ✓ Supported | `pywing_host.exe` + `pywing_native.dll`; Win32 host with DirectComposition renderer |
| macOS 11+ (arm64 / x86_64) | ✓ Supported | `pywing_host` + `pywing_native.dylib`; AppKit + Metal; no pyobjc needed at runtime |
| Linux | ✗ **Unsupported** | `pywing.platforms.linux` is a placeholder with `SUPPORTED = False` and `UNSUPPORTED.md` |

**Linux is not supported.** On Linux, `pyw dev` and `pyw build` fail with `pywing native UI currently supports Windows and macOS (Linux is unsupported)`, and `App.run()` raises `NotSupportedError`.

## Prerequisites

- **Python >= 3.12** on Windows 10/11 or macOS 11+.
- **uv** (recommended) or **pip**.
- Apps do not require Node.js, npm, a frontend bundler, WebView2 Runtime SDK, or pyobjc. Building C++ host/engine binaries from source additionally requires MSVC (Windows) or Xcode Command Line Tools (macOS).

## Create and run an app

### Using `uv`

```bash
uv tool install pywing
pyw new my-app
cd my-app
pyw dev
```

Or inside an existing Python project: `uv add pywing` and run `uv run pyw ...`.

### Using pip

```bash
python -m pip install pywing
pyw new my-app
cd my-app
pyw dev
```

- `pyw new <name> [--path DIR]` creates `<name>` as a subdirectory (inside `DIR` with `--path`).
- `pyw init [--name TEXT]` scaffolds into the current directory (run from that folder). It refuses if conflicting files exist and merges `.gitignore`.

Both commands create only native Python files:

- `pywing.toml` with `ui = "native"` and `entry = "src-pywing/main.py"`
- `src-pywing/main.py` — a counter using `Signal`, `Button`, `Switch`, and `Slider`
- `.gitignore` and agent skill stubs in `.agents/skills/pywing-skills` and `.claude/skills/pywing-skills`

The `--ts` / `--js` frontend flags have been removed.

### Development mode (`pyw dev`)

`pyw dev [--path DIR] [--reload/--no-reload]` launches the native C++ host running your entry script. By default (`reload`), changing `.py` or `.toml` files restarts the Python app while keeping the host lifecycle clean. No Vite dev server or `npm install` step runs.

## A first app from scratch

Create a folder with this `main.py` and run `python main.py` (or run `pyw dev` with a matching `pywing.toml`):

```python
from pywing import App, Button, Column, NativeView, Row, Signal, Text

count = Signal(0)


def build_counter():
    return Column(
        Text("Flex Counter", font_size=24, font_weight=700),
        Text(count.map(lambda n: f"Count {n}"), font_size=18, color="#2563eb"),
        Row(
            Button("Increment", on_click=lambda: count.update(lambda n: n + 1)),
            Button("Reset", on_click=lambda: count.set(0), background="#475569"),
            gap=12,
            width="fill",
        ),
        gap=16,
        padding=24,
        width="fill",
        height="fill",
        background="#f1f5f9",
    )


if __name__ == "__main__":
    App(
        title="pywing flex counter",
        width=640,
        height=360,
        content=NativeView(build_counter),
        splash=False,
    ).run()
```

`App(content=None)` is also valid: it defaults `app.content` to `NativeView(lambda: Column(width="fill", height="fill"))`. See the [API reference](/api) for all `App` parameters (`title`, `width`, `height`, `debug`, `base_dir`, `close_to_tray`, `tray`, `menu`, `splash`, `background`, `material`, `background_destroy_after`, `plugins`).

## Core concepts

### 1. `NativeView` and element trees

`NativeView(factory, theme=None)` takes a zero-arg factory returning an `Element` (or an `Element` directly). The factory builds your declarative widget tree once for the window; `pywing.ui` uses `Element` subclasses for native nodes and lightweight factories (like `Switch` and `Checkbox`, which return an `Element`) for composite controls.

Layout containers use flexbox-style parameters:

- `Column(*children, gap=..., padding=..., width=..., height=..., align=..., justify=..., background=..., ...)` — vertical flex container (children can be passed positionally or as one list/tuple).
- `Row(*children, **kwargs)` — horizontal `Column` (`direction="row"`).
- Lengths: numbers (points/pixels), `"fill"` (fill available space), or `"50%"` strings. `align` is `"start" | "center" | "end" | "stretch"`; `justify` also accepts `"space-between"`, `"space-around"`, etc.
- Other useful layout props: `margin`, `min_width`, `max_width`, `flex_grow`, `flex_shrink`, `flex_basis`, `wrap`, `radius`, `border_color`, `border_width`, `opacity`, `visible`, `enabled`.

Padding and margin accept a number, a tuple (1, 2, or 4 values), or `pywing.ui.protocol.Insets`.

### 2. Reactive state with `Signal` and `Binding`

```python
from pywing import Signal
from pywing.ui.signal import combine

count = Signal(0)
label = count.map(lambda n: f"Count: {n}")  # Binding[str]
unsub = label.subscribe(lambda text: print("label is now", text))

count.set(5)
count.update(lambda n: n + 1)
assert count.value == 6

# Derive a Binding from two signals
summary = combine(count, Signal(True), lambda n, on: f"{n} ({'on' if on else 'off'})")
```

Pass a `Signal` or `Binding` to any bindable widget property — `Text(count.map(str))`, `Button(count.map(lambda n: f"Add ({n})"))`, `Column(visible=open_signal)`, etc. Native property bindings subscribe to changes and update the C++ view without rebuilding the window.

Note on `Signal` vs `Binding` methods:

- `Signal` exposes `.value` (getter/setter), `.get()`, `.set(value)`, `.update(fn)`, and `.map(fn)`.
- `Binding` (returned by `.map()` or `combine()`) exposes `.value`, `.map(fn)`, and public `.subscribe(callback) -> unsubscribe_fn`. To subscribe directly to a `Signal`, map it to a `Binding` (`sig.map(lambda x: x).subscribe(cb)`) or bind it to a widget property.

Themes: `Theme.light()` and `Theme.dark()` (from `pywing` or `pywing.ui`) set colors via `NativeView(factory, theme=...)`, or use `pywing.ui.theme.set_current_theme(Theme.dark())` / `themed(light, dark)` for global theme-aware colors.

### 3. Structure: `Show`, `For`, `VirtualList`, `Scroll`

Use structure primitives for conditional and list content so the native reconciler manages subtrees and signal subscriptions:

```python
from pywing import Column, For, Show, Signal, Text, VirtualList

items = Signal([{"id": 1, "title": "First"}])
logged_in = Signal(False)

view = Column(
    Show(logged_in, lambda: Text("Welcome back"), lambda: Text("Please sign in")),
    For(items, key=lambda item: item["id"], child=lambda item: Text(item["title"])),
    VirtualList(
        items,
        item_height=32,
        item_gap=4,
        child=lambda item: Text(item["title"]),
        height=240,
    ),
)
```

- `Show(condition, when_true, when_false=None)` — branches can be `Element`s or zero-arg callables returning an `Element` (or `None`).
- `For(items, *, key, child)` — keyed reconciliation of `child(item) -> Element`.
- `VirtualList(items, *, item_height, child, item_gap=0.0, overscan=3, height=240, ...)` — native fixed-extent windowing that materializes only visible rows.

### 4. Inputs and callbacks

All widget interaction happens in Python through callbacks — no serialization across IPC:

```python
from pywing import Button, Signal, Text, TextInput
from pywing.ui import Checkbox, RadioGroup, SegmentedControl, Select, Slider, Switch, TextField

name = Signal("")
wifi = Signal(True)
agreed = Signal(False)
volume = Signal(30.0)
flavor = Signal("vanilla")
size = Signal("m")

widgets = [
    TextInput(name, placeholder="Your name", on_change=lambda s: print(s), on_submit=lambda: print(name.value)),
    TextField(name, label="Display name", placeholder="Required", required=True),
    Switch(wifi, label="Wi-Fi", on_change=lambda on: print("wifi", on)),
    Checkbox(agreed, label="Accept terms", on_change=lambda on: print("agreed", on)),
    Slider(volume, min=0, max=100, step=1, on_change=lambda v: print("volume", v)),
    Select(["Small", ("m", "Medium"), {"value": "l", "label": "Large"}], value=size, on_change=lambda v: print("size", v)),
    RadioGroup(flavor, [("vanilla", "Vanilla"), ("choc", "Chocolate")], on_change=lambda v: print("flavor", v)),
    SegmentedControl(size, [("s", "S"), ("m", "M"), ("l", "L")], on_change=lambda v: print("seg", v)),
    Button("Submit", on_click=lambda: print(name.value)),
]
```

`Select`, `RadioGroup`, `Tabs`, `SegmentedControl`, and `Sidebar` accept option items as plain values, `(value, label)` or `(value, label, enabled)` tuples, or `{"value": ..., "label": ..., "enabled": ...}` dicts.

Overlays and navigation in `pywing.ui`:

- `Modal(visible_signal, *children, title="...", on_close=..., close_on_esc=True, close_on_backdrop=True)` — `modal.open()` / `modal.close()` helpers.
- `Toast(position="bottom", closable=False, ...)` — place it in the root tree (preferably last) and call `toast.show("Saved!", kind="success", duration=2.6)` (`kind` is `"info"`, `"success"`, `"error"`, or `"warning"`) or `toast.hide()`.
- `Router({name: factory}, initial="home")` — stack-based page routing; `factory(params)` returns an `Element`. Call `router.push("detail", params={...})`, `router.replace(...)`, or `router.back()`.
- `Tabs(value, items, on_change=...)`, `Sidebar(items, value=..., searchable=True, header=..., on_change=...)` — see `examples/native-showcase` and `examples/liquid-glass`.

### 5. Process-wide Python event bus

Use `pywing.on` / `pywing.emit` for decoupled Python-to-Python notifications (for example from background threads or plugins). It is synchronous and thread-safe:

```python
import pywing

unsubscribe = pywing.on("refresh-requested", lambda payload: print(payload))
pywing.emit("refresh-requested", {"source": "menu"})
unsubscribe()
```

`from pywing.events import off, EventBus` also provides `off(event, callback)` and independent `EventBus()` instances with `.on()`, `.off()`, `.emit()`, `.clear()`.

### 6. Window materials (Liquid Glass / Acrylic / Mica)

Set `App(material="glass")` or `[app] material = "glass"` in `pywing.toml`, or call `get_window().set_material("glass")` at runtime. Values are `"glass"`, `"glass-clear"`, `"vibrancy"`, or `None`/`"none"` (off).

- **macOS:** `"glass"` and `"glass-clear"` create `NSGlassEffectView` on macOS 26+ (styles 0 and 1) and fall back to `NSVisualEffectView` (`NSVisualEffectMaterialUnderWindowBackground`) on older macOS. `"vibrancy"` uses `NSVisualEffectView` with `NSVisualEffectMaterialSidebar`. The window titlebar becomes transparent with `FullSizeContentView`, so content extends behind the titlebar (leave top padding for traffic-light buttons — `examples/liquid-glass` uses a 56pt sidebar top inset).
- **Windows:** `"glass"` applies Acrylic blur behind with a medium tint (`0x60FFFFFF`), `"glass-clear"` applies low-tint Acrylic (`0x12FFFFFF`), and `"vibrancy"` requests the Mica backdrop (`kBackdropMainWindow`) with an Acrylic fallback.

Use translucent backgrounds (e.g. `"#ffffffb8"`, `"#00000040"`) on root containers so the blur material is visible.

### 7. Menus, tray, splash, and multi-window control

```python
from pywing import App, Menu, MenuItem, TrayOptions, get_window

file_menu = Menu((
    MenuItem("new", "New", action=lambda: print("new"), accelerator="Ctrl+N"),
    MenuItem("save", "Save", action=None, enabled=False),
    None,  # separator
    MenuItem("quit", "Quit", action="quit"),
))

tray_menu = Menu.tray_default()  # Show / Hide / separator / Quit

app = App(
    title="Menus Demo",
    content=...,
    menu=Menu((MenuItem("file", "File", submenu=file_menu),)),
    tray=TrayOptions(tooltip="Menus Demo", menu=tray_menu),  # or tray=True
    close_to_tray=True,
)
```

- Built-in `MenuItem.action` strings are `"show"`, `"hide"`, and `"quit"`; you can also pass a zero-arg Python callable. `MenuItem.accelerator` is display-only text.
- Runtime menu functions (`pywing.menu_api`, also on `pywing.menu`): `set_checked(id, bool)`, `set_enabled(id, bool)`, `popup_menu(items, x=None, y=None) -> str | None`. For `popup_menu`, items can be a `Menu` or a list of dicts `{"id", "label", "enabled", "checked", "submenu"}` and `None` separators; it returns the selected item id and never runs `MenuItem.action`.
- Splash: `splash=True` (default) or `SplashOptions(text=..., subtitle="Loading…", image="logo.png", animation="spinner.gif", animation_fps=12.0)`. Pass `splash=False` to disable.

Window control via `get_window()`:

```python
from pywing import NativeView, get_window

win = get_window()
win.set_title("New title")
win.set_bounds(x=100, y=100, width=900, height=600)
win.center()
wid = win.open(
    label="about",
    title="About",
    width=420,
    height=300,
    resizable=False,
    content=NativeView(lambda: ...),  # any Element factory
)
win.focus(window=wid)       # or window="about"
png_path = win.screenshot("window.png")
```

`WindowController` supports `show`, `hide`, `close(force=False)`, `focus`, `quit`, `open`, `list_windows`, `get_info`, `get_label`, `set_title`/`get_title`, `set_bounds`/`get_bounds`, `set_position`/`get_position`, `set_size`/`get_size`, `center`, `set_min_size`/`get_min_size`, `set_max_size`/`get_max_size`, `minimize`/`maximize`/`restore`, `is_minimized`/`is_maximized`, `set_fullscreen`/`is_fullscreen`, `set_decorations`/`has_decorations`, `set_resizable`/`is_resizable`, `set_always_on_top`/`is_always_on_top`, `set_theme`/`get_theme`, `set_icon`, `is_focused`, `is_visible`, `current_monitor`/`primary_monitor`/`available_monitors`, `screenshot(path)`, and `set_close_interception`/`resolve_close`. All window-targeted calls accept `window=` (`None` for primary window, `int` id, or label `str`).

`get_window().open(...)` has **no `url=` parameter** and `WindowController` has **no `execute_js` method**.

### 8. Events from global shortcuts and single instance

Built-in plugins communicate system events over the Python bus:

```python
import pywing
from pywing.plugins.global_shortcut import GlobalShortcutPlugin
from pywing.plugins.single_instance import SingleInstancePlugin

shortcuts = GlobalShortcutPlugin(shortcuts=["Ctrl+Shift+Space"])
instance = SingleInstancePlugin(
    app_id="com.example.myapp",
    on_second_instance=lambda info: print("another launch", info),
)

pywing.on("global-shortcut", lambda payload: print("shortcut event:", payload))
pywing.on("second-instance", lambda payload: print("second instance:", payload))

# In an App callback after startup:
shortcuts.register("Alt+F9")
shortcuts.unregister("Alt+F9")
shortcuts.is_registered("Ctrl+Shift+Space")
```

Pass `[shortcuts, instance]` to `App(plugins=[...])` or enable `global_shortcut = true` / `single_instance = true` (with option tables) in `pywing.toml`.

### 9. Updater

The updater ships a **native updater window** on Windows and macOS (`UpdaterPlugin.open_window(auto_check=True)`), built from native `NativeView` elements — there is no web updater page and no `pywing://` scheme.

1. Generate an Ed25519 signing key pair: `pyw update-keygen` (writes `~/.pywing/keys/pywing-update.key` and `.pub`; add public key text to config, keep private key secret).
2. Configure `[plugins.updater]` in `pywing.toml` with `public_key`, `url` (HTTPS/GitHub release feed JSON URL), `channel` (`"stable"`), and optional `version`, `auto_check`, `check_interval_hours`, `timeout`, `language`. `cryptography` is required (install extra or `pip install cryptography`); `pyw build` includes `cryptography>=43` automatically when the built-in `updater` plugin is enabled.
3. Call Python methods on the plugin instance (`updater.info()`, `updater.check()`, `updater.download()`, `updater.install()`, or `updater.open_window(auto_check=True)`), or subscribe to `pywing.on("updater-event", cb)` from your own native update UI.
4. Build release packages (`pyw build --bundle installer` on Windows with Inno Setup 6, or `pyw build --bundle app` / `dmg` / `zip` on macOS with signing) and publish signed manifests atomically with `pyw update-publish --repo OWNER/REPO` (`--dry-run` validates locally first).

### 10. Opening external URLs

`pywing` has no embedded browser for external sites. Open `http`, `https`, or `mailto` links in the user's default browser:

```python
from pywing.shell import open_external_url

open_external_url("https://github.com/r1cardohj/pywing")
```

## `pywing.toml` reference

Only current keys are listed below — unknown keys in `[app]` or `[build]` produce warnings, and `ui` other than `"native"` is an error. Removed legacy keys (`url`, `frontend_dir`, `frontend_dist`, `dev_url`, `before_dev_command`, `before_build_command`, `[security]`) are ignored with warnings and must be deleted.

### `[app]`

- `name` (default: directory name), `title` (default: `name`), `width` (`960`), `height` (`640`)
- `entry` (default: `"src-pywing/main.py"`)
- `ui` (default and required: `"native"`)
- `material` (`"glass"` / `"glass-clear"` / `"vibrancy"`, optional default window material)
- `bundle_id` (optional macOS bundle identifier)

`icon` is not an `[app]` field (use `[build].icon` for the app icon).

### `[build]`

- `output` (`"dist"`), `bundle` (`"dir"`, `"app"`, `"dmg"`, `"zip"`, or `"installer"`), `artifact_name`, `icon`, `publisher`
- `files` (extra file patterns to copy) and `extra_resources` (extra resource specs; runtime root via `pywing.resources_path()`, which honors `PYWING_RESOURCES_DIR` in packaged builds and returns the project root in dev)
- `include_packages`, `exclude_packages`, `extras`, `hookspath`, `runtime_hooks`
- `precompile` (`true`), `bytecode_only` (`true`), `prune_stdlib` (`true`), `include_stdlib`, `exclude_stdlib`, `prune_pywin32` (`true`)
- `after_pack`, `after_sign` (hook commands)
- macOS signing/notarization: `sign` (`true`), `signing_identity` (ad-hoc when unset), `hardened_runtime` (`true` for named identity, else `false`), `entitlements`, `notarize` (`false`), `notarize_keychain_profile`

## Packaging with `pyw build`

```bash
pyw build                          # portable folder ("dir") by default
pyw build --bundle zip             # Windows or macOS archive
pyw build --bundle installer       # Windows installer (Inno Setup 6 ISCC.exe required)
pyw build --bundle app --no-sign   # macOS .app without signing/notarization
pyw build --bundle dmg             # macOS DMG
pyw build --console                # attach console (Windows and macOS .app)
```

`pyw build` uses fastbuild to produce a standalone, pruned Python runtime with your entry point and the bundled C++ native host and UI engine. It does not require a local C++ compiler or run any frontend build; `--skip-frontend` is a compatibility no-op.

Platform matrix for `--bundle` and `[build].bundle`:

| Format | Windows | macOS | Notes |
| --- | --- | --- | --- |
| `dir` (default) | ✓ | ✓ | Portable directory containing launcher, runtime, and resources |
| `zip` | ✓ | ✓ | Zip of the bundle |
| `app` | — | ✓ | macOS application bundle |
| `dmg` | — | ✓ | macOS disk image |
| `installer` | ✓ | — | Inno Setup installer (requires Inno Setup 6 `ISCC.exe`) |

`pyw build` on Linux fails with the unsupported-Linux error.

## Plugins from TOML and CLI

In `pywing.toml`:

```toml
[plugins]
clipboard = true
notifications = true

[plugins.fs]
roots = ["/Users/me/Documents"]
write = false
delete = false

[plugins.my_tool]
factory = "plugins.my_tool:create"
```

- Built-in plugin names (`BUILTIN_PLUGINS` in `pywing.plugins.config`): `dialogs`, `clipboard`, `notifications`, `single_instance`, `global_shortcut`, `fs`, `updater`, `sqlite`.
- `pyw plugin list [--json]` shows built-ins and resolved project plugins.
- `pyw plugin new <name>` writes `src-pywing/plugins/<name>.py` (a `Plugin` subclass with a sample `ping` method and `create()` factory) and adds `[plugins.<name>] factory = "plugins.<name>:create"` to `pywing.toml`. `src-pywing` is the entry script's directory, so `plugins.<name>` imports cleanly when the app runs.
- `pyw plugin new <name> --package` scaffolds `pywing-plugin-<name>/` — a standalone Python package with a `pyproject.toml` registering a `pywing.plugins` entry point. Install it with `pip install -e .` (or `uv pip install -e .`) and enable it in your app with `<name> = true` under `[plugins]`.
- Call plugin methods directly in Python; there is no command/IPC routing to plugins.

## Native testing and automation

### CLI: `pyw automation`

Automation is enabled by `AutomationPlugin` when `PYWING_DEV=1` (automatic under `pyw dev`), `PYWING_AUTOMATION=1`, or `App(plugins=[AutomationPlugin()])`. `PYWING_AUTOMATION=0` forces it off.

```bash
pyw automation list
pyw automation open --pid 12345 --session dev
pyw automation windows --session dev
pyw automation snapshot -i --session dev
pyw automation click "@e3" --session dev --settle
pyw automation fill "Your name" "Ada" --session dev
pyw automation key Enter --session dev
pyw automation type "hello" --session dev
pyw automation press "Submit" --session dev
pyw automation text "Count" --session dev
pyw automation screenshot shot.png --pid 12345
pyw automation close --session dev
```

Subcommands are `list`, `open`, `windows`, `snapshot`, `click`, `press`, `fill`, `key`, `type`, `text`, `screenshot`, `close` — there is **no `eval`** subcommand. (`close` detaches the automation session and leaves the app running.)

Native selectors (resolved by the native automation tree, not a browser DOM) are:

- Refs from `snapshot`: `@e1` / `e1`
- `role=<role>` — matches the element's `role` property
- `text=<text>` or plain `<text>` — matches text, value, or placeholder (exact match first, then substring match)

Some `--help` descriptions in the CLI still say "DOM"/"webview" or mention CSS selectors for historical reasons, but the native driver only resolves the native selector forms above.

### Python: `pywing.testing.launch`

`pywing.testing` exports `launch`, `E2ESession`, and `E2ETimeoutError` (`MockRuntime`, `InvokeError`, `mock_runtime` are removed):

```python
import pytest
from pywing.testing import E2ETimeoutError, launch


def test_native_greeting():
    with launch("examples/native-greeting") as app:
        snap = app.snapshot(interactive=True)
        ref = app.find_ref("Enter your name", interactive=True)  # matches input placeholder, returns "@e..."
        app.fill(ref, "Ada")
        app.click("Greet")
        greeting = app.wait_for("Hello", text="Ada", timeout=10.0)
        assert "Ada" in greeting
```

`launch` accepts a project directory, `pywing.toml` path, or Python entry script as `target`, or `executable=...` for a built app binary. Sessions run in isolated child processes with isolated automation discovery directories and collect a snapshot, log tail, and failure screenshot automatically on exceptions.

`E2ESession` methods: `windows`, `snapshot`, `find_ref`, `click`, `press`, `fill`, `key`, `type_text`, `text`, `hover`, `wheel`, `drag`, `wait_for`, `screenshot`, `logs_tail`, `start`, `close` (properties `process`, `pid`, `temp_dir`, `log_path`). `E2ESession` has neither `eval` nor `wait_until`.

Run real-window E2E tests on Windows or macOS GUI sessions (they open actual native windows).

## CLI, diagnostics, and agent skills

- `pyw doctor [--path DIR] [--json]` — checks OS platform, Python, pip, uv (optional), C++ host binary (`pywing_host`/`pywing_host.exe`), native engine library (`pywing_native.dylib`/`pywing_native.dll`), source-hash build stamp freshness, fastbuild configuration, and configured plugins. It does not check WebView2 Runtime, Node/npm, or Linux GTK libraries.
- `pyw skills` (or `pyw skills list`) — list bundled agent guides for your installed pywing version (`development`, `testing`, `automation`).
- `pyw skills get development` — print the full guide text to stdout.
- `pyw skills install [PATH]` — install/update the `pywing-skills` stub in `.agents` and `.claude` under `PATH` (default `.`). `pyw new` and `pyw init` do this automatically.

## Bundled examples

Run any of these from the repo root with `pyw dev examples/<name>`:

- `examples/native-counter` — minimal `Signal` + `Button` counter with flex layout
- `examples/native-greeting` — small greeting window
- `examples/native-gallery` — native widget gallery
- `examples/native-polls` — multi-file polls app with pages, store, and custom widgets
- `examples/native-primitives` — native primitive elements, images/icons, and overlays
- `examples/native-showcase` — comprehensive `pywing.ui` showcase
- `examples/liquid-glass` — macOS System Settings style app demonstrating `material` glass switching, `Sidebar`, `Card`, `SettingRow`, `SegmentedControl`, `Select`, `Slider`, and `Switch`

Older WebView examples (`hello`, `react-demo`, `vue-demo`, `webview-host`, `window-demo`, `monitor-demo`, `plugin-demo`, `plugins-demo`, `global-shortcut-demo`, `package-plugin-demo`) have been deleted.

## Building pywing itself from source

PyPI wheels are pure Python wheels containing prebuilt native binaries with embedded source-hash stamps:

- Windows: `pywing_host.exe`, `pywing_native.dll` in `pywing/platforms/win/bin/`
- macOS: `pywing_host`, `pywing_native.dylib` in `pywing/platforms/mac/bin/`

For framework development in a checkout:

```bash
# Install dev dependencies
uv sync

# macOS: rebuild native UI dylib and C++ host (requires clang++ / Xcode CLT)
scripts/build_native.sh
scripts/build_host.sh src/pywing/platforms/mac/bin/pywing_host

# Windows: run from an MSVC x64 Native Tools prompt
scripts\build_native.bat
scripts\build_host.bat

# Verify or rebuild prebuilt binaries with source stamps
python scripts/native_prebuilt_check.py verify
python scripts/native_prebuilt_check.py build

# Run tests (Python unit/integration suite + headless C++ engine tests)
python -m pytest -q
python scripts/test_native_engine.py
```

Notes:

- Build scripts write a build stamp header (`scripts/write_build_stamp.py`) embedded in the binaries; `pywing.host.native_freshness` hashes native sources (`native/include`, `native/ui`, `native/host`, `pywing_ui.cpp`, `pywing_native.cpp`, `src/pywing/ui/protocol.py`, and build scripts).
- `pyw dev` auto-rebuilds missing or source-stale local `pywing_host` binaries in a source checkout; `pyw doctor` reports stamp freshness.
- `.github/workflows/native-prebuilt.yml` checks stamps on native changes and can rebuild and commit fresh prebuilts on demand (`workflow_dispatch` with `commit_prebuilt=true`). `publish.yml` checks prebuilt freshness and publishes **PyPI wheels only** — `@pywing/api` and npm publishing have been removed.

## Upgrading from 0.1.x

If you are coming from a WebView/`@command` pywing app, read the step-by-step [0.2.0 migration guide in CHANGELOG.md](https://github.com/r1cardohj/pywing/blob/master/CHANGELOG.md#020---unreleased) for before/after code snippets covering `App(url=...)`, `@command`/`invoke`, `listen`/`emit`, `MockRuntime`, `pywing://` URLs, and updater changes.
