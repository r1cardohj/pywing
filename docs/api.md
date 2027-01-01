# API reference

[English](/api) | [中文](/zh/api) · [Quickstart](/)

pywing 0.2.0 exposes a pure Python native UI API. Top-level `pywing` holds core primitives, window/tray/menu types, and process-wide events; widgets and composite controls live in `pywing.ui`; plugins subclass `pywing.plugins.base.Plugin` and are called directly from Python.

## Platform availability

- Supported: Windows (`sys.platform == "win32"`) and macOS (`sys.platform == "darwin"`). `pywing.platforms.SUPPORTED_PLATFORMS == ("win32", "darwin")`.
- Linux is **unsupported**: `pywing.platforms.linux` sets `SUPPORTED = False` (see its `UNSUPPORTED.md`). `pyw dev` and `pyw build` fail with an unsupported-platform error on Linux, and `create_host(app)` on Linux raises `pywing.platforms.capabilities.NotSupportedError`.

## `pywing` top-level exports

`pywing.__all__` is exactly (alphabetical order, plus `"__version__"`):

| Export | Source module | Kind |
| --- | --- | --- |
| `App` | `pywing.app` | Application class |
| `Binding` | `pywing.ui` (`pywing.ui.signal`) | Derived reactive binding |
| `Button` | `pywing.ui` (`pywing.ui.elements`) | Push button element |
| `Column` | `pywing.ui` (`pywing.ui.elements`) | Vertical flex container |
| `Element` | `pywing.ui` (`pywing.ui.elements`) | Base element class |
| `For` | `pywing.ui` (`pywing.ui.structure`) | Keyed list structure |
| `Icon` | `pywing.ui` (`pywing.ui.elements`) | Vector icon element |
| `Menu` | `pywing.menu` | Menu model |
| `MenuItem` | `pywing.menu` | Menu item model |
| `NativeView` | `pywing.ui` (`pywing.ui.view`) | Window content factory wrapper |
| `PointerEvent` | `pywing.ui` (`pywing.ui.events`) | Pointer event dataclass |
| `Row` | `pywing.ui` (`pywing.ui.elements`) | Horizontal flex container |
| `Scroll` | `pywing.ui` (`pywing.ui.elements`) | Scroll container |
| `Show` | `pywing.ui` (`pywing.ui.structure`) | Conditional branch structure |
| `Signal` | `pywing.ui` (`pywing.ui.signal`) | Mutable reactive value |
| `SplashOptions` | `pywing.splash` | Native splash config |
| `Text` | `pywing.ui` (`pywing.ui.elements`) | Text label element |
| `TextInput` | `pywing.ui` (`pywing.ui.elements`) | Single-line text input |
| `Theme` | `pywing.ui` (`pywing.ui.theme`) | Color/border theme dataclass |
| `TrayOptions` | `pywing.tray` | Tray icon config |
| `VirtualList` | `pywing.ui` (`pywing.ui.structure`) | Windowed list container |
| `WindowNotFoundError` | `pywing.window` | `LookupError` subclass |
| `WindowOptions` | `pywing.window` | Window config dataclass |
| `emit` | `pywing.events` | Publish on default event bus |
| `get_window` | `pywing.window_api` | Get active `WindowController` |
| `on` | `pywing.events` | Subscribe on default event bus |
| `resources_path` | `pywing.project` | Packaged resource root path |
| `__version__` | `pywing` | Version string |

Exports are resolved lazily via module `__getattr__`. Top-level `pywing` does **not** export `command`, `middleware`, `TypedEvent`, `typed_event`, `schema`, `WebView`, `Content`, `Card`, `Switch`, `Slider`, or `Select`. New widgets such as `Switch`, `Slider`, `Card`, `Modal`, `Router` must be imported from `pywing.ui`.

## `App`

```python
def App(  # App.__init__ signature
    *,
    title=None,          # str | None
    width=None,          # int | None
    height=None,         # int | None
    content=None,        # NativeView | None
    debug: bool = False,
    base_dir=None,       # str | Path | None
    close_to_tray: bool = False,
    tray=None,           # TrayOptions | bool | None
    menu=None,           # Menu | None
    splash=True,         # SplashOptions | bool | None
    background=None,     # str | None, hex color
    material=None,       # str | None: glass / glass-clear / vibrancy
    background_destroy_after=None,  # float | None
    plugins=None,        # Sequence[Plugin] | None
    actions=None,        # Sequence[Action | Shortcut] | None
) -> None:
    ...
```

| Parameter | Behavior |
| --- | --- |
| `title`, `width`, `height` | Window title/size. When `None`, read from `pywing.toml` `[app]` in `base_dir`, falling back to `"pywing"`, `960`, `640`. |
| `content` | A `NativeView`. Passing anything else (or `url=...`, `registry=...`) is invalid; `None` defaults to `NativeView(lambda: Column(width="fill", height="fill"))`. Exposed as `app.content`; also stored on `app.options.content`. |
| `debug` | Debug mode flag stored on `WindowOptions.debug` (scaffolds set `debug=os.environ.get("PYWING_DEV") == "1"`). |
| `base_dir` | Project base directory (default `Path.cwd()`). Used to locate `pywing.toml` for default title/size/material/plugins. Exposed as `app.base_dir`. |
| `close_to_tray` | If `True`, closing the primary window hides it to tray; creates a default `TrayOptions` if `tray` is `None`. |
| `tray` | `True` creates `TrayOptions(tooltip=resolved_title)`; `False`/`None` means no tray unless `close_to_tray=True`; or pass `TrayOptions(...)`. Stored as `app.tray` and added to the system tray / status bar. |
| `menu` | Optional window `Menu` (`app.menu`), installed on the native menu bar at startup. |
| `splash` | `True` (default) creates `SplashOptions()`; `False` or `None` disables splash; or pass `SplashOptions(...)`. Stored as `app.splash`. |
| `background` | Hex window background color (`"#rrggbb"` or `"#rgb"`), parsed to RGB (`app.background_rgb`). |
| `material` | `"glass"`, `"glass-clear"`, `"vibrancy"`, or `None` (falls back to `pywing.toml` `[app].material`). |
| `background_destroy_after` | Non-negative finite seconds or `None`. Retained from 0.1.x (`ValueError` if negative or non-finite); native windows have no WebView to tear down. |
| `plugins` | Sequence of `Plugin` instances, appended after plugins loaded from `pywing.toml` `[plugins]`. Combined into `app.plugins` (`PluginManager`). |
| `actions` | Optional sequence of `pywing.ui.Action` / `Shortcut` commands (`app.actions`). Their `shortcut` chords are bound at window level when the native host bridge attaches. Entries without a `trigger`/`shortcut` raise `TypeError`. |

Automation integration in `App.__init__`: if `PYWING_AUTOMATION` is set and not in `{"0", "false", "off", "no"}` (case-insensitive), or `PYWING_AUTOMATION` is unset and `PYWING_DEV == "1"`, an `AutomationPlugin` is added automatically unless one is already registered.

Methods and attributes:

- `app.run(*, host_factory=None) -> None` — on `win32`/`darwin` with default `host_factory=None`, runs the C++ native app runner (`pywing.host.app_runner.run_for_current_app`). Custom `host_factory` is a callable `(App) -> Host` used by tests/embedders. Blocks until exit. On Linux without override, platform host creation raises `NotSupportedError`.
- `app.prepare() -> None` — lifecycle hook before host startup (no-op by default).
- `app.register_plugin(plugin: Plugin) -> None` — add a plugin before `run()` starts; raises `RuntimeError` after startup has begun, `ValueError` on duplicate/invalid name.
- `app.plugins: PluginManager` — `.plugins` property returns a tuple of all registered plugins (config-loaded plus passed ones, plus automation if enabled). `app.options` is a `WindowOptions`.
- `app.post(fn, *args, **kwargs) -> None` — non-blocking enqueue of `fn(*args, **kwargs)` onto the native UI worker loop (callback exceptions are logged). With no active native session (headless/tests), runs `fn` inline on the calling thread and propagates exceptions.
- `app.invoke(fn, *args, **kwargs) -> Any` — runs `fn` on the native UI worker loop and blocks until it returns (or raises). Runs inline when already on the worker thread or when headless.
- `app.run_async(coro, *, on_error=None) -> concurrent.futures.Future` — schedules a coroutine object or zero-arg coroutine factory on the process-wide daemon asyncio loop thread (`pywing-asyncio`); `.result(timeout=...)` blocks sync callers. Exceptions are logged (and passed to `on_error` if given).
- `app.call_later(delay: float, callback: Callable[[], Any], *, repeat: bool = False) -> Timer` — creates, starts, and returns a `pywing.ui.Timer` whose callbacks are dispatched via `app.post` onto this app's UI thread.

## `NativeView`

```python
def NativeView(  # NativeView constructor signature
    factory: Callable[[], Element] | Element,
    theme=None,  # Theme | Signal[Theme] | Binding[Theme] | None
):
    ...
```

Frozen dataclass. `factory` is either a zero-arg callable returning an `Element` tree or an `Element` instance. `build() -> Element` invokes the factory (or returns the static `Element`) and raises `TypeError` if a factory does not return an `Element`. Pass to `App(content=NativeView(build))` or to `get_window().open(..., content=NativeView(...))`.

```python
from pywing import App, NativeView, Theme
from pywing.ui import Column, Text

view = NativeView(lambda: Column(Text("Dark UI")), theme=Theme.dark())
app = App(title="Themed", content=view)
```

## Reactive state: `Signal`, `Binding`, `combine`

### `Signal`

`pywing.ui.signal.Signal` (also top-level `pywing.Signal`):

```python
signal: Signal = Signal(0)  # Signal(value: T)
```

- `.value` property (get/set — setting calls `.set`), `.get() -> T`
- `.set(value: T) -> None` — updates and notifies listeners only when `value != self._value`.
- `.update(updater: Callable[[T], T]) -> T` — applies function under lock, notifies if changed, returns the current value.
- `.map(transform: Callable[[T], U]) -> Binding[U]` — creates a derived `Binding`.

`Signal` itself exposes no public `subscribe` method (its internal listener hook is `_subscribe`); subscribe via `.map(...).subscribe(...)` on the resulting `Binding`, or pass the `Signal` directly to a widget property. `Signal` is thread-safe for reads/writes. While a native host loop is running, `.value` updates immediately under lock, and listeners from a background thread's `set`/`update` are marshalled (coalesced per Signal to the latest value) onto the native UI worker thread — so background threads and asyncio coroutines can safely call `Signal.set(...)` to drive UI updates. Listeners run inline synchronously when `set`/`update` is called on the UI worker thread or when no native loop dispatcher is registered.

### `Binding`

`pywing.ui.signal.Binding` (also top-level `pywing.Binding`):

```python
binding: Binding = signal.map(transform)  # Binding(signal, transform)
```

- `.value` property — computed `transform(signal.value)`.
- `.subscribe(callback: Callable[[U], None]) -> Callable[[], None]` — calls `callback` with the transformed value on source changes and returns a zero-arg unsubscribe callable.
- `.map(transform) -> Binding` — chains transformations.

### `combine` and `themed`

These live in submodules rather than `pywing.ui.__all__`:

```python
from pywing.ui.signal import combine
from pywing.ui.theme import current_theme, set_current_theme, themed

combined = combine(a_signal_or_binding, b_signal_or_binding, lambda a, b: ...)
theme_signal = current_theme  # Signal[Theme] (global)
set_current_theme(Theme.dark())
text_color = themed("#111827", "#f9fafb")  # Binding[str] switching on luminance
```

## `Theme` and window options

### `Theme`

`Theme` (`pywing` or `pywing.ui`) is a frozen dataclass with fields:

- `window_background` (`"#ffffff"`), `surface_background` (`"#ffffff"`), `input_background` (`"#ffffff"`)
- `text_primary` (`"#111827"`), `text_secondary` (`"#94a3b8"`), `accent` (`"#2663eb"`), `border` (`"#94a5b8"`), `disabled_border` (`"#bfc7d1"`)
- `selection_background` (`"#bfdcff"`), `scrollbar_thumb` (`"#737d858c"`), `scrollbar_thumb_active` (`"#575e6ad9"`)
- `focus_ring_width` (`2.0`), `border_width` (`1.0`)

Classmethods `Theme.light()` and `Theme.dark()` return presets. Use `NativeView(factory, theme=...)` or `pywing.ui.theme.set_current_theme(...)`.

Theme switches are batched: native theme colors and all `themed()` property overrides commit in a single native apply frame atomically. `Table` and `TreeView` rows (backgrounds, selection highlights, and text) follow the current light/dark theme automatically.

### `WindowOptions` and `WindowNotFoundError`

`WindowOptions` (`pywing` or `pywing.window`) is a frozen dataclass (primarily populated by `App` and `WindowController.open`):

`title="pywing"`, `width=960`, `height=640`, `debug=False`, `close_to_tray=False`, `label=None`, `x=None`, `y=None`, `min_width=None`, `min_height=None`, `max_width=None`, `max_height=None`, `resizable=True`, `decorations=True`, `always_on_top=False`, `fullscreen=False`, `theme="system"` (`"system"`, `"light"`, `"dark"`), `icon=None`, `material=None` (`"glass"`, `"glass-clear"`, `"vibrancy"` on macOS; Acrylic / Mica mapping on Windows), `content: NativeView | None = None`.

`WindowNotFoundError` (`pywing` or `pywing.window`) subclasses `LookupError`, raised when a window `int` id or `str` label does not match an open window.

## Element model and layout

`Element` is the base class for all native UI nodes:

- `element.children: tuple[Element, ...]`
- `element.properties: dict[int, Any]` — static/initial native property values
- `element.bindings: dict[int, Binding]` — reactive property bindings subscribed by the native UI context
- `element.handlers: dict[str, Callable]` — Python callbacks such as `"click"`, `"change"`, `"submit"`, `"key"`, `"pointer"`, `"scroll"`

`pywing.ui.protocol` (`import pywing.ui.protocol as p`) exposes `NodeKind`, `EventType`, `Color`, `Length`, `Insets`, and color helper `p.color(...)` for advanced custom styling.

### Common layout and style keyword arguments

Most visual widgets accept:

- Sizing: `width`, `height` (number, `"fill"`, `"50%"`, or `None`), `min_width`, `min_height`, `max_width`, `max_height`
- Flex item: `flex_grow` (default `None`; number or `Signal[float]`/`Binding[float]`), `flex_shrink` (`1`), `flex_basis`, `align_self` (`"auto"` or align keyword), `margin` (number, tuple, or `Insets`)
- Container (`Column`/`Row`/`Card` etc.): `gap` (`0`), `padding` (`0`), `align` (`"stretch"` default; `"start"`, `"center"`, `"end"`, `"stretch"`), `justify` (`"start"` default; also `"center"`, `"end"`, `"space-between"`, `"space-around"`, `"space-evenly"`), `wrap`, `align_content`, `direction`
- Appearance/state: `background`, `border_color`, `border_width`, `radius`, `opacity`, `enabled`, `visible`, `z_index`, `overlay` (overlay on top of siblings), `x`/`y` (overlay offsets), `cursor` (e.g. `"pointer"`), `shadow`, `transition` (duration in ms for native property animations), `role` (accessibility/automation role string)

### `Column` and `Row`

```python
from pywing import Column, Row, Text

col = Column(
    Text("Child"),  # *children: Element | Iterable[Element]
    gap=0,
    padding=0,
    width=None,          # number, "fill", "50%" or None
    height=None,
    align="stretch",     # start | center | end | stretch
    justify="start",
    background=None,
    direction="column",
    on_click=lambda: None,
    on_key=lambda event: None,
    on_pointer=lambda event: None,
    focusable=True,
)
row = Row(Text("Child"))  # Column with direction="row"; accepts same kwargs
```

If a single non-`Element` iterable is passed as the first child argument (`Column([a, b])`), it is unpacked as the children list. `Column` also accepts `anchor`, `placement`, `placement_align`, `placement_offset` for anchored popups.

## Widgets in `pywing.ui`

All names below are in `pywing.ui.__all__` and importable via `from pywing.ui import ...`.

### Text and display

| Widget | Constructor signature (abbreviated) & key arguments |
| --- | --- |
| `Text` | `Text(text: str \| Signal[str] \| Binding[str], *, font_size=16, color=None, width=None, height=None, align="left", valign="top", wrap=False, ellipsis=False, line_height=None, font_weight=None, font_family=None, selectable=False, on_pointer=None, cursor=None, ...)` — `align`: `"left"`, `"center"`, `"right"`; `valign`: `"top"`, `"center"`; `font_weight` numeric or keyword weight. |
| `Button` | `Button(text: str \| Signal[str] \| Binding[str] \| None = None, *, on_click: Callable[[], Any] \| None = None, action=None, font_size=14, color="#ffffff", background="#2563eb", radius=6, width=None, height=None, enabled=None, visible=True, hover_factor=None, pressed_factor=None, disabled_opacity=None, on_focus=None, on_blur=None, on_key=None, on_pointer=None, ...)` — `on_click` receives no arguments (returning `True` marks handled). Pass `action=Action(...)` (or `Shortcut`) to default text to `action.label`, click to `action.trigger`, and `enabled` to `action.enabled_signal`; explicit `text`/`on_click`/`enabled` win. `Button()` without text or action raises `TypeError`. |
| `Icon` | `Icon(name: str, *, size=16, color=None, on_pointer=None, cursor=None, ...)` — `name` is a non-empty icon name (e.g. `"gear"`, `"wifi"`, `"check"`, `"person"`, `"sun"`, `"globe"`). |
| `Image` | `Image(source: str \| Signal[str] \| Binding[str], *, width=64.0, height=64.0, radius=0.0, ...)` — local image **file path** string (loaded from disk by the renderer, not a network URL). Use `resources_path()` to locate images bundled with the app. |
| `RichText` | `RichText(spans: list[dict[str, Any]] \| Signal \| Binding, *, font_size=12.0, line_height=None, wrap=True, color=None, selectable=False, width="fill", height=None, ...)` — span dicts encoded via `pywing.ui.protocol.encode_spans` (`{"text": ..., "color": ..., "font_weight": ...}` etc.). |
| `ProgressBar` | `ProgressBar(value: float \| Signal[float] \| Binding \| None = None, *, track_color="#0000001a", fill_color="#007aff", width="fill", height=8.0, radius=None, ...)` |
| `Divider` | `Divider(*, color=None, thickness=1.0, inset=0.0, end_inset=0.0, margin=None, width="fill")` — horizontal separator line. |

### Inputs and controls

| Widget | Constructor signature & callback contract |
| --- | --- |
| `TextInput` | `TextInput(value: str \| Signal[str], *, on_change=None, on_submit=None, on_focus=None, on_blur=None, on_key=None, on_pointer=None, placeholder="", font_size=16, color=None, background=None, width=None, height=None, read_only=False, radius=None, border_width=None, border_color=None, ...)` — single-line native input; passing `Signal[str]` enables two-way native text binding; `on_change(text: str)`, `on_submit()` (no args). |
| `TextArea` | `TextArea(value: str \| Signal[str] = "", *, placeholder="", on_change=None, on_submit=None, on_focus=None, on_blur=None, on_key=None, on_pointer=None, read_only=False, word_wrap=True, tab_indent=True, tab_width=4, font_size=14.0, font_family=None, line_height=None, color=None, background=None, width="fill", height=140.0, min_width=None, min_height=72.0, max_width=None, max_height=None, margin=0, flex_grow=None, flex_shrink=1, flex_basis=None, align_self="auto", enabled=True, visible=True, border_color=None, border_width=None, radius=None, transition=None, role=None)` — multiline native editor (exported from `pywing.ui` only). Enter inserts newline; `Ctrl+Enter` (`on_submit`, when given) emits submit; Tab/Shift+Tab indent/outdent spaces when `tab_indent=True` (otherwise moves focus); `tab_width` in `1..32`. |
| `CodeEditor` | `CodeEditor(value: str \| Signal[str] = "", *, indent_width=4, word_wrap=False, line_height=None, font_family=None, font_size=13.0, height=200.0, **kwargs)` — lightweight monospace `TextArea` preset (`Menlo` on macOS, `Consolas` on Windows) with soft wrap off by default; no syntax highlighting. Exported from `pywing.ui` only. |
| `TextField` | `TextField(value: Signal[str] \| str, *, label="", placeholder="", error="", on_change=None, on_submit=None, required=False, clear_error_on_change=True, font_size=14.0, height=38.0, width="fill", enabled=True, border_color=None, radius=6.0, ...)` — composite `Column` of label + `TextInput` + error text; exposes `.input` and `.value_signal`, `.error_signal`. |
| `Switch` | Factory function returning `Element`: `Switch(value: Signal[bool] \| bool = False, *, label="", on_change: Callable[[bool], Any] \| None = None, accent="#007aff", track_color=None, thumb_color="#ffffff", track_width=36.0, track_height=16.0, font_size=13.0, text_color=None, gap=10.0, inset=1.0, thumb_width=None, margin=0, enabled=True, width=None, transition=180.0)` — toggles `value_signal` (or internal `Signal` when bool passed) and calls `on_change(bool)` on user toggle. |
| `Checkbox` | Factory function returning `Element`: `Checkbox(checked: Signal[bool] \| bool, *, label="", on_change: Callable[[bool], Any] \| None = None, color="#007aff", text_color=None, font_size=13.0, gap=8.0, margin=0, enabled=True, width=None)` — first arg `checked` is required. |
| `Slider` | `Slider(value: float \| Signal[float] \| Binding[float] = 0.0, *, min=0.0, max=1.0, step=None, on_change: Callable[[float], Any] \| None = None, fill_color=None, track_color=None, width="fill", height=24.0, enabled=True, visible=True, ...)` — `max` must be `> min`; exposes `.value_signal` and calls `on_change(float)` on value change. Dragging runs natively in C++. |
| `Select` | `Select(options: Iterable[Any], value: Signal[Any] \| Any = None, *, placeholder="请选择", on_change=None, width=None, popup_width=None, height=28.0, font_size=13.0, accent="#007aff", text_color=None, button_color=None, popup_color=None, enabled=True, z_index=500)` — options: value, `(value, label[, enabled])` tuple, or `{"value", "label", "enabled"}` dict. Exposes `.value_signal` and calls `on_change(value)` when selection changes. |
| `RadioGroup` | Factory function returning `Column`: `RadioGroup(value: Signal[Any] \| Any, options: Iterable[Any], *, on_change=None, orientation="vertical", color="#007aff", text_color="#1d1d1f", font_size=14.0, gap=10.0, item_gap=8.0, margin=0, enabled=True, width=None, error="", clear_error_on_change=True, ...)` — `orientation` is `"vertical"` or `"horizontal"`; `on_change(value)` fires when value changes. |
| `SearchField` | `SearchField(value: Signal[str] \| str = "", *, placeholder="搜索", on_change=None, on_submit=None, height=28.0, font_size=13.0, radius=None, background=None, border_color=None, icon_color=None, text_color=None, clearable=True, width="fill", enabled=True, ...)` — includes clear button (`on_change("")`). |
| `SegmentedControl` | `SegmentedControl(value: Signal[Any] \| Any = None, items: Iterable[Any] = (), *, on_change=None, accent=None, height=28.0, font_size=13.0, track_color=None, selected_color=None, text_color=None, selected_text_color=None, equal_widths=True, gap=2.0, padding=2.0, radius=None, ...)` — `items` accepts values, `(value, label[, enabled])` tuples, or dicts; `on_change(value)` on selection change. |

For `Switch` and `Checkbox`, if you pass a plain `bool` rather than a `Signal`, a fresh internal `Signal` is created on construction (so keep a `Signal` yourself if you read the state later).

`TextArea` and `CodeEditor` (`from pywing.ui import TextArea, CodeEditor`; not exported at top-level `pywing`) provide a native caret, multi-line selection rectangles, IME composition, native undo/redo, and internal vertical/horizontal scrolling. `.text` / `.value` / `.value_signal` read or set text (`value` accepts `str` or a `Signal[str]`; pass a persistent `Signal` when `ui()` rebuilds). Editor methods (which require a running native view and raise `RuntimeError` otherwise): `undo() -> bool`, `redo() -> bool`, `select_all()`, `set_selection(start, end=None)` (Unicode character indices), `selection() -> tuple[int, int]`, `caret_position`, `selected_text() -> str`, `insert_text(text) -> bool` / `replace_selection(text)` (replace current selection as one undo step), `replace_range(start, end, replacement) -> bool`, `replace_all(query, replacement, *, case_sensitive=False) -> int` (single undo step via native set-text), and `find(query, *, start=None, case_sensitive=False, wrap=True) -> int | None` (selects the match).

### Layout primitives (`Grid`, `Splitter`, `Stack`)

These are exported from `pywing.ui` only (`from pywing.ui import Grid, Splitter, Stack`).

- `Grid(*children, columns: int, column_weights=None, row_weights=None, column_gap=8.0, row_gap=8.0, gap=None, align_items="stretch", justify_items="start", padding=0, width="fill", height=None, enabled=True, visible=True)`:
  arranges children row-major into `columns` (`>= 1`) columns using native flex rows and proportional `flex_grow` tracks.
  - `None` entries are explicit empty cells that keep their track position; the last row is padded with empty cells.
  - `column_weights` (length `columns`) and `row_weights` (length `row_count`) must be positive; omitting `row_weights` sizes rows to content height.
  - `gap` sets both `column_gap` and `row_gap`. `align_items` and `justify_items` accept `"start"`, `"center"`, `"end"`, `"stretch"`.
  - Exposes `.columns`, `.row_count`, `.column_count`, `.grid_rows` (`tuple` of row `Row` elements).

```python
Grid(Text("A"), Text("B"), None, Text("C"), columns=3, gap=12)  # 2 rows; row 0 col 2 is empty
```

- `Splitter(*children, orientation="horizontal", ratios=None, min_sizes=None, handle_size=6.0, handle_color="#d1d5db", handle_hover_color="#007aff", on_change=None, gap=0, padding=0, width="fill", height="fill", enabled=True, visible=True)`:
  Qt-like `QSplitter` with `N >= 2` panes and `N - 1` draggable, focusable handles (`role="separator"`, `resize-h`/`resize-v` cursors).
  - `orientation="horizontal"` puts panes left/right (drag horizontally); `"vertical"` stacks panes top/bottom (drag vertically).
  - `ratios` (positive, normalized to sum to 1; defaults to equal ratios) binds pane `flex_grow` via `.ratios_signal` without rebuilding the tree.
  - Dragging redistributes only the adjacent pane pair (their ratio sum is preserved), clamped to `min_sizes` (default `40.0` per pane). Handle arrow keys (`Left`/`Right` or `Up`/`Down`) adjust the pair by `0.02`. Handle drags use the pane extent from native bounds (or window client size fallback); drag extent is captured at press time.
  - `on_change(ratios: list[float])` fires when ratios change. Properties/methods: `.ratios` (copy), `set_ratios(values)`, `.count`, `.handle_count`, `.save_state() -> {"version": 1, "orientation": ..., "ratios": [...]}` and `restore_state(state) -> bool` (invalid state returns `False` without changing ratios).

```python
splitter = Splitter(left_pane, right_pane, orientation="horizontal", ratios=[0.3, 0.7], min_sizes=[120, 160])
state = splitter.save_state()  # JSON-serializable
splitter.restore_state(state)
```

- `Stack(*children, index=0, mode="single", spacing=0, padding=0, width="fill", height=None, enabled=True, visible=True, x=0.0, y=0.0)`:
  - `mode="single"` behaves like `QStackedLayout`/`QStackedWidget`: only the page at `index` is visible and laid out (`visible=False` wrappers reserve no space and are omitted from automation snapshots). `index` may be `int`, `Signal[int]`, or `Binding[int]`; exposes `.index_signal`, `.index`, `.count`, `set_index(i)` (clamped), `next()`, `previous()` (clamped at ends).
  - `mode="all"` places every child in an overlay layer with increasing `z_index` (QML layer stacking). Native non-anchored overlays use window client coordinates, so pass explicit numeric `width`, `height` and `x`/`y` to position layers precisely inside a larger window.

```python
stack = Stack(page_home, page_settings, mode="single", index=0)
Button("Next", on_click=lambda: stack.next())
```

### Data table (`Table`, `TableColumn`, `TableModel`)

Exported from `pywing.ui` only (`from pywing.ui import Table, TableColumn, TableModel`). `Table` subclasses `Column` and renders its header plus a native `VirtualList` body: only visible rows (plus `overscan`) are materialized, so 10,000+ row models stay lightweight. Header track wrappers and row cell track wrappers share the same `weights_signal` flex-grow bindings and `min_width` constraints, keeping columns pixel-aligned when columns are resized.

- `TableColumn(key, label=None, width=1.0, min_width=48.0, sortable=True, editable=False, align="start", formatter=None, parser=None, cell=None, resizable=True)`:
  - `key` is a non-empty row field name. `width` is a relative flex track weight fitted proportionally to the table width (not fixed points); `min_width` is a point minimum (`>= 16`).
  - `align` is `"start"`, `"center"`, or `"end"`. `formatter(value) -> str` customizes label text (default `""` for `None` else `str(value)`). `parser(text) -> value` converts editor text back to a field value (default `str` identity; pass `int`/`float` for numeric columns).
  - `cell(row) -> Element` optionally supplies a custom cell body while `Table` keeps track width alignment. `resizable` controls the 6px header resize handle (`role="separator"`).
- `TableModel(rows=(), *, key=None, search_fields=None)`:
  - `key` is a field name, `row -> key` callable, or `None` (auto-uses `row["id"]` for mappings, the hashable row itself for hashable objects, else the original index fallback). Provide `key=` for stable selection across sort/filter.
  - `set_sort(key, ascending=None)` sorts (`None` key restores original order); `toggle_sort(key)` cycles ascending -> descending -> unsorted. `visible_items() -> list[(row_key, row)]` puts `None` sort values last in both directions and sorts mixed types safely (`None` last, stable original-order tiebreak).
  - `set_filter(query)` accepts a case-insensitive substring string (matched across `search_fields`, all mapping values, or `str(row)`) or a `row -> bool` predicate; `""` clears it. `set_filter_predicate(fn)` sets a predicate (`None` clears). `set_rows(rows)` replaces rows while preserving sort/filter.
  - `subscribe(listener) -> unsubscribe`, `notify()`, `refresh()`, `row_by_key(key)`, `update_cell(row_key, col_key, value) -> bool` (writes mapping items or object attributes and notifies), `.rows` (copy), `.total_count`, `.visible_count`, `.filter_query`, `.sort_key`, `.sort_ascending`. `field_value(row, key)` reads mapping keys or object attributes.
- `Table(model_or_rows, columns, *, row_height=36.0, header_height=38.0, height=320.0, width="fill", on_select=None, on_edit=None, zebra=True, sortable=True, overscan=4, enabled=True, visible=True, padding=0, border_color=None, border_width=1.0, radius=8.0)`:
  - Pass either a `TableModel` or an iterable of rows (converted into an internal `TableModel` stored as `.model`). `columns` entries may be `TableColumn` or mapping specs.
  - Selection: `.selected_keys` (`Signal[list]`), `.selected_rows` (rows in selection order), `.select_key(key, toggle=False, extend=False)` (Ctrl/Cmd-click toggles, Shift-click extends a range from the anchor in visible order), `.clear_selection()`, `.select_all(visible_only=True)`. `on_select(keys: list)` fires whenever selection changes. Row pointer handlers return `False` so normal focus behavior continues.
  - Editing: `start_edit(row_key, column_key) -> bool` (also triggered by double-clicking an editable cell), `commit_edit(value=None) -> bool`, `cancel_edit()`, `.editing_cell`. Editable cells use a native `TextInput` (`placeholder="Cell editor"`), commit on Enter/blur, and cancel on Escape. Parse errors keep the editor open and leave the row unchanged. With `on_edit` omitted, commits call `model.update_cell`; otherwise `on_edit(row_key, col_key, new_value)` is called.
  - Other members: `.weights_signal` (live column weight list shared by header and cells), `.set_sort(key, ascending=None)`, `.set_filter(query)`, `.refresh()`, `.visible_rows`, `.visible_count`, `.columns`.

```python
from pywing import NativeView, TextInput
from pywing.ui import Column, Table, TableColumn

columns = [
    TableColumn("name", label="Name", width=2.0, editable=True),
    TableColumn("size", label="Size", width=1.0, parser=int, align="end"),
]
table = Table(rows, columns, height=420)  # rows: list[dict] with "id", "name", "size"
search = TextInput("", placeholder="Filter", on_change=table.set_filter)
view = NativeView(lambda: Column(search, table, width="fill", height="fill"))
```

### Tree view (`TreeView`, `TreeNode`)

Exported from `pywing.ui` only (`from pywing.ui import TreeNode, TreeView`). `TreeView(Column)` flattens expanded `TreeNode` items into a native `VirtualList`, rendering disclosure icons (`chevron-down`/`chevron-right` in a `role="tree-toggle"` cell), depth indentation, and labels in `role="treeitem"` rows.

- `TreeNode(label, *, key=None, children=(), data=None, expanded=False)` — `children` accepts `TreeNode` or mapping dicts (`label`, `children`, optional `key`/`data`/`expanded`). For dict nodes `data` defaults to the original dict; `TreeNode.from_dict(d)` and `TreeNode.from_value(v)` convert mappings. `TreeView` assigns hierarchical path keys (`"0"`, `"0/0"`, ...) to nodes with `key=None`.
- `TreeView(nodes, *, row_height=32.0, indent=20.0, height=300.0, width="fill", expand_all=True, on_select=None, on_activate=None, selected_key=None, overscan=4, enabled=True, visible=True, padding=0, background=None)`:
  - `expand_all=True` initially expands all nodes with children; `False` uses each `TreeNode.expanded` flag. `expanded_keys` is a `Signal[set]` of expanded keys.
  - Methods: `toggle(key)`, `expand(key)`, `collapse(key)`, `expand_all()`, `collapse_all()`, `set_selected(key)`, `activate(key)` (toggles children and calls `on_activate(node)`). Properties: `.selected_node` (`TreeNode | None`), `.visible_count`, `.visible_nodes`, `.nodes`.
  - `on_select(node: TreeNode)` fires on selection (`selected_key` Signal, `selected_node` property). Clicking a label selects; double-clicking a label expands/collapses and activates. Up/Down move selection (clamped at ends); Left collapses or moves to parent; Right expands or moves to first child.

```python
from pywing import NativeView
from pywing.ui import TreeView

tree = TreeView(
    [{"label": "src", "children": [{"label": "main.py"}, {"label": "ui.py"}]}],
    expand_all=True,
    on_select=lambda node: print(node.label, node.data),
)
view = NativeView(lambda: tree)
```

### Structure and scrolling

- `Scroll(*children, orientation="vertical", width="fill", height="fill", padding=0, background=None, show_scrollbar=True, scroll_x=0.0, scroll_y=0.0, on_scroll=None, ...)` — `orientation` `"vertical"`, `"horizontal"`, or `"both"` (see `pywing.ui.elements`); `scroll_x`/`scroll_y` accept `float` or `Signal[float]`; `on_scroll` receives a `ScrollEvent`.
- `Show(condition: bool | Signal[bool] | Binding[bool], when_true, when_false=None)` — `when_true`/`when_false` are `Element`, zero-arg factory callable returning `Element | None`, or `None`. Transparent `FRAGMENT` node reconciled by the builder.
- `For(items: Iterable[T] | Signal[Iterable[T]] | Binding[Iterable[T]], *, key: Callable[[T], Hashable], child: Callable[[T], Element])` — keyed child reconciliation; exposes `.values`.
- `VirtualList(items, *, item_height: float, child: Callable[[T], Element], item_gap=0.0, overscan=3, width="fill", height=240, scroll_y=0.0, on_scroll=None, padding=0, background=None, enabled=True, visible=True, role="list", ...)` — requires `item_height > 0` and `overscan >= 0`; materializes only visible rows.

### Cards and settings composites

- `Card(*children, padding=16.0, radius=12.0, gap=0.0, background=None, border_color=None, border_width=0.0, shadow=False, width="fill", height=None, margin=0, ...)` — also accepts `on_click` (sets pointer cursor when provided).
- `SettingRow(label: str | Element, control: Element | None = None, *, hint=None, leading=None, icon=None, icon_color="#8e8e93", icon_size=22.0, trailing=None, chevron=False, on_click=None, padding=(12, 11), min_height=44.0, gap=..., ...)` — settings row with optional icon block, label/hint, trailing control, and chevron.

### Navigation, overlays, and tabs

- `Tabs(value: Signal[Any] | Any = None, items: Iterable[Any] = (), *, on_change=None, tab_width=128.0, height=40.0, font_size=14.0, accent="#007aff", text_color=None, indicator_height=2.5, indicator_inset=12.0, gap=0.0, enabled=True, width=None, transition=..., ...)` — `items` same formats as `Select`; `on_change(value)`.
- `Sidebar(items: Iterable[Any], value: Signal[Any] | Any = None, *, on_change=None, searchable=False, search_placeholder="搜索", placeholder=None, header=None, footer=None, width=232.0, height="fill", accent="#007aff", font_size=13.0, item_height=32.0, ...)` — items can include `icon`/`color`/`key`/`label` dicts (see `examples/liquid-glass`). Exposes `.search` (`SearchField`) when searchable.
- `Modal(visible: Signal[bool] | bool = False, *children, title="", on_close=None, close_on_esc=True, close_on_backdrop=True, width=460.0, scrim_color="#0f172a66", background="#ffffff", text_color="#0f172a", radius=12.0, z_index=200, transition=120.0)` — methods `open()` and `close()` toggle internal visibility signal; `on_close()` called on close request. Note positional order: `Modal(visible_signal, child1, child2, title=...)` — `*children` follows `visible`.
- `Toast(*, position="bottom", closable=False, background="#1e293b", text_color="#ffffff", z_index=1000)` — `position` `"bottom"` or `"top"`. Place inside your root tree and call `toast.show(message, duration=2.6, kind="info")` (`kind`: `"info"`, `"success"`, `"error"`, `"warning"`) and `toast.hide()`.
- `Router(routes: dict[str, Callable[[dict[str, Any]], Element]], *, initial: str | tuple[str, dict[str, Any]], initial_params=None, on_route_change=None, on_root_back=None, width="fill", height="fill", background=None, **kwargs)` — requires non-empty `routes` and a valid `initial` route name. Methods: `router.push(name, params=None, **kwargs) -> Router`, `router.replace(name, params=None, **kwargs) -> Router`, `router.back() -> bool`. Exposes `router.current` (`Signal` of current route entry dict).

### Event dataclasses in `pywing.ui`

| Class | Fields | Delivered to |
| --- | --- | --- |
| `KeyEvent` | `key: int`, `modifiers: int`, `repeat: bool = False` | `on_key` callbacks (key codes are engine key codes, e.g. space `32`, enter `13`, esc `27`, arrows `37`–`40`) |
| `PointerEvent` | `x: float`, `y: float`, `button: int`, `modifiers: int`, `phase: str` | `on_pointer` callbacks |
| `ScrollEvent` | `x: float`, `y: float` | `on_scroll` callbacks |

### `Action` and `Shortcut` (`pywing.ui` only)

Exported **only** from `pywing.ui` (never top-level `pywing`):

```python
from pywing.ui import Action, Shortcut

Action(
    label: str = "",
    *,
    shortcut: str | None = None,
    on_trigger: Callable[[], Any] | None = None,
    action: str | Callable[[], Any] | None = None,  # "show" | "hide" | "quit" or callable
    icon: str | None = None,
    id: str | None = None,
    enabled: bool | Signal[bool] = True,
    checked: bool | Signal[bool] | None = None,
    visible: bool = True,
)

Shortcut(
    shortcut: str,
    on_trigger: Callable[[], Any],
    *,
    enabled: bool | Signal[bool] = True,
    label: str = "",
)  # non-empty shortcut required
```

An `Action` is a plain Python command object, not an `Element`. It exposes `id`, `label`, `submenu` (`None`), `accelerator` (`shortcut`), `enabled`, `checked`, `visible`, `icon`, `shortcut`, plus `enabled_signal: Signal[bool]` and `checked_signal: Signal[bool] | None`. `trigger(window_ref=None)` returns `False` when hidden or disabled; a callable `on_trigger`/`action` runs and its return value is passed through; builtin `action="show" | "hide" | "quit"` calls `pywing.window_api.get_window()` (`show`/`hide` pass `window=window_ref` when given); with no callback and a `checked_signal` it toggles checked and returns `True`. `set_enabled(value)` and `set_checked(value)` update the signals.

Ways to use `Action` / `Shortcut`:

- `App(actions=[...])` — binds their `shortcut` chords for the window without needing a menu entry. Use `Shortcut("Ctrl+Shift+P", callback)` here.
- `Menu(items=[Action(...), ...])` — an `Action` works directly as a leaf `MenuItem` (label, shortcut hint via `accelerator`, enabled/checked state, click handling). `MenuItem(action=action, accelerator=...)` is also supported and merges `item.enabled` with `action.enabled`. Reactive `enabled_signal` / `checked_signal` changes sync to native menu items.
- `Button(action=action)` — defaults button text to `action.label` (pass `text` positionally or by keyword to override), `on_click` to `action.trigger`, and `enabled` to `action.enabled_signal` unless `enabled` is passed explicitly. Action shortcuts bound via `App(actions=...)` or `Menu` also work while a button or other widget has focus.

Async callbacks: an `async def` `Action`/`Shortcut` `on_trigger` (and callable `MenuItem(action=...)`) is scheduled on the shared asyncio loop and `trigger()` returns `True` (handled). Similarly, `async def` widget handlers are scheduled automatically: `on_click` counts as handled (`True`), `on_change`/`on_submit`/`on_focus`/`on_blur`/`on_scroll` run without altering return semantics, and `async on_key`/`on_pointer` are scheduled while returning `False` so the key/pointer is not falsely consumed by coroutine truthiness.

### `Timer` and `run_on_ui` (`pywing.ui` only)

Exported **only** from `pywing.ui` (never top-level `pywing`):

```python
from pywing.ui import Timer, run_on_ui

Timer(
    interval: float,  # seconds, finite, >= 0 (> 0 required when repeat=True)
    callback: Callable[[], Any] | None = None,  # positional or keyword
    *,
    repeat: bool = True,
    on_timeout: Callable[[], Any] | None = None,  # alternative to callback (not both)
    post: Callable[[Callable[[], None]], None] | None = None,  # custom UI enqueue fn
)
run_on_ui(fn: Callable[[], Any]) -> None
```

- `timer.start() -> Timer` (restarts if already active, invalidating stale ticks by generation), `timer.stop()` (idempotent), `timer.is_active -> bool` (`False` once a one-shot fires or after `stop()`), `timer.callback` / `timer.on_timeout` (settable aliases). Supports `with Timer(...) as t:` (`start` on enter, `stop` on exit).
- `Timer.single_shot(delay: float, callback: Callable[[], Any]) -> Timer` creates, starts, and returns a non-repeating timer.
- Tick behavior: with `post` given (e.g. `app.post` from `app.call_later`) callbacks route through it; else with a native loop active they enqueue via `run_on_ui` onto the UI thread; with neither (headless tests) callbacks run on the timer thread. Callback coroutine results are scheduled on the shared asyncio loop.
- `run_on_ui(fn)` runs `fn` inline when already on the UI worker thread (or with no native loop registered), otherwise enqueues `fn` non-blockingly on the native UI loop. Prefer `app.post`/`app.invoke` when you hold an `App` instance.

Widget `async def` handlers and asyncio code run their coroutine bodies on a shared daemon loop thread, **not** the native UI thread: never touch native UI APIs directly from them — update `Signal`s (auto-marshalled) or call `app.post` / `run_on_ui`.

Shortcut chord syntax (parsed by `pywing.ui.shortcuts.parse_shortcut`): modifiers `Ctrl`/`Control`/`Cmd`/`Command`/`Meta` (all map to the engine `MOD_CTRL` bit, so `Ctrl` and `Cmd` unify on macOS), `Shift`, `Alt`/`Option`, separated by `+` (case-insensitive, e.g. `"Ctrl+Shift+K"`, `"Cmd+S"`, `"Alt+F4"`). Named keys: `Escape`/`Esc`, `Enter`/`Return`, `Space`, `Tab`, `Backspace`, `Delete`/`Del`, `Left`/`Up`/`Right`/`Down`, `Home`, `End`, `PageUp`/`PageDown`, `F1`–`F24` (F1–F12 native VK codes 112–123 on both platforms), plus ASCII letters/digits/punctuation.

Safety rule: a chord must include `Ctrl` or `Alt` unless its key is a function key (`F1`–`F24`). Bare letters/digits/`Space`/arrows/`Escape` are rejected with `ValueError` so shortcuts never hijack text input or widget navigation (internal `allow_unmodified=True` opt-out exists on `parse_shortcut` and `ShortcutRouter.bind`). `ShortcutRouter` (`pywing.ui.shortcuts`) matches exact effective modifiers, ignores key repeats unless bound with `allow_repeat=True`, resolves duplicate chords most-recent-binding-first (LIFO), skips disabled actions without consuming the key, and treats `False` returned from `trigger()`/`on_trigger()` as "not handled" so the key keeps bubbling (any other return value, including `None`, consumes the key; callback exceptions are logged and consumed). Window shortcuts work while the app window is active and route through the native engine even with no focused widget; for OS-global hotkeys use the `global_shortcut` plugin.

## Menus and tray

### `Menu` and `MenuItem` (`pywing` top-level or `pywing.menu`)

```python
from pywing import Menu, MenuItem

menu = Menu(items=(MenuItem("save", "Save", action=None), None))  # None = separator
default_tray = Menu.tray_default()  # Show / Hide / separator / Quit

item = MenuItem(
    id="save",
    label="Save",
    action=None,       # "show" | "hide" | "quit" | Callable[[], None] | None
    enabled=True,
    submenu=None,      # Menu | None
    accelerator=None,  # str | None, display-only hint
    checked=False,
)
```

Frozen dataclasses. `MenuItem` with `submenu` set ignores `action`. `accelerator` is trimmed and must not contain control characters (`ValueError` otherwise); when it parses as a shortcut chord (e.g. `"Ctrl+S"`, `"F5"`) on an actionable item attached to the native menu bar, it also routes key presses through the window shortcut router — non-chord strings such as `"⌘S"` stay display-only. `Menu.items` also accepts `pywing.ui.Action` entries directly (their `shortcut` becomes the displayed accelerator and routed chord), and `MenuItem(action=...)` accepts an `Action` (merging enabled/checked state). `menu_display_label(item)` returns label with `\t` + accelerator on non-submenu items.

### Runtime menu functions

Available from `pywing.menu` and `pywing.menu_api`:

- `set_checked(item_id: str, checked: bool) -> bool` — updates checkmark on running menu; `False` if `id` not found; `RuntimeError` if app not running.
- `set_enabled(item_id: str, enabled: bool) -> bool` — enables/disables item by `id`.
- `popup_menu(items, x: float | None = None, y: float | None = None) -> str | None` — shows context menu and returns selected item id (or `None` if dismissed). `items` is a `Menu` or list of dicts (`id` required and unique across tree, `label` default `""`, `enabled`, `checked`, `accelerator`, `submenu`) and `None` separators (nesting depth max 8). `x` and `y` are client coordinates and must be provided together. Never executes `MenuItem.action`.

### `TrayOptions`

Frozen dataclass (`pywing` or `pywing.tray`):

```python
tray = TrayOptions(tooltip="", icon=None, menu=None)  # icon: str | Path | None; menu: Menu | None
```

When `menu` is omitted, a default Show/Hide/Quit tray menu is used by the host.

### `SplashOptions`

Frozen dataclass (`pywing` or `pywing.splash`):

```python
splash = SplashOptions(
    text=None,  # str | None, defaults to window title
    subtitle="Loading…",  # str | None, None hides subtitle
    image=None,     # str | Path | None: PNG/BMP/JPEG (or first frame of GIF)
    animation=None, # str | Path | None: animated GIF
    animation_fps=12.0,
)
```

## Window control (`get_window()`)

`get_window()` (`pywing.get_window` or `pywing.window_api.get_window`) returns the installed `WindowController` (`pywing.platforms.base.WindowController`). Before `App.run()` installs a controller, an `UnboundWindowController` is returned whose methods raise `RuntimeError("window is not available (App not running?)")`.

Most methods accept keyword-only `window: int | str | None = None` (`WindowRef`): `None` targets the primary window, `int` is the window id, `str` is its label. Unknown ids/labels raise `WindowNotFoundError`.

### Lifecycle, windows, and geometry

| Method | Signature summary |
| --- | --- |
| `show` | `show(window: WindowRef = None) -> None` |
| `hide` | `hide(window: WindowRef = None) -> None` |
| `close` | `close(window: WindowRef = None, *, force: bool = False) -> None` |
| `focus` | `focus(window: WindowRef = None) -> None` |
| `quit` | `quit() -> None` (closes all windows and exits event loop) |
| `open` | `open(*, label=None, title="pywing", width=720, height=480, debug=None, x=None, y=None, min_width=None, min_height=None, max_width=None, max_height=None, resizable=True, decorations=True, always_on_top=False, fullscreen=False, theme="system", icon=None, content: NativeView \| None = None) -> int` |
| `list_windows` | `list_windows() -> list[dict[str, Any]]` |
| `get_info` | `get_info(*, window=None) -> dict[str, Any]` |
| `get_label` | `get_label(*, window=None) -> str` |
| `set_title` / `get_title` | `set_title(title: str, *, window=None)` / `get_title(*, window=None) -> str` |
| `set_bounds` / `get_bounds` | `set_bounds(*, x=None, y=None, width=None, height=None, window=None)` / `get_bounds(*, window=None) -> dict[str, int]` |
| `set_position` / `get_position` | `set_position(x: int, y: int, *, window=None)` / `get_position(*, window=None)` |
| `set_size` / `get_size` | `set_size(width: int, height: int, *, window=None)` / `get_size(*, window=None)` |
| `center` | `center(*, window=None) -> None` |
| `set_min_size` / `get_min_size` | `set_min_size(width: int, height: int, *, window=None)` / `get_min_size(*, window=None)` |
| `set_max_size` / `get_max_size` | `set_max_size(width: int, height: int, *, window=None)` / `get_max_size(*, window=None)` |
| `minimize` / `maximize` / `restore` | `minimize(*, window=None)` / `maximize(*, window=None)` / `restore(*, window=None)` |
| `is_minimized` / `is_maximized` | `is_minimized(*, window=None) -> bool` / `is_maximized(*, window=None) -> bool` |

### State, theme, monitors, screenshots, and close interception

- Fullscreen & chrome: `set_fullscreen(fullscreen: bool, *, window=None)`, `is_fullscreen(*, window=None)`, `set_decorations(decorations: bool, *, window=None)`, `has_decorations(*, window=None)`, `set_resizable(resizable: bool, *, window=None)`, `is_resizable(*, window=None)`, `set_always_on_top(always_on_top: bool, *, window=None)`, `is_always_on_top(*, window=None)`.
- Theme & icon: `set_theme(theme: str, *, window=None)` (`"system"`, `"light"`, `"dark"`), `get_theme(*, window=None) -> str`, `set_icon(icon: str | Path | None, *, window=None)`.
- Focus/visibility & monitors: `is_focused(*, window=None)`, `is_visible(*, window=None)`, `current_monitor(*, window=None) -> dict | None`, `primary_monitor() -> dict | None`, `available_monitors() -> list[dict]`.
- Native PNG screenshot: `screenshot(path: str | Path, *, window=None) -> str` — captures native window UI to PNG via the UI context and returns `str(path)`.
- Close interception: after `set_close_interception(True, window=...)`, closing emits `"close-requested"` on `pywing.on` with `{"window": int, "request_id": str}`; call `resolve_close(request_id, allow, window=...)` to close (`allow=True`) or keep it open (`allow=False`, clears only the pending request). `close_to_tray=True` hides the primary window to tray automatically without emitting the event.
- Material: on native host controllers (`HostWindowController` on Windows and `MacHostWindowController` on macOS), `set_material(material: str | None, *, window=None)` accepts `"glass"`, `"glass-clear"`, `"vibrancy"`, or `None`/`"none"` (`ValueError` on unsupported strings). (This concrete-host method is not an abstract method on the base ABC.)

Neither `execute_js` nor `url=` on `open` exists.

## Process-wide event bus (`pywing.events`)

```python
from pywing.events import EventBus, emit, off, on
# pywing.on and pywing.emit are the same functions on the default bus
```

- `pywing.on(event: str, callback: Callable[[Any], None]) -> Callable[[], None]` — subscribes and returns `unsubscribe()`. Raises `ValueError` on empty/blank event name and `TypeError` on non-callable callback.
- `pywing.emit(event: str, payload: Any = None) -> int` — synchronously calls listeners with `payload` and returns count of successfully notified listeners. Exceptions inside a handler are logged with `logger.exception` and skipped. Coroutine return values from `async` listeners are scheduled on the shared asyncio loop and still count toward `delivered`.
- `off(event: str, callback: Handler) -> None` (in `pywing.events`, not top-level `pywing`) — removes matching callback registrations.
- `EventBus()` — independent bus instance with `.on(event, callback)`, `.off(event, callback)`, `.emit(event, payload=None)`, `.clear()` (removes all listeners). Thread-safe via `RLock`.

Built-in bus event names published by the host and built-in plugins:

- `"close-requested"` — emitted when close interception is enabled for a window (`{"window": int, "request_id": str}`); resolve with `get_window().resolve_close(...)`
- `"global-shortcut"` — emitted by `GlobalShortcutPlugin` on shortcut press/release
- `"second-instance"` — emitted by `SingleInstancePlugin` when a second launch is detected
- `"updater-event"` — emitted by `UpdaterPlugin` on state snapshot changes (`UPDATER_EVENT` constant in `pywing.plugins.updater`)

## External URLs and resource paths

### `pywing.shell.open_external_url`

```python
from pywing.shell import open_external_url

ok: bool = open_external_url("https://example.com")  # open_external_url(url: str) -> bool
```

Opens an `http`, `https` (both require non-empty netloc), or `mailto` (non-empty path) URL via `webbrowser.open(url, new=2)` in the OS default browser. Returns `True` on success and `False` for invalid/unsupported schemes or launch failure (never raises on browser launch errors). There is no `pywing://` custom scheme, `pywing.protocol`, or `pywing.security` module.

### `pywing.resources_path`

`pywing.resources_path() -> Path` (`pywing` top-level): returns `Path(PYWING_RESOURCES_DIR)` when that env var is set (exported by fastbuild packaged bundles), otherwise the containing `pywing.toml` project root when found, otherwise `Path.cwd()`.

## Plugins API

### `Plugin`, `PluginContext`, `PluginManager`

In `pywing.plugins.base`:

```python
class Plugin:
    name: str = ""

    def on_startup(self, ctx: PluginContext) -> bool | None: ...
    def on_window_ready(self, window_id: int) -> None: ...
    def on_shutdown(self) -> None: ...
    # property: services -> PlatformServices (raises RuntimeError before startup)
```

- `PluginContext` dataclass fields: `app: App`, `base_dir: Path`, `services: PlatformServices`.
- `Plugin.services` returns `self._services`, which the base `on_startup` sets from `ctx.services` (`PlatformServices` dataclass with optional `.dialogs`, `.clipboard`, `.notifications`, `.single_instance`, `.global_shortcut`). Accessing `.services` before `on_startup` runs raises `RuntimeError("plugin is not started (is App running?)")`. If overriding `on_startup` without calling `super().on_startup(ctx)`, set `self._services = ctx.services` yourself.
- `on_startup` return value: return `False` to abort startup cleanly before the window appears; `True` or `None` continues.
- `Plugin` has **no `commands()` method** and `PluginContext` has **no `registry`**.

`PluginManager` (`app.plugins`):

- `PluginManager(plugins: Iterable[Plugin] | None = None)`
- `.plugins` -> `tuple[Plugin, ...]`
- `.add(plugin)` — validates non-empty `name` without `:` or `|` and unique across manager; raises `RuntimeError` after startup began.
- `.startup(*, app, base_dir, services) -> bool`, `.window_ready(window_id)`, `.shutdown()` (runs shutdowns in reverse startup order, once).

To call a plugin's methods from app code, keep the reference you passed to `App(plugins=[my_plugin])` or find it by name:

```python
plugin = next(p for p in app.plugins.plugins if p.name == "my_plugin")
plugin.my_method(...)
```

### Configuring plugins (`pywing.plugins.config`)

- `BUILTIN_PLUGINS`: dict mapping names to `(module, factory_attr)`:
  - `"dialogs"` -> `pywing.plugins.dialogs:dialogs`
  - `"clipboard"` -> `pywing.plugins.clipboard:clipboard`
  - `"notifications"` -> `pywing.plugins.notifications:notifications`
  - `"single_instance"` -> `pywing.plugins.single_instance:single_instance`
  - `"global_shortcut"` -> `pywing.plugins.global_shortcut:global_shortcut`
  - `"fs"` -> `pywing.plugins.fs:fs`
  - `"updater"` -> `pywing.plugins.updater:updater`
  - `"sqlite"` -> `pywing.plugins.sqlite:sqlite`
- `BUILTIN_DESCRIPTIONS`: human-readable description per built-in name.
- `ENTRY_POINT_GROUP = "pywing.plugins"` — installed packages register factories in this entry-point group.
- `load_configured_plugins(plugins_config: dict) -> list[Plugin]` — resolves and instantiates enabled plugins.
- Resolution order for `[plugins]` entries:
  1. `false` (or table with `enabled = false`) -> skipped.
  2. Table with `factory = "module:function"` -> calls `function(**remaining_options)`.
  3. Built-in names in `BUILTIN_PLUGINS` -> calls built-in factory with remaining options.
  4. Otherwise looks up installed package via `pywing.plugins` entry point named `name`, then `pywing_plugin_<name>:create` module convention. Enforces `Requires-Dist: pywing...` compatibility ranges when distribution metadata declares them (`PluginCompatibilityError` if version mismatch; `PluginNotFoundError` if uninstalled; `PluginFactoryError` if factory import/call fails).

### Built-in plugin classes and methods

All built-in modules also define a lowercase factory function with the same options as the class constructor (returning a `Plugin` instance).

#### `dialogs` — `DialogPlugin` (`pywing.plugins.dialogs`, factory `dialogs()`)

- `open_file(window=None, title=None, default_path=None, filters=None) -> str | None`
- `open_files(window=None, title=None, default_path=None, filters=None) -> list[str]`
- `save_file(window=None, title=None, default_path=None, filters=None) -> str | None`
- `pick_directory(window=None, title=None, default_path=None) -> str | None`

`filters` is an optional list of dicts shaped `{"name": "Text files", "extensions": ["txt"]}` (`name` defaults to `"Files"`; `extensions` entries are strings with leading `*.` stripped).

Requires native dialog services on `self.services.dialogs`.

#### `clipboard` — `ClipboardPlugin` (`pywing.plugins.clipboard`, factory `clipboard()`)

- `read_text() -> str`
- `write_text(text: str = "") -> None`

#### `notifications` — `NotificationPlugin` (`pywing.plugins.notifications`, factory `notifications()`)

- `send(title: str = "", body: str = "") -> None`

#### `single_instance` — `SingleInstancePlugin`

Constructor / factory: `SingleInstancePlugin(app_id: str | None = None, on_second_instance: Callable[[dict], None] | None = None, *, activate: bool = True)` (also `single_instance(...)`, `activate` keyword-only).

- Acquires the single-instance lock in `on_startup`; if another instance is already running, notifies it and returns `False` from `on_startup` so the second process exits cleanly without showing a window (subject to `activate`).
- Emits `"second-instance"` on `pywing.events` and calls `on_second_instance(payload)` on subsequent launch attempts.

#### `global_shortcut` — `GlobalShortcutPlugin`

Constructor / factory: `GlobalShortcutPlugin(shortcuts: Sequence[str] | dict[str, str] | None = None)` (also `global_shortcut(...)`).

Methods:
- `register(accelerator: str) -> dict[str, Any]` — registers e.g. `"Ctrl+Alt+K"` or `"CmdOrCtrl+Shift+P"`.
- `unregister(accelerator: str) -> bool`
- `unregister_all() -> None`
- `is_registered(accelerator: str) -> bool`

Emits `"global-shortcut"` on the Python event bus (payload includes shortcut id/accelerator and press state). `shortcuts` initial list is registered on `on_window_ready`. Unregisters all on `on_shutdown`.

#### `fs` — `FsPlugin` (`pywing.plugins.fs`, factory `fs(...)`) — experimental, sandboxed

Constructor: `FsPlugin(roots: Sequence[str] | None = None, *, read=True, write=True, create_dirs=True, delete=False, max_file_bytes=8388608, max_entries=2000)` — each `roots` entry must be an existing directory (`ValueError` otherwise); operations outside configured roots are rejected.

Methods: `roots()`, `exists(path)`, `read_text(path)`, `write_text(path, ...)`, `read_dir(path)`, `stat(path)`, `mkdir(path, parents=False)`, `delete(path, recursive=False)` (gated by capability flags and file size limits).

#### `sqlite` — `SqlitePlugin` (`pywing.plugins.sqlite`, factory `sqlite(...)`)

Constructor: `SqlitePlugin(path: str | Path | None = None, *, app_id="pywing-app", filename="app.db", foreign_keys=True, wal=True)`.

Opens stdlib `sqlite3` database on `on_startup`. Properties/methods: `.database_path`, `open() -> sqlite3.Connection`, `connection` property, `close()`, `query(sql, params=None)`, `query_one(sql, params=None)`, `scalar(sql, params=None)`, `execute(sql, params=None) -> int`, `executemany(sql, seq_of_params) -> int`, `executescript(sql_script)`, `transaction()` (context manager yielding connection). The `sqlite3` module is bundled by fastbuild only when this plugin is enabled (or listed in `[build].include_stdlib`).

#### `updater` — `UpdaterPlugin` (`pywing.plugins.updater`, factory `updater(...)`)

Constructor:


```python
from pywing.plugins.updater import UpdaterPlugin

updater_plugin = UpdaterPlugin(
    public_key="NH1ldZ9QI73+lKABhrDFNGV3dfmhvDtAuXj1nTbw+SI=",  # example base64 Ed25519 key; use your own from pyw update-keygen
    url="https://example.com/update-stable.json",  # required feed URL (str)
    channel="stable",
    version=None,                # str | None
    app_id=None,                 # str | None
    auto_check=False,
    check_interval_hours=24.0,   # 0.01..720
    timeout=15.0,                # 1..120 seconds
    language="auto",
    app_name=None,               # str | None
    icon=None,                   # str | None
)
```

Methods (call directly in Python):
- `open_window(auto_check: bool = True) -> int` — opens the native `NativeView` updater window (`label="pywing-updater"`, initial `496x187`, non-resizable, auto-fits height to content), focuses existing updater window if already open, and optionally starts a check. Raises `RuntimeError` if platform is not Windows/macOS.
- `info() -> dict[str, Any]` — current public state snapshot.
- `check(user_initiated: bool = True) -> dict` — checks feed and returns updated state.
- `download(version: str | None = None) -> dict` and `cancel_download() -> bool` — background download and cancellation.
- `install(version: str | None = None) -> dict` — verifies and launches platform installer/relaunch flow.
- `skip_version(version: str | None = None) -> dict`
- `set_automatic_checks(enabled: bool = True)` and `set_automatic_downloads(enabled: bool = True)`

State updates push into the native window's Signals and emit `"updater-event"` on `pywing.events`.

### `AutomationPlugin` and `PlatformServices`

- `pywing.plugins.automation.AutomationPlugin` — starts a local-only (`127.0.0.1`) socket automation server with per-launch token and JSON discovery files in `~/.pywing/automation/` (or `PYWING_AUTOMATION_HOME`). Enabled by `PYWING_AUTOMATION=1` (non-falsy value), `PYWING_DEV=1` (`pyw dev`), or `App(plugins=[AutomationPlugin()])`.
- `pywing.platforms.capabilities.NotSupportedError` — raised by platform backends or plugin services when an optional capability (or platform like Linux) is unavailable.

## Native testing API (`pywing.testing`)

Exports: `launch`, `E2ESession`, `E2ETimeoutError` (`pywing.testing` re-exports from `pywing.e2e`). `MockRuntime`, `InvokeError`, and `mock_runtime` do not exist.

### `launch`

```python
from pywing.testing import launch

session = launch(
    "examples/native-greeting",  # target: entry .py, project dir, or pywing.toml (str | Path)
    executable=None,              # OR built binary path instead of target
    manage_process=True,
    python=None,                  # interpreter path (default sys.executable)
    args=None,                    # Sequence[str] | None
    cwd=None,
    window=None,                  # default window id (int) or label (str)
    env=None,
    session="e2e",
    startup_timeout=45.0,
    command_timeout=20.0,
    screenshot_on_failure=True,
    screenshots_dir=None,
)  # unstarted E2ESession; start via `with session:` or session.start()
```

Pass exactly one of `target` (entry script `.py`, app directory, or `pywing.toml`) or `executable` (built binary path). (`launch` also accepts a legacy `url: str | None = None` keyword in its signature that is ignored and not forwarded to `E2ESession`; do not rely on it.) Starts the child process with an isolated `PYWING_AUTOMATION_HOME` and enables automation. Returns an unstarted `E2ESession` (context manager `with launch(...) as app:` calls `start()` on enter and `close()` on exit). Note: `launch` does not start the process until used as a context manager or `.start()` is called.

### `E2ESession`

Constructor accepts the same options as `launch(...)` except it does not accept `url`.

| Member | Signature / description |
| --- | --- |
| `start` / `close` | `start() -> E2ESession`, `close() -> None` |
| `process`, `pid`, `temp_dir`, `log_path`, `runtime_dir` | Properties: subprocess handle, PID, per-session work dir (deleted on close when `manage_process=True`), app log path, automation runtime dir |
| `windows` | `windows() -> list[dict[str, Any]]` |
| `snapshot` | `snapshot(*, interactive: bool = False, full: bool = False, window: int \| str \| None = None) -> str` — ref-tagged native tree lines |
| `find_ref` | `find_ref(text: str, *, interactive: bool = False, window=None) -> str` — first token (`@e...`) of first snapshot line containing `text`; raises `AssertionError` if none |
| `click` / `press` | `click(selector, *, settle=True, window=None, timeout=None) -> str` / `press(...)` — `settle=True` returns UI diff string |
| `fill` | `fill(selector: str, value: str, *, settle=True, window=None, timeout=None) -> str` |
| `key` | `key(*keys: str, selector=None, settle=True, window=None, timeout=None) -> str` |
| `type_text` | `type_text(text: str, *, settle=True, window=None, timeout=None) -> str` |
| `text` | `text(selector: str, *, window=None, timeout=None) -> str` — text or input value |
| `hover` / `wheel` / `drag` | `hover(selector=None, ...)` / `wheel(selector=None, *, dx=0.0, dy=-120.0, ...)` / `drag(selector, *, dx=80.0, dy=0.0, ...)` |
| `wait_for` | `wait_for(selector: str, *, text: str \| None = None, timeout: float = 10.0, poll: float = 0.2, window=None) -> str` — polls `text(selector)` until it matches or contains `text`, else raises `E2ETimeoutError` |
| `screenshot` | `screenshot(path: str \| Path, *, window=None) -> Path` |
| `logs_tail` | `logs_tail(max_chars: int = 4000) -> str` |

`E2ETimeoutError` subclasses `TimeoutError` (raised on startup/wait timeouts). There is no `eval`, `wait_until`, or `find_ref` by CSS selector; native selectors are `@e...` refs, `role=...`, `text=...`, or visible label/placeholder text.

## CLI reference (`pyw` / `python -m pywing.cli`)

Entry point: `pyw = "pywing.cli:main"` (console script, or `python -m pywing.cli`).

### Scaffolding

- `pyw new NAME [--path DIRECTORY]`
  - `--path` — parent directory in which to create the app folder (default `.`).
- `pyw init [--name TEXT]`
  - No `--path` option — scaffolds into the current working directory; refuses if conflicting files exist; merges `.gitignore`; writes `pywing.toml` and `src-pywing/main.py` and installs agent skill stubs.

### Development and build

- `pyw dev [--path DIRECTORY] [--reload / --no-reload]`
  - `--reload` default on: restarts Python when backend `.py`/`.toml` files change.
  - Non-Windows/macOS platforms fail with `pywing native UI currently supports Windows and macOS (Linux is unsupported)`.
- `pyw build [--path DIRECTORY] [--bundle [dir|app|dmg|zip|installer]] [--console/--no-console] [--no-sign] [--skip-frontend]`
  - Default `bundle` from `[build].bundle` (default `"dir"`).
  - `--console` default off (applies on Windows and macOS `.app` bundles).
  - `--no-sign` skips macOS code signing and notarization for `.app`/`.dmg`/`.zip`.
  - `--skip-frontend` is a compatibility no-op.

### Plugins

- `pyw plugin list [--path DIRECTORY] [--json]`
- `pyw plugin new NAME [--package] [--path DIRECTORY]`
  - Without `--package`: local module in `src-pywing/plugins/<name>.py`, updates `pywing.toml` `[plugins.<name>]` with `factory = "plugins.<name>:create"`.
  - With `--package`: standalone `pywing-plugin-<slug>` directory (`pyproject.toml` with `pywing.plugins` entry point). `--path` is app directory (local mode) or parent directory (`--package`).

### Automation

Group: `pyw automation` (`AutomationPlugin` enabled by `PYWING_DEV=1` under `pyw dev`, `PYWING_AUTOMATION=1`, or explicit plugin registration). Common options on window/action subcommands: `--pid INTEGER`, `--window TEXT` (window id or label), `--session TEXT` (default `"default"`), `--timeout TEXT` (default `"15s"`), `--settle` (on click/press/fill/key/type).

- `pyw automation list [--json]`
- `pyw automation open [--json] [--pid PID] [--window TEXT] [--session TEXT]`
- `pyw automation windows [...]`
- `pyw automation snapshot [-i/--interactive] [--full] [--json] [...]`
- `pyw automation click SELECTOR [--settle] ...`
- `pyw automation press SELECTOR [--settle] ...`
- `pyw automation fill SELECTOR TEXT... [--settle] ...`
- `pyw automation key KEYS... [--selector TEXT] [--settle] ...` (e.g. `Enter`, `Tab`, `Escape`, `Shift+Tab`, `CmdOrCtrl+A`)
- `pyw automation type TEXT... [--settle] ...` — types into currently focused element
- `pyw automation text SELECTOR` — prints element text or input value
- `pyw automation screenshot OUT` — saves PNG screenshot of the native window
- `pyw automation close [--session TEXT] ...` — detaches session from instance (app keeps running)

`pyw automation eval` does not exist.

### Doctor, skills, and updater publishing

- `pyw doctor [--path DIRECTORY] [--json]` — read-only diagnostics of OS, Python, pip, uv, fastbuild/C++ host (`pywing_host` or `pywing_host.exe`), native engine library (`pywing_native.dylib`/`pywing_native.dll`), build stamps/prebuilt freshness, cache, build config, and plugins. No WebView2 Runtime, Node/npm, or GTK checks.
- `pyw skills [COMMAND]`:
  - Bare `pyw skills` or `pyw skills list` — list bundled guides (`development`, `testing`, `automation`).
  - `pyw skills get NAME` — print guide text.
  - `pyw skills install [PATH]` — install/update `pywing-skills` stub into `.agents` and `.claude` (default `.`).
- `pyw update-keygen [--out-dir DIRECTORY] [--force]` — writes Ed25519 `pywing-update.key` and `pywing-update.pub` (default `~/.pywing/keys`). Refuses overwrite unless `--force`.
- `pyw update-publish [OPTIONS]` — atomically publish signed `update-*.json` manifests and installers to GitHub Releases:
  `--path`, `--dist-dir`, `--repo OWNER/REPO`, `--tag` (default `v<version>`), `--version`, `--title`, `--body`, `--files` (repeatable), `--platform` (repeatable, e.g. `windows/x64`), `--draft`, `--overwrite` (reuse unpublished draft only), `--prerelease`, `--latest`, `--target-commitish`, `--token` (or `GITHUB_TOKEN` / `GH_TOKEN` / `gh auth token`), `--dry-run`.

Removed CLI commands and flags: `pyw types`, `pyw new --ts/--js`, `pyw init --ts/--js`, `pyw automation eval`.

## Removed modules and symbols (do not import)

The following 0.1.x modules/APIs no longer exist in `src/pywing`:

- `pywing.commands`, `pywing.ipc`, `pywing.command_context`, `pywing.async_runtime`, `pywing.schema`, `pywing.typed_events`
- `pywing.protocol` (`pywing://` handler), `pywing.security` (`SecurityPolicy`), `pywing://` URLs
- `pywing.testing.MockRuntime`, `pywing.testing.InvokeError`, `pywing.testing.mock_runtime`
- `@pywing/api` JavaScript/TypeScript package, `bridge.js`, `pyw types`, `WebView2Loader.dll` and `pn_host_webview_*` native exports
