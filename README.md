# pauri

Windows-first Python desktop apps (Win32 + WebView2 + `@command` IPC).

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
- Broadcasts to every open window; `emit("progress", data, hwnd=...)` targets one.
- Dropped (returns `False`) when no app is running, so a worker that outlives its window doesn't crash. Events sent before a listener is registered are not queued.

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
