# API

[English](/api) | [中文](/zh/api)

## Python (`import pywing`)

### `App(...)`

```python
App(*, title=None, width=None, height=None, url=None, debug=False,
    base_dir=None, registry=None, close_to_tray=False, tray=None,
    menu=None, splash=True, background=None, background_destroy_after=None,
    plugins=None)
```

Most options default to values in `pywing.toml` when a project is found next to `base_dir`.

| Option | Type / default | Description |
| --- | --- | --- |
| `title` | `str` / toml `app.title` | Window title. |
| `width`, `height` | `int` / `960`, `640` | Initial window size. |
| `url` | `str` / toml `app.url` | Default `pywing://localhost/` (serves `frontend_dist`); `pyw dev` overrides with Vite URL. |
| `debug` | `bool` / `False` | Enable WebView DevTools and include tracebacks in error replies. |
| `base_dir` | `str \| Path` / cwd | Directory containing `pywing.toml` (or project root). |
| `plugins` | `Sequence[Plugin]` | Plugin instances to register (in addition to `[plugins]` in `pywing.toml`). |
| `menu` | `Menu` | Native window menu bar (Windows). |
| `tray` | `bool \| TrayOptions` | Enable system tray icon; `True` uses default Show/Hide/Quit menu. |
| `close_to_tray` | `bool` / `False` | Hide window instead of quitting when closed to tray. |
| `splash` | `bool \| SplashOptions` / `True` | Startup splash shown on the **primary window only** until the frontend loads (secondary `open()` windows never show it). |
| `background` | `str` | Hex window background color (e.g. `"#ffffff"`), avoids white flash. |
| `background_destroy_after` | `float \| None` / `None` | Windows: seconds before a hidden/minimized WebView is destroyed. `None` keeps it suspended with page state intact; a numeric delay frees more memory but reloads the page on restore. |
| `registry` | `CommandRegistry` | Custom command registry (defaults to the global registry). |

On Windows, hiding or minimizing a window also hides and suspends its WebView2
and selects the low memory usage target. Showing or restoring resumes it. With
`background_destroy_after`, restore recreates the WebView and reloads the page,
so frontend state must be persisted by the application if it is needed.

Methods:
- `app.run()` — create the native window and block until the app exits.
- `app.register_plugin(plugin)` — add a `Plugin` before `run()`.

`app.options` is a `WindowOptions` instance (experimental, frozen dataclass).
`App()` with neither `content=` nor `url=` defaults to an empty `NativeView` (`Column(width="fill", height="fill")`); `pyw new` scaffolds `ui = "native"` pure Python apps with no Vite/npm. New setting composites are exported from `pywing.ui` only (not top-level `pywing`).
On macOS, `WindowOptions.material` / `App(material=...)` / `[app].material` in
`pywing.toml` sets a whole-window background material: `"glass"` uses
`NSGlassEffectView` (Regular Liquid Glass on macOS 26+, falling back to
`NSVisualEffectView` on older macOS), `"glass-clear"` uses `NSGlassEffectViewStyleClear`
where available, and `"vibrancy"` uses `NSVisualEffectView`. Setting a material
makes the window non-opaque, extends content into the transparent titlebar
(`fullSizeContentView`, hidden titlebar separator and hidden window title text, so
leave top padding for the traffic-light buttons), and makes `WKWebView` transparent
so HTML pages should use a transparent `body` background. Root containers should
avoid painting an opaque `background` or they will cover the glass. Other platforms
ignore the option. Runtime controllers also expose `set_material(material)` with
`"none"` (or `None`) to turn it off.

Native settings composites (`pywing.ui`): `Card` (rounded theme-surface group container),
`Divider` (`inset` indents its leading edge), `SettingRow` (leading icon/badge or custom
element + label/hint on the left, trailing control/chevron on the right), `SegmentedControl`
(capsule track, native white-capsule default when `accent=None` or accent-colored selection,
`←`/`→` keyboard navigation, `role="radiogroup"`), `SearchField` (rounded input with search
icon and inline clear button), and `Sidebar` (grouped items, colored icon badges or custom
`icon` elements, `searchable` filter, `badge` count pill / `trailing` slot, `↑`/`↓` selection
navigation). `Text` accepts reactive `font_weight` (`Signal`/`Binding`) and `padding`.
Additional built-in vector `Icon` names include `search`, `wifi`, `bluetooth`, `globe`,
`battery`, `gear`, `sun`, `moon`, `display`, `sound`, `bell`, `lock`, `person`, `menu`,
`wallpaper`, `accessibility`, `hourglass`, `info`, `drive`, and `chevron-left`. `Slider` is an engine-backed native slider (6pt track, 20x16pt oblate white thumb,
`min`/`max`/`step`, smooth C++ pointer dragging emitting float change events, plus
keyboard arrow/Home/End support, `role="slider"` and `numeric_value` reporting).
`Switch` defaults to measured macOS Liquid Glass proportions (36x16pt track, 21x14pt oval
thumb (inset 1pt), `#dcdcdc` off track and `#007aff` accent). `Select` defaults to a
compact borderless label + capsule-chevron button that opens a native-style menu
(24pt option rows, 6pt menu inset, left check gutter, `#007aff` selected row with
white checkmark and text, width fitted to the widest option). Default colors
of `Select`, `Switch`, `Tabs`, `Checkbox`, and `TextField` follow the current engine theme
(updated via `set_theme` / `NativeView(theme=...)`), falling back to `Theme.dark()` colors
when a dark theme is set; explicit color arguments still override the theme.
On Windows, windows and default tray icons use the bundled pywing logo unless
`icon` / `setIcon` specifies another `.ico`; `setIcon(null)` restores the default.
Packaged `.exe` files embed the same logo by default (custom `[build].icon` overrides it).
On Windows, `WindowOptions.browser_accelerator_keys` defaults to `False` outside
debug mode: browser-chrome shortcuts (`Ctrl+P`, `Ctrl+F`, `F5`, etc.) do not
trigger native print/find/reload while DOM `keydown` still reaches JavaScript.
When `App(debug=True)` is used, accelerators remain enabled so F12 /
`Ctrl+Shift+I` can still open DevTools. To opt back in for a non-debug window,
replace options before `app.run()`:

```python
from dataclasses import replace

app.options = replace(app.options, browser_accelerator_keys=True)
```

The native setting requires WebView2's `ICoreWebView2Settings3`; older runtimes
or older native shims that lack it fall back non-fatally. It is ignored by
macOS and Linux hosts.

### `@command`

```python
from pywing import command

@command
def greet(name: str = "world") -> str: ...

@command(name="my.custom_name")
async def fetch_data(url: str): ...
```

- Registers a Python callable under `name` (defaults to function name).
- Input from `invoke(cmd, args)` is bound by parameter name from the `args` dict. If exactly one parameter is unfilled and `args` is a non-empty dict, the whole `args` dict is passed to that parameter (convenient for `def create(item: dict)`).
- `async def` runs on the host asyncio loop; plain `def` runs on a worker thread.
- Raising an exception rejects frontend `invoke()` with a plain `Error` carrying `str(exc)` (plus `traceback` field only when `App(debug=True)`). Avoid leaking sensitive internals in exception messages.
- With supported parameter annotations (primitive/container/`Union`/`Literal`/`Enum` types, `@schema`/`@dataclass`, or `TypedDict`), arguments are converted at the IPC boundary before the handler runs; conversion failures reject with `InvokeError` (`code: "validation_error"`, structured field issues in `details.issues`). Return values are serialized to JSON without return-schema validation. See **Typed IPC and code generation (Experimental)** below.

### `emit(event, payload=None, *, window=None, hwnd=None) -> bool`

Sends a JSON-serializable `payload` to frontend `listen(event, ...)` handlers. Broadcasts to all windows by default; pass `window` (window id / HWND) or `hwnd` to target one. Safe to call from any thread. Returns `False` when no window host is attached (event dropped without raising). For a typed, reusable event declaration with payload validation, use `typed_event(...)` (see Typed IPC section).

Early-event buffering (works for `emit`, `typed_event`, and plugin events across Windows, macOS, and Linux):

- **Before page load completes**: the host holds outbound push events (messages without an `"id"`; `invoke` command replies are **never** delayed) in a per-window FIFO queue (`max 200` per window, oldest evicted on overflow) until the page finishes loading (`navigation_completed` on WebView2, `didFinishNavigation` on WKWebView, WebKit `LoadEvent.FINISHED`), then flushes them in order after bridge re-injection. Reload/navigation sets the window back to not-ready so events during reload are also held; closing a window discards its pending early events.
- **Before DOMContentLoaded in the bridge**: `bridge.js` also buffers up to `500` push events that arrive with no listener while `document.readyState === "loading"` (never `"close-requested"`), and delivers them in order at `DOMContentLoaded` (after deferred/module scripts run).
- **After DOM ready**: unlistened events drop immediately as before — `unlisten()` still guarantees no later event is replayed when you subscribe again. Events emitted before `EMITTER` transport attaches (very early pre-host startup) still return `False` and drop.

### Menus and tray

`Menu(items=(... , None, ...))` — ordered entries; `None` is a separator. `Menu.tray_default()` returns a Show / Hide / Quit menu.

`MenuItem(id, label, action=None, enabled=True, submenu=None)` (frozen dataclass):

| Field | Description |
| --- | --- |
| `id` | Unique identifier string. |
| `label` | Display text. |
| `action` | `"quit"`, `"show"`, `"hide"`, or a zero-argument Python callable. Omit on submenu parents. |
| `enabled` | Whether the item can be clicked. |
| `submenu` | Nested `Menu` to make this item a parent. |
| `accelerator` | Optional display-only shortcut hint on leaf items (e.g. `"Ctrl+S"`). Right-aligned on Windows (`\t`), appended as a suffix on Linux GTK; does not register or trigger any shortcut. |
| `checked` | Initial checkmark on leaf items (`bool`, default `False`), shown on Windows, macOS, and Linux. Update at runtime with `set_checked` / `menu.setChecked`. |

`TrayOptions(tooltip="", icon=None, menu=None)` — `icon` is a path to an image; `menu` defaults to `Menu.tray_default()`.

```python
from pywing import App, Menu, MenuItem, TrayOptions

App(
    tray=TrayOptions(tooltip="My App"),
    close_to_tray=True,
).run()
```

`accelerator` is a pure hint on Windows and Linux (control characters are rejected, and submenu labels ignore it); macOS hints are deferred because native `keyEquivalent` also intercepts and fires the menu action. Shortcut handling still belongs in your JS (see capture-phase handling in Quickstart). Runtime label text changes are not exposed yet.

#### Runtime menu updates (`set_checked` / `set_enabled`)

Update **window menu bar** items by `MenuItem.id` from Python or from JS (experimental `menu` namespace in `@pywing/api`):

```python
from pywing.menu import set_checked, set_enabled

set_checked("wrap", False)     # -> True if item found and updated, False if id not found
set_enabled("save", False)
```

```js
import { menu } from "@pywing/api";

await menu.setChecked("wrap", true);   // -> boolean (true if found)
await menu.setEnabled("save", true);
// Equivalent IPC: await invoke("menu_set_checked", { item_id: "wrap", checked: true });
```

- Both Python functions and JS calls are **thread-safe**: native calls are marshalled onto the UI thread (safe both inside menu `action` callbacks on the UI thread and from background Python threads).
- Return `True` when the item id exists and was updated, `False` for an unknown id (rather than raising). Empty/non-string ids raise `ValueError`; calling Python `set_checked`/`set_enabled` when no app is running raises `RuntimeError`.
- Scope: applies to the primary window's menu bar items (tray context menus are not targeted). On Linux GTK, `set_checked` updates items rendered as native check items and returns `False` for items created as plain `Gtk.MenuItem` (initial `checked=False`); Windows and macOS update any leaf item.

#### Context popup menus (`popup` / `popup_menu`)

Show a native context menu and get the selected `id` back (or `null` / `None` if the user presses Esc or clicks outside). Supported on **Windows, macOS, and Linux**.

```js
import { menu } from "@pywing/api";

// On a contextmenu handler: pass e.clientX / e.clientY (or omit both for cursor pos).
window.addEventListener("contextmenu", async (e) => {
  e.preventDefault();
  const picked = await menu.popup(
    [
      { id: "rename", label: "Rename", accelerator: "F2" },
      null, // separator
      { id: "enabled", label: "Enabled toggle", checked: true },
      { id: "more", label: "More", submenu: [{ id: "export", label: "Export" }] },
    ],
    { x: e.clientX, y: e.clientY } // omit options (or x/y) to pop at the mouse cursor
  );
  if (picked === "rename") {
    // handle in JS
  }
});
```

```python
from pywing.menu import popup_menu

picked = popup_menu(
    [{"id": "ok", "label": "OK"}, None, {"id": "del", "label": "Delete"}],
    # x=120, y=80  # optional CSS client coords; omit both to use cursor position
)
```

Rules and behavior:
- Items are `{ id, label, enabled?, checked?, accelerator?, submenu? }` dicts (`null`/`None` is a separator); you can also pass a `pywing.Menu` from Python. `id` values must be non-empty strings and **unique across the whole tree** (submenus count too); empty item/submenu lists raise `ValueError`.
- **Popup never runs `MenuItem.action`** — actions are stripped internally so picking an item never double-fires Python callbacks or built-in `"quit"`. The caller handles the returned `id` (or `None`/`null` when cancelled).
- Coordinates: omit both `x` and `y` to use the current mouse cursor position; pass both for `event.clientX`/`event.clientY` CSS client coordinates (host converts to native screen/view coordinates on each platform). Passing only one raises `ValueError`.
- `checked` and `enabled` render natively inside popup items (`accelerator` hint text renders on Windows and Linux). Blocking inside the host never blocks your JS: on Windows it runs `TrackPopupMenu` on the UI thread; on macOS `popUpMenuPositioningItem` on the AppKit main thread; on Linux GTK `menu.popup` is asynchronous and waits on completion signals (worker callers block on an Event while GTK's main loop runs; synchronous Python callers on the GTK main thread run a bounded nested loop).

### Window handle (Python)

`from pywing import get_window` returns the primary `WindowController` for Python-side control (`show`, `hide`, `close`, `set_title`, `set_size`, etc.). For rich per-window control from JS, prefer `@pywing/api`'s `getCurrentWindow()`. `close(window=..., force=False)` participates in window close interception by default (see `close-requested` below); `force=True` bypasses both interception and `close_to_tray` and destroys the window immediately.

### Helpers

- `resources_path() -> Path` — bundle resource directory in packaged builds (`extra_resources` destination root), or project root in development.
- `from pywing.project import resolve_app_root` — pass `resolve_app_root(Path(__file__).resolve())` as `base_dir` so `src-pywing/main.py` finds `pywing.toml` both in dev and in packaged bundles.

## JavaScript (`@pywing/api`)

Import everything from `@pywing/api` (subpath imports `@pywing/api/core`, `/event`, `/window`, `/plugins`, `/mocks` also work).

### Commands and events

| Export | Signature | Notes |
| --- | --- | --- |
| `invoke` | `invoke<T>(cmd: string, args?: object): Promise<T>` | Call a Python `@command` or `plugin:<name>\|<method>`. |
| `listen` | `listen<T>(event: string, cb: (e: { event: string; payload: T }) => void): () => void` (plus `"close-requested"` overload) | Subscribe to backend `emit()`, plugin events, or `close-requested`; returns an unsubscribe function. |
| `event` (Experimental) | `event<T>(name: string): { name: string; on(cb: (payload: T) => void): () => void; once(cb: (payload: T) => void): () => void }` | Typed event handle (used by generated `events` object, or usable directly): `on`/`once` pass `payload` directly and return unsubscribe functions. |
| `whenBridgeReady` | `whenBridgeReady(timeoutMs = 5000): Promise<void>` | Resolves once the native bridge is injected; rejects with `InvokeError` (`"bridge_unavailable"` or `"timeout"`). |
| `isBridgeAvailable` | `isBridgeAvailable(): boolean` | Sync check for native bridge presence (false in a plain browser). |
| `InvokeError` | `class InvokeError extends Error { code: string; details?: unknown }` | Thrown by `whenBridgeReady`/version checks and typed IPC parameter conversion failures (`code: "validation_error"`). Other Python command failures reject with a plain `Error`. |

### Typed IPC and code generation (Experimental)

`pyw types` inspects your Python `@command` functions in an isolated child process and generates a TypeScript module with model type aliases, a `PywingCommandMap` type, and an `api` object of typed functions — so command names, argument shapes, and result types are checked by `tsc` at compile time instead of relying on hand-written `invoke<T>("...")` casts.

1. Write typed Python commands:

```python
from dataclasses import field
from pywing import command, schema

@schema
class MoveArgs:
    path: str = field(metadata={"description": "Target path"})
    dry_run: bool = False

@schema
class MoveResult:
    ok: bool
    message: str

@command
def move_file(args: MoveArgs) -> MoveResult:
    # Inside the handler, args is a real MoveArgs dataclass instance.
    return MoveResult(ok=True, message=f"checked {args.path}")
```

2. Generate the frontend wrapper and import `api`:

```bash
pyw types                      # writes src/generated/pywing.ts (or [ipc].types_out)
pyw types --check              # CI check: fails if generated file is missing/stale (no writes)
pyw types --out src/lib/ipc.ts # custom output path (relative to project root)
pyw types --stdout             # print generated TS to stdout
pyw types --module extra_cmds  # also import additional Python modules holding @command handlers
```

```ts
import { api } from "./generated/pywing";

const result = await api.moveFile({ args: { path: "a.txt", dry_run: true } });
// result is typed as MoveResult (no manual Promise<T> assertion).
// Compile error: await api.moveFile({ args: { path: 123 } });
```

- **Automatic generation in `pyw dev` and `pyw build`**: once a generated output file exists (i.e. you ran `pyw types` once) or `[ipc].auto_generate = true` is set in `pywing.toml`, both `pyw dev` and `pyw build` regenerate types automatically. Set `auto_generate = false` or pass `--no-types` to either command to disable it for a run. Apps without a generated file and with no explicit opt-in do nothing (zero effect on non-typed apps).
  - `pyw dev` generates once at startup (both `--reload` and `--no-reload`) and again before restarting Python on backend source changes; it **only writes the file when content changed** (LF endings) so unchanged models never trigger Vite reload loops. Generation failures in dev are logged as warnings (`typed IPC types generation skipped` / `python-change hook failed`) and keep the previous `.ts` file and dev session running while you edit. No watch is run in `--no-reload` mode (initial run only).
  - `pyw build` regenerates **before** running `before_build_command` (Vite build), so the bundled frontend receives fresh types. Generation or invalid `[ipc]` config errors **fail the build** with a clear message (`pass --no-types to skip`) rather than silently shipping a stale TS client.
- **Naming rules**: client function names are **camelCase** derived from the command name (`read_file` → `api.readFile`, existing camelCase names kept as-is); **argument keys always keep exact Python parameter names** (typically snake_case, e.g. `max_results`) because Python binds by keyword name. Model names are the Python class names (`MoveArgs` → `export type MoveArgs = { ... }`). Both sync `def` and `async def` commands return `Promise<R>`; `-> None` maps to `Promise<void>`.
- **Discovery**: `pyw types` loads `pywing.toml`'s `[app].entry` (with the entry's parent directory on `sys.path`) plus any `--module` arguments in a fresh subprocess, then collects `@command` handlers whose source file lives inside the project root (built-in window/menu/plugin commands and `plugin:...` names are excluded). Avoid top-level side effects in modules outside `if __name__ == "__main__":` guards. Generated files use LF line endings so `--check` works across Windows/Linux.
- **Supported type subset** (shared by the TS generator and runtime converter):
  - `str`/`int`/`float`/`bool`/`None` → `string`/`number`/`number`/`boolean`/`null`; parameters with Python defaults become optional TS properties (`foo?: T`).
  - `list[T]` → `Array<T>` (`list` → `Array<unknown>`), `dict[str, V]` → `Record<string, V>` (`dict` → `Record<string, unknown>`), tuples, `Union` / `T | None`, `Literal[...]`, string/int `Enum`, `@schema`/`@dataclass` (defaults and default factories supported), and `TypedDict` (honors `__required_keys__`). `Annotated[T, ...]` renders as `T`; metadata does not add runtime constraints.
  - `Path`, `datetime`, `date`, `UUID` → `string` on the wire. Explicit `Any` maps to `unknown` (never `any`).
  - **Explicit errors instead of silent `any`**: unsupported annotations (e.g. `set[T]` or arbitrary custom classes), `*args`/`**kwargs` command parameters, non-string/int enum values, duplicate camelCase function names, and duplicate model class names fail generation with an error naming the offending command. Untyped parameters map to `unknown`.
  - Schema classes can use `field(metadata={"description": "..."})`; the description is emitted as JSDoc. `@schema` is a standard dataclass decorator with a PyWing marker, so no model base class or extra dependency is needed. Both `@schema` and `@schema(...)` are supported; keyword options such as `slots=True`, `kw_only=True`, and `frozen=True` are forwarded to `dataclasses.dataclass`. `init=False` fields are optional in generated TypeScript.
- **Forward reference resolution**: `@command` and `typed_event` resolve and cache parameter/payload and nested model field annotations when the declaration executes, while local names are still in scope. Local types and self-/mutually-recursive models declared in the same scope are supported. Unresolvable annotations raise `TypedIpcError` with field names instead of falling back to raw strings or skipping conversion.
- **Runtime conversion & serialization**:
  - After signature binding and `apply_defaults()`, supported parameters are converted structurally using Python type annotations. Dictionaries become `@schema`/`@dataclass` instances, nested containers are converted recursively, and `Enum`, `Path`, `datetime`, `date`, and `UUID` values are materialized. Missing required dataclass fields and malformed container/model shapes produce conversion errors. Defaults and default factories are applied by the dataclass constructor, and extra input keys are ignored for both dataclass and `TypedDict` fields. `init=False` fields are ignored on input; `to_wire()` still includes their values on output. Conversion is limited to depth 64 and deeper structures fail with a structured error.
  - Scalars (`str`/`int`/`float`/`bool`) pass through without strict runtime type checking or string-to-number coercion. `Literal` values are matched and `TypedDict` remains a dict while known fields are converted and required keys are checked. Unions select exact matches (None, literals, existing model instances, exact scalar types) before structural conversions, then prefer schema/dataclass branches over generic object/container fallbacks. If multiple distinct branches tie at the highest priority, conversion fails with an `ambiguous union value` error instead of silently choosing the first. `Any` and unannotated values pass through; unsupported annotation shapes such as `set[T]` or `dict[int, ...]` produce conversion errors.
  - Annotation value ranges are shared by code generation and runtime validation: `dict` keys must be `str`, `Enum` values must be all `str` or all `int` (no booleans), and `Literal` values must be `str`/`int`/`bool`. `Annotated[T, ...]` always converts as `T` and ignores its metadata.
  - On conversion failure, `IpcRouter` returns `code: "validation_error"` and `details: { issues: [{ path: [...], message: "..." }] }`. Raw `window.pywing.invoke` rejects with an `Error` carrying `.code`/`.details`; `@pywing/api`'s `invoke` wraps those into an `InvokeError` (`instanceof InvokeError` works). Other command exceptions keep rejecting with plain `Error` (or `InvokeError` only when `code` is present).
  - **Return values are serialized, not schema-validated**: every result is passed through `to_wire()` (dataclasses, `Enum` `.value`, dicts, lists/tuples/sets, `Path`, `datetime`/`date`, and `UUID` are encoded to JSON-compatible structures). Return annotations are used by TypeScript generation only; defaults are not added to returned dicts, and extra keys are not filtered out. Return only fields that are safe to expose.
  - **Dependencies and packaging**: typed IPC uses only Python's standard library. Neither `pywing` nor fastbuild installs or bundles a third-party model/validation runtime for typed commands or events. Business-specific validation belongs in command code.
**Typed events (`typed_event` + `events`)** — modeled on mygo's `NewEvent[T]` (Experimental):

1. Declare events at module top level with a payload type and emit through the typed event object:

```python
# events.py (or directly in main.py)
from pywing import schema, typed_event

@schema
class ProgressInfo:
    done: int
    total: int
    name: str = ""

# Sent while exporting files (this comment becomes JSDoc in the generated TS)
ExportProgress = typed_event("export-progress", ProgressInfo)

# Broadcast to all windows (payload converted and serialized first):
ExportProgress.broadcast({"done": 1, "total": 10, "name": "a.txt"})
# Or target one window:
ExportProgress.emit(ProgressInfo(done=5, total=10), window=window_id)
```

2. Run `pyw types` — when at least one typed event is declared in the project it also emits an `events` object:

```ts
import { events } from "./generated/pywing";

const off = events.exportProgress.on((p) => {
  // p is typed as ProgressInfo -> { done: number; total: number; name: string }
  bar.value = p.done / p.total;
});
// once() fires at most once; both return an unsubscribe function:
const offOnce = events.exportProgress.once((p) => console.log(p.total));
offOnce();
off();
```

- **Declaration rules & validation**: `typed_event(name, payload_type)` registers into a global event registry and returns a `TypedEvent` object. Names must be trimmed non-empty strings without control characters; `"pywing:"` prefix and pywing built-in event names (`close-requested`, `updater-event`, `second-instance`, `pywing-ready`) are reserved and rejected. Declaring the **same name with a different payload type raises `TypedIpcError`**; re-declaring the same name with the same payload type (including after a Python module reload, compared by module + class qualname) is **idempotent** and returns the existing `TypedEvent` instance.
- **Source-side payload conversion**: `TypedEvent.emit(payload, *, window=None, hwnd=None)` converts the payload with the same annotation converter used for command parameters and then serializes it with `to_wire()` before calling `pywing.emit`. Matching plain dicts become schema/dataclass instances, existing instances are accepted, and `Any` payloads only go through `to_wire`. Payloads whose structure cannot be converted raise `CommandValidationError` **in the backend before anything is sent**; scalar values otherwise follow the parameter pass-through rules. Return value is `bool` (`False` if no window host is attached, matching `pywing.emit`). `broadcast(payload)` is an alias that sends to all windows.
- **Generated `events` object**: event keys are camelCase (`export-progress` / `export_progress` / `export:progress` → `exportProgress`; separator characters `_`, `:`, `-`, spaces etc. all act as word boundaries); two event names mapping to the same key fail generation with `TypedIpcError`. Payload types use the same model `type` aliases and type mapping as commands (a model shared by a command and an event is emitted only once). Adjacent `#` comments directly above the declaration are extracted as JSDoc. Only `typed_event` declarations made inside project-root files are collected (same discovery process as `@command`); use `--module` to import additional declaration modules if they are not imported by your entry module. `events` is omitted from the generated file (and `event` not imported) when no typed events exist.
- **`@pywing/api` `event<T>(name)` helper**: returns `{ name, on, once }` on top of normal bridge `listen` (so it works with `@pywing/api/mocks` `mockInvoke`'s `handle.emit` out of the box). `on(cb)` passes `ev.payload` directly and returns an `Unlisten`; `once(cb)` unsubscribes after its first delivery and also returns an `Unlisten` that can cancel before it fires. `event` is exported from the top-level package and `@pywing/api/event` under Experimental.

- **Notes & limits**: custom field aliases, runtime constraint metadata, and TS branded value types are not in this slice. `pyw types` generates `api` for `@command` (including typed async streams) and `events` for `typed_event()`; `plugin:...` namespaced plugin types and frontend-to-backend streaming sources are follow-up slices. Early events emitted before page DOM readiness are buffered and delivered on page ready (see `emit` section).

### Cancellable calls, typed async streams, command context, and middleware (Experimental)

Generated client functions accept a trailing `options?: InvokeOptions` (for a command with no declared parameters, the only parameter is `options?`). Pass `{ signal }` to cancel from an `AbortController`:

```ts
const ac = new AbortController();
const work = api.slowTask({ input: "large" }, { signal: ac.signal });
ac.abort();
await work; // rejects with signal.reason (an AbortError by default)
```

Raw `invoke(cmd, args, { signal })` works the same way. Cancellation removes the frontend pending entry immediately and ignores late replies. Navigation, `pagehide`, window close, and app shutdown also cancel backend work. Cancel and credit messages are restricted to calls owned by the sender's window.

An **async generator** command annotated with `AsyncIterator[T]`, `AsyncIterable[T]`, or `AsyncGenerator[T, S]` is a typed stream. `T` drives TypeScript generation. Items are serialized with `to_wire()` without runtime schema validation, matching ordinary command returns. Unannotated async generator commands are rejected by `pyw types`.

```python
from collections.abc import AsyncIterator
from pywing import command, current_command_ctx, schema

@schema
class Token:
    text: str
    done: bool = False

@command
async def generate(text: str) -> AsyncIterator[Token]:
    for word in text.split():
        current_command_ctx.raise_if_cancelled()
        yield Token(text=word + " ")
```

```ts
const ac = new AbortController();
let output = "";
for await (const token of api.generate({ text: "typed streams" }, { signal: ac.signal })) {
  output += token.text;
  if (output.length > 100) break; // cancels and closes Python's generator
}
```

You can also use `invokeStream<T>(cmd, args, { signal })` directly. With `mockInvoke`, return an `AsyncIterable` from the mock handler; `helpers.signal` is also provided.

Stream rules:

- Items are ordered and scoped to one invocation, separate from `emit()` events and other streams. Completion sends `end` after all items.
- Flow control uses credits: the bridge starts with 32 credits and replenishes one per consumed item. The backend sends only with credit and prefetches at most one extra item for end detection.
- `break`, `iterator.return()`, `AbortSignal`, navigation/unload, and window close cancel the call and close the generator. Local cancellation does not emit a duplicate error; external abort rejects with `signal.reason`.
- Parameter conversion failures reject with `code: "validation_error"`. Generator exceptions fail the stream with their normal error message; there is no separate stream item schema-validation error code.
- An ordinary call returning an async iterator is rejected with guidance to use `invokeStream`; calling `invokeStream` on a non-iterator command fails the stream with a clear error.

`current_command_ctx` is a context-local proxy and is not a command parameter. Outside command handling it raises `RuntimeError`. It provides `window_id`, `call_id`, `cancellation_token`, `metadata`, `cancelled`, `cancel()`, `raise_if_cancelled()`, and `wait_cancelled()`. `CancellationToken` provides `is_cancelled`, `cancel()`, `raise_if_cancelled()`, and `await wait_cancelled()`.

`async def` handlers are cancelled by cancelling their asyncio task. Plain `def` handlers run in a worker thread that Python cannot forcibly kill: the frontend settles immediately, while cooperative code checks the token and exits. `contextvars` context is propagated to that thread.

Middleware can be registered per registry or per app and may be `def` or `async def`. It receives one `next_call` callable that may be called at most once, otherwise the call fails with `RuntimeError`:

```python
import time
from pywing import App, current_command_ctx

app = App()

@app.middleware
async def timing(next_call):
    started = time.perf_counter()
    try:
        return await next_call()
    finally:
        print(current_command_ctx.call_id, time.perf_counter() - started)
```

Global `@middleware` (or `middleware(fn)`) registers on the global registry; `registry.middleware(...)` and `registry.use(...)` work on a `CommandRegistry`. Middleware runs after argument conversion and applies to commands in the same registry. For a stream, `next_call()` returns once the async iterator is produced; put generator lifetime cleanup in its `try/finally`. `current_command_ctx` remains bound for the generator's lifetime.

### Windows

`getCurrentWindow(): WindowHandle` — control the window this page runs in (all methods return `Promise`s):

- **Lifecycle:** `show()`, `hide()`, `close(options?: { force?: boolean })`, `focus()`
- **Title & info:** `setTitle(title)`, `getTitle()`, `getInfo()`, `getLabel()`, `isVisible()`, `isFocused()`
- **Geometry:** `getBounds()` / `setBounds({x?, y?, width?, height?})`, `getPosition()` / `setPosition(x, y)` (or `{x, y}`), `getSize()` / `setSize(w, h)` (or `{width, height}`), `center()`, `getMinSize()` / `setMinSize(...)`, `getMaxSize()` / `setMaxSize(...)`
- **Window state:** `minimize()`, `maximize()`, `restore()`, `isMinimized()`, `isMaximized()`, `setFullscreen(flag)` / `isFullscreen()`
- **Appearance & behavior:** `setDecorations(flag)` / `hasDecorations()`, `setResizable(flag)` / `isResizable()`, `setAlwaysOnTop(flag)` / `isAlwaysOnTop()`, `setTheme("light" | "dark" | "system")` / `getTheme()`, `setIcon(pathOrNull)`
- **Monitors:** `currentMonitor()`, `primaryMonitor()`, `availableMonitors()`

Other window helpers:

- `openWindow(options?): Promise<number>` — opens another window, resolves to its numeric id. Options: `{ label?, title?, width?, height?, url?, x?, y?, debug?, resizable?, decorations? }` (additional `OpenWindowOptions` like `min_width`, `always_on_top` use snake_case). Multi-window is lightly tested compared to single-window apps.
- `listWindows(): Promise<WindowInfo[]>`

#### Intercepting window close (`close-requested`)

Use `listen("close-requested", handler)` to intercept close requests for the calling window (title-bar X, Alt+F4, macOS `Cmd+W`, window-menu Close, and programmatic `close()`):

- Once a `close-requested` listener is registered, native close is deferred. The handler receives a `CloseRequestedEvent` (`payload` is `{ windowId, label }`, plus `defaultPrevented` and `preventDefault()`); TypeScript infers this type automatically via an overload on `listen`.
- **`preventDefault()` must be called synchronously inside the handler.** After synchronous dispatch finishes, the bridge reports the decision to the host: if any listener called `preventDefault()`, this close is cancelled; otherwise the close proceeds normally.
- To show an async confirmation UI (Save / Don't Save / Cancel), call `event.preventDefault()` synchronously to keep the window open, then call `getCurrentWindow().close({ force: true })` after the user confirms. `force: true` bypasses `close-requested` listeners so it cannot loop back into your confirmation handler.
- With no `close-requested` listener, close behavior is unchanged. Removing the last listener with `unlisten()` disables interception for that window. Repeated close clicks while a request is awaiting its reply are coalesced; after a cancel, the next close gets a fresh request.
- **`close_to_tray` takes precedence:** when enabled, a normal close click hides the window to the tray without emitting `close-requested`. `close({ force: true })` bypasses both `close-requested` and `close_to_tray`.
- **App-level quit is not intercepted yet:** `quit()` / Python `get_window().quit()`, macOS `Cmd+Q`, and tray Quit still exit directly.

Example (`openUnsavedModal` / `saveAll` are your app's own HTML modal and save function; avoid `window.confirm()`, which has no WKWebView script-confirm panel wired up on macOS):

```js
import { listen, getCurrentWindow } from "@pywing/api";

let dirty = false; // set to true when editor content changes

const unlisten = listen("close-requested", (event) => {
  if (!dirty) return; // clean: close normally

  event.preventDefault(); // synchronously cancel this close
  openUnsavedModal().then(async (choice) => {
    // choice: "save" | "discard" | "cancel"
    if (choice === "cancel") return;
    if (choice === "save") await saveAll();
    dirty = false;
    await getCurrentWindow().close({ force: true });
  });
});

// Call unlisten() when the page/component is disposed.
```

Type-only exports `CloseWindowOptions`, `CloseRequestedPayload`, and `CloseRequestedEvent` are available from `@pywing/api`. For frontend unit tests, `@pywing/api/mocks` `mockInvoke` can handle `window_close` commands.

### Built-in plugins

Enable in `pywing.toml` (recommended — no Python code needed):

```toml
[plugins]
dialogs = true
clipboard = true
notifications = true
single_instance = true
global_shortcut = true
```

Or in Python: `App(plugins=[dialogs(), clipboard(), ...])` using factories from `pywing.plugins.<name>` (e.g. `from pywing.plugins.dialogs import dialogs`).

| `pywing.toml` name | JS API (`import { ... } from "@pywing/api"`) | Methods / events |
| --- | --- | --- |
| `dialogs` | `dialogs` | `openFile(opts?)`, `openFiles(opts?)` → path or paths; `saveFile(opts?)` → path \| null; `pickDirectory(opts?)` → path \| null. `opts` = `{ title?, defaultPath?, filters?: [{ name, extensions: string[] }] }` (returns `null` when cancelled). |
| `clipboard` | `clipboard` | `readText(): Promise<string>`, `writeText(text): Promise<void>` |
| `notifications` | `notifications` | `send(titleOrOpts)` — `send("Hello")` or `send({ title: "Hi", body: "Body" })` |
| `global_shortcut` | `globalShortcut` | `register("Ctrl+Shift+K", (e) => ...)` (or array of accelerators), `unregister(...)`, `unregisterAll()`, `isRegistered(key)`. `e` is `{ shortcut, id, state: "Pressed" \| "Released" }` — handle only `"Pressed"` for one-shot actions. OS-wide shortcuts; on Linux requires X11 (`XGrabKey`). |
| `single_instance` | via `listen` / Python options | Focuses the existing window on second launch and emits `"second-instance"` with `{ args: string[], cwd: string }`. Custom Python callback: `App(plugins=[single_instance(on_second_instance=cb)])` (`from pywing.plugins.single_instance import single_instance`). |
| `fs` (Experimental) | `fs` (also `plugins.fs`) | Opt-in sandboxed UTF-8 file access; disabled by default and requires configured `roots`. See below. |
| `updater` (Experimental) | `updater` (also `plugins.updater`) | Signed auto-update with a built-in Sparkle-style update window: `updater.openWindow()` or `updater.check()`, download, skip version, and in-place upgrade + relaunch (Windows Inno / macOS `.app` zip). See below. |
| `sqlite` | `invoke("plugin:sqlite\|query")` etc., or Python `from pywing.plugins.sqlite import sqlite` | Optional stdlib SQLite database (parameterized `query`/`query_one`/`execute`/`execute_script` commands plus `transaction()` in Python). Stores under `user_data_dir(app_id)` unless `path` is given; bundles `sqlite3` only when enabled. |

Namespace helpers: `plugins.list()` → enabled plugin names; `plugins.isAvailable(name)` (also exported standalone as `listPlugins()`, `isPluginAvailable()`, and `plugins.dialogs` etc. are the same objects).

### Sandboxed fs plugin (Experimental)

`fs` is off by default and **default-deny**: enabling it without `roots` grants access to nothing. It uses only Python's standard library.

```toml
[plugins.fs]
roots = ["/path/to/notes"]   # absolute paths (or paths resolved from cwd); must exist
read = true                  # default true
write = true                 # default true
create_dirs = true           # default true (also required for writeText createParents)
delete = false               # default false
max_file_bytes = 8388608     # default 8 MiB; enforced on readText and writeText
max_entries = 2000           # default cap for readDir results
```

Or in Python: `from pywing.plugins.fs import fs` → `App(plugins=[fs(roots=[...])])`.

TypeScript methods (`fs` from `@pywing/api`; options use camelCase, returned dict fields use snake_case like `is_dir`, `is_file`, `mtime`):

| Method | Returns | Notes |
| --- | --- | --- |
| `fs.readDir(path, { recursive?, maxEntries? })` | `FsEntry[]` | Sorted entries `{ name, path, is_dir, size, mtime }`. No name-based folders are filtered out, but symlinks resolving outside `roots` are omitted. |
| `fs.exists(path)` / `fs.stat(path)` | `boolean` / `FsStat` | Both still check root containment (out-of-root paths throw `PermissionError`, not `false`). |
| `fs.readText(path)` | `FsTextFile` `{ path, name, content, size, mtime }` | Strict UTF-8; rejects NUL/binary files and files over `max_file_bytes`. |
| `fs.writeText(path, content, { expectedMtime?, createParents? })` | `FsWriteResult` | Atomic via temp file + `os.replace` in the same directory. If `expectedMtime` is given and differs on disk, rejects without overwriting. `createParents` requires `create_dirs` permission. |
| `fs.mkdir(path, { parents? })` | `FsStat` | Requires `create_dirs` permission. |
| `fs.delete(path, { recursive? })` | `{ path, deleted }` | Requires `delete = true` (off by default). Never deletes a configured root; non-empty directories require `recursive: true`. |

Safety rules:
- All paths (`..`, absolute paths, symlink targets and parent directories) are resolved and must stay inside `roots`. Out-of-root access is rejected cleanly.
- **The frontend cannot expand `roots` at runtime.** If roots must come from user settings, load them in Python before creating the app (or construct `fs(roots=[...])` yourself) — never expose an unchecked Python command that adds roots from untrusted input.
- `fs` works with `MockRuntime` (`App(plugins=[fs(roots=[...])])`) and `@pywing/api/mocks` `mockInvoke` in tests.
- Calling via the generic dynamic proxy requires verbatim snake_case command names: `plugin("fs").read_text({ path })` (not `.readText`). Prefer the typed `fs` namespace above.

Minimal safe example composed with `dialogs` (the chosen path must still lie inside a configured `roots` entry):

```js
import { dialogs, fs } from "@pywing/api";

const path = await dialogs.openFile({
  filters: [{ name: "Markdown / Text", extensions: ["md", "txt"] }],
});
if (path) {
  const file = await fs.readText(path); // rejects if outside configured roots
  await fs.writeText(path, file.content + "\n", { expectedMtime: file.mtime });
}
```

### `updater` auto-update plugin (Experimental)

`updater` is an official opt-in plugin providing **Ed25519-signed update manifest builds, `update-keygen`, typed check/download/install APIs, and a built-in Sparkle-style default update window** (modeled on mygo / Sparkle's layout and interaction). One-click installation supports **Windows Inno Setup installations** and **macOS `.app` ZIP bundles**; checking, verification, and downloading work cross-platform.

Install the optional crypto dependency (fastbuild bundles `cryptography` into apps only when the `updater` plugin is enabled):

```bash
pip install "pywing[updater]"
```

1. Generate an Ed25519 key pair:

```bash
pyw update-keygen
# or choose a directory: pyw update-keygen --out-dir ./local-keys
```

By default keys are written to **`~/.pywing/keys/` (outside your project to avoid accidental commits)** as `pywing-update.key` (private) and `pywing-update.pub` (public). Existing files are not overwritten unless you pass `--force` (key rotation — installed apps pinned to the old key will reject feeds signed by a new key). The private key is **never printed to stdout**. Both `public_key` and the private key value are base64 of their raw 32-byte Ed25519 values.

2. Configure `pywing.toml` and build an update-enabled bundle:

```toml
[build]
bundle = "installer"   # Windows one-click install; on macOS use "zip" (.app bundle archive)

[plugins.updater]
url = "https://github.com/you/my-app/releases/latest/download/"  # feed directory URL (trailing / normalized)
public_key = "..."      # required: base64 public key from pyw update-keygen
channel = "stable"      # default stable; starts with [A-Za-z0-9], may contain . _ -
version = "0.2.0"       # optional PEP 440 override; defaults to pyproject.toml [project].version
# app_id = "com.example.myapp"  # optional identity override; defaults to app.bundle_id / bundle metadata
# app_name = "My App"           # display name in window text; defaults to app title
# icon = "assets/icon.png"      # optional 64px left icon (relative to app dir or absolute path)
# auto_check = false            # background auto checks (default false; try manual menu/button first)
# check_interval_hours = 24     # background check interval in hours (0.01..720, default 24)
# timeout = 15                  # network timeout seconds (1..120, default 15)
# language = "auto"             # "auto" (system locale, en / zh-CN) | "en" | "zh-CN"
```

- `url` must be **https** (`http` is allowed only for loopback hosts `127.0.0.1`/`localhost`/`::1` during local testing) and must not contain credentials, query strings, or fragments. It is the feed **directory base URL**: clients will fetch `<url>update-<platform>-<arch>.json`.
- Because `pywing.toml` ships inside your app bundle, **keep private keys out of it**. Build-time signing keys are read only from environment variables on the build machine:
  - `PYWING_UPDATE_PRIVATE_KEY` — base64 private key value (recommended for CI secrets);
  - `PYWING_UPDATE_PRIVATE_KEY_FILE` — path to a `.key` file containing the base64 value (handy locally; inline env var wins);
  - `PYWING_UPDATE_REQUIRE_KEY=1` (or `true`) — fail the build if no private key is configured. By default a build with no key still produces the installer and logs that the signed manifest was skipped.
- Before signing, the builder checks that the public key derived from the private key matches `public_key`. `pyw build --bundle installer` (Windows) writes **`update-windows-x64.json`** alongside the installer in `dist/`; `pyw build --bundle zip` (macOS) writes **`update-macos-arm64.json`** or **`update-macos-x64.json`** alongside `<name>.zip` in `dist/`. Other bundle formats (`app`, `dmg`, `dir`) are skipped with a log note. If `updater` is enabled but this build is unsigned (or format unsupported), any stale manifest in `dist/` is removed so an old signature never sits next to a new unsigned artifact.
- Feed and installer outputs are staged before replacing existing outputs: signing errors leave previous installer and manifest files intact.
- The builder also writes `app/updater-info.json` inside the bundle with `{ version, app_id, channel, platform, arch, launcher, app_name }` so the packaged plugin resolves its running version and launcher without `pyproject.toml`; that file is covered by `build-manifest.json`'s file hashes. If you register `updater(...)` programmatically via `App(plugins=[...])` without `[plugins.updater]` in TOML, fastbuild's static config scan cannot see the plugin table — add `include_packages = ["cryptography"]` under `[build]` yourself (prefer TOML `[plugins.updater]` so dependencies are collected automatically).

3. Manifest format and replay protection:

- Fields: `schema` (`1`), `app_id` (`app.bundle_id` or builder default), `channel`, `platform` (`windows` / `macos`), `arch` (`x64` / `arm64`), `version` (normalized PEP 440), `published_at` (UTC ISO timestamp), `kind` (`"inno-installer"` or `"macos-app-zip"`), `url` (asset filename, e.g. `demo-setup.exe` or `demo.zip` — a stable name works with GitHub `releases/latest/download/`), `size` (bytes), `sha256` (lowercase hex), optional `notes` (auto-extracted by the builder from `CHANGELOG.md` under `## <version>` or `## [version]`, capped at 12000 chars), and `signature` (base64 of the 64-byte Ed25519 signature).
- Signed bytes are `"pywing-update-manifest-v1\n"` (domain separator) plus the **canonical JSON** of all fields except `signature` (sorted keys, compact separators, UTF-8, no NaN/Infinity). `app_id`, `channel`, `platform`, `arch` (and `notes` and any other non-signature fields) are all signed, preventing cross-app/channel/platform replay and rollback tampering.
- Default output is `<name>-setup.exe` on Windows and `<name>.zip` on macOS (override with `[build].artifact_name` — `url` tracks the actual filename). Upload the asset and its `update-<platform>-<arch>.json` feed to a GitHub Release. Transport requires **HTTPS** (loopback HTTP only for tests), downloads are verified against **SHA-256 and byte size**, and OS code signing (Windows `signtool` / macOS `codesign` + notarization) is complementary — macOS `.app` updates keep working best when built with signing enabled (default) and `notarize` for production distribution.

4. Publish to GitHub Releases (`pyw update-publish`):

With `url = "https://github.com/OWNER/REPO/releases/latest/download/"` in `[plugins.updater]`, clients always resolve `<url>update-<platform>-<arch>.json` and the relative installer `url` against GitHub's `latest` download base. Upload both to the same GitHub Release using `pyw update-publish`:

```bash
# 1) Local pre-flight check (signature, app_id/channel, tag/version match, sha256/size). No network or token needed:
pyw update-publish --repo OWNER/REPO --dry-run

# 2) Build signed installer (set PYWING_UPDATE_PRIVATE_KEY or PYWING_UPDATE_PRIVATE_KEY_FILE first) and publish:
pyw update-publish --repo OWNER/REPO
```

- **Atomic draft publish**: `update-publish` creates an **unpublished draft release** (or reuses an existing draft when `--overwrite` is passed), uploads installer + `--files` binaries **first**, uploads the verified `update-*.json` feed(s) **last**, verifies each upload reports `state: "uploaded"` with the expected byte size, and only then flips `draft: false` (with `make_latest: "true"` for stable releases). Because GitHub excludes drafts from `releases/latest`, clients never see a half-uploaded release.
- **GitHub edge cache note**: GitHub's API `/releases/latest` updates immediately on publish, but the redirect for `releases/latest/download/<asset>` is cached at GitHub's CDN for roughly **2 minutes** (measured ~2 min in live tests). Right after publishing, a check may still fetch the previous release's manifest for 1–2 minutes; that manifest is still authentically signed and treated as `up-to-date` until the cache expires (no rollback or partial-download risk).
- **Failure recovery**: if an upload fails partway, the draft is left unpublished (invisible to `/releases/latest/download/`). Fix the cause and re-run `pyw update-publish --overwrite` to resume into that draft (stale conflicting draft assets are replaced). **Already-published releases are never modified**, even with `--overwrite` — publish a new version instead.
- **Local safety checks before any API call**: each `update-*.json` in `dist/` must verify against `[plugins.updater].public_key`, match `app_id` and `channel`, have a filename matching its signed `platform`/`arch`, and match the release version. The installer referenced by `url` must exist in `dist/` as a plain filename with matching SHA-256 and byte size. Tags default to `v<version>` and must match the version (`--tag` override is also checked). Feed manifests must come from `dist/` and cannot be passed via `--files` (which is for extra assets like checksum files, with no duplicate basenames).
- **Repo & auth**: `--repo` defaults to github.com `updater.url` inference (so ambient CI env cannot redirect an app's configured release destination) → `GITHUB_REPOSITORY` env (fallback when `updater.url` is a custom domain) → `git remote get-url origin`. Token resolution order: `--token` → `GITHUB_TOKEN` → `GH_TOKEN` → `gh auth token` (uses your existing `gh` login locally). GitHub Enterprise works via `GITHUB_API_URL` or the Python API `api_url`/`upload_url` args.
- **Other options**: `--path` (project dir), `--dist-dir`, `--platform windows/x64` or `macos/arm64` (filter feeds when multiple platforms/arches are built; omit to publish all `update-*.json` in `dist/` — for matrix CI builds, download all platform artifacts into one `dist/` directory first and run `update-publish` once from a single job), `--draft` (leave unpublished after uploading), `--prerelease` (defaults to PEP 440 prerelease status; prereleases are never marked latest, matching GitHub `releases/latest` semantics), `--latest`, `--title`, `--body` (defaults to the `CHANGELOG.md` `## <version>` section, falling back to manifest `notes`), and `--target-commitish` (branch/SHA for the new tag).
- Standard library `urllib` only — `pyw update-publish` does not need the `gh` binary or any extra dependency.

Example `.github/workflows/release.yml` for a pywing app:

```yaml
name: Release
on:
  push:
    tags: ["v*"]
permissions:
  contents: write
jobs:
  release:
    runs-on: windows-latest   # windows-latest includes Inno Setup 6
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v5
      - uses: actions/setup-node@v4
        with:
          node-version: "22"
      - run: npm ci
      - name: Build signed installer and manifest
        env:
          PYWING_UPDATE_PRIVATE_KEY: ${{ secrets.PYWING_UPDATE_PRIVATE_KEY }}
          PYWING_UPDATE_REQUIRE_KEY: "1"
        run: uv run --extra updater pyw build --bundle installer
      - name: Publish GitHub Release
        env:
          GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}
        run: uv run pyw update-publish --repo ${{ github.repository }} --target-commitish ${{ github.sha }}
```

5. Typed frontend API (`import { updater, UPDATER_EVENT } from "@pywing/api"`, Experimental; also `plugins.updater`):

```js
import { updater, UPDATER_EVENT } from "@pywing/api";

// Open or focus pywing's built-in update window (autoCheck defaults to true).
const winId = await updater.openWindow({ autoCheck: true });

// Custom UIs can drive updates directly. All methods resolve to UpdaterState
// snapshots — network/signature/hash failures resolve with state: "error"
// and an `error` message rather than rejecting.
const s = await updater.check({ userInitiated: true });
if (s.state === "available") {
  // await updater.download(); await updater.install(); // or use the default window
}

const unlisten = updater.onEvent((state) => {
  // state.state: idle | checking | available | downloading | downloaded |
  //              installing | up-to-date | cancelled | error
  // state.progress: 0..1 or null; state.speedBytesPerSec: download speed
});
// Or listen(UPDATER_EVENT, (e) => ...) directly (UPDATER_EVENT === "updater-event").
```

| Method | Notes |
| --- | --- |
| `updater.info()` | Returns the current `UpdaterState` snapshot (config, `version`, `availableVersion`, `notes`, `progress`, `speedBytesPerSec`, `downloadedBytes`/`totalBytes`, `skippedVersion`, `automaticChecks`, `automaticDownloads`, localized `strings`, etc.). |
| `updater.check({ userInitiated?: boolean })` | Fetches `<url>update-<platform>-<arch>.json` (≤ 1 MiB), verifies Ed25519 signature before field checks, pins `app_id`/`channel`/`platform`/`arch`, and rejects non-newer versions via PEP 440 (anti-rollback). `userInitiated` defaults to `true`: manual checks still show a skipped version; background checks with `userInitiated: false` suppress a skipped version but show newer versions. Every new check clears previous pending/downloaded targets so failed or tampered checks cannot leave an old installer ready. |
| `updater.openWindow({ autoCheck?: boolean })` | Opens or focuses the built-in update window (non-resizable, auto-centered, compact status size vs 620×440 release size auto-fitted). Returns window id. |
| `updater.download({ version?: string })` | Downloads the asset verified by the last `check` (**callers cannot pass arbitrary URLs or file paths**). Streams to `.part`, verifies size + SHA-256, atomically renames; a cached file with matching SHA-256 is reused without re-downloading. Cancelling removes `.part`. |
| `updater.cancelDownload()` | Cancels an in-progress download (`false` when none is running). |
| `updater.install({ version?: string })` | Re-verifies SHA-256/size of the downloaded `.exe` or `.zip` before launching. Supported in **packaged Windows Inno installer installations** and **macOS `.app` bundles** (`Contents/Resources/launcher.conf` + `Info.plist` layout, `updater-info.json` launcher metadata, and a writable parent directory of the `.app`); unpackaged/dev builds or unsupported kinds return `state: "error"`. Enters `installing` and cleanly quits the old app after ~0.6s. |
| `updater.skipVersion({ version?: string })` | Persists skipped version in user preferences (`pywing-updater/.../preferences.json`). Background checks skip it; newer versions still show. |
| `updater.setAutomaticChecks(enabled)` / `updater.setAutomaticDownloads(enabled)` | Persist background-check and automatic-download preferences. Background auto checks run only when enabled (10s after startup when not in a dev session, then every `check_interval_hours`). |
| `updater.onEvent(cb)` | Subscribes to status/progress events, returning an unsubscribe function (`listen(UPDATER_EVENT, ...)` equivalent). |

Matching snake_case methods exist on the Python plugin instance (`user_initiated`, `auto_check`), or call `invoke("plugin:updater|check", { user_initiated: true })`. Works with `MockRuntime` (full plugin lifecycle).

6. Built-in default update window (modeled on mygo / Sparkle):

- Flat dialog surface (white on Windows, automatic dark theme), a **64×64 app icon** on the left (built-in update icon by default, custom `icon` option or `icon.png` resource) and a right column with **bold 13px title**, natural version sentence (e.g. `"{app} {version} is now available—you have {current}. Would you like to install it now?"`), progress bar (with `done / total` and speed detail while downloading), small muted error detail, **`Release Notes:` bold 11px label + white 1px-bordered scrolling notes panel** (safe Markdown rendering: heading sizes, list markers, code blocks, quotes, bold/inline code — all via DOM `textContent`), and the automatic-downloads checkbox on available prompts.
- Sparkle button arrangement and keys: left **Skip This Version** secondary button; right **Remind Me Later** (`Escape`) and blue **Install Update** primary button (`Enter`); checking/downloading show a right **Cancel** (closes window and cancels download); installing disables Cancel; up-to-date / error show a single right **OK** (`Enter`/`Escape`). Content area auto-fits to **640×480** for release notes views, **520×224** for release prompts without notes, and **~520×156–192** for status views, centered; Windows converts client→outer size in physical pixels so DPI scaling is handled, and macOS adds the standard 28pt title bar height to convert client height to outer frame height.
- `language = "auto"` follows the OS locale: Simplified Chinese systems get Chinese strings and a `"软件更新"` title, others English; force `"en"` or `"zh-CN"` explicitly if desired. English and zh-CN strings match mygo's wording.
- Served from trusted `pywing://localhost/__pywing_updater__/index.html` backed by pywing's own bundled assets (`..`/encoded traversal and unknown filenames rejected). Strict CSP (`default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'none'` — no inline scripts, no page network access), so remote `notes` can never execute script.

7. Install and relaunch mechanics:

Windows (Inno in-place upgrade):

- SHA-256 and size are re-checked immediately before launching.
- The plugin spawns a hidden **PowerShell helper outside the app directory** (`-EncodedCommand` UTF-16LE base64, no temp `.ps1` file needed): it first waits up to 60s for the old app PID to exit (writes `app-still-running` and exits if still running), then runs the installer synchronously with `/SP- /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /CLOSEAPPLICATIONS /LOG=...`.
- Inno scripts include `CloseApplications=yes` and a stable AppId for in-place upgrade preserving `%APPDATA%` user data. On exit code `0` or `3010` the helper starts the installed launcher (`<InstallDir>\<name>.exe`); non-zero codes are recorded without relaunching a half-installed app.

macOS (`.app` zip in-place swap):

- SHA-256 and size are re-checked, the installed bundle's `CFBundleIdentifier` is pinned to the signed manifest `app_id`, and the `.app`'s parent directory must be writable. Apps running from a DMG / translocated read-only location are rejected cleanly.
- An external detached `/bin/sh` helper (spawned via `start_new_session=True`, paths passed as positional argv — never interpolated into shell code) waits up to 60s for the old app PID to exit (treating zombie `Z*` state as exited so an unreaping parent cannot stall updates), then extracts the archive with `/usr/bin/ditto -x -k` (preserving symlinks, permissions and signatures) into a staging dir created **next to the target `.app`** so all moves stay on one volume for atomic `rename(2)`.
- Before touching the installed app, the helper requires exactly one `.app` in the archive, verifies its `CFBundleIdentifier` matches the installed bundle, and (when `Contents/_CodeSignature` is present) runs `codesign --verify --deep --strict` and removes only `com.apple.quarantine`.
- Swap is `mv` of old `.app` to a backup dir followed by `mv` of the new `.app` into place, then `/usr/bin/open` relaunch. If `open` fails, the backup is restored to the original path and reopened. Helper script, extracted leftovers and the old backup are removed on completion. App preferences and user data live outside the `.app` bundle (`~/Library/...`) and are unaffected.

Diagnostic files live in the download cache dir (Windows default `%LOCALAPPDATA%/pywing-updater/<app_id>/downloads/<version>/`, macOS default `~/Library/Application Support/pywing-updater/<app_id>/downloads/<version>/`, override root via `PYWING_UPDATER_DATA_DIR`): `install-result.log` (`0` or Inno exit code on success; `app-still-running` or failure tags such as `extract-failed` / `bundle-id-mismatch` / `codesign-verification-failed` / `relaunch-failed-restored` on failure) and `inno-setup.log` / `macos-install.log`.

8. Python verification and version helpers (from `pywing.update_manifest`):

```python
from pywing.update_manifest import verify_manifest, is_newer_version, UpdateManifestError

verified = verify_manifest(
    manifest_dict,                    # parsed JSON dict (whitespace/formatting does not affect signature)
    public_key_b64,                   # pinned trust-root public key
    expected_app_id="com.pywing.demo", # optional bindings for channel/platform/arch also accepted
    expected_platform="windows",
    expected_arch="x64",
)   # raises UpdateManifestError on failure; signature checked before semantic field validation

if is_newer_version(verified["version"], current_version):  # PEP 440 compare; raises UpdateManifestError if invalid
    ...
```

### Custom and local plugins

Generate a local plugin in an existing app with `pyw plugin new my-tool` (writes `src-pywing/plugins/my_tool.py`, a JS wrapper in `src/plugins/`, and registers `factory` in `pywing.toml`).

Or write a `Plugin` subclass manually:

```python
# src-pywing/plugins/notes.py
from pywing.plugins.base import Plugin

class NotesPlugin(Plugin):
    name = "notes"

    def commands(self):
        return {"ping": self.ping}

    def on_startup(self, ctx) -> bool:
        return True

    def ping(self, value: str = "") -> str:
        return f"pong: {value}"

def create() -> Plugin:
    return NotesPlugin()
```

Register in `pywing.toml`:

```toml
[plugins.notes]
factory = "plugins.notes:create"
# Any extra keys in this table are passed to create(**options).
```

Call from JS with `plugin("notes")` or `invoke`:

```js
import { plugin, invoke } from "@pywing/api";

const notes = plugin("notes");
const reply = await notes.ping({ value: "hi" });   // -> plugin:notes|ping
// Equivalent: await invoke("plugin:notes|ping", { value: "hi" });
```

`Plugin` lifecycle hooks:
- `commands()` → `dict[str, callable]` (required for commands; namespaced to `plugin:<name>|<cmd>`).
- `on_startup(ctx) -> bool | None` — runs before main window creation; `ctx` has `app`, `registry`, `base_dir`, `services`. Return `False` to abort startup.
- `on_window_ready(window_id)` — runs when each webview is attached.
- `on_shutdown()` — runs on exit (reverse startup order).

Installable third-party plugins are regular Python distributions exposing a `pywing.plugins` entry point; after installing them into the Python env, just list `[plugins] my_plugin = true` in `pywing.toml`. `pyw plugin list` shows resolved plugins, and `pyw build` bundles them automatically.

### Frontend unit tests (`@pywing/api/mocks`)

Test frontend code without the desktop shell:

```js
import { mockInvoke, uninstallMockInvoke } from "@pywing/api/mocks";

mockInvoke(async (cmd, args) => {
  if (cmd === "add") return Number(args?.a) + Number(args?.b);
  throw new Error(`unexpected ${cmd}`);
});
// after test: uninstallMockInvoke();
```

`mockInvoke(handler, options?)` installs a mock bridge (supports simulated `emit`/`listen` events via handler helpers by default); `uninstallMockInvoke()` and `clearMocks()` clean up.

## `pywing.toml` reference

| Section | Keys |
| --- | --- |
| `[app]` | `name`, `entry` (`src-pywing/main.py`), `title`, `width`, `height`, `url`, `ui` (`web`/`native`), `material` (`glass`/`glass-clear`/`vibrancy` on macOS), `frontend_dir` |
| `[security]` | `remote_origins` — list of https origins allowed to load and call IPC (empty by default) |
| `[plugins]` | `dialogs = true`, `clipboard = true`, `notifications = true`, `single_instance = true`, `global_shortcut = true`; or `[plugins.fs]` with `roots = [...]` and permission options; or `[plugins.updater]` with `public_key`, `url`, `channel`, `version`, `app_id`, `app_name`, `icon`, `auto_check`, `language` (Experimental, see above); or `[plugins.sqlite]` with optional `path`, `app_id`, `filename`, `foreign_keys`, `wal` (bundles stdlib `sqlite3` only when enabled); or `[plugins.<name>]` with `factory = "module:attr"` plus factory options |
| `[ipc]` | `types_out` — output path for `pyw types` relative to project root (default `src/generated/pywing.ts`); `auto_generate` (bool) — override auto-generation in `pyw dev` / `pyw build` (default: on when output file exists) |
| `[build]` | `output` (`dist`), `frontend_dir` (`src`), `frontend_dist` (`dist-frontend`), `dev_url`, `before_dev_command`, `before_build_command`, `bundle` (`dir`/`zip`/`app`/`dmg`/`installer`), `files` (glob patterns, `!` excludes), `extra_resources` (string path or `{ source, destination }`), `include_packages`, `exclude_packages`, `icon`, `publisher` |

Packaging options beyond these (hooks, signing identities, pruning toggles, bytecode settings) are available for advanced builds; run `pyw doctor` to validate your environment and config first.
