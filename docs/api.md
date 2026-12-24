# API

[English](/api) | [中文](/zh/api)

## Python (`import pywing`)

### `App(...)`

```python
App(*, title=None, width=None, height=None, url=None, debug=False,
    base_dir=None, registry=None, close_to_tray=False, tray=None,
    menu=None, splash=True, background=None, plugins=None)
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
| `splash` | `bool \| SplashOptions` / `True` | Startup splash shown until the frontend loads. |
| `background` | `str` | Hex window background color (e.g. `"#ffffff"`), avoids white flash. |
| `registry` | `CommandRegistry` | Custom command registry (defaults to the global registry). |

Methods:
- `app.run()` — create the native window and block until the app exits.
- `app.register_plugin(plugin)` — add a `Plugin` before `run()`.

`app.options` is a `WindowOptions` instance (experimental, frozen dataclass).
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

### `emit(event, payload=None, *, window=None, hwnd=None) -> bool`

Sends a JSON-serializable `payload` to frontend `listen(event, ...)` handlers. Broadcasts to all windows by default; pass `window` (window id / HWND) or `hwnd` to target one. Safe to call from any thread.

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
| `whenBridgeReady` | `whenBridgeReady(timeoutMs = 5000): Promise<void>` | Resolves once the native bridge is injected; rejects with `InvokeError` (`"bridge_unavailable"` or `"timeout"`). |
| `isBridgeAvailable` | `isBridgeAvailable(): boolean` | Sync check for native bridge presence (false in a plain browser). |
| `InvokeError` | `class InvokeError extends Error { code }` | Thrown by `whenBridgeReady`/version checks. Python command failures reject with a plain `Error`. |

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
| `[app]` | `name`, `entry` (`src-pywing/main.py`), `title`, `width`, `height`, `url`, `frontend_dir` |
| `[security]` | `remote_origins` — list of https origins allowed to load and call IPC (empty by default) |
| `[plugins]` | `dialogs = true`, `clipboard = true`, `notifications = true`, `single_instance = true`, `global_shortcut = true`; or `[plugins.fs]` with `roots = [...]` and permission options; or `[plugins.<name>]` with `factory = "module:attr"` plus factory options |
| `[build]` | `output` (`dist`), `frontend_dir` (`src`), `frontend_dist` (`dist-frontend`), `dev_url`, `before_dev_command`, `before_build_command`, `bundle` (`dir`/`zip`/`app`/`dmg`/`installer`), `files` (glob patterns, `!` excludes), `extra_resources` (string path or `{ source, destination }`), `include_packages`, `exclude_packages`, `icon`, `publisher` |

Packaging options beyond these (hooks, signing identities, pruning toggles, bytecode settings) are available for advanced builds; run `pyw doctor` to validate your environment and config first.
