---
name: development
description: Build and modify native pywing desktop apps on Windows and macOS with Python NativeView UI, Signals, native widgets, windows/menus/tray, built-in and custom plugins, pywing.toml, and pyw dev/build. Read before changing Python UI code, app configuration, or native packaging.
---

# pywing native app development

pywing is a native-only Python desktop UI framework: Python code builds an element
tree rendered by the native C++ UI engine. Supported app platforms are **Windows and
macOS** with **Python >= 3.12** (`pywing.platforms.linux.SUPPORTED` is `False`; Linux
is an unsupported placeholder).

There is one UI model and one call path: widgets, `Signal` values, plain Python
callbacks, `Menu`/`MenuItem`, and direct plugin methods. No separate frontend
project, package.json, generated client, or command registry is involved.

## Check the installed source first

When a signature or option is in doubt, inspect the pywing installed for the app,
not an older guide or memory:

```bash
uv run python -c "import pywing; print(pywing.__version__, pywing.__file__)"
.venv/bin/python -c "import pywing; print(pywing.__version__, pywing.__file__)"
```

Useful ground-truth files relative to the installed package (`src/pywing/` in a
source checkout):

- `__init__.py` for lazy top-level exports (`App`, `NativeView`, `Signal`,
  `Button`, `Column`, `Row`, `Text`, `TextInput`, `Scroll`, `Show`, `For`,
  `VirtualList`, `Icon`, `Theme`, `Menu`, `MenuItem`, `TrayOptions`,
  `SplashOptions`, `WindowOptions`, `WindowNotFoundError`, `Binding`,
  `PointerEvent`, `get_window`, `on`, `emit`, `resources_path`, and
  `__version__`). `pywing.off` is not a top-level export; import `off` from
  `pywing.events`.
- `app.py` (`App`), `ui/view.py` (`NativeView`), `ui/elements.py` and `ui/*.py`
  (widget signatures), `ui/signal.py`, `ui/builder.py` (event dispatch and
  reactive updates), `ui/theme.py`.
- `platforms/base.py` (`WindowController` contract), `host/window_ops.py` and
  `host/mac_window_ops.py` (native controller operations), `menu.py`,
  `menu_api.py`, `tray.py`, `splash.py`, `shell.py`, `events.py`.
- `project.py` (`DEFAULT_TOML`, `_APP_FIELDS`, `_BUILD_FIELDS`,
  `resources_path`, `resolve_app_root`), `cli.py`, `doctor.py`,
  `fastbuild/` for packaging behavior.
- `plugins/base.py`, `plugins/config.py`, and each built-in plugin module.

## Scaffold and project layout

Create a pure native project with the installed CLI:

```bash
pyw new my-app --path .
cd my-app
pyw init --name my-app   # alternative: scaffold into an existing directory
```

`pyw new <name>` creates a new subdirectory named after the normalized slug and
fails if it already exists. `pyw init` scaffolds into the current directory, fails
if `pywing.toml` or backend entry files conflict, and merges `.gitignore`.
Neither command has JavaScript-related options.

A scaffolded app contains:

```text
my-app/
  pywing.toml                 # [app] ui = "native", entry, window size, [build]
  src-pywing/
    main.py                   # entry module; App(...).run() under __main__
  .gitignore
  .agents/skills/pywing-skills/
    SKILL.md
    agents/openai.yaml
  .claude/skills/pywing-skills/
    SKILL.md
```

`src-pywing` has a hyphen and is not an importable dotted package name. Put
additional Python modules beside `main.py` and import them normally at runtime
(the host makes the entry directory importable). Typical additions are:

```text
  src-pywing/
    main.py
    models.py                 # pure data/domain logic
    services.py               # storage, network, domain services
    views/
      __init__.py
      settings.py
    plugins/                  # created by `pyw plugin new <name>`
      __init__.py
      my_tool.py
  assets/                     # bundled via [build].extra_resources
  tests/                      # pytest unit and real-window E2E tests
```

`pyw new` and `pyw init` do not create a frontend directory and do not write
`pyproject.toml`. A `pyproject.toml` is useful for project dependencies, an
optional-dependency group, and `[project].version` (read by packaging and the
updater); keep the app's virtualenv and pywing version consistent.

Scaffold startup copies `pywing/templates/app/src_pywing/main.py.tmpl`, renames
the staging directory `src_pywing` to `src-pywing`, renames `main.py.tmpl` to
`main.py`, writes `pywing.toml` from `project.DEFAULT_TOML`, substitutes title/name
placeholders, and installs the skill stubs. Keep that staging layout intact when
contributing to pywing's templates.

In pywing source checkouts, `pyw skills install [path]` refreshes only
`.agents/skills/pywing-skills/SKILL.md`,
`.agents/skills/pywing-skills/agents/openai.yaml`, and
`.claude/skills/pywing-skills/SKILL.md`. It preserves unrelated skills, extra
files, and existing settings. `pyw skills` (or `pyw skills list`) lists guides;
`pyw skills get development`, `testing`, or `automation` prints one guide matched
to the installed pywing package.

## `pywing.toml`: valid native keys only

Minimal native configuration:

```toml
[app]
name = "notes"
entry = "src-pywing/main.py"
ui = "native"
title = "Notes"
width = 960
height = 640
# material = "glass"           # window material, e.g. glass / glass-clear / vibrancy
# bundle_id = "com.example.notes"

[build]
output = "dist"
bundle = "dir"
precompile = true
bytecode_only = true
prune_stdlib = true
prune_pywin32 = true
# include_stdlib = ["sqlite3"]
# include_packages = ["some-dynamic-dependency"]
# extra_resources = ["assets"]
```

Allowed `[app]` keys (`project._APP_FIELDS`):

- `name` (default: project directory name), `entry` (default:
  `src-pywing/main.py`), `title` (default: `name`).
- `width` and `height` (integers, 100..10000, defaults 960 and 640).
- `ui` — must be `"native"` or omitted (the default is native).
- `material` — optional window material string such as `"glass"`,
  `"glass-clear"`, or `"vibrancy"`.
- `bundle_id` — optional bundle identifier; also used as the default updater
  app identity and on macOS bundle metadata.

Allowed `[build]` keys (`project._BUILD_FIELDS`):

- Output and dependencies: `output`, `bundle`, `include_packages`,
  `exclude_packages`, `extras` (names of `pyproject.toml`
  `[project.optional-dependencies]` groups), `hookspath`, `runtime_hooks`.
- Python bytecode and pruning: `precompile`, `bytecode_only`, `prune_stdlib`,
  `include_stdlib`, `exclude_stdlib`, `prune_pywin32`.
- Project/resource files and artifact naming: `files`, `extra_resources`,
  `artifact_name`, `icon`.
- Packaging/signing stages: `after_pack`, `after_sign` (string or list of command
  strings run around packaging/signing), `publisher`, `sign`,
  `signing_identity`, `hardened_runtime`, `entitlements`, `notarize`,
  `notarize_keychain_profile`.

Unknown `[app]`/`[build]` fields emit `UserWarning`; invalid types or values raise
`ConfigError` with the section/key and remediation. The only `[app].ui` value is
`"native"`. Do not add old web-app or IPC sections; they are not part of the
native schema.

Bundle formats (`--bundle` or `[build].bundle`):

| `bundle` | Platforms | Notes |
| --- | --- | --- |
| `dir` | Windows, macOS | Default directory bundle; fast for verification |
| `zip` | Windows, macOS | Archive bundle; on macOS use for `.app` update feeds |
| `app` | macOS only | macOS `.app` bundle |
| `dmg` | macOS only | macOS disk image |
| `installer` | Windows only | Inno Setup installer; used by the Windows updater |

`include_stdlib` and `exclude_stdlib` take dotted stdlib module names (for example
`"sqlite3"` or `"email.parser"`). `include_packages` accepts installed
distribution names or importable module names that map to an installed
distribution. If static import analysis misses a module loaded dynamically,
list it explicitly. `bytecode_only = true` (with `precompile = true`) ships
compiled bytecode without sibling `.py` sources by default.

`files` is a whitelist of project-relative glob patterns (with optional `!`
negations) for project Python/data files copied into the bundle; `pywing.toml`
and the configured entry must remain selected. `extra_resources` entries are
relative paths or `{ source = "...", destination = "..." }` tables and are copied
into the packaged resource directory without replacing bundle-internal files.

Find resource and project paths from Python:

```python
from pathlib import Path

from pywing import resources_path
from pywing.project import resolve_app_root

ROOT = resolve_app_root(Path(__file__).resolve())
ASSETS_DIR = resources_path() / "assets"
```

`resources_path()` returns `PYWING_RESOURCES_DIR` in packaged apps and the
project root in development. `resolve_app_root(Path(__file__).resolve())` handles
`src-pywing/main.py` and flat packaged layouts; the scaffold passes `base_dir=ROOT`
to `App`.

## `App` and `NativeView`

Minimal complete app:

```python
from pathlib import Path

from pywing import App, Button, Column, NativeView, Row, Signal, Text
from pywing.project import resolve_app_root

ROOT = resolve_app_root(Path(__file__).resolve())
count = Signal(0)


def increment() -> None:
    count.update(lambda value: value + 1)


def build_view() -> Column:
    return Column(
        Text("Counter", font_size=26, font_weight=700),
        Row(
            Text(count.map(lambda value: f"Count: {value}"), font_size=18, flex_grow=1),
            Button("Increment", on_click=increment, height=38),
            gap=12,
            align="center",
            width="fill",
        ),
        gap=20,
        padding=24,
        width="fill",
        height="fill",
    )


if __name__ == "__main__":
    App(
        base_dir=ROOT,
        title="Counter",
        width=520,
        height=320,
        content=NativeView(build_view),
        splash=False,
    ).run()
```

`App` is keyword-only (`app.py`):

- `title`, `width`, `height`: fall back to `pywing.toml` values found from
  `base_dir` (or cwd), then built-in defaults (`pywing`, 960, 640).
- `content: NativeView | None`: `None` creates an empty fill `Column` wrapped in a
  `NativeView`. Passing any non-`NativeView` object raises `TypeError`. `App`
  only accepts its listed keyword arguments.
- `base_dir: str | Path | None`: base for project lookup and `PluginContext`.
- `menu: Menu | None`, `tray: TrayOptions | bool | None` (`True` creates default
  tray options), `close_to_tray: bool` (creates a default tray if needed).
- `splash: SplashOptions | bool | None` (defaults to `True`, which creates native
  `SplashOptions()`; pass `False` to disable).
- `material: str | None`: overrides `[app].material` when supplied.
- `background: str | None` (hex window background), `background_destroy_after`,
  `debug: bool = False`.
- `plugins: Sequence[Plugin] | None`: custom plugin instances, appended after
  plugins loaded from `[plugins]` in `pywing.toml`.

`NativeView` (`ui/view.py`) is a small frozen dataclass with
`factory` (a zero-arg callable returning `Element`, or an `Element` instance) and
optional `theme` (`Theme`, `Signal[Theme]`, or `Binding[Theme]`). Its `.build()`
method calls the factory when needed and verifies that the result is an `Element`.
The UI builder attaches the tree once and keeps property bindings, `Show`,
`For`, and `VirtualList` synchronized with their Signals/Bindings. Prefer
`NativeView(build_view)` so the builder returns a fresh tree cleanly.

## Reactivity: `Signal`, `Binding`, and structures

`Signal` (`ui/signal.py`):

- Read with `.value` or `.get()`; write with `.set(value)` or `.value = value`.
- Update from current state atomically with `.update(lambda current: new_value)`.
- Derive a read-only `Binding` with `.map(transform)`. Setting an equal value is a
  no-op (listeners are not notified).
- `Signal.set`/`update` is thread-safe: while a native app loop is active, calls
  from background threads/asyncio update `.value` immediately and deliver
  listeners coalesced on the UI worker thread; calls on the UI thread stay inline.
- `Signal` subscriptions used internally by the UI use private `_subscribe`;
  public `.subscribe(callback)` is on **`Binding`**. A `Binding.subscribe`
  returns a zero-argument unsubscribe function.

`Binding` has `.value`, `.map(transform)`, and `.subscribe(callback)`. Combine
multiple Signals with `combine` from `pywing.ui.signal`:

```python
from pywing.ui import Signal
from pywing.ui.signal import combine

price = Signal(12.5)
quantity = Signal(2)
total = combine(price, quantity, lambda p, q: round(p * q, 2))
label_text = total.map(lambda amount: f"Total: {amount:.2f}")

unsubscribe = total.subscribe(lambda amount: print("total changed:", amount))
price.set(15.0)
unsubscribe()
```

Pass a `Signal` or `Binding` directly to widget props such as `Text(...)`,
`Button(text=...)`, `TextInput(value=...)`, `visible=...`, or `enabled=...`.
Do not mutate a list/dict in place and expect notification: replace it via
`signal.set(new_list)` or `signal.update(lambda old: [*old, item])`.

Structural elements in `pywing` (also in `pywing.ui`):

- `Show(condition, when_true, when_false=None)`: each branch may be an `Element`,
  a zero-arg callable returning `Element | None`, or `None`. Lambdas defer branch
  creation until that branch is active. Exposes `.visible` for the current state.
- `For(items, *, key, child)`: `items` is an iterable or Signal/Binding of one;
  `key(item)` must return a unique hashable key (duplicates raise `ValueError`);
  `child(item)` returns an `Element`. Exposes `.values` as the current tuple.
- `VirtualList(items, *, item_height, child, ...)`: a scrolling list with fixed
  positive `item_height` that materializes only visible rows. `child(item)`
  takes one item and returns an `Element`.

Example with keyed collection updates:

```python
from pywing import Button, Column, For, Row, Scroll, Signal, Text


def item_row(item: dict) -> Row:
    item_id = int(item["id"])
    return Row(
        Text(item["title"], flex_grow=1),
        Button(
            "Remove",
            on_click=lambda iid=item_id: remove_item(iid),
            width=90,
            height=30,
        ),
        width="fill",
        align="center",
        gap=8,
    )


def remove_item(item_id: int) -> None:
    rows.update(lambda current: [r for r in current if r["id"] != item_id])


rows = Signal([{"id": 1, "title": "First"}, {"id": 2, "title": "Second"}])


def build_list() -> Column:
    return Column(
        Scroll(
            Column(For(rows, key=lambda r: r["id"], child=item_row), gap=8),
            width="fill",
            height="fill",
            flex_grow=1,
        ),
        width="fill",
        height="fill",
        padding=16,
    )
```

## Python callbacks and native UI events

Widget callbacks are ordinary Python callables, not serialized commands.
`ui/builder.py` invokes them on the native UI worker thread (async results are
scheduled on the shared asyncio loop, with sync return rules noted below):

| Callback parameter | Handler call | Arguments / notes |
| --- | --- | --- |
| `on_click` | `handler()` | Zero args on buttons, clickable containers, `Column`/`Row`. Returning `True` stops bubbling. |
| `on_change` | `handler(value)` | `str` for text inputs/search/text field, `bool` for Switch/Checkbox, `float` for Slider, selected option value for Select/Radio/Tabs/Segmented/Sidebar. |
| `on_submit` | `handler()` | Zero args (for example Enter in `TextInput`). |
| `on_focus`, `on_blur` | `handler()` | Zero args. |
| `on_key` | `handler(KeyEvent)` | Returns `True` when handled to stop bubbling, `False` otherwise. |
| `on_pointer` | `handler(PointerEvent)` | Returns `True` to stop bubbling. |
| `on_scroll` | `handler(ScrollEvent)` | Receives `.x`, `.y` scroll offsets; scroll signals also update. |

Native input updates `TextInput.value_signal` before invoking `on_change`, so
reading `value_signal.value` inside `on_change` sees the new text. `Switch` and
`Checkbox` toggle their Signal before calling `on_change`; `Slider` clamps and
applies `step` before notifying.

Event dataclasses live in `pywing.ui.events` (`UiEvent`, `KeyEvent`,
`ScrollEvent`, `PointerEvent`). `KeyEvent` and `PointerEvent` are also exported
from `pywing.ui`, and `PointerEvent` from top-level `pywing`.

- `KeyEvent(key: int, modifiers: int, repeat: bool = False)`: key codes include
  Enter 13, Escape 27, Space 32, arrows Left/Up/Right/Down = 37/38/39/40, Home 36,
  End 35, Delete 46; letters use uppercase ASCII codes (`ord("S")` = 83).
  Modifier bits are `MOD_SHIFT = 1`, `MOD_CTRL = 2`, `MOD_ALT = 4` in
  `pywing.ui.protocol`.
- `PointerEvent(x, y, button, modifiers, phase)`: `phase` is `"down"`, `"move"`,
  `"up"`, or `"cancel"`.
- `UiEvent(type, node, sequence, detail=0, value=None)` is the engine event record
  consumed by `UiBuilder.dispatch`, not what normal widget `on_key` handlers
  receive.

```python
from pywing.ui import KeyEvent
from pywing.ui.protocol import MOD_CTRL


def on_save_key(event: KeyEvent) -> bool:
    if event.key == ord("S") and (event.modifiers & MOD_CTRL):
        save_document()
        return True
    return False


def save_document() -> None:
    # Write state / run domain operation; keep UI callbacks short.
    ...
```

Widget handlers may be `async def` (or return an awaitable) and are scheduled on
a shared daemon asyncio loop thread (`pywing.ui.async_bridge`), never blocking the
UI loop: `on_click` counts as handled (`True`), `on_change`/`on_submit`/`on_focus`/
`on_blur`/`on_scroll` keep their normal return behavior, and `async on_key` /
`on_pointer` run while returning `False` (propagation is not falsely consumed by
coroutine truthiness). `async def` `Action`/`Shortcut` `on_trigger`, callable
`MenuItem(action=async_fn)`, and `async` event-bus listeners are also scheduled.

Important: coroutine bodies run on the asyncio thread, **not** the native UI
worker thread. Do not call native window APIs directly from coroutines; update
`Signal`s (safe from any thread—`set`/`update` values apply immediately and
listeners are coalesced and marshalled onto the native UI worker thread) or
schedule UI work with `app.post(fn, ...)` (non-blocking), `app.invoke(fn, ...)`
(blocking result; inline on worker thread), or `pywing.ui.run_on_ui(fn)`.
`app.run_async(coro)` returns a `concurrent.futures.Future` on the shared loop.

For delayed/periodic work on the UI thread use `app.call_later(delay, cb, repeat=False)`
or `pywing.ui.Timer(interval, callback, repeat=True, on_timeout=None, post=...)`
(also `Timer.single_shot`, `.start()`, `.stop()`, `.is_active`). When no native
dispatcher exists (`Timer` without `post` and headless), `Timer` callbacks run on
its background thread; otherwise callbacks dispatch onto the UI thread. Always
`stop()` timers when done, and keep heavy file/network/CPU work off both the UI
thread and async loop (e.g. a daemon `threading.Thread` writing results to Signals).

## Widget catalog and exact parameter conventions

Top-level `pywing` provides `Button`, `Column`, `Row`, `Text`, `TextInput`,
`Scroll`, `Icon`, `For`, `Show`, `VirtualList`, `Element`. Import richer
composites and form controls from `pywing.ui`:

```python
from pywing import Button, Column, Icon, Row, Scroll, Text, TextInput
from pywing.ui import (
    Card,
    Checkbox,
    CodeEditor,
    Divider,
    Image,
    Modal,
    ProgressBar,
    RadioGroup,
    RichText,
    Router,
    SearchField,
    SegmentedControl,
    Select,
    SettingRow,
    Sidebar,
    Slider,
    Switch,
    Tabs,
    TextArea,
    TextField,
    Toast,
)
```

Check each constructor before using less common options. Key conventions verified
in `src/pywing/ui/`:

- `Text(text, ...)` and `Button(text, ...)` take `text` positionally (also
  `text=` keyword). `Text` supports `font_size`, `font_weight` (number or names
  like `"bold"`), `font_family`, `color`, `align` (`"left"|"center"|"right"`),
  `valign`, `wrap`, `ellipsis`, `line_height`, `selectable`.
- `TextInput(value, *, on_change=None, on_submit=None, placeholder="", ...)`
  takes a `str` or `Signal[str]` as `value` (not `checked`). Use a `Signal` for
  two-way state. `read_only=True` allows selection/focus without edits. For
  multiline text use `TextArea` (import from `pywing.ui`, never top-level
  `pywing`; `word_wrap=True`, `tab_indent=True`, `tab_width=4`, `on_submit` fires
  on Ctrl+Enter) or `CodeEditor` (monospace preset with `indent_width`,
  `word_wrap=False` default; no syntax highlighting). Pass a persistent
  `Signal[str]` for `value` when `ui()` rebuilds. Text commands (`undo`, `redo`,
  `select_all`, `set_selection`, `selection`, `insert_text`, `replace_all`,
  `find`, `.text` setter) require a running native view.
- `Switch(value=False, *, label="", on_change=None, ...)` and
  `Checkbox(checked, *, label="", on_change=None, ...)` differ in their first
  parameter name (`value` vs `checked`). Pass their backing `Signal` and retain
  it to read state.
- `Slider(value=0.0, *, min=0.0, max=1.0, step=None, on_change=None, ...)` uses
  `min`/`max` (not `minimum`/`maximum`); `max` must exceed `min`.
- `Select(options, value=None, *, placeholder=..., on_change=None, width=None, ...)`:
  options can be bare values, `(value, label[, enabled])` tuples, or
  `{"value": ..., "label": ..., "enabled": ...}` dicts. `value_signal` holds the
  selected value. Its placeholder default is non-English, so pass an explicit
  `placeholder` for English UIs.
- `TextField(value, *, label="", placeholder="", error="", on_change=None, on_submit=None, required=False, ...)`:
  composites label + `TextInput` + error text. Exposes `.input`, `.value_signal`,
  `.error_signal`, `.set_error(message)`, and `.validate(predicate=None)` (returns
  the error string). Supply a predicate returning `str | None` for custom rules.
- `SearchField(value="", *, placeholder=..., on_change=None, on_submit=None, ...)`:
  exposes `.input` and `.value_signal`; its placeholder also has a non-English
  default, so pass it explicitly.
- `RadioGroup(value, options, *, on_change=None, orientation="vertical", ...)`:
  `value` comes before `options`; option forms match `Select`. Pass keywords
  `value=...` and `options=...` to avoid confusion.
- `SegmentedControl(value=None, items=(), *, on_change=None, ...)` and
  `Tabs(value=None, items=(), *, on_change=None, tab_width=128, ...)` take
  `items` and `value`. `Tabs` renders the tab strip and indicator only—pair its
  `value` Signal with your own content switch or `Router` to render panels.
- `Sidebar(items, value=None, *, on_change=None, searchable=False, search_placeholder=..., header=None, footer=None, width=232, ...)`:
  items accept `key` (or `value`), `label`, `icon`, `color`, `group`, `badge`,
  `enabled` keys. `on_change` receives the selected item key. Exposes `.value_signal`.
- `Card(*children, padding=16, radius=12, ...)`, `Divider(color=..., thickness=1, inset=0)`,
  and `SettingRow(label, control=None, *, hint=None, trailing=None, icon=None, on_click=None, ...)`:
  use `trailing=` or the second positional `control` for the right-side control.
- `ProgressBar(value=None, *, track_color=..., fill_color=..., ...)`: 0..1 fraction;
  `None` maps to indeterminate progress.
- `Image(source, *, width=64, height=64, radius=0, ...)`: `source` is a local
  image path string/Signal/Binding (PNG/ICO paths are used by examples). Use
  `resources_path()` for bundled image files.
- `RichText(spans, *, font_size=12, line_height=None, wrap=True, selectable=False, ...)`:
  each span dict has required `"text"` and optional `"size"`, `"weight"`,
  `"family"`, `"color"`.
- `Icon(name, *, size=16, color=None, ...)`: built-in glyph name such as
  `"check"`, `"close"`, `"search"`, `"chevron-right"`, `"chevron-down"`,
  `"gear"`, `"person"`, or `"sun"`.
- `Modal(visible=False, *children, title="", on_close=None, close_on_esc=True, close_on_backdrop=True, width=460, ...)`:
  include the Modal element in the root tree and keep `visible` as a `Signal[bool]`,
  or call `.open()` / `.close()`. It is an overlay (`overlay=True`, focus scope).
- `Toast(*, position="bottom", closable=False, ...)`: place last in the root
  tree and call `.show(message, duration=2.6, kind="info")` where `kind` is
  `"info"`, `"success"`, `"error"`, or `"warning"`; `.hide()` hides it.
- `Router(routes, *, initial, initial_params=None, on_route_change=None, ...)`: `routes` maps
  route names to `factory(params_dict) -> Element`. Navigate with `.push(name, params=None, **kwargs)`,
  `.replace(...)`, `.back()`; inspect `.current` (Signal of route entry dict),
  `.can_back`, and `.depth`. Route factories receive a `dict` of params.

Small reactive form with overlays (all params verified):

```python
from pywing import Button, Column, NativeView, Row, Signal, Text
from pywing.ui import Modal, Select, Slider, Switch, Toast

notifications_on = Signal(True)
volume = Signal(40.0)
channel = Signal("stable")


def build_settings() -> Column:
    toast = Toast(position="bottom", closable=True)
    about = Modal(
        False,
        Text("Native Python settings built with pywing."),
        title="About",
        width=420,
    )

    def save() -> None:
        toast.show(
            f"Saved volume {volume.value:.0f} on {channel.value}",
            kind="success",
        )

    return Column(
        Text("Settings", font_size=24, font_weight=700),
        Switch(notifications_on, label="Notifications", on_change=lambda _on: None),
        Row(
            Text(volume.map(lambda v: f"Volume: {v:.0f}"), width=120),
            Slider(volume, min=0, max=100, step=5, width=220),
            align="center",
            gap=12,
        ),
        Select(
            options=[("stable", "Stable"), ("beta", "Beta")],
            value=channel,
            placeholder="Update channel",
            width=220,
        ),
        Row(
            Button("Save", on_click=save),
            Button("About", on_click=about.open, background="#475569"),
            gap=10,
        ),
        about,
        toast,
        width="fill",
        height="fill",
        padding=24,
        gap=16,
    )


view = NativeView(build_settings)
```

## Layout, styling, Theme, and window materials

Core `Column` and `Row` conventions (`ui/elements.py`):

- Pass children as positional `Element` arguments or as one list/tuple/generator.
- Dimensions (`width`, `height`, `min_width`, `min_height`, `max_width`,
  `max_height`, `flex_basis`): numbers are points; strings can be `"fill"`,
  `"auto"`, `"content"`, or a percentage such as `"88%"`. `None` is auto.
- `padding` and `margin`: one number, `(horizontal, vertical)` 2-tuple, or
  `(left, top, right, bottom)` 4-tuple; `pywing.ui.protocol.Insets(left, top, right, bottom)`
  is also accepted. A 4-tuple is **left, top, right, bottom**.
- `Column` defaults `direction="column"`, `align="stretch"`, `justify="start"`;
  `Row` sets `direction="row"` and inherits the same align/justify keywords.
  `align` values: `"start"`, `"center"`, `"end"`, `"stretch"`; `justify` values:
  `"start"`, `"center"`, `"end"`, `"space-between"`, `"space-around"`,
  `"space-evenly"`.
- Flex and layout controls: `gap`, `flex_grow` (float or `Signal`/`Binding[float]`),
  `flex_shrink`, `flex_basis`, `align_self` (`"auto"` plus align values),
  `wrap` (`False`/`True` or `"nowrap"|"wrap"|"wrap-reverse"`), `direction`
  (`"column"`, `"row"`, and reverse variants on Column).
- Layout primitives from `pywing.ui` (not top-level `pywing`):
  - `Splitter(*panes, orientation="horizontal", ratios=None, min_sizes=None, handle_size=6, on_change=None, ...)`:
    Qt-like `QSplitter`; `.ratios_signal` / `.set_ratios(...)`, `.save_state()` / `.restore_state(state)`.
  - `Grid(*items, columns=N, column_weights=None, row_weights=None, gap=8, ...)`:
    row-major proportional flex grid; `None` items are explicit empty cells.
  - `Stack(*pages, index=0, mode="single")`:
    `QStackedLayout`-style exclusive pages (`.set_index`, `.next`, `.previous`, hidden pages
    take no space); `mode="all"` overlaps layers via window-coord overlays (pass explicit numeric
    `width`, `height`, `x`, `y`).
  - Data grid / tree from `pywing.ui` (not top-level `pywing`):
    `Table(model_or_rows, [TableColumn(key, width=weight, min_width=48, ...)], ...)` with
    `TableModel` (sort/filter/`update_cell`) renders virtualized `VirtualList` rows sharing
    header `flex_grow` weights (drag header `separator` handles to resize proportionally);
    `TreeView(nodes, expand_all=True, on_select=None)` takes `TreeNode` or dict nodes and
    exposes `expanded_keys`, `selected_key`, `.toggle(key)`, `.set_selected(key)`.
- Visuals: `background`, `color`, `border_color`, `border_width`, `radius`,
  `opacity`, `shadow`, `hover_background`, `cursor` (`"pointer"`, `"text"`,
  `"default"`, `"arrow"`, `"hand"`, resize cursors), `z_index`, `overlay`,
  `visible`, `enabled`, `transition` (duration in ms for native C++ transitions).
- Colors accept `#rgb`, `#rgba`, `#rrggbb`, and `#rrggbbaa` strings (alpha is the
  last pair). Use `visible=signal_or_binding` and `enabled=...` for reactive state
  instead of rebuilding widgets manually.
- Default widget colors are explicit on primitives such as `Button`
  (`background="#2563eb"`, `color="#ffffff"`). Pass colors explicitly when a
  button or surface sits on a dark background.

`Theme` is a frozen dataclass (`ui/theme.py`) with `Theme.light()` and
`Theme.dark()` constructors and `window_background`, `surface_background`,
`input_background`, `text_primary`, `text_secondary`, `accent`, `border`, etc.
Pass `theme=` to `NativeView` to apply it and subscribe to a Signal/Binding of
themes:

```python
from pywing import Column, NativeView, Signal, Text
from pywing.ui import Theme
from pywing.ui.theme import set_current_theme, themed

theme_state = Signal(Theme.light())


def build_themed_view() -> Column:
    return Column(
        Text("Adaptive text", color=themed("#1e293b", "#f1f5f9")),
        padding=20,
    )


app_view = NativeView(build_themed_view, theme=theme_state)


def use_dark_mode(enabled: bool) -> None:
    chosen = Theme.dark() if enabled else Theme.light()
    theme_state.set(chosen)  # NativeView(theme=...) also updates current_theme


def sync_from_external_theme(chosen: Theme) -> None:
    set_current_theme(chosen)  # updates current_theme and themed(...) bindings
```

Call `set_current_theme` (or use `NativeView(theme=...)`) before or as views
attach so views using `themed(...)` start with matching colors.
`set_current_theme` updates the Python theme Signal and `themed(...)` bindings;
applying colors to the native engine goes through `UiBuilder.set_theme` (used by
`NativeView(theme=...)`), `NativeUiContext.set_theme`, or `NativeUi.set_theme`. `get_window().set_theme("system" | "light" | "dark")`
controls native window appearance; keep your `Theme` Signal in sync with it when
implementing a theme switcher.

Window materials:

- `App(material="glass")`, `[app] material = "glass"`, or the running native
  controller's `get_window().set_material("glass-clear")` set the background
  material. Supported names in native controllers are `"glass"`, `"glass-clear"`,
  and `"vibrancy"` (macOS Liquid Glass materials; mapped to native backdrop
  materials on Windows per `window.py`), plus `"none"`/`None` to turn it off.
- On macOS, give content inside a full-window material room for the titlebar and
  translucent sidebar (the `examples/liquid-glass` example uses `top_padding=56`
  and semi-transparent surfaces/cards). Keep text contrast high on glass.
- Reference examples in the repository: `examples/native-counter`,
  `examples/native-greeting`, `examples/native-gallery`,
  `examples/native-primitives`, `examples/native-showcase`, and
  `examples/liquid-glass`. Run an example from a checkout with
  `pyw dev --path examples/native-gallery`.

## Windows, child windows, menus, tray, splash, and external links

`get_window()` (`from pywing import get_window` or `pywing.window_api`) returns the
active native `WindowController`. Before `App.run()` installs a controller, calls
on it raise `RuntimeError("window is not available ...")`; call window methods in
widget callbacks, menu callbacks, or plugin hooks after the window is ready.

Every controller method accepting `window=` treats `None` as the primary window,
an `int` as the window id returned by `open()`, and a `str` as the window label.
Core `WindowController` methods (`platforms/base.py`):

- Lifecycle/visibility: `show`, `hide`, `focus`, `close(window=..., force=False)`,
  `quit()`.
- Child windows: `open(*, label=None, title="pywing", width=720, height=480, ..., content=NativeView(...)) -> int`.
  Native secondary windows require `content=NativeView(...)`; the native child
  manager raises `NotSupportedError` when `content` is omitted. Returns the new
  integer window id. The app exits when its last window closes.
- Titles/geometry: `set_title`/`get_title`, `get_bounds`/`set_bounds`,
  `get_position`/`set_position`, `get_size`/`set_size`, `set_min_size`,
  `set_max_size`, `center`, `minimize`, `maximize`, `restore`, `set_fullscreen`,
  `set_decorations`, `set_resizable`, `set_always_on_top`, `set_icon`.
- State/monitors/capture: `list_windows()`, `get_info(window=...)`,
  `get_label(window=...)`, `is_visible`, `is_focused`, `current_monitor()`,
  `primary_monitor()`, `available_monitors()`, `set_theme`/`get_theme`,
  and `screenshot(path, window=...) -> str` (PNG path or `NotSupportedError`).
- Close handling: after `set_close_interception(enabled, window=...)`, native
  close attempts emit `"close-requested"` on `pywing.on` with payload
  `{"window": int, "request_id": str}`; call
  `resolve_close(request_id, allow, window=...)` to close (`allow=True`) or keep
  the window open (`allow=False`; stale request ids are ignored).
  For tray-background apps prefer `close_to_tray=True` with a `TrayOptions`:
  closing the primary window hides it to tray without emitting the event, and
  left-clicking the tray icon toggles primary window visibility.

```python
from pywing import Column, NativeView, Text, get_window


def open_details(item_id: int) -> None:
    window_id = get_window().open(
        label=f"details-{item_id}",
        title=f"Item {item_id}",
        width=520,
        height=380,
        content=NativeView(
            lambda item_id=item_id: Column(
                Text(f"Details for item {item_id}", font_size=20),
                padding=24,
            )
        ),
    )
    get_window().center(window=window_id)
```

`Menu` and `MenuItem` (`menu.py`) model window and tray menus:

- `Menu(items=(...))` accepts `MenuItem` entries, `None` for separators, and
  nested `submenu=Menu(...)` items. `Menu.tray_default()` is Show / Hide / Quit.
- Leaf `MenuItem(id, label, action=...)` uses `action="show"`, `"hide"`, `"quit"`,
  or a zero-argument callable. Parent items use `submenu=` (`action` is ignored).
- `enabled` and `checked` are supported. `accelerator` is shown next to leaf
  labels; when it parses as a shortcut chord (e.g. `"Ctrl+S"`, `"F5"`) on an
  actionable menu-bar leaf it also routes key presses, while strings like `"⌘S"`
  stay display-only.

Window-level actions and keyboard shortcuts use `Action` and `Shortcut` imported
from `pywing.ui` (never top-level `pywing`). `Action(label="", *, shortcut=None,
on_trigger=None, action=None, enabled=True, checked=None, ...)` supports
`action="show"|"hide"|"quit"` or a zero-arg callback, reactive
`enabled_signal`/`checked_signal`, and `.trigger(window_ref=None)` (returns
`False` when disabled/hidden or declined; an `async def` callback is scheduled on
the shared asyncio loop and `trigger()` returns `True`). `Shortcut(shortcut, on_trigger, *,
enabled=True, label="")` is a non-menu binding with a required shortcut. Bind
them with `App(actions=[...])`, place `Action` directly in `Menu` items (or pass
`MenuItem(action=action)`), or use `Button(action=action)` (label, click and
enabled follow the action unless overridden). Chords use `Ctrl`/`Cmd` (unified on
the engine `MOD_CTRL` bit), `Shift`, `Alt` and named keys or `F1`–`F24`; except
function keys they must include `Ctrl` or `Alt` so typing and arrow navigation are
not hijacked. Shortcuts run while the app window is active even when no widget
has focus; use the `global_shortcut` plugin only for OS-global hotkeys.
- Runtime menu helpers in `pywing.menu` (also `pywing.menu_api`):
  `set_checked(item_id, checked) -> bool`,
  `set_enabled(item_id, enabled) -> bool`, and
  `popup_menu(items, x=None, y=None) -> str | None`. They require an active host
  menu controller and raise `RuntimeError` if none is installed. `popup_menu`
  accepts a `Menu` or a list of item dicts and `None` separators, shows a context
  menu at client coordinates (pass both `x` and `y` or neither), and returns the
  selected item id or `None` on dismissal without running item actions.

```python
from pywing import App, Menu, MenuItem, TrayOptions, get_window
from pywing.menu import set_checked

always_on_top_state = False


def toggle_pin() -> None:
    global always_on_top_state
    always_on_top_state = not always_on_top_state
    get_window().set_always_on_top(always_on_top_state)
    set_checked("always-on-top", always_on_top_state)


menu = Menu(
    items=(
        MenuItem(
            "window",
            "Window",
            submenu=Menu(
                items=(
                    MenuItem("show-main", "Show", action="show"),
                    MenuItem("hide-main", "Hide", action="hide"),
                    None,
                    MenuItem(
                        "always-on-top",
                        "Always on Top",
                        action=toggle_pin,
                        checked=False,
                    ),
                    None,
                    MenuItem("quit", "Quit", action="quit"),
                )
            ),
        ),
    )
)

tray = TrayOptions(tooltip="Notes", menu=Menu.tray_default())
app = App(menu=menu, tray=tray, close_to_tray=True)
```

`SplashOptions` (`pywing.splash`) has `text` (defaults to window title), `subtitle`
(default `"Loading…"`, `None` hides it), static `image` (PNG/BMP/JPEG or first GIF
frame), `animation` (GIF), and `animation_fps` (default 12.0). Splash is native
startup chrome; pass `splash=False` for apps that open immediately.

Open external web or email links in the OS default browser with
`pywing.shell.open_external_url(url) -> bool`. Only `http`, `https`, and `mailto`
schemes are accepted; other schemes and malformed URLs return `False`.

## Process-wide Python event bus

`pywing/events.py` is a thread-safe, synchronous in-process publish/subscribe bus
for decoupled notifications (for example plugin lifecycle notifications). It is
complementary to widget callbacks and Signals.

- `pywing.on(event, callback) -> unsubscribe_fn` subscribes on the default bus.
- `from pywing.events import off` calls `off(event, callback)` on the default bus;
  or simply call the zero-arg `unsubscribe_fn` returned by `pywing.on`.
- `pywing.emit(event, payload=None) -> int` notifies current subscribers and
  returns the number notified. Handlers take **one argument** (`payload`).
  Subscriber exceptions are logged and isolated from other subscribers.
- `from pywing.events import EventBus` creates an isolated bus with `.on`,
  `.off`, `.emit`, and `.clear` for tests or encapsulated subsystems.

```python
from pywing import Signal, emit, on

status = Signal("Idle")


def on_progress(payload: dict) -> None:
    done = int(payload["done"])
    total = int(payload["total"])
    status.set(f"Processed {done}/{total}")


unsubscribe = on("job-progress", on_progress)
emit("job-progress", {"done": 1, "total": 4})
assert status.value == "Processed 1/4"
unsubscribe()
```

Prefer direct calls between adjacent UI objects and Signals for local state; use
named bus events at plugin or cross-component boundaries. Always unsubscribe
long-lived listeners on shutdown to avoid stale callbacks.

## Built-in plugins: configure, instantiate, call directly

Built-ins in `plugins/config.py` `BUILTIN_PLUGINS`:

| Plugin name | Module / factory | Main factory options and Python methods |
| --- | --- | --- |
| `dialogs` | `pywing.plugins.dialogs:dialogs` | No-arg factory. `.open_file(...)`, `.open_files(...)`, `.save_file(...)`, `.pick_directory(...)`. Accept `title`, `default_path`, `filters=[{"name": "Text", "extensions": ["txt"]}]`; open/save return `str | None`, `open_files` returns `list[str]`. |
| `clipboard` | `pywing.plugins.clipboard:clipboard` | No-arg. `.read_text() -> str`, `.write_text(text) -> None` (plain text). |
| `notifications` | `pywing.plugins.notifications:notifications` | No-arg. `.send(title="", body="") -> None`. |
| `single_instance` | `pywing.plugins.single_instance:single_instance` | `app_id=None`, `on_second_instance=None` (callable `(args: list[str], cwd: str)`), `activate=True`. Emits `"second-instance"` with `{"args": [...], "cwd": "..."}`; shows main window by default; second launch exits startup. |
| `global_shortcut` | `pywing.plugins.global_shortcut:global_shortcut` | `shortcuts` sequence or mapping of strings. `.register(accelerator) -> {"shortcut", "id"}`, `.unregister(accelerator) -> bool`, `.unregister_all()`, `.is_registered(accelerator) -> bool`. Initial list registers on window ready. |
| `fs` | `pywing.plugins.fs:fs` | Sandboxed UTF-8 text access. `roots` (default deny), `read=True`, `write=True`, `create_dirs=True`, `delete=False`, `max_file_bytes=8 MiB`, `max_entries=2000`. |
| `updater` | `pywing.plugins.updater:updater` | Requires `public_key` and `url`; `channel="stable"`, `version=None`, `app_id=None`, `auto_check=False`, `check_interval_hours=24`, `timeout=15`, `language="auto"`, `app_name=None`, `icon=None`. See updater section below. |
| `sqlite` | `pywing.plugins.sqlite:sqlite` | `path=None` (defaults to per-user data dir + `filename`), `app_id="pywing-app"`, `filename="app.db"`, `foreign_keys=True`, `wal=True`. `.query`, `.query_one`, `.scalar`, `.execute`, `.executemany`, `.executescript`, `.transaction()`, `.connection`, `.close()`. |

Enable in `pywing.toml`. A plugin entry is `true`, `false`, or a table. Table keys
`enabled` (default `true`) and `factory` (`"module:function"`) are special; all
other table keys are passed as keyword arguments to the factory and validated
against its signature before calling it:

```toml
[plugins]
dialogs = true
clipboard = true
notifications = true

[plugins.fs]
roots = ["/Users/me/NotesData"]
read = true
write = true
delete = false

[plugins.sqlite]
app_id = "com.example.notes"
wal = true

[plugins.global_shortcut]
shortcuts = ["Ctrl+Shift+Space"]

[plugins.single_instance]
app_id = "com.example.notes"
activate = true
```

Important details:

- `fs` roots must already exist as directories when the factory runs. With empty
  `roots` every path is refused (`PermissionError`). Relative roots resolve
  against the process cwd, so use absolute roots in config. Paths outside roots,
  symlink escapes, disabled capabilities (`write`, `create_dirs`, `delete`), and
  binary/non-UTF-8 `read_text` content are refused.
  - `read_text(path)` returns a dict with `content`, `path`, `name`, `size`, and
    `mtime` (not a bare string).
  - `write_text(path, content, expected_mtime=None, create_parents=False)` does
    atomic replace and optional optimistic concurrency via `expected_mtime`.
  - Also `.read_dir(path, recursive=False, max_entries=None)`, `.exists(path)`,
    `.stat(path)`, `.mkdir(path, parents=False)`, `.delete(path, recursive=False)`.
- `sqlite` `.query()` returns `list[dict]`, `.query_one()` returns `dict | None`,
  `.execute()` commits and returns affected row count. Use SQL `?` parameters.
  `.transaction()` commits on normal exit and rolls back on exception. Without an
  explicit `path`, the database lives in `pywing.paths.user_data_dir(app_id)` and
  `sqlite3` is kept by fastbuild's pruning analysis because the plugin imports it.
- `global_shortcut` emits `"global-shortcut"` on the process bus with payload
  `{"shortcut": str, "id": int, "state": str}`; subscribe with
  `pywing.on("global-shortcut", handler)` where `handler(payload)` takes one dict.
  Duplicate registration raises `ValueError`; `.unregister` returns `False` if
  not registered. The plugin unregisters all shortcuts on shutdown.
- `single_instance` `on_second_instance(args, cwd)` is a Python callable, so pass
  it through the Python factory (`App(plugins=[single_instance(...)]`) rather than
  TOML. If configured in TOML, use `pywing.on("second-instance", handler)` for a
  one-argument dict handler.
- Plugins that use `self.services` (dialogs, clipboard, notifications, etc.)
  require `on_startup` to have run—normally call them after `App.run()` starts,
  such as inside button callbacks or `on_window_ready`.

### Calling plugin instances from app code

Keep the instance reference when passing Python plugins to `App(plugins=[...])`:

```python
from pathlib import Path

from pywing import App, Button, Column, NativeView, Signal
from pywing.plugins.dialogs import dialogs as make_dialogs
from pywing.plugins.fs import fs as make_fs

selected_path = Signal("")
dialogs_api = make_dialogs()

# roots must already exist. Use your configured workspace directory.
workspace_root = str(Path.home())


def choose_text_file() -> None:
    chosen = dialogs_api.open_file(
        title="Open text file",
        filters=[{"name": "Text files", "extensions": ["txt", "md"]}],
    )
    if chosen:
        selected_path.set(chosen)


# Create a sandbox rooted at an existing directory and call it directly later:
notes_fs = make_fs(roots=[workspace_root], write=False, delete=False)


def read_selected_note() -> str:
    result = notes_fs.read_text(selected_path.value)
    return str(result["content"])


open_btn = Button("Choose text file", on_click=choose_text_file)
view = NativeView(lambda: Column(open_btn, padding=24))
app = App(content=view, plugins=[dialogs_api, notes_fs])
```

In widget callbacks on that `app`, `choose_text_file` calls `open_file` on the
already-started plugin. In tests of pure `fs` or `sqlite` behavior you can call
their methods directly on a factory instance without running `App`.

If plugins were loaded from `pywing.toml`, find an instance by `.name` after
startup (for example in a button callback or plugin `on_window_ready`):

```python
from pywing.plugins.base import Plugin


def plugin_by_name(app, name: str) -> Plugin:
    for plugin in app.plugins.plugins:
        if plugin.name == name:
            return plugin
    raise KeyError(f"plugin not registered: {name}")
```

Do not register the same plugin name twice: `App(plugins=[...])` instances and
TOML-configured instances are combined, and `PluginManager.add` raises
`ValueError` on duplicate `name`. `app.register_plugin(plugin)` (or
`app.plugins.add(plugin)`) works only before `App.run()` starts.

Built-in classes may still expose internal compatibility metadata in their
modules; application code should use their public Python methods directly and
never build a custom method-dispatch layer on top of them.

## Writing custom plugins

Subclass `pywing.plugins.base.Plugin` (`plugins/base.py`):

- Set a non-empty unique `name` (without `:` or `|`).
- `on_startup(self, ctx: PluginContext) -> bool | None`: call
  `super().on_startup(ctx)` (which stores `self._services` for `self.services`)
  and return `True` (returning `False` aborts startup cleanly without showing the
  primary window). `PluginContext` fields are `ctx.app`, `ctx.base_dir` (`Path`),
  and `ctx.services`.
- `on_window_ready(self, window_id: int) -> None`: native window and UI context
  are ready; good place for initial window-bound work (such as registering
  global shortcuts).
- `on_shutdown(self) -> None`: release resources in reverse startup order.
  Always let `on_shutdown` tolerate partially initialized state.
- `self.services` is `PlatformServices` (`dialogs`, `clipboard`,
  `notifications`, `global_shortcut`, `single_instance`, etc. services where
  supported). It raises `RuntimeError` before startup.
- Expose ordinary public Python methods and call them directly on the plugin
  instance. Do not define a `commands()` method or expect a registry context
  attribute.

Example custom plugin and direct instance usage:

```python
from pathlib import Path

from pywing.plugins.base import Plugin, PluginContext


class NotesStorePlugin(Plugin):
    name = "notes_store"

    def __init__(self, filename: str = "notes.txt") -> None:
        super().__init__()
        self.filename = filename
        self._file: Path | None = None

    def on_startup(self, ctx: PluginContext) -> bool:
        super().on_startup(ctx)
        self._file = Path(ctx.base_dir) / self.filename
        return True

    def append_line(self, text: str) -> None:
        if self._file is None:
            raise RuntimeError("notes_store is not started")
        with self._file.open("a", encoding="utf-8") as handle:
            handle.write(text.rstrip("\n") + "\n")

    def on_shutdown(self) -> None:
        self._file = None


def create() -> Plugin:
    return NotesStorePlugin()


store = NotesStorePlugin()
# Later, after App(content=..., plugins=[store]).run() starts the app:
# store.append_line("hello")
```

`create()` above is the factory convention used by both local and package
plugins. When writing tests, pass an explicit `base_dir` to `PluginContext` if
calling `on_startup` manually.

### App-local plugins with `pyw plugin new`

From an app directory (or pass `--path <app_dir>`):

```bash
pyw plugin new my_tool
pyw plugin list
```

`plugin_new_cmd` (`cli.py`) canonicalizes the name to lowercase underscores
(ASCII identifier starting with a letter), refuses built-in names and already
configured plugin names, and creates:

- `src-pywing/plugins/my_tool.py` (or `project.entry.parent / "plugins/my_tool.py"`)
  containing a `Plugin` subclass and `create() -> Plugin` factory;
- `src-pywing/plugins/__init__.py` and `README.md` if missing;
- an appended block in `pywing.toml`:
  ```toml
  [plugins.my_tool]
  factory = "plugins.my_tool:create"
  ```
  (factory module path `plugins.my_tool` is relative to `src-pywing` on
  `sys.path`). Additional `[plugins.my_tool]` table keys become keyword args to
  `create`, so update `create(**options)` in the module when you add custom
  options. The generated template's `create()` takes no arguments, so leave it
  at zero options until you extend its signature.

`pyw plugin new` only scaffolds the module and config; add public methods and
call them from app code. `pyw plugin list` (and `--json`) lists built-ins and
project plugin configuration status. `pyw plugin` has only `new` and `list`
subcommands.

### Standalone plugin packages with `--package`

```bash
pyw plugin new my_tool --package
cd pywing-plugin-my-tool
uv pip install -e .        # or: python -m pip install -e .
```

`--path <dir>` chooses the parent directory for the package (default cwd).
`package_template.py` normalizes `my-tool`, `my_tool`, `pywing-plugin-my-tool`, or
`pywing_plugin_my_tool` to:

- distribution directory/name `pywing-plugin-my-tool`;
- plugin entry-point name `my_tool`;
- import package `pywing_plugin_my_tool` at `src/pywing_plugin_my_tool/__init__.py`;
- `pyproject.toml` entry:
  `[project.entry-points."pywing.plugins"]` with
  `my_tool = "pywing_plugin_my_tool:create"`.

Install the package into the app's Python environment, then enable it in
`pywing.toml`:

```toml
[plugins]
my_tool = true
```

Resolution (`plugins/config.py`) checks a `[plugins.<name>]` `factory` override
first, then built-ins, then `pywing.plugins` entry points, then the module
convention `pywing_plugin_<name>:create`. Package metadata `Requires-Dist` for
`pywing` is checked by `_check_compatibility`: inspect the generated
`pyproject.toml` `pywing` requirement and update it to a range that includes the
pywing version your app runs. Add `Requires-Dist` dependencies or hook/include
settings needed for packaging, and give `create` keyword parameters if you pass
plugin options in TOML. Third-party plugin compatibility and factory errors are
checked by `pyw doctor` and `pyw build`.

## Auto-update (`updater` plugin and release CLI)

The updater requires the optional dependency `cryptography` (declared by
`pywing[updater]`). Install the `updater` extra in build/dev environments:

```bash
python -m pip install "pywing[updater]"
# or in a uv project: uv sync --extra updater
```

1. Generate an Ed25519 key pair (kept outside the project by default at
   `~/.pywing/keys/pywing-update.key` and `.pub`; never commit or bundle the
   private key):

   ```bash
   pyw update-keygen
   # optional: --out-dir /secure/keys (refuses overwrite unless --force)
   ```

2. Configure the public key and feed base URL in `pywing.toml`:

   ```toml
   [plugins.updater]
   url = "https://github.com/OWNER/REPO/releases/latest/download/"
   public_key = "PASTE_PUBLIC_KEY_BASE64_FROM_UPDATE_KEYGEN"
   channel = "stable"
   auto_check = false
   language = "auto"
   # version = "0.1.0"       # optional when pyproject.toml [project].version is set
   ```

   Feed `url` must be http(s) without credentials, query, or fragment; plain
   `http` is accepted only for loopback hosts. Other options are
   `check_interval_hours` (0.01..720, default 24), `timeout` (1..120 seconds),
   `version`, `app_id`, and `icon`. If `version` and `pyproject.toml`
   `[project].version` are both absent, manifest generation cannot resolve a
   version. `app_id` defaults to `bundle_id` (or `com.pywing.<name>`) via
   `default_app_id`.

3. Build an **update-capable** bundle format and sign the feed:

   - Windows in-place updates use `installer` (Inno Setup): `pyw build --bundle installer`.
   - macOS in-place updates use `zip` containing the `.app` bundle: `pyw build --bundle zip`.
   - Set `PYWING_UPDATE_PRIVATE_KEY_FILE` to the private key path (or
     `PYWING_UPDATE_PRIVATE_KEY` to its base64 string in CI secrets). Build also
     supports `PYWING_UPDATE_REQUIRE_KEY=1` to fail instead of skipping feed
     generation when no private key is set.
   - `write_update_feed` verifies the derived public key equals
     `[plugins.updater].public_key`, then writes signed
     `update-<platform>-<arch>.json` into the build output directory alongside
     the installer artifact. Other bundle formats skip feed generation.
   - In-place installation supports Windows Inno Setup installers and macOS
     `.app` ZIP bundles; the update runs after the old app exits and validates
     hashes and (on macOS) bundle id/code signature.

4. Publish manifests and installers atomically to a GitHub Release:

   ```bash
   pyw update-publish --repo OWNER/REPO --dry-run
   pyw update-publish --repo OWNER/REPO
   ```

   `update-publish` uploads binaries into a draft release first, uploads
   `update-*.json` last, and only then publishes the release so
   `releases/latest/download/` never serves half-uploaded assets. Useful options:
   `--path`, `--dist-dir`, `--tag`, `--version`, `--title`, `--body`, `--draft`,
   `--prerelease`, `--platform` (for example `windows/x64`), `--files` (repeatable),
   `--overwrite` (for unpublished drafts), and `--token` (defaults to
   `GITHUB_TOKEN`, `GH_TOKEN`, or `gh auth token`).

Runtime usage:

- Simplest: keep a reference to an `UpdaterPlugin` passed to
  `App(plugins=[plugin])` (or get the TOML-loaded instance by name from
  `app.plugins.plugins`) and call `plugin.open_window(auto_check=True)` from a
  menu item or button after the main window is open. On Windows/macOS this opens
  a native child window (`label="pywing-updater"`) backed by
  `UpdaterNativeController` in `pywing.plugins.updater_native`, whose Signals
  render state and which runs check/download/install actions for the user.
  `open_window` focuses an already-open updater window and returns its window id.
- Direct Python methods: `.info()`, `.check(user_initiated=True)`,
  `.download(version=None)`, `.install(version=None)`, `.cancel_download() -> bool`,
  `.skip_version(version=None)`, `.set_automatic_checks(enabled=True)`,
  `.set_automatic_downloads(enabled=True)`. These return status snapshot dicts
  (except `cancel_download`); direct `check` and `download` perform network/disk
  work synchronously, so run them on a worker thread for custom UI.
- State snapshots are also published on the process event bus as
  `"updater-event"` (`UPDATER_EVENT`) via `pywing.on("updater-event", handler)`
  with keys such as `state`, `version`, `availableVersion`, `progress`,
  `downloadedBytes`, `totalBytes`, `notes`, and `error`.

## Everyday CLI workflow (`pyw`)

Run `pyw --help` or a subcommand's `--help` against the installed package. The
top-level commands are `new`, `init`, `dev`, `build`, `doctor`, `plugin`
(`new`, `list`), `skills` (`list`, `get`, `install`), `automation` (`list`,
`open`, `windows`, `snapshot`, `click`, `press`, `fill`, `key`, `type`, `text`,
`screenshot`, `close`), `update-keygen`, and `update-publish`.

### Development

```bash
pyw dev                          # walk up from cwd to find pywing.toml
pyw dev --path path/to/app       # explicit project directory
pyw dev --no-reload              # disable Python/.toml restart watching
pyw doctor                       # human-readable environment report
pyw doctor --json                # structured checks with remediation
```

`pyw dev` launches the native C++ host (`pywing_host`) for `[app].entry`. It sets
`PYWING_DEV=1` (so automation is enabled by default unless disabled via env) and
restarts the native host when `.py` or `.toml` content changes under the project
(`watchdog`). There are no frontend compilation steps or frontend dev servers.
You can also run `python src-pywing/main.py` directly from an activated
environment.

`pyw doctor` performs read-only checks (and redacts home paths and common secrets
in output): OS/CPU platform, Python >= 3.12, pip and optional uv, fastbuild and
launcher readiness, native host/shim binaries for Windows or macOS, native build
stamps, build cache, and configured plugin resolution/compatibility/factory
loading. Its exit code is nonzero when a blocking check fails.

### Packaging with `pyw build`

```bash
pyw build --bundle dir
pyw build --bundle app --no-sign              # macOS .app without signing/notarizing
pyw build --bundle dmg --no-sign              # macOS .dmg
pyw build --bundle zip --no-sign              # macOS/Windows zip
pyw build --bundle installer                  # Windows Inno Setup installer
pyw build --console                           # attach console (Windows; macOS app bundles)
```

Options are `--path`, `--bundle {dir,app,dmg,zip,installer}`,
`--console/--no-console` (default `--no-console`), and `--no-sign` (skips macOS
code signing and notarization for `.app`/`.dmg`/`.zip`). `pyw build` packages the
native Python app directly with fastbuild—there is no frontend build step.

Packaging checks to keep green:

- Dynamic imports: add missing distribution/module references to
  `include_packages`, stdlib modules to `include_stdlib`, or adjust
  `prune_stdlib = false` temporarily to diagnose pruning issues. `prune_pywin32`
  similarly trims pywin32 on Windows.
- Optional plugin requirements: `updater` adds `cryptography>=43` to build
  requirements automatically when enabled, and plugin `plugin_import_targets`
  are included for dependency scanning. Third-party package distributions must
  be installed in the environment running `pyw build`.
- Resources: include non-Python assets with `extra_resources` and read them via
  `resources_path()` (not a cwd-relative path that breaks after install).
- Signing/notarization on macOS: `[build]` `sign`, `signing_identity`,
  `hardened_runtime`, `entitlements`, `notarize`, `notarize_keychain_profile`,
  or `--no-sign` for local unsigned test builds. Windows installer metadata uses
  `publisher` and `icon`.

## Native C++ source changes and prebuilt stamps (pywing contributors)

In a pywing source checkout, native binaries embed a source hash stamp computed
from watched files (`native/include/`, `native/ui/`, `native/host/`,
`native/pywing_ui.cpp`, `native/pywing_native.cpp`, `src/pywing/ui/protocol.py`,
and build scripts). After editing C++/ObjC++/header native sources or build
scripts:

1. Let `pyw dev` / `pyw doctor` detect stale local host stamps, or run
   `pyw doctor --json` to see `native-host-freshness` and
   `native-prebuilt-freshness` results.
2. Rebuild the official prebuilt host and native UI library **on each matching
   target OS** (the script enforces this) into
   `src/pywing/platforms/<win|mac>/bin`:

   ```bash
   # Windows (on a Windows machine):
   python scripts/native_prebuilt_check.py build --platform win32
   # macOS (on a Mac):
   python scripts/native_prebuilt_check.py build --platform darwin
   ```

   These call the official `scripts/build_native.*` and `scripts/build_host.*`
   scripts and then verify the freshly built binary stamps.

3. Verify committed prebuilt binaries and protocol version agreement:

   ```bash
   python scripts/native_prebuilt_check.py verify --platform darwin
   # or: --platform win32, or --platform all (checks both + protocol constants)
   ```

   `verify` checks `PROTOCOL_VERSION` in `src/pywing/ui/protocol.py` against
   `PN_UI_PROTOCOL_VERSION` in `native/include/pn_ui.h` as well as binary source
   stamps. If protocol constants or C ABI change, update Python and C++ headers
   and both platform binaries together; never disable stamp checks to hide a
   stale native library.

See `pyw skills get testing` for unit, native engine, and real-window E2E testing,
and `pyw skills get automation` for driving a live native app from the shell.
