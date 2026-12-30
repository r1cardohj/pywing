# Quickstart

[English](/) | [中文](/zh/)

pywing builds desktop apps with a **Python backend** and a **web frontend**, rendered in the **system WebView** (WebView2 on Windows, WKWebView on macOS, WebKitGTK on Linux) — no bundled Chromium. Python exposes functions with `@command`; the frontend calls them with `invoke()`.

## Prerequisites

- **Python 3.12+** and **Node.js 20+**.
- **Windows 10/11** (WebView2; preinstalled on most systems) — primary platform.
- **macOS** (WKWebView) — Beta. Packaging without an Apple Developer identity works with `pyw build --no-sign`.
- **Linux (Preview)** — Ubuntu 24.04 x86_64, X11, WebKitGTK 4.1, directory bundle only. Install system libraries first, and use `--system-site-packages` if `import gi` is missing inside your venv:

  ```bash
  sudo apt install python3-gi gir1.2-gtk-3.0 gir1.2-webkit2-4.1
  python3 -m venv --system-site-packages .venv
  ```

## 1. Create and run an app

```bash
python -m pip install pywing
mkdir my-app && cd my-app
pyw init
npm install
pyw dev
```

Or create a subdirectory in one step: `pyw new my-app` (first run of `pyw dev` runs `npm install` automatically if `node_modules` is missing). **Scaffolds default to strict TypeScript with typed IPC** (`src/main.ts`, `tsconfig.json`, pre-generated `src/generated/pywing.ts` using generated `api`/`events`); pass `--js` (or `--ts` explicitly) to choose JavaScript instead.

- `pyw dev` starts Vite and launches the native window in debug mode. Frontend changes hot-reload; saving a Python file in `src-pywing/` restarts the backend (pass `--no-reload` to disable).

Common CLI commands:

| Command | What it does |
| --- | --- |
| `pyw init` | Scaffold into the current directory (TypeScript by default, `--js` for JavaScript; refuses to overwrite existing files). |
| `pyw new my-app` | Scaffold into `./my-app` (`--ts` default, `--js` for JavaScript). |
| `pyw dev` | Run Vite dev server + desktop window with backend auto-reload. |
| `pyw build` | Run `npm run build`, then package into `dist/` (format from `pywing.toml`). |
| `pyw build --bundle zip` | Package as a `.zip` (`dir`/`zip` on Windows & Linux, `app`/`dmg`/`zip` on macOS). |
| `pyw build --bundle installer` | Windows Inno Setup installer (requires Inno Setup 6). |
| `pyw doctor` | Diagnose WebView, GTK, toolchain, and config issues (`--json` for JSON). |
| `pyw skills` | List agent guides bundled with this pywing version (`pyw skills get <name>` prints one). |
| `pyw skills install` | Install or update the `pywing-skills` agent skill stub into `.agents/skills` and `.claude/skills`. |
| `pyw automation` | Drive a running pywing app (snapshots, click/fill/key/text, `--settle` diffs, JS eval, screenshots). |

## 2. Project layout

```text
my-app/
├── pywing.toml          # App, plugin, and build configuration
├── src-pywing/
│   └── main.py          # Python entry point ([app] entry)
├── src/                 # Frontend source (Vite entry, HTML/CSS/JS/TS)
│   ├── main.ts          # (--js 时为 main.js)
│   └── generated/pywing.ts  # pyw types 生成的类型化 api / events
├── index.html
├── package.json
└── .agents/skills/pywing-skills/  # plus .claude/skills/pywing-skills/SKILL.md
```

`pyw build` compiles the frontend into `dist-frontend/` and serves it inside the app at `pywing://localhost/`.

Scaffolds also install a tiny `pywing-skills` agent skill stub (for Codex / `.agents/skills` and Claude Code / `.claude/skills`) that points agents at `pyw skills`. The guides themselves ship inside the installed `pywing` package, so they always match the app's pinned pywing version. Run `pyw skills install` in an existing app (such as one created by an older pywing version) to add or refresh the stub; your other skills and `.claude/settings.json` are left untouched.

### Driving a live app from scripts or agents

`pyw dev` automatically enables a loopback-only automation bridge (or set `PYWING_AUTOMATION=1` when running the app another way; `PYWING_AUTOMATION=0` forces it off). `pyw automation snapshot` prints the window DOM as short refs (`@e1`, `@e2`), `click`/`fill`/`press`/`key`/`type`/`text` act on them, and `--settle` waits for DOM quiet and prints only what changed. `eval` runs JavaScript and returns JSON; `screenshot out.png` saves a PNG of the webview (Windows/macOS/Linux). All instances use a random per-launch token stored under `~/.pywing/automation/`; packaged apps never listen unless explicitly opted in. Run `pyw skills get automation` for the full agent guide.

For real-window E2E tests in pytest, use `from pywing.testing import launch`: `with launch("src-pywing/main.py") as app:` runs an isolated app process and waits for an automation snapshot. It supports both WebView and Native UI windows: `fill`/`click`/`press`/`key`/`type_text`/`text`/`screenshot` and `wait_for` work on both; `eval` and `wait_until` are WebView-only. Native selectors can be `@eN` refs, `role=...`, `text=...` or label text. On test failure, `launch` saves a screenshot and attaches the last UI snapshot and log notes. Native projects set `[app] ui = "native"` in `pywing.toml`.

## 3. Expose Python functions and send events

Edit `src-pywing/main.py`:

```python
import asyncio
from pathlib import Path
from pywing import App, command, emit
from pywing.project import resolve_app_root

ROOT = resolve_app_root(Path(__file__).resolve())

@command
def add(a: int, b: int) -> int:
    return a + b

@command
async def count_to(n: int = 5) -> str:
    for i in range(1, n + 1):
        await asyncio.sleep(0.2)
        emit("progress", {"current": i, "total": n})
    return "done"

if __name__ == "__main__":
    App(base_dir=ROOT).run()
```

- `invoke("add", { a: 2, b: 3 })` matches **arguments by parameter name**. Omitted parameters use function defaults.
- Both plain `def` and `async def` work. Plain `def` runs on a worker thread so blocking file/network IO won't freeze the window; `emit()` is thread-safe.
- Return JSON-serializable values (dicts, lists, strings, numbers, booleans, `None`).

## 4. Call from the frontend

In `src/main.js` (or `.ts`):

```js
import { invoke, listen } from "@pywing/api";

const sum = await invoke("add", { a: 2, b: 3 }); // 5

const stop = listen("progress", (event) => {
  console.log(event.payload.current, "/", event.payload.total);
});

// Later: stop();
```

### Cancellable typed streams (Experimental)

An async generator with an `AsyncIterator[T]` return annotation generates an `AsyncIterable<T>` client. It supports `{ signal }`, early `break` cancellation, and bounded credit-based flow control:

```python
from collections.abc import AsyncIterator
from pywing import command, current_command_ctx

@command
async def tokens(text: str) -> AsyncIterator[str]:
    for word in text.split():
        current_command_ctx.raise_if_cancelled()
        yield word + " "
```

```ts
import { api } from "./generated/pywing";

const ac = new AbortController();
for await (const token of api.tokens({ text: "hello streaming" }, { signal: ac.signal })) {
  console.log(token);
  // break also cancels Python and runs generator try/finally cleanup
}
```

For a regular command, pass `options?: { signal?: AbortSignal }` as the generated client's last argument (or `invoke(cmd, args, { signal })`). Inside any command, `current_command_ctx` provides `window_id`, `call_id`, `cancellation_token`, and `raise_if_cancelled()` without changing the frontend args; `@app.middleware` / `@middleware` register `(next_call)` middleware. See [API](/api) for exact cleanup and sync-thread cancellation semantics.

## 5. Configuration (`pywing.toml`)

Defaults generated by `pyw init` work out of the box. Common keys:

```toml
[app]
name = "my-app"
entry = "src-pywing/main.py"
title = "My App"
width = 960
height = 640
url = "pywing://localhost/"

# Built-in plugins enabled by name (see API docs for the full list).
[plugins]
dialogs = true
clipboard = true
notifications = true

# Only needed when embedding remote https pages. A listed origin can call ALL
# registered Python commands — only add origins you fully trust.
# [security]
# remote_origins = ["https://app.example.com"]

[build]
frontend_dir = "src"
frontend_dist = "dist-frontend"
bundle = "dir"              # "dir", "zip", "app", "dmg", or "installer"
# files = ["pywing.toml", "src-pywing/**", "dist-frontend/**"]
# include_packages = []     # extra packages loaded via dynamic import
# extra_resources = ["assets"]
# publisher = "Your Company"
```

- **Dependencies:** fastbuild scans `import`s in shipped Python files. With `[build].files` set, only selected files are scanned; otherwise `tests/` and `frontend_dir` are skipped. Put dynamically imported packages in `include_packages`.
- **Resources:** files listed in `extra_resources` are placed in the bundle's resource folder. Read them in Python via `from pywing import resources_path` → `resources_path() / "assets" / "logo.png"`.

## 6. Native menu example

Menu items run Python callbacks or built-in actions (`"quit"`, `"show"`, `"hide"`), and can push actions to the frontend via `emit()`:

```python
from pywing import App, Menu, MenuItem, emit

menu = Menu(items=(
    MenuItem("file", "File", submenu=Menu(items=(
        MenuItem("save", "Save", action=lambda: emit("menu", {"action": "save"})),
        None,  # separator
        MenuItem("quit", "Quit", action="quit"),
    ))),
))
App(menu=menu).run()
```

## Tips and known limitations

- **Windows browser shortcuts:** outside debug mode, browser accelerator keys (`Ctrl+P` print, `Ctrl+F` find, `Ctrl+R`/`F5` reload) are disabled by default in the native host and DOM `keydown` events reach your app. Debug mode keeps them enabled so F12 / `Ctrl+Shift+I` open DevTools. On very old WebView2 runtimes that cannot apply this setting, or if you opt back in with `browser_accelerator_keys=True`, capture `keydown` in your page to own those shortcuts:

  ```js
  window.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && ["p", "f", "s"].includes(e.key.toLowerCase())) {
      e.preventDefault();
      e.stopPropagation();
    }
  }, true);
  ```
- **Command errors:** if a Python command raises, `invoke()` rejects with a plain `Error` whose message is the exception text — show a friendly message to the user rather than parsing it.
- **Unsigned artifacts:** Windows binaries are unsigned by default (SmartScreen may warn); macOS bundles are unsigned/unnotarized without an Apple Developer certificate.
- **Close confirmation:** closing a window exits immediately; there is no built-in unsaved-changes confirmation callback yet.

Next: see the [API reference](/api) for all Python, JavaScript, plugin, and window interfaces.
