---
name: automation
description: Inspect and drive a running pywing app from the shell - Web DOM or native UI snapshots with refs and diffs, click/fill/key/type actions, and PNG screenshots. Use to verify UI behavior or reproduce bugs in a live pywing app.
---

# pywing automation

`pyw automation` drives a running pywing app's windows over a loopback TCP
connection owned by the app process (`AutomationPlugin`). It is enabled by
default under `pyw dev` and off by default otherwise. To enable it on a normal
`python src-pywing/main.py` run or a packaged build, set `PYWING_AUTOMATION=1`
in the app's environment before starting it. Set `PYWING_AUTOMATION=0` to force
it off even in dev.

Discovery records (port, token, pid) live in `~/.pywing/automation/<pid>.json`.
Override that directory with `PYWING_AUTOMATION_HOME` on **both** the app and
the `pyw automation` commands when testing isolated instances.

The loop is: **snapshot -> act with `--settle` -> read the diff -> act again**.
Diff lines carry the refs you act on next, so you rarely need a new snapshot.
The same commands work for WebView windows (DOM snapshots) and native UI windows
(C++ semantic snapshots); the driver is selected per window automatically.

```sh
pyw automation list
pyw automation snapshot
# @e2 [button] "Slow greet" key=slowGreet
# @e3 [textField] "Name" value="world"
pyw automation fill @e3 "Ada" --settle
# - @e3 [textField] "Name" value="world"
# + @e3 [textField] "Name" value="Ada" focused
pyw automation click @e2 --settle
pyw automation screenshot /tmp/app.png
```

Run the commands with the same Python environment that provides `pyw` when
`pyw` is not on PATH (`uv run pyw automation ...` or `.venv/Scripts/pyw`).

## Native UI windows

For `NativeView` windows, roles are `group` (Column/Row), `text`, `button`, and
`textbox`. Actions use native hit-testing, focus, keyboard and text-input
injection, not DOM events. Use:

- `@eN`: ref from the latest snapshot/diff; stale refs are rejected.
- `role=button` or `role=textbox`: first matching role.
- `text=Greet`: label/value substring or exact text.
- A plain label such as `"Greet"` or `"Enter your name"`.

`click`, `press`, `fill`, `key`, `type` and `text` work on native windows.
`fill` requires a `textbox`. `eval` is WebView-only and returns an error on native
windows. Native screenshots capture the rendered Metal surface to PNG on macOS
and the rendered D3D surface to PNG on Windows.

Projects using native UI declare `ui = "native"` under `[app]` in `pywing.toml`.
They do not need `frontend_dist/index.html` or a Vite build, and `pyw dev`,
`pyw doctor` and `pyw build` skip Web frontend checks for them. `pyw dev` still
enables this automation plugin and restarts Python on source changes.

## Selecting the app and window

- `--pid <pid>` targets a specific app instance. `--window <id-or-label>`
  targets a specific window (ids come from `windows` / `list`, labels from
  window creation options). Default window is the primary window.
- `--session <name>` (default `default`) keeps separate session state per name
  on the app's server (baseline snapshot for diffs) and remembers the attached
  instance/window in a client session file.
- Give each agent (or parallel app run) its own `--session`, e.g.
  `--session work1`. Without `--pid`, a session attached with `open` reuses
  that pid; otherwise a single running instance is picked automatically.
  If several instances run and no session/pid is set, pass `--pid`.
- `pyw automation open --pid <pid> [--window <id|label>]` attaches the session
  and prints its windows.
- `pyw automation windows` lists open windows (`* id=... label=... "title"`).
  Use `--window` with any command to act on another window. Refs carry their
  window: a `@eN` from window B acts on window B even if the session's default
  window is different.
- `pyw automation close` detaches the session. **The app keeps running.** Quit
  it via its own menu/UI or stop the process yourself.

## Reading the UI

`pyw automation snapshot` prints one line per visible element in DOM order
(two spaces of indentation per printed ancestor level):

```
@e1 [heading] "pywing"
  @e2 [textField] "Your name" placeholder="Type here" value="world" key=name
  @e3 [button] "Greet" key=greet
```

- Line shape: `@eN [role] "label"` followed by `placeholder=`, `value=`,
  `key=` (`data-key`, `data-testid`, or `name` attribute), then states such as
  `disabled`, `checked`/`unchecked`, `expanded`/`collapsed`, `readOnly`,
  `multiline`, `focused`, `password` (password values are never printed).
  Labels are whitespace-collapsed and truncated to ~120 chars.
- Roles follow accessibility names (`button`, `link`, `textField`, `checkBox`,
  `radio`, `slider`, `comboBox`, `switch`, `heading`, `text`, `list`,
  `listItem`, `dialog`, `navigation`, `main`, plus explicit ARIA `role`).
- `-i` (`--interactive`) keeps interactive controls (buttons, inputs, links,
  `[tabindex]`, click handlers, `cursor:pointer`) and omits plain text lines.
- `--full` adds `id=` and `bounds=x,y,wxh` (CSS pixels relative to viewport).
- `--json` returns raw snapshot JSON (`entries`, `text`, `window`, `title`,
  `url`) and still records the baseline for diffs.

## Selectors and acting

Commands that take a selector accept:

- `@e7` or `e7`: a ref from the latest snapshot or diff. Refs persist for an
  element while it stays in the DOM (a fresh DOM node gets a new number). A
  removed element's ref is refused as **stale**; run `snapshot` again.
- `key=<value>`: element with matching `data-testid`, `data-key`, `id`, or
  `name` attribute. Keys survive re-renders better than positional refs.
- A CSS selector (e.g. `#save-btn`, `form button[type=submit]`): matches the
  first element in the DOM. Prefer `@ref` or `key=` for stability.

Commands (all support `--window`, `--pid`, `--session`):

| Command | Does |
| --- | --- |
| `snapshot [-i] [--full]` | Prints the tree and sets the diff baseline |
| `press <sel>` | Activates a control like assistive tech (click/focus + click) |
| `click <sel>` | Focuses, dispatches mouse events, and calls `.click()` on the element |
| `fill <sel> <text>` | Replaces field value via native setter + `input`/`change` events (works with React/Vue controlled inputs); `fill @e3 ""` empties it |
| `key <key>...` | Sends keydown/keyup to focused element (or `--selector <sel>` to focus first): `Enter`, `Escape`, `Tab`, `Shift+Tab`, `Backspace`, `CmdOrCtrl+A`; `key` does not insert text — use `type` for text |
| `type <text>` | Inserts text at the caret of the focused input/textarea/contenteditable |
| `text <sel>` | Prints the element's text (or input `.value`; password values omitted) without changing the diff baseline |
| `eval <expr>` | Runs JS in WebView page context and prints JSON result (`await` supported); not available for native UI windows |

### Settle and diff

`--settle` waits after the action until two animation frames have run and no
DOM mutations occur for 150 ms (hard cap controlled by `--timeout`, default
`15s` total budget) and then prints the diff since the last snapshot or
`--settle` for that window in the same session:

```
- @e4 [text] "Count: 0"
+ @e4 [text] "Count: 1"
```

If nothing changed it prints `(no visible changes)`. Without `--settle` an
action prints `ok` once dispatched to the page — the page may still be
updating.

Synthetic DOM events note: `press`/`click` use DOM `.click()` (activates
buttons, links, checkboxes, menu buttons). `key` dispatches DOM `KeyboardEvent`s
— handlers listening to `keydown` work, but browser-default key behaviors
like native Tab focus traversal or Monaco's internal keybindings that ignore
untrusted events may need `eval` or `fill` instead.

## Screenshots

`pyw automation screenshot out.png` captures the webview contents to PNG and
prints `<path> (<bytes> bytes)` only once the file is fully written.

- Supported on **Windows** (WebView2 `CapturePreview` — requires a current
  `pywing_native.dll`; rebuild with `scripts/build_native.bat` when building
  pywing from source if the bundled DLL predates `pn_capture_preview`), **macOS**
  (WKWebView `takeSnapshotWithConfiguration:`), and **Linux** (WebKitGTK/GTK3
  window pixels captured via `GdkPixbuf` — no PyCairo dependency).
- From pytest, prefer the Python API `from pywing.testing import launch` (see
  `pyw skills get testing`): it launches an isolated app process, exposes
  `fill`/`click`/`text`/`wait_for`/`screenshot`, and automatically attaches
  DOM snapshot + `app.log` notes and saves a failure screenshot on test errors.

## Debugging failures

- "no running pywing automation instances found": start the app via `pyw dev`,
  or relaunch it with `PYWING_AUTOMATION=1` set. If you overrode
  `PYWING_AUTOMATION_HOME`, pass the same env var to the CLI.
- "timed out ... page may still be loading": the window was mid-navigation or
  unresponsive; retry `snapshot` after Vite finishes compiling.
- Untrusted remote pages are never injected with the bridge; automation
  commands also work best on the app's own trusted frontend URL.
