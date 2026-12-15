# pyw

Python desktop apps (OS API + native WebView2/WKWebView/WebKitGTK + `@command` IPC).

On Windows, WebView2 is driven through a small C++ shim (`pyw_native.dll`, ~40 KB) called via ctypes; windows, menus, trays and the message pump are plain pywin32. On macOS, AppKit and WKWebView are used through PyObjC. On Linux, GTK 3 and WebKitGTK are used through system PyGObject.

Tauri-like layout: **Vite frontend** + **Python backend**.

```text
my-app/
  package.json / vite.config.js / index.html
  src/                  # frontend
  src-pyw/            # backend (like src-tauri)
  dist-frontend/        # vite build output
  pyw.toml
```

## Setup

```bash
uv sync --group dev
```

Needs:

- Windows 10/11, macOS, or Linux (X11/Wayland with WebKitGTK)
- [Node.js](https://nodejs.org/) (frontend toolchain)
- Windows only: [WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/) (usually already installed)
- Linux only: system packages `python3-gi`, `gir1.2-gtk-3.0`, and
  `gir1.2-webkit2-4.1` (or distro equivalents)

The dependency markers install pywin32 only on Windows and PyObjC only on macOS.
Linux uses the system PyGObject stack rather than a pip wheel.
No .NET runtime or SDK is required, not even for building apps.

## Windows native shim

The prebuilt `pyw_native.dll` and `WebView2Loader.dll` ship in
`src/pyw/platforms/win/bin/` and are bundled into packaged apps automatically,
so using pyw needs no C++ toolchain.

To change the shim itself:

- Source: `native/pyw_native.cpp` (WebView2 COM via WRL)
- Python bindings: `src/pyw/platforms/win/native.py` (ctypes)
- Build: `scripts/build_native.bat` — needs MSVC and the WebView2 native SDK
  headers/libs (`WebView2.h`, `WebView2EnvironmentOptions.h`, `WebView2Loader.dll.lib`)

The shim owns only WebView2. Both create calls pump messages until their COM
callback fires; every other call returns immediately on the UI thread.

## Cross-platform

Windows, macOS, and Linux are supported. The public API never imports
OS-specific modules; everything native lives behind the backend contract in
`pyw/platforms/` (`Host`, `WindowController`, event transport, dev reload).
See [docs/cross-platform.md](docs/cross-platform.md) for the rules and backend
implementation details.

## Main path

```powershell
pyw new my-app
cd my-app
pyw dev       # auto npm install → Vite → desktop window
pyw build     # vite build → Nuitka onefile (.exe on Windows, binary on macOS/Linux)
pyw build --app   # macOS: wrap the build in a .app bundle for release
```

| Command | What it does |
|---|---|
| `pyw new <name>` | Scaffold Vite + `src-pyw` |
| `pyw dev` | Vite HMR + Python process reload |
| `pyw build` | Frontend build then Nuitka |
| `pyw init` | Write `pyw.toml` only |

`pyw build` ships a single binary by default: a windowed `.exe` on Windows, a
self-extracting binary on macOS. On macOS, `--app` wraps the build in a `.app`
bundle for release. Pass `--console` if you need logs while debugging a packaged
build (Windows and macOS `.app` only; Linux binaries need system WebKitGTK).

Builds bundle only the modules your app imports. Use `--full-package` if dynamic
imports (e.g. a plugin loader) leave modules missing at runtime.

## Frontend URL

```python
from pyw import App, frontend_url

app = App(url=frontend_url(), base_dir=ROOT, debug=True)
```

- `pyw dev` → `http://127.0.0.1:5173`
- packaged app → `pyw://localhost/` (serves `dist-frontend/`)

```js
await pyw.greet({ name: "world" });
await pyw.slow_greet({ name: "world" }); // async @command
```

```python
@command
async def slow_greet(name: str = "world") -> str:
    await asyncio.sleep(0.3)
    return f"Hello, {name}!"
```

Commands run off the UI thread (sync via thread pool, `async def` on an asyncio loop), so the window stays responsive.

## Events (Python → JS)

`invoke` answers one call; `emit` pushes to every subscriber. Use it for progress, streaming output and anything the backend starts on its own.

```python
from pyw import command, emit

@command
async def stream(steps: int = 5) -> str:
    for i in range(1, steps + 1):
        await asyncio.sleep(0.2)
        emit("progress", {"step": i, "total": steps})
    return "done"
```

```js
const unlisten = pyw.listen("progress", ({ payload }) => {
  console.log(`${payload.step}/${payload.total}`);
});

await pyw.stream({ steps: 5 });
unlisten(); // stop receiving; safe to call twice
```

- Callable from any thread: commands, asyncio tasks, plain workers.
- Broadcasts to every open window; `emit("progress", data, window=<id>)` targets
  one window id (the HWND on Windows, an opaque integer on macOS; `hwnd=` is
  still accepted as an alias).
- Dropped (returns `False`) when no app is running, so a worker that outlives its window doesn't crash. Events sent before a listener is registered are not queued.

## Startup splash and background

Until the web controller exists no HTML can be rendered, so pyw paints a
**native splash** as soon as the window shows (GDI on Windows, AppKit on macOS).
The page paints over it once loaded. `App(splash=False)` disables it.

```python
from pyw import App, SplashOptions

app = App(
    title="my-app",
    background="#1e1e1e",  # splash + WebView2 DefaultBackgroundColor
    splash=SplashOptions(
        text="My App",                    # default: the window title
        subtitle="正在启动…",              # default "Loading…"; None hides it
        image="assets/logo.png",          # optional static logo
        animation="assets/loading.gif",   # optional GIF, played frame by frame
        animation_fps=12,
    ),
)
```

- Text color is picked from the background's luminance.
- On Windows, images are decoded with GDI+ (PNG/BMP/JPEG/GIF) — no imaging dependency.
- On Windows, GIF frames advance on a `WM_TIMER` at a fixed `animation_fps`; per-frame GIF
  delays are not read. Painting is double-buffered, so it does not flicker.
- On macOS, `image` is loaded with AppKit and `animation` is decoded frame by frame in
  Python (`pyw.platforms.mac.gif`), stepped by an `NSTimer` at the same fixed
  `animation_fps`. A GIF with a single frame shows as a still image.
- A missing or unreadable asset logs a warning and falls back to text only;
  it never blocks startup.
- Put splash assets in the frontend's `public/` so Vite copies them into
  `dist-frontend/` and they get bundled into the exe (see `examples/hello`).

`PYW_TRACE=1` logs startup marks with wall-clock timestamps; set
`PYW_TRACE_OUT=<file>` to write them to a file instead (works for console-less
packaged apps). Marks: `window-shown`, `first-visible`, `environment-ready`,
`controller-ready`, `webview-visible`, `navigation-completed`.

## Window chrome

```python
from pyw import App, Menu, MenuItem, TrayOptions, get_window

app = App(
    title="my-app",
    url=frontend_url(),
    base_dir=ROOT,
    close_to_tray=True,
    tray=TrayOptions(tooltip="my-app"),
    menu=Menu((
        MenuItem("window", "Window", submenu=Menu((
            MenuItem("show", "Show", action="show"),
            MenuItem("hide", "Hide", action="hide"),
            MenuItem("more", "New window", action=lambda: get_window().open(title="More")),
        ))),
        MenuItem("app", "App", submenu=Menu((
            MenuItem("quit", "Quit", action="quit"),
        ))),
    )),
)
```

`MenuItem(..., submenu=Menu(...))` nests dropdowns (window bar + tray). Built-in invoke commands: `show_window`, `hide_window`, `quit_app`, `open_window`, plus the `window_*` commands behind the JS window API.

On macOS the menu bar also gets the standard AppKit menus that carry keyboard shortcuts: an application menu (About, Hide ⌘H, Hide Others, Show All, Quit ⌘Q — a top-level `id="app"` item is moved to the front), an **Edit** menu (Undo/Redo/Cut/Copy/Paste/Select All) and a **Window** menu (Close Window ⌘W, Minimize ⌘M, Zoom). Missing standard items are added to your `"app"` / `"window"` menus; define your own top-level `"edit"` menu to replace the default Edit menu.

## Window API

Python (`get_window()`) and the frontend (`pyw.window.*`) share one window API. Every Python method takes an optional `window=` selector: `None` means the primary window, an `int` is the id returned by `open()`, and a `str` is a window label (the primary window's label is `"main"`). In the frontend, `pyw.window.*` always targets the window that made the call.

```python
from pyw import get_window

win = get_window()
about = win.open(label="about", title="About", width=420, height=320,
                 resizable=False, always_on_top=True, theme="dark")
win.set_title("Settings", window=about)
win.set_bounds(x=100, y=80, width=800, height=600, window="main")
win.set_min_size(480, 360)
win.set_fullscreen(True)
win.set_always_on_top(True)
win.set_decorations(False)
win.set_theme("light")          # "system" | "light" | "dark"
win.focus(window="about")
win.get_info(window="about")
win.list_windows()
win.current_monitor()           # monitor the window is on
win.primary_monitor()
win.available_monitors()
```

```js
// Inside any pyw window
const w = window.pyw.window;
await w.setTitle("Settings");
const { x, y, width, height } = await w.getBounds();
await w.setSize({ width: 800, height: 600 });
await w.setMinSize(480, 360);
await w.setFullscreen(true);
await w.setAlwaysOnTop(true);
await w.setDecorations(true);
await w.setTheme("dark");
await w.setIcon("icon.png");
await w.focus();
const id = await w.open({ label: "about", title: "About", width: 420, height: 320 });
const monitor = await w.currentMonitor();      // Monitor | null
const primary = await w.primaryMonitor();      // Monitor | null
const all = await w.availableMonitors();       // Monitor[]
```

| Group | Python / JS methods |
|---|---|
| Lifecycle | `show`, `hide`, `close`, `focus`, `open`, `list_windows`/`list`, `get_info`/`getInfo`, `get_label`/`getLabel` |
| Title | `set_title`/`setTitle`, `get_title`/`getTitle` |
| Geometry | `get_bounds`/`getBounds`, `set_bounds`/`setBounds`, `get_position`/`getPosition`, `set_position`/`setPosition`, `get_size`/`getSize`, `set_size`/`setSize`, `center` |
| Size limits | `set_min_size`/`setMinSize`, `set_max_size`/`setMaxSize`, `get_min_size`/`getMinSize`, `get_max_size`/`getMaxSize` (`0` clears a limit) |
| Window state | `minimize`, `maximize`, `restore`, `is_minimized`, `is_maximized`, `set_fullscreen`/`setFullscreen`, `is_fullscreen`, `is_focused`, `is_visible` |
| Chrome | `set_decorations`/`setDecorations`, `has_decorations`, `set_resizable`/`setResizable`, `is_resizable`, `set_always_on_top`/`setAlwaysOnTop`, `is_always_on_top`, `set_theme`/`setTheme`, `get_theme`/`getTheme`, `set_icon`/`setIcon` |
| Displays | `current_monitor`/`currentMonitor`, `primary_monitor`/`primaryMonitor`, `available_monitors`/`availableMonitors` |

Coordinates are screen pixels in top-left origin. `get_bounds()` returns the outer window frame (`x`, `y`, `width`, `height`); `setBounds`/`set_size` also act on the outer frame, while `open(width=, height=)` keeps its existing content-size meaning.

Monitor objects follow Tauri's `Monitor` model. Python returns:

```python
{
    "name": "\\\\.\\DISPLAY1",          # str or None
    "position": {"x": 0, "y": 0},
    "size": {"width": 1920, "height": 1080},
    "work_area": {
        "position": {"x": 0, "y": 0},
        "size": {"width": 1920, "height": 1040},   # excludes taskbar/menu bar/dock
    },
    "scale_factor": 1.25,               # DPI / backing scale
}
```

The JS bridge exposes the same data with Tauri's camelCase names (`workArea`, `scaleFactor`); `currentMonitor()` returns `null` (Python: `None`) when the window is not on any monitor. On macOS monitor geometry is in screen points, matching `get_bounds()`; on Windows and Linux it uses the native desktop pixel units.

On macOS there is no per-window title-bar icon, so `set_icon()` sets the image shown for the minimized window (Dock) instead; on Windows it sets the `WM_SETICON` small and large icons. `set_theme()` changes the native window chrome and, where the system web view follows window appearance (WKWebView on macOS), CSS `prefers-color-scheme` as well.

## Hot reload

| Change | Behavior |
|---|---|
| frontend | Vite HMR |
| `src-pyw/` / `pyw.toml` | Restart Python (Vite stays up) |

## Examples

`examples/window-demo` is an interactive playground for the window API (title,
bounds, size limits, fullscreen, decorations, always-on-top, theme, icon,
monitor info, multi-window list and focus). It uses a static `ui/` frontend, so `pyw dev`
needs no Vite or npm install:

```bash
uv run pyw dev --path examples/window-demo
```

`examples/monitor-demo` visualizes the display API: it draws every connected
monitor to scale, highlights the current and primary display, tracks the window
on the map, and has a button that moves the window to the next monitor:

```bash
uv run pyw dev --path examples/monitor-demo
```

`examples/hello` is the Vite-based starter demo (commands, events, splash GIF,
tray and menus):

```powershell
uv run pyw dev --path examples\hello
uv run pyw build --path examples\hello
```

## Performance

Windows 11 Pro 26100, WebView2 Runtime already installed, warm start.
Startup = process create → frontend bridge ready (stricter than "window shown").
Memory = whole process tree, private bytes, sampled after the page settles.

| Metric | Result |
|---|---|
| **First visible content (native splash)** | **~0.65 s** |
| Startup to interactive, packaged onefile exe | ~1.35 s (median of 5 runs) |
| Startup to interactive, running from source | ~1.2 s |
| Onefile exe size | 7.80 MiB |
| Standalone folder size | 28.1 MiB |
| Memory, packaged exe | ~140 MB |

Reproduce: `uv run --with psutil python scripts/bench/measure.py --runs 5`.
Most of the remaining startup time and about two thirds of the memory are
WebView2 itself, not Python. For the size breakdown and why OpenSSL is a fixed
cost, see [docs/packaging.md](docs/packaging.md).
