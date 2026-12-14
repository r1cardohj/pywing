# pauri

Windows-first Python desktop apps (Win32 + native WebView2 COM + `@command` IPC).

**No CLR, no pythonnet, no .NET assemblies.** WebView2 is driven through a small
C++ shim (`pauri_native.dll`, ~40 KB) called via ctypes; windows, menus, trays
and the message pump are plain pywin32.

Tauri-like layout: **Vite frontend** + **Python backend**.

```text
my-app/
  package.json / vite.config.js / index.html
  src/                  # frontend
  src-pauri/            # backend (like src-tauri)
  dist-frontend/        # vite build output
  pauri.toml
```

## Setup

```powershell
uv sync --group dev
```

Needs:

- [Node.js](https://nodejs.org/) (frontend toolchain)
- [WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/) (usually already on Windows 10/11)

No .NET runtime or SDK is required, not even for building apps.

## Native shim

The prebuilt `pauri_native.dll` and `WebView2Loader.dll` ship in
`src/pauri/platforms/win/bin/` and are bundled into packaged apps automatically,
so using pauri needs no C++ toolchain.

To change the shim itself:

- Source: `native/pauri_native.cpp` (WebView2 COM via WRL)
- Python bindings: `src/pauri/platforms/win/native.py` (ctypes)
- Build: `scripts/build_native.bat` — needs MSVC and the WebView2 native SDK
  headers/libs (`WebView2.h`, `WebView2EnvironmentOptions.h`, `WebView2Loader.dll.lib`)

The shim owns only WebView2. Both create calls pump messages until their COM
callback fires; every other call returns immediately on the UI thread.

## Cross-platform

Windows-first, not Windows-only. The public API never imports OS-specific
modules; everything native lives behind the backend contract in
`pauri/platforms/` (`Host`, `WindowController`, event transport, dev reload).
See [docs/cross-platform.md](docs/cross-platform.md) for the rules and the
checklist a macOS/Linux backend has to implement.

## Main path

```powershell
pauri new my-app
cd my-app
pauri dev       # auto npm install → Vite → desktop window
pauri build     # vite build → Nuitka onefile (~8–10 MB)
```

| Command | What it does |
|---|---|
| `pauri new <name>` | Scaffold Vite + `src-pauri` |
| `pauri dev` | Vite HMR + Python process reload |
| `pauri build` | Frontend build then Nuitka |
| `pauri init` | Write `pauri.toml` only |

`pauri build` ships a windowed exe by default. Pass `--console` if you need logs while debugging a packaged build.

## Frontend URL

```python
from pauri import App, frontend_url

app = App(url=frontend_url(), base_dir=ROOT, debug=True)
```

- `pauri dev` → `http://127.0.0.1:5173`
- packaged app → `pauri://localhost/` (serves `dist-frontend/`)

```js
await pauri.greet({ name: "world" });
await pauri.slow_greet({ name: "world" }); // async @command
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
from pauri import command, emit

@command
async def stream(steps: int = 5) -> str:
    for i in range(1, steps + 1):
        await asyncio.sleep(0.2)
        emit("progress", {"step": i, "total": steps})
    return "done"
```

```js
const unlisten = pauri.listen("progress", ({ payload }) => {
  console.log(`${payload.step}/${payload.total}`);
});

await pauri.stream({ steps: 5 });
unlisten(); // stop receiving; safe to call twice
```

- Callable from any thread: commands, asyncio tasks, plain workers.
- Broadcasts to every open window; `emit("progress", data, window=<id>)` targets
  one window id (the HWND on Windows; `hwnd=` still accepted as an alias).
- Dropped (returns `False`) when no app is running, so a worker that outlives its window doesn't crash. Events sent before a listener is registered are not queued.

## Startup splash and background

Until the WebView2 controller exists no HTML can be rendered, so pauri paints a
**native GDI splash** as soon as the window shows. The page paints over it once
loaded. `App(splash=False)` disables it.

```python
from pauri import App, SplashOptions

app = App(
    title="my-app",
    background="#1e1e1e",  # splash + WebView2 DefaultBackgroundColor
    splash=SplashOptions(
        text="My App",                    # default: the window title
        subtitle="正在启动…",              # default "Loading…"; None hides it
        image="assets/logo.png",          # optional static logo
        animation="assets/loading.gif",   # optional GIF, played via GDI+
        animation_fps=12,
    ),
)
```

- Text color is picked from the background's luminance.
- Images are decoded with GDI+ (PNG/BMP/JPEG/GIF) — no imaging dependency.
- GIF frames advance on a `WM_TIMER` at a fixed `animation_fps`; per-frame GIF
  delays are not read. Painting is double-buffered, so it does not flicker.
- A missing or unreadable asset logs a warning and falls back to text only;
  it never blocks startup.
- Put splash assets in the frontend's `public/` so Vite copies them into
  `dist-frontend/` and they get bundled into the exe (see `examples/hello`).

`PAURI_TRACE=1` logs startup marks with wall-clock timestamps; set
`PAURI_TRACE_OUT=<file>` to write them to a file instead (works for console-less
packaged apps). Marks: `window-shown`, `first-visible`, `environment-ready`,
`controller-ready`, `webview-visible`, `navigation-completed`.

## Window chrome

```python
from pauri import App, Menu, MenuItem, TrayOptions, get_window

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

`MenuItem(..., submenu=Menu(...))` nests dropdowns (window bar + tray). Built-in invoke commands: `show_window`, `hide_window`, `quit_app`, `open_window`.

## Hot reload

| Change | Behavior |
|---|---|
| frontend | Vite HMR |
| `src-pauri/` / `pauri.toml` | Restart Python (Vite stays up) |

## Example

```powershell
uv run pauri dev --path examples\hello
uv run pauri build --path examples\hello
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
| Onefile exe size | 8.64 MiB |
| Standalone folder size | 31.4 MiB |
| Memory, packaged exe | ~140 MB |

Reproduce: `uv run --with psutil python scripts/bench/measure.py --runs 5`.
Most of the remaining startup time and about two thirds of the memory are
WebView2 itself, not Python.
