---
name: automation
description: Inspect and drive a running native pywing app from the shell using pyw automation or Python automation_client - native widget snapshots with @eN refs, role/text selectors, click/fill/key/type actions, settle diffs, and PNG screenshots. Use to verify native UI behavior or reproduce bugs in a live app.
---

# pywing native UI automation

`pyw automation` drives a running native pywing app's windows over loopback TCP
owned by the app process (`AutomationPlugin` in `plugins/automation.py`).
Requests are executed by the window's **`NativeAutomationDriver`**
(`ui/automation.py`): native widget snapshots, native hit-testing/focus,
keyboard/text input injection, native UI state settling, and native surface PNG
capture.

Supported app platforms are **Windows and macOS** with Python >= 3.12. Native
projects declare `[app] ui = "native"` (or omit `ui`, which defaults to native)
in `pywing.toml` and pass `content=NativeView(...)` to `App`.

> CLI help note: a few `pyw automation` `--help` strings still contain generic
> legacy wording (for example CSS selectors, `key=...`, or page-oriented settle
> wording). For native windows the behavior is defined by
> `NativeAutomationDriver` in `src/pywing/ui/automation.py` and documented here:
> selectors are `@eN` refs, `role=...`, `text=...`, or visible text/value/
> placeholder labels, and settling polls native UI snapshots.

## Enabling the automation server

Automation is off by default for normal or packaged runs and enabled by default
under `pyw dev`:

- `pyw dev` sets `PYWING_DEV=1`; `App` auto-attaches an `AutomationPlugin` unless
  disabled by environment.
- Set `PYWING_AUTOMATION=1` in the app's environment before starting it with
  `python src-pywing/main.py`, another launcher, or a packaged build.
- Set `PYWING_AUTOMATION=0` (or `"false"`, `"off"`, `"no"`, case-insensitive) to
  force it **off** even under `pyw dev`. Any other non-empty value enables it;
  unset/empty falls back to `PYWING_DEV == "1"`.
- Or attach explicitly in Python (works even when env auto-attach is disabled,
  and `App` avoids adding a duplicate `AutomationPlugin` when env also enables it):

  ```python
  from pywing import App, Column, NativeView
  from pywing.plugins.automation import AutomationPlugin

  automation = AutomationPlugin()  # optional: runtime_dir=..., host=..., port=...
  app = App(
      content=NativeView(lambda: Column(width="fill", height="fill")),
      plugins=[automation],
  )
  ```

  Default host is `"127.0.0.1"` and default port is `0` (OS-assigned free port).
  Do not bind a public interface.

### Discovery records, tokens, and isolation

Each running server writes `<runtime_dir>/<pid>.json` containing `pid`, `port`,
`token` (random 32-byte hex secret per launch), `host`, `cwd`, `executable`,
`started`, and `app_title` (`windows` and `title` are added by `list_instances`
after a successful `ping`). Default `<runtime_dir>` is:

```text
~/.pywing/automation/
```

On POSIX the runtime directory is created with mode `0700` and discovery files
`0600`. Every request must include the matching token over a newline-delimited
JSON request on loopback TCP; tokens are compared in constant time and rejected
requests fail with `"unauthorized"`. The discovery file is removed on plugin
shutdown and process `atexit`.

Override the directory with `PYWING_AUTOMATION_HOME` on **both** the app process
and the `pyw automation` / Python client process:

```bash
# POSIX shell example: start an app with isolated automation discovery
PYWING_AUTOMATION=1 PYWING_AUTOMATION_HOME=/tmp/my-pw-runtime python src-pywing/main.py

# In another shell, pass the same runtime dir for every command:
PYWING_AUTOMATION_HOME=/tmp/my-pw-runtime pyw automation list
PYWING_AUTOMATION_HOME=/tmp/my-pw-runtime pyw automation snapshot
```

On Windows PowerShell set `$env:PYWING_AUTOMATION_HOME = "C:\\temp\\pw-runtime"`
for both processes. Session files also live under that runtime directory at
`sessions/<session>.json`, so overriding `PYWING_AUTOMATION_HOME` isolates
session state too. Never commit discovery records or tokens to source control.

Run `pyw` with the Python environment that provides pywing when `pyw` is not on
PATH (`uv run pyw ...`, `.venv/bin/pyw ...`, `.venv/Scripts/pyw.exe ...`, or
`python -m pywing.cli ...`).

## The native loop: snapshot -> act -> diff

Start the app via `pyw dev` (or with `PYWING_AUTOMATION=1`) and run:

```bash
pyw automation list
pyw automation snapshot
# Example output for a greeting window (refs depend on node ids):
# @e1 [text] "Say hello"
# @e2 [text] "Hello!"
# @e3 [textbox] "Enter your name"
# @e4 [button] "Greet"
# @e5 [button] "Clear"

pyw automation fill "text=Enter your name" "Ada" --settle
pyw automation click "Greet" --settle
pyw automation text "Hello, Ada!"
pyw automation screenshot /tmp/pywing-native.png
```

CLI actions without `--settle` print `ok` once dispatched. With `--settle` they
print `-`/`+` diff lines or `(no visible changes)`.

## Commands and exact options

Run `pyw automation --help` and `pyw automation <subcommand> --help` for the
installed CLI. Subcommands (`cli.py` lines 729-1078) are:

| Command | Options | What it does on native windows |
| --- | --- | --- |
| `list` | `--json` | Lists reachable automation instances (pid, port, title, window count, started time, cwd). Takes no `--pid`/`--window`. |
| `open` | `--pid`, `--window`, `--session`, `--json` | Attaches a client session to a running instance (and default window) and prints its windows. |
| `windows` | `--pid`, `--window`, `--session`, `--json` | Queries open windows from the target app (`get_window().list_windows()`). |
| `snapshot` | `-i`/`--interactive`, `--full`, `--json`, plus `--pid`, `--window`, `--session` | Prints native tree lines and sets the diff baseline for that `(session, window)`. |
| `click <selector>` | `--settle`, `--timeout`, `--pid`, `--window`, `--session` | Native pointer down/up click at the center of the target node's bounds. |
| `press <selector>` | `--settle`, `--timeout`, `--pid`, `--window`, `--session` | Activates the target node via native pointer down/up click (same native driver path as `click`). |
| `fill <selector> <text...>` | `--settle`, `--timeout`, `--pid`, `--window`, `--session` | Focuses a `textbox` node, selects existing text, injects replacement text. Joins multiple `<text...>` words with spaces; use `""` to clear. |
| `key <keys...>` | `--selector <sel>` plus `--settle`, `--timeout`, `--pid`, `--window`, `--session` | Presses key combos on the focused control, or clicks/focuses `--selector` first. Keys use `+` for modifiers. |
| `type <text...>` | `--settle`, `--timeout`, `--pid`, `--window`, `--session` | Injects text into the **currently focused** native control (no selector argument; use `click` or `key --selector` first). |
| `text <selector>` | `--pid`, `--window`, `--session` | Prints textbox `.value` for textbox roles or text for other nodes; never settles and does not change the diff baseline. |
| `screenshot <out.png>` | `--timeout` (default `15s`), `--pid`, `--window`, `--session` | Captures the native UI surface to PNG and prints `<path> (<bytes> bytes)`. Creates parent directories. |
| `close` | `--session` (default `default`) | Deletes the client session attachment file. **The app keeps running.** |

Notes on option placement and types:

- `<text...>` and `<keys...>` are variadic Click arguments; quote multi-word
  strings so selectors and text stay together:
  `pyw automation fill @e3 "Ada Lovelace"`, `pyw automation key Enter`,
  `pyw automation key Ctrl+A --selector @e3`. (Quote `--selector` values too
  when they contain spaces or shell-special characters.)
- `--timeout` accepts durations such as `500ms`, `15s`, or plain numeric seconds
  like `20` (`parse_duration_seconds`). Default for CLI actions/screenshots is
  `15s`. For actions the CLI derives `settle_timeout_ms` from that budget,
  clamped to 500..12000 ms, and allows extra socket round-trip margin.
- `text` has a fixed 20-second client timeout in `cli.py` and does not accept
  `--timeout` or `--settle`. `close` only takes `--session`.

### Selecting app instance and window

Common targeting options on snapshot/action/window commands:

- `--pid <pid>` selects a specific process instance. Without it, instance
  resolution order (`automation_client.resolve_instance`) is:
  1. pid saved in `--session` (if that instance is still reachable);
  2. `PYWING_AUTOMATION_PID` environment variable if numeric;
  3. the only reachable instance (when exactly one exists).
  Zero instances raises "no running pywing automation instances found"; multiple
  instances raise an error listing pids and telling you to pass `--pid` or attach
  with `open`.
- `--window <id-or-label>` selects a window by integer id (decimal strings are
  converted to int) or exact `label`. When omitted, `_auto_target` uses the
  session's saved window (if attached to the same pid) or `None` (primary window
  on the native controller). Invalid labels report available `id(label)` pairs.
- `--session <name>` defaults to `"default"`. Names must match
  `[A-Za-z0-9_.-]{1,64}`. Sessions serialize non-ping requests per name on the
  server and keep independent diff baselines and ref-to-window mappings.

Give each agent or parallel task its own session and, when several apps run,
explicit `--pid`:

```bash
pyw automation open --pid 4242 --window main --session work1
pyw automation windows --session work1
pyw automation snapshot --session work1
pyw automation click @e7 --settle --session work1
pyw automation windows --window settings --session work1
pyw automation close --session work1   # detaches session; app keeps running
```

Refs carry their window: when a `@eN` selector is used, the server looks up the
window id that ref belonged to in that session (`_ref_windows`), so acting on a
ref from window B works even if the session's current default window is A.

## Reading a native snapshot

`NativeAutomationDriver._format_entries` formats one line per native snapshot
node (`"  " * indent` indentation by tree depth):

```text
@e10 [group] ""
  @e11 [text] "Profile"
  @e12 [textbox] "Ada"
  @e13 [switch] "Notifications" checked=true
  @e14 [button] "Save"
```

Exact line construction (`ui/automation.py` lines 78-128 and C++ `snapshot_json`):

- Hidden nodes (`visible=False`) are excluded from C++ snapshots entirely.
- `@eN` where `N` is the native node id (`node["id"]`).
- `[role]` — `PROP_ROLE` when set, otherwise the engine kind mapping: `button`,
  `text` (Text and RichText), `textbox` (TextInput), `scroll`, `icon`, `image`,
  `progressbar`, or `group` (columns/rows and custom containers). Composite
  widgets also set semantic roles such as `checkbox`, `switch`, `slider`,
  `combobox`, `listbox`, `option`, `radiogroup`, `radio`, `tab`, `tablist`,
  `list`, `dialog`, and `searchfield`.
- Label is JSON-quoted `text`, or for `role == "textbox"` the `placeholder` when
  `text` is empty. In the native engine both `text` and `value` come from the
  text control's text content (`kPropText`), so an empty `TextInput` shows its
  placeholder in quotes (`@e3 [textbox] "Enter your name"`), while one containing
  `Ada` normally shows `@e3 [textbox] "Ada"`.
- `value="..."` is appended only if role is `textbox`, `value` is non-empty, and
  `label != value` (uncommon for standard `TextInput` because `text == value`).
  Even when a textbox's quoted label shows its current value, its original
  `placeholder` remains in `node["placeholder"]` and selectors still match it.
  Be careful sharing snapshots of sensitive field values—they appear in `text`.
- `[focused]` is appended when the node is focused.
- `checked=true|false`, `expanded=true|false`, and `selected=true|false` appear
  for keys present in the native node snapshot.
- `numeric_value=<value>` (formatted with `.4g`) appears for nodes with
  `numeric_value` in the native snapshot, and for all slider and progressbar
  nodes.

Flags:

- `-i` / `--interactive`: filters native nodes to those with
  `node.get("focusable")` true (not "everything clickable"—a non-focusable
  container with a click handler is omitted). Plain labels are usually omitted.
  This option is remembered with the baseline and used when formatting settle
  diffs for that session/window.
- `--full`: in text mode the lines stay the compact format above. In `--json`
  output each entry additionally includes `parent` and `composing`.
- `--json`: prints a JSON object containing `text` (formatted tree string),
  `entries` (structured list), and `window` (window id), and still updates the
  session ref map and diff baseline. Each entry normally contains `ref`, `line`,
  `indent`, `node`, `role`, `text`, `value`, `placeholder`, `bounds`, `enabled`,
  and `focused`, plus state fields when present. Parse `entries` when you need
  bounds or programmatic fields rather than scraping text lines.

## Native selectors: exact matching rules

`_find_node` (`ui/automation.py` lines 138-190) evaluates string selectors in
this order:

1. **`@eN` or `eN`**: looks up the canonical `@eN` in the current session's ref
   map, then finds that node id in the live native tree. Raises `unknown or stale
   native ref` if missing from the map or `no longer exists` if the node is gone.
   Run `snapshot` (or use a ref from a recent `--settle` diff) to get fresh refs.
2. **`role=<name>`**: case-insensitive `role=` prefix; matches the first node
   whose role equals the lowercased name (for example `role=button`,
   `role=textbox`, `role=slider`). Returns no match error if no node has it.
3. **Plain label or `text=<needle>`** (`text=` prefix is stripped):
   - First pass: exact case-insensitive equality against node `text`, `value`, or
     `placeholder`, in snapshot order.
   - Second pass: first substring match (case-insensitive) across `text`,
     `value`, or `placeholder`.
   - If `needle` is empty no plain-text node matches; use `@ref` or `role=...`.

Consequences for reliable selectors:

- Plain labels and `text=...` also search textbox values/placeholders, not only
  visible static text. Use `role=...` or `@ref` to disambiguate a button and
  textbox that share a phrase.
- `role=button` always picks the **first** matching button in snapshot order. To
  click the second of two buttons with different labels, use its label or ref.
- Refs survive while the underlying native node id remains alive and mapped in
  the session, and action settle formatting refreshes session refs. Re-run
  `snapshot` after errors or major navigation/list replacement instead of
  reusing old refs blindly.
- Selectors are strings on the wire. Dict filters accepted by the Python driver
  class directly are converted to strings by the server's `_do_action` and do
  not work as query objects—pass string selectors through automation.
- Prefer `@eN` from the latest snapshot or stable exact visible labels over
  generic `role=` when more than one matching control exists. Native automation
  does not execute arbitrary scripts or page probes.

## Acting and settling accurately

Action mechanics (`NativeAutomationDriver._perform`):

- `click` / `press`: queries current node bounds, injects native pointer down
  and pointer up at the center (`x + width/2`, `y + height/2`), and drains
  native events. Both run widget `on_click` handlers and native focus behavior.
- `fill`: rejects a non-`textbox` node with `cannot fill non-textbox native node`.
  Clicks/focuses it, sends select-all (`A` with Ctrl modifier), injects text,
  and drains native events. Controlled `TextInput` Signal values update through
  the normal change dispatch.
- `key`: with `--selector` clicks/focuses that node first, then sends each key
  down/up pair and drains events. Without `--selector` it sends directly to
  whatever control currently has focus. `key` presses keys (navigation,
  shortcuts, Enter/Escape); use `type` or `fill` to enter text.
  Supported key names (case-insensitive): `backspace`, `tab`, `enter`/`return`,
  `escape`/`esc`, `space`, `pageup`, `pagedown`, `end`, `home`,
  `left`/`up`/`right`/`down`, `delete`, and single alphanumeric characters
  (`a`-`z`, `0`-`9`). Modifier prefixes joined by `+`:
  `ctrl`/`control`/`cmd`/`command`/`cmdorctrl`/`meta` (all map to the native
  `MOD_CTRL` flag in the protocol driver), `shift`, `alt`/`option`. Examples:
  `Enter`, `Escape`, `Shift+Tab`, `Ctrl+A`, `CmdOrCtrl+A`.
- `type`: injects native text into the focused element and drains events. If no
  editable control is focused, the text may go nowhere—focus first with `click`
  or `key ... --selector <field>`.

### Settle and diff (`--settle`)

When `settle` is truthy on click/press/fill/key/type:

1. `_wait_for_idle` polls native snapshot state roughly every 50 ms until two
   consecutive serialized snapshots match **and** no node reports
   `composing=True` (IME composition finished), up to the driver's internal
   8-second idle cap.
2. The server captures formatted entries using the baseline's `interactive` and
   `full` options for that `(session, window)` and computes line diffs by ref
   against the last baseline stored for that `(session, window)`:
   - `- @e4 [text] "Count: 0"`
   - `+ @e4 [text] "Count: 1"`
3. The stored baseline and ref map are updated to the new entries. If no lines
   changed, CLI prints `(no visible changes)`.

Baselines are separate per session and window. `snapshot` always sets the
baseline; a `text` call never does. Without `--settle`, no baseline comparison is
performed and CLI prints `ok` after dispatch, which is useful when an external
process or long task updates asynchronously and you will poll `text` or
`snapshot` yourself.

For multi-window flows: a child native window opened with
`get_window().open(..., content=NativeView(...))` returns its integer window id
immediately. List windows with `pyw automation windows`, or snapshot the child
by label/id before acting:

```bash
pyw automation windows --session work1
pyw automation snapshot --window settings --session work1
pyw automation click "Close" --window settings --settle --session work1
```

## Screenshots

`pyw automation screenshot out.png` requests method `"screenshot"` with the
target window id and path. The plugin resolves/expands the path, creates parent
directories, and calls `NativeAutomationDriver.screenshot`, which dispatches
native context `capture_png(path)` on the UI thread and returns
`path` plus file byte `size`. Capture renders the native window content to PNG
on Windows and macOS. Capture is only supported on windows with a registered
native automation driver; closed windows or missing native contexts fail.

From pytest, prefer `pywing.testing.launch` (`pyw skills get testing`), which
gives isolated discovery dirs, `app.screenshot(path)`, automatic failure
snapshots/logs, and failure screenshots. Inside app Python code,
`get_window().screenshot(path)` also captures a native window to PNG via the
active window controller.

## Driving from Python (`automation_client`)

`pywing/automation_client.py` provides the client protocol used by both CLI and
`E2ESession`. Useful functions:

- `list_instances(timeout=0.4, root=None) -> list[dict]` — scans discovery JSON
  files, sends `"ping"` with token auth, drops dead records, and attaches live
  `title` and `windows`. Pass `root=Path(...)` to override `PYWING_AUTOMATION_HOME`
  for one call.
- `resolve_instance(*, pid=None, session="default", timeout=0.8) -> dict` —
  applies the resolution precedence described above and returns a live
  instance dict (with `port` and `token`).
- `send_request(instance, method, params=None, *, timeout=30.0) -> Any` — opens a
  loopback TCP connection to the instance's `host`/`port`, sends one JSON line
  `{id, token, method, params}`, reads one reply line, returns `reply["result"]`,
  and raises `AutomationClientError` on timeout, connection error, bad reply,
  or `ok: false`.
- Session file helpers: `load_session`, `save_session`, `clear_session`, plus
  `parse_duration_seconds("500ms" | "15s" | 20) -> float`.

Supported server methods (`AutomationPlugin._handle_request`):

- `"ping"` (`{}`) and `"windows"` (`{}`).
- `"snapshot"` with `window`, `session`, `interactive`, `full`, `timeout` —
  returns dict with `text`, `entries`, `window`.
- `"screenshot"` with `path` and `window` — returns `{"path", "size", "window"}`.
- Actions: `"click"`, `"press"`, `"fill"`, `"key"`, `"type"`, `"text"`, plus
  `"hover"`, `"wheel"`, and `"drag"`. Note the last three have Python
  `send_request` / `E2ESession` access but no dedicated `pyw automation` CLI
  subcommand.

Common action params: `window` (int id, label, or `None`), `session`, `settle`
(bool), `selector` (where applicable), plus action-specific fields: `value` for
`fill`, `keys` (list of strings) and optional `selector` for `key`, `text` for
`type`. For `wheel`: optional `selector` and `dx`/`dy` deltas (if `selector` is
omitted the driver uses `(0, 0)` coordinates because server `page_req` does not
forward `x`/`y`). For `drag`: `selector` and `dx`/`dy` deltas. For `hover`, pass a
`selector` through the server so it hovers the target node center.

Example Python script attaching to a known pid:

```python
import sys

from pywing.automation_client import resolve_instance, send_request


def main(pid: int) -> None:
    instance = resolve_instance(pid=pid)
    session = "py-driver"

    snapshot = send_request(
        instance,
        "snapshot",
        {"window": None, "session": session, "interactive": False, "full": False},
        timeout=20.0,
    )
    print(snapshot["text"])

    filled = send_request(
        instance,
        "fill",
        {
            "window": None,
            "session": session,
            "selector": "text=Enter your name",
            "value": "Ada",
            "settle": True,
        },
        timeout=20.0,
    )
    print(filled.get("diff") or "(no visible changes)")


if __name__ == "__main__":
    main(int(sys.argv[1]))
```

When supplying `settle=True` through raw `send_request`, pass `settle_timeout_ms`
explicitly if you want a budget other than the server's default 8000 ms. Always
set `send_request(timeout=...)` larger than expected UI settle time.

## Debugging failures

- **`no running pywing automation instances found`**: start with `pyw dev`, or
  relaunch the app with `PYWING_AUTOMATION=1`. Check that `PYWING_AUTOMATION=0` is
  not set in its environment. If `PYWING_AUTOMATION_HOME` was customized on the
  app, pass the identical value to the CLI/client. Check the runtime dir has a
  `<pid>.json` for the live pid.
- **`multiple pywing automation instances running`**: pass `--pid <pid>` or run
  `pyw automation open --pid <pid> --session <unique-name>`. `pyw automation list`
  shows candidate pids.
- **Connection refused / dead pid**: the app restarted (for example `pyw dev`
  file-change restart). Old client session files may point to an old port/pid;
  run `pyw automation open --pid <new-pid> --session <name>` or pass `--pid`.
- **`unauthorized`**: you are talking to a different process than the discovery
  file described, or mixed runtime directories/tokens. Re-read `list` with the
  right `PYWING_AUTOMATION_HOME` and do not hand-edit `port`/`token`.
- **`unknown or stale native ref` / `no longer exists`**: run `snapshot` in the
  same `--session` and use fresh refs. Refs belong to a session; a snapshot from
  session A does not register refs for session B (though `driver` node ids
  themselves are numeric, `_refs[session]` mapping must exist in that session).
- **`native selector did not match any node`**: run `snapshot` **without** `-i`
  to include non-focusable labels, verify the exact visible text/placeholder or
  `role=...` value, and verify `--window` / default window is the window showing
  that control.
- **`cannot fill non-textbox native node`**: target a `[textbox]` node (or the
  input inside a `TextField`/`SearchField` composite). Composite containers and
  buttons use `click`, `press`, or `key`.
- **`type` appears to do nothing**: `type` sends to the currently focused
  element. Click/focus the target first, or use `fill <textbox-sel> <value>`
  which focuses the field itself.
- **Native UI or screenshot missing/failing**: run `pyw doctor` to check the
  native host and `pywing_native` library and source-stamp freshness. Ensure you
  are on Windows or macOS in an interactive desktop session. Re-run `windows`
  after a window closes.
- **Stopping the app**: `pyw automation close --session ...` only detaches the
  client session. Quit the app through its own Quit menu/button, close its last
  window, or stop the process you started. (Windows/macOS native menus and
  `Menu.tray_default()` can provide `"quit"` actions; see `pyw skills get
  development` for native window/menu APIs.)
