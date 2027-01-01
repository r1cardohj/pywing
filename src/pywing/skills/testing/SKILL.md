---
name: testing
description: Test native pywing apps on Windows and macOS with pure Python and Signal unit tests, NativeView element-tree and callback tests, direct plugin tests, native C++ engine and native UI integration tests, and real-window E2E via pywing.testing.launch and pytest. Use when adding tests or verifying a pywing change or packaged build.
---

# Testing native pywing apps

pywing apps are pure Python driving a native UI engine. Choose the cheapest test
layer that covers the behavior, and reserve real-window tests for native window,
rendering, input, and packaging behavior.

| Layer | Needs a window? | Best for |
| --- | --- | --- |
| Pure Python functions, `Signal`/`Binding`, `EventBus`, plugin methods | No | Domain logic, validation, state transitions, SQL and sandboxed file operations, custom plugin lifecycle |
| `NativeView(...).build()` element tree and widget `.handlers` | No | View structure, labels, bindings, callback wiring, composite behavior |
| `python scripts/test_native_engine.py` (pywing source checkout) | No (mock renderer) | C++ `ui_engine.cpp` layout, state, text, focus, and event logic |
| Native UI integration (`native_ui_support.py` in pywing source checkout) | Native context + C++ UI library (`pywing_native`) | Real native node creation, bounds, engine input/rendering behavior |
| `pywing.testing.launch(...)` / pytest E2E | Yes (Windows/macOS desktop session) | Full app process, real native window interactions, multi-window flows, packaged executables |
| `pyw automation ...` (see `pyw skills get automation`) | Yes, attaches to a running app | Interactive agent checks of a dev run without writing a test first |

Application runtime and real-window tests are supported on **Windows and macOS**
only, with Python >= 3.12. `pywing.platforms.linux.SUPPORTED` is `False`.

## 1. Pure Python unit tests (no window)

Keep business logic in functions/classes separate from element construction so
it is directly importable and callable. `Signal` and `EventBus` are plain Python
and need no native library:

```python
from pywing import Signal
from pywing.events import EventBus


def test_signal_and_binding():
    count = Signal(1)
    doubled = count.map(lambda value: value * 2)
    seen: list[int] = []
    unsubscribe = doubled.subscribe(seen.append)

    assert doubled.value == 2
    count.set(3)
    count.update(lambda value: value + 1)
    assert doubled.value == 8
    assert seen == [6, 8]  # 2 -> 6 -> 8; setting an equal Signal value is a no-op

    unsubscribe()
    count.set(100)
    assert seen == [6, 8]


def test_isolated_event_bus():
    bus = EventBus()
    payloads: list[dict] = []
    bus.on("tick", payloads.append)

    assert bus.emit("tick", {"n": 1}) == 1
    assert payloads == [{"n": 1}]
    assert bus.emit("tick", {"n": 2}) == 1
    assert payloads[-1] == {"n": 2}
```

`Signal` exposes `.value`, `.get()`, `.set()`, `.update()`, and `.map()`. Public
`.subscribe(callback)` returning an unsubscribe function belongs to the derived
`Binding` (and `combine(...)` results).

### Testing async callbacks, thread-marshalled Signals, and Timer

- `Signal.set` from background threads delivers listeners synchronously inline
  only when no UI dispatcher is registered (or on the UI thread). Unit tests that
  install `set_ui_dispatcher(fake_enqueue, thread_id)` MUST clear it in a fixture
  (`clear_ui_dispatcher()` in teardown) so global state never leaks into other tests.
- Async widget/`Action` callbacks run on a shared process asyncio thread: assert
  completion with `threading.Event.wait(timeout)` or `Future.result(timeout=...)`,
  and run with `-W error::RuntimeWarning` to catch unawaited coroutine leaks.
- For `Timer` unit tests prefer `repeat=False` with short intervals or pass an
  explicit `post=queue.put` scheduler and run queued functions manually. Always
  `stop()` timers in `finally` so background timers never outlive a test.

### Test built-in `fs` and `sqlite` plugins directly

`fs` and `sqlite` methods do not depend on `self.services` and work without
starting an `App`:

```python
import pytest

from pywing.plugins.fs import fs
from pywing.plugins.sqlite import sqlite


def test_sandboxed_fs_plugin(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    note = workspace / "hello.txt"
    note.write_text("hello", encoding="utf-8")

    files = fs(roots=[str(workspace)], write=True, delete=False)
    info = files.read_text(str(note))
    assert info["content"] == "hello"

    files.write_text(str(note), "updated", expected_mtime=info["mtime"])
    assert files.read_text(str(note))["content"] == "updated"

    outside = tmp_path / "outside.txt"
    with pytest.raises(PermissionError):
        files.read_text(str(outside))
    with pytest.raises(PermissionError):
        files.delete(str(note))  # delete=False in factory options


def test_sqlite_plugin_and_rollback(tmp_path):
    db = sqlite(path=str(tmp_path / "app.db"))
    try:
        db.execute(
            "CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT NOT NULL)"
        )
        assert db.execute("INSERT INTO items (name) VALUES (?)", ("one",)) == 1
        assert db.query_one(
            "SELECT id, name FROM items WHERE id = ?", (1,)
        ) == {"id": 1, "name": "one"}

        with pytest.raises(RuntimeError):
            with db.transaction() as conn:
                conn.execute("INSERT INTO items (name) VALUES (?)", ("two",))
                raise RuntimeError("abort transaction")
        assert db.scalar("SELECT COUNT(*) FROM items") == 1
    finally:
        db.close()
```

Use `db.close()` in `finally` (or a pytest fixture with yield) so temporary
database files are released on Windows. `fs` root directories must already exist
when `fs(roots=[...])` is constructed.

For plugins that read `self.services` (dialogs, clipboard, notifications, global
shortcut, single instance), unit-test their pure logic without calling service
methods, or cover them in real-window tests. `plugin.services` raises
`RuntimeError` until `Plugin.on_startup` runs with platform services.

### Test custom plugin lifecycle with `PluginManager` (still no window)

`PluginManager.startup` and `.shutdown` run plugin hooks with a `PluginContext`;
you supply a `PlatformServices` instance and a minimal `App` object. Plugins in
this test do not touch OS window services, so `window_ready(12345)` only exercises
the Python hook:

```python
from pathlib import Path

from pywing import App
from pywing.platforms.capabilities import PlatformServices
from pywing.plugins.base import Plugin, PluginContext, PluginManager


class LocalStatePlugin(Plugin):
    name = "local_state_test_plugin"

    def __init__(self) -> None:
        super().__init__()
        self.root: Path | None = None
        self.ready_window: int | None = None

    def on_startup(self, ctx: PluginContext) -> bool:
        super().on_startup(ctx)
        self.root = ctx.base_dir / "state"
        self.root.mkdir(exist_ok=True)
        return True

    def on_window_ready(self, window_id: int) -> None:
        self.ready_window = window_id

    def save(self, value: str) -> None:
        assert self.root is not None
        (self.root / "value.txt").write_text(value, encoding="utf-8")

    def on_shutdown(self) -> None:
        self.root = None


def test_plugin_manager_lifecycle(tmp_path):
    app = App(base_dir=tmp_path, splash=False)
    instance = LocalStatePlugin()
    manager = PluginManager([instance])

    assert manager.startup(
        app=app,
        base_dir=tmp_path,
        services=PlatformServices(),
    ) is True
    manager.window_ready(12345)
    instance.save("saved")
    assert (tmp_path / "state" / "value.txt").read_text(encoding="utf-8") == "saved"
    assert instance.ready_window == 12345

    manager.shutdown()
    manager.shutdown()  # shutdown is idempotent
    assert instance.root is None
```

`PlatformServices()` defaults its optional platform service fields to `None`;
plugins that require real OS services (such as `ClipboardPlugin`) need a running
native host or an appropriate service double supplied to their test. Use unique
plugin names within one `PluginManager`.

## 2. `NativeView.build()` element-tree and callback tests

`NativeView(factory).build()` (`src/pywing/ui/view.py`) returns the root `Element`
without creating a native window or loading `pywing_native`:

- `element.children` is the static tuple of child elements for ordinary widgets.
- `element.properties` holds initial resolved property values and
  `element.bindings` holds `Binding` objects for reactive properties. For a
  derived `Text` value, read `text_el.bindings[protocol.PROP_TEXT].value` to get
  the current computed value even without a mounted UI context.
- `element.handlers` maps `"click"`, `"change"`, `"submit"`, `"focus"`, `"blur"`,
  `"key"`, `"pointer"`, and `"scroll"` to the registered Python callbacks.
- Structural `Show`, `For`, and `VirtualList` elements are transparent fragment
  containers mounted by `UiBuilder`, so their `.children` is empty. Test their
  state via `Show.visible`, `For.values` / `VirtualList.values`, or test mounted
  behavior with native UI integration / E2E.

Self-contained tree and callback test:

```python
import pywing.ui.protocol as p
from pywing import Button, Column, NativeView, Signal, Text


def make_counter_view():
    count = Signal(0)

    def increment() -> None:
        count.update(lambda n: n + 1)

    view = NativeView(
        lambda: Column(
            Text(count.map(lambda n: f"Count: {n}"), font_size=20),
            Button("Increment", on_click=increment),
            padding=16,
        )
    )
    return count, view


def test_counter_view_tree_and_click_callback():
    count, native_view = make_counter_view()
    root = native_view.build()
    label, button = root.children

    assert isinstance(root, Column)
    assert label.bindings[p.PROP_TEXT].value == "Count: 0"

    button.handlers["click"]()
    assert count.value == 1
    assert label.bindings[p.PROP_TEXT].value == "Count: 1"
```

Composite widgets also expose constructor-backed attributes useful in tests:
for example `TextField.value_signal`, `.error_signal`, `.input` and `.validate()`;
`Select.option_rows` and `value_signal`; `Switch.value_signal`; `Tabs.tab_rows`
and `select_index`; and `RadioGroup.item_rows` (attached dynamically). Prefer
public callbacks and Signals where available, and verify attribute names in the
installed widget source.

### Loading an app's `src-pywing/main.py` in tests

The directory `src-pywing` contains a hyphen and is not a dotted Python package.
Load the entry file with `importlib.util` and prepend `src-pywing` to `sys.path`
so sibling module imports and local `plugins.*` factories resolve:

```python
import importlib.util
import sys
from pathlib import Path

import pytest
from pywing import Column, NativeView


@pytest.fixture()
def entry_module(monkeypatch):
    root_dir = Path(__file__).resolve().parents[1]
    monkeypatch.syspath_prepend(str(root_dir / "src-pywing"))
    spec = importlib.util.spec_from_file_location(
        "tested_entry_module", root_dir / "src-pywing" / "main.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, module)
    spec.loader.exec_module(module)
    return module


def test_view_builds_without_window(entry_module):
    root = NativeView(entry_module.build_view).build()
    assert isinstance(root, Column)
    assert root.children
```

Entry modules guard `App(...).run()` with `if __name__ == "__main__":` (the
scaffold does), so importing them under a test module name builds functions and
Signals without opening a window. `monkeypatch` removes the temporary module and
`sys.path` entry on teardown. Reset module-level Signals in a fixture so state
from one test does not leak into another.

## 3. Headless C++ engine tests and native UI integration (pywing source checkout)

### C++ engine test binary with mock renderer

From the pywing repository root:

```bash
python scripts/test_native_engine.py
```

This compiles `native/ui/ui_engine.cpp` and `native/tests/ui_engine_test.cpp` with
a mock renderer into `native/build/engine-tests/` and runs the executable. On
Windows it locates MSVC `vcvars64.bat` through `scripts/find_vcvars.ps1` via
PowerShell and uses `cl /std:c++17`; on POSIX systems it uses `c++`, `clang++`, or
`g++`. It requires a C++17 compiler but no app window, and directly tests native
layout, text, focus, pointer/keyboard, and protocol logic. Run it after changing
C++ UI engine code, and pair it with prebuilt stamp checks (section 6).

### Native UI library integration tests (`native_ui_support.py`)

`tests/native_ui_support.py` defines `NATIVE_UI_AVAILABLE`:

- Windows: `sys.platform == "win32"` **and**
  `src/pywing/platforms/win/bin/pywing_native.dll` exists.
- macOS: `sys.platform == "darwin"` **and** both `AppKit` and `objc` are
  importable via `importlib.util.find_spec` (PyObjC) **and**
  `src/pywing/platforms/mac/bin/pywing_native.dylib` exists.
- Other platforms: `False`.

Existing native UI tests import these helpers and apply a module-level skip:

```python
import pytest
from native_ui_support import NATIVE_UI_AVAILABLE, native_window_context
from pywing import Button, Column, NativeView, Text
from pywing.ui.builder import UiBuilder

pytestmark = pytest.mark.skipif(
    not NATIVE_UI_AVAILABLE,
    reason="requires native UI library (and PyObjC on macOS)",
)


def test_native_button_mounts():
    clicks = []

    with native_window_context(420, 220) as (context, _native_window):
        builder = UiBuilder(context, post=lambda fn: fn(), changed=lambda: None)
        try:
            builder.attach(
                NativeView(
                    lambda: Column(
                        Text("Counter"),
                        Button("Increment", on_click=lambda: clicks.append(1)),
                        padding=16,
                    )
                )
            )
            context.frame()
            texts = [node.get("text") for node in context.snapshot()]
            assert "Increment" in texts
        finally:
            builder.close()
```

`native_window_context(width, height)` yields `(NativeUiContext, native_window)`
and destroys the native context/window on exit; always close `UiBuilder` in
`finally` so subscriptions are released. On Windows the second value is an HWND
int; on macOS it is the `NSWindow` object. This helper lives in `tests/` of a
**pywing source checkout** (where tests run with `tests/` on `sys.path`), not in
the installed wheel—do not depend on it from an external app's tests. External
apps should use pure element/callback tests and `pywing.testing.launch`.

Additional integration suites have stricter platform markers. For example, tests
running a worker-thread `PnHost` message loop are Windows-only, and macOS host
run-loop tests follow AppKit main-thread rules. Keep per-test `skipif` markers
rather than removing them to force a pass.

When Python protocol constants or C++ native sources change, rebuild and verify
prebuilt native binaries (section 6) before interpreting native UI test failures.

## 4. Real-window E2E tests with `pywing.testing.launch`

`from pywing.testing import launch` returns an `E2ESession` (`src/pywing/e2e.py`).
It starts a separate child process in an **isolated automation discovery/runtime
directory**, sets `PYWING_AUTOMATION=1` and its own `PYWING_AUTOMATION_HOME`, waits
until a native snapshot succeeds, and yields an attached session. Tests never
accidentally attach to a developer's `pyw dev` instance, and parallel E2E tests do
not collide.

Requirements:

- Run on Windows or macOS inside an interactive desktop session with native host
  and native UI binaries (`pywing_host` and `pywing_native` library) available.
- Skip on headless/unsupported CI jobs (use `sys.platform` checks and CI runner
  labels). A C++ compiler is needed only if the host must be built from source.
- `launch` uses `python=sys.executable` by default to run Python entry scripts;
  run pytest with the app's virtualenv interpreter (or pass `python=`). It also
  prepends the importing pywing checkout's `src/` to child `PYTHONPATH`.

Signature essentials (`e2e.py` `launch`):

```text
launch(
    target=None,                    # script file, app directory, or pywing.toml
    *,
    executable=None,                # packaged executable path
    manage_process=True,
    python=None,                    # Python executable for target scripts
    args=None,                      # extra CLI args appended to child argv
    cwd=None,
    window=None,                    # default window id or label
    env=None,                       # extra environment overrides
    session="e2e",
    startup_timeout=45.0,
    command_timeout=20.0,
    screenshot_on_failure=True,
    screenshots_dir=None,
)
```

Pass **exactly one** of `target` (positional or keyword) and `executable=`;
passing neither or both raises `ValueError`.

- `target` may be `"src-pywing/main.py"`, `"."` (reads `pywing.toml` and launches
  `project.entry`), a path to `pywing.toml`, or a directory containing it.
- `target` runs the Python entry directly (not `pyw dev`): there is no hot reload
  watcher inside the E2E session, so each test run starts fresh from current files.
- `executable=` launches an already-built binary (for example a fastbuild `dir`
  executable), independent of source scripts.

### E2E example against `examples/native-greeting`

Run from the pywing repository root with native binaries available:

```python
from pywing.testing import launch


def test_native_greeting():
    with launch("examples/native-greeting", startup_timeout=20.0) as app:
        app.fill("text=Enter your name", "Ada")
        app.click("Greet")
        assert (
            app.wait_for("Hello, Ada!", text="Hello, Ada!", timeout=5.0)
            == "Hello, Ada!"
        )
        screenshot_path = app.screenshot("test-results/native-greet.png")
        assert screenshot_path.is_file()
```

In an external app's `tests/test_e2e.py` (replace selectors with controls your
app actually renders):

```python
import sys
from pathlib import Path

import pytest
from pywing.testing import launch

PROJECT_ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(
    sys.platform not in {"win32", "darwin"},
    reason="pywing native real-window E2E runs on Windows and macOS",
)
def test_app_round_trip():
    with launch(PROJECT_ROOT, startup_timeout=30.0) as app:
        assert app.windows()  # at least the primary native window exists
        app.fill("text=Enter your name", "Ada")
        app.click("Greet")
        app.wait_for("Hello, Ada!", text="Hello, Ada!", timeout=10.0)
```

### Native selectors on `E2ESession` and automation

The native driver (`ui/automation.py` `NativeAutomationDriver`) resolves:

1. `@eN` (or `eN`) refs returned by `snapshot()` / action diffs / `find_ref()`.
   Refs belong to the session; unknown, stale, or removed node refs raise an error
   and require a fresh snapshot.
2. `role=button`, `role=textbox`, `role=slider`, etc. — first node with that role.
3. `text=Greet` or a plain label such as `"Greet"` or `"Enter your name"` — exact
   case-insensitive match on text, textbox value, or placeholder first, then
   substring match, in snapshot order.

Common roles emitted by native widgets include `group`, `text`, `button`,
`textbox`, `checkbox`, `switch`, `slider`, `combobox`, `listbox`, `option`,
`radiogroup`, `radio`, `tab`, `tablist`, `list`, `dialog`, and `searchfield`
(plus custom `role=` strings passed to core containers).

Snapshot text lines have shape `@eN [role] "label"` (hidden nodes are omitted).
For a textbox, `label` is its current text if non-empty, otherwise its
placeholder; `value=` is appended only when value differs from that label.
Lines may also include `[focused]`, `checked=true/false`, `expanded=...`,
`selected=...`, and `numeric_value=...` (sliders and progressbars include
`numeric_value`). `interactive=True` filters to focusable nodes. `full=True`
includes extra fields (`parent`, `composing`) in raw entries; the
human-readable text lines keep the compact format. `fill` and `text=` selectors
can still match a non-empty textbox by its original placeholder because selector
lookup checks `text`, `value`, and `placeholder`.

### `E2ESession` methods and waiting

- Queries and diagnostics:
  - `snapshot(interactive=False, full=False, window=None) -> str` — native tree
    text and diff baseline for this session/window.
  - `find_ref(text, interactive=False, window=None) -> str` — returns `@eN` from
    the first snapshot line containing `text`; raises `AssertionError` with the
    snapshot text if not found.
  - `text(selector, window=None, timeout=None) -> str` — textbox value for
    `textbox` nodes, otherwise node text.
  - `windows() -> list[dict]` — open window state dictionaries.
  - `logs_tail(max_chars=4000) -> str` — child stdout/stderr log tail.
- Actions (`settle=True` by default, `window=` and `timeout=` accepted):
  - `click(selector)` and `press(selector)` — native center hit-test click /
    activation (in the native driver both dispatch pointer down/up).
  - `fill(selector, value)` — requires a `textbox` node: focuses/clicks it, selects
    existing text, injects new text, and drains native events.
  - `key(*keys, selector=None)` — sends native key combos (for example
    `app.key("Enter")` or `app.key("CmdOrCtrl+A", selector="text=Name")`). If
    `selector` is supplied the node is clicked/focused first. Supported key names:
    `Backspace`, `Tab`, `Enter`/`Return`, `Escape`/`Esc`, `Space`, `PageUp`,
    `PageDown`, `End`, `Home`, arrows `Left`/`Up`/`Right`/`Down`, `Delete`, and
    single alphanumeric characters. Modifiers `Ctrl`/`Cmd`/`CmdOrCtrl`,
    `Shift`, `Alt`/`Option` combine with `+`.
  - `type_text(text)` — inserts text at the focused native input via native text
    injection (note Python method name is `type_text`; CLI subcommand is `type`).
  - Also available on `E2ESession`: `hover(selector=None)`, `wheel(selector=None,
    dx=0.0, dy=-120.0)`, and `drag(selector, dx=80.0, dy=0.0)` for pointer paths.
  - `settle=True` waits for native UI state to stabilize and IME composition to
    finish, then returns the `-`/`+` diff string since the previous snapshot or
    settled action for that `(session, window)` (empty string when unchanged).
    Pass `settle=False` to return `""` immediately after dispatch.
- Explicit waits:
  `wait_for(selector, *, text=None, timeout=10.0, poll=0.2, window=None) -> str`.
  It polls `text(selector)` and returns the full string once `text` is a
  substring (`text=None` returns as soon as the selector resolves). Raises
  `E2ETimeoutError` (from `pywing.testing`) on timeout. Prefer `wait_for` over
  `time.sleep` for asynchronous updates (including `async def` widget/Action
  handlers and `Timer`/`app.call_later` ticks, which deliver on the UI thread).
- Window targeting: pass `window=<id or label>` to `launch` to set a session
  default; override any method call with `window=...`. Native child windows
  created with `get_window().open(..., content=NativeView(...))` are native
  immediately, but still wait for a specific element/text in the new window
  before acting on it.

Child windows and window targeting (assuming the app opens a window labeled
`"settings"` containing `"Settings"` text and a `"Close"` button):

```python
from pywing.testing import launch


def test_open_child_window():
    with launch("src-pywing/main.py") as app:
        app.click("Open Settings")
        app.wait_for("Settings", text="Settings", timeout=10.0, window="settings")
        app.click("Close", window="settings")
```

Use `app.windows()` to inspect actual ids and labels rather than guessing labels.

### Automatic failure diagnostics and cleanup

Inside `with launch(...) as app:`, an exception triggers `_capture_failure_context`
before cleanup:

- Current UI snapshot (for the last targeted window) and `app.log` tail are added
  to `exc.__notes__` (shown by pytest in the failure report).
- A failure screenshot is saved to `test-results/` under the current working
  directory by default; set `screenshots_dir=` to another directory or
  `screenshot_on_failure=False` to disable it. Parent directories for explicit
  `app.screenshot(...)` paths are created by the automation server.

With `manage_process=True` (default), `close()` / context exit gracefully closes
windows where supported and terminates a still-running child process if needed,
then removes the temporary work directory (`app.temp_dir`, which holds
`app.log` and isolated discovery files). Save failure artifacts to an explicit
project directory such as `test-results/` if you want them after the context exits.

### Testing self-exit of packaged binaries (`manage_process=False`)

When verifying that closing the last window or clicking Quit exits the process
without leaving residual processes, pass `manage_process=False`. Then
`close()` / `with` exit only **detaches**: it never closes or terminates the
process and never deletes `app.temp_dir` while the app may still be running.

The test itself must wait for (or terminate on failure) process exit and remove
`app.temp_dir` afterwards. Pass `executable=` (not `target`) for packaged
binaries:

```python
import shutil
from pathlib import Path
from subprocess import Popen

from pywing.testing import launch


def test_packaged_app_exits_cleanly(executable_path: Path):
    session = launch(executable=executable_path, manage_process=False)
    proc: Popen[bytes] | None = None
    work_dir = None
    try:
        with session as app:
            proc = app.process
            work_dir = app.temp_dir
            app.click("Quit")
            assert proc.wait(timeout=15) == 0
    finally:
        if proc is not None and proc.poll() is None:
            proc.kill()
            proc.wait(timeout=10)
        if work_dir is not None:
            shutil.rmtree(work_dir, ignore_errors=True)
```

In normal app tests prefer the context manager's default `manage_process=True`
cleanup. Locate `executable_path` from the output of `pyw build --bundle dir` (or
an installed `.app`/`exe` launcher path for your platform).

## 5. Testing automation server integration (optional)

Most real-window tests should use `launch` or `pyw automation`, which already
drive the automation server. If testing `AutomationPlugin` itself:

- Enable with `PYWING_AUTOMATION=1` (or `App(plugins=[AutomationPlugin()])`).
- Use `PYWING_AUTOMATION_HOME` to point both app and client at a temporary
  directory in custom multi-process tests.
- External Python code can call
  `pywing.automation_client.send_request(instance, method, params, timeout=...)`
  or helpers `list_instances`, `resolve_instance`. It talks to the in-process
  `NativeAutomationDriver` over loopback TCP with token auth and handles native
  widget actions only. Handle `AutomationClientError` on failure.

See `pyw skills get automation` for request methods, discovery, and selectors.

## 6. Pre-merge, native C++ changes, and packaged verification

For an application project:

1. Run unit/tree tests and real-window tests on Windows and/or macOS:

   ```bash
   pytest -q
   pyw doctor --json
   ```

2. Build a fast directory bundle and test the produced executable (not just
   `python main.py`):

   ```bash
   pyw build --bundle dir
   # Windows debug logs if startup fails: pyw build --bundle dir --console
   ```

   Launch the resulting executable with `launch(executable=...)` and verify:
   - startup and primary native view rendering;
   - at least one real widget round trip (`fill` / `click` -> `text` or `wait_for`);
   - database/filesystem access using packaged paths (`resources_path()` and
     user data dir), and configured plugins (`dialogs`, `sqlite`, etc.);
   - updater flows in a signed packaged build if shipping auto-update
     (in-place install is supported for Windows `installer` and macOS `zip` of
     `.app`).

3. Diagnose missing modules/assets when dev passes but packaged fails:
   - Dynamic third-party or stdlib imports removed by static analysis -> add
     `[build].include_packages` or `include_stdlib` (or temporarily set
     `prune_stdlib = false` to isolate the cause). On Windows check
     `prune_pywin32` behavior.
   - Non-Python assets missing -> check `[build].extra_resources` and read via
     `resources_path()`.
   - Optional updater crypto dependency missing -> install `pywing[updater]` in
     the environment running `pyw build` and at runtime; updater feeds are only
     emitted for Windows `installer` and macOS `zip` bundles when a signing key
     is set and matches `public_key`.

For pywing framework source changes:

```bash
# Pure Python / UI unit suites (native integration tests self-skip when unavailable):
pytest -q

# Headless C++ ui_engine tests with mock renderer:
python scripts/test_native_engine.py

# After C++/ObjC++/header or protocol changes, on each matching target OS:
# Windows:
python scripts/native_prebuilt_check.py build --platform win32
python scripts/native_prebuilt_check.py verify --platform win32
# macOS:
python scripts/native_prebuilt_check.py build --platform darwin
python scripts/native_prebuilt_check.py verify --platform darwin
```

`native_prebuilt_check.py verify --platform all` checks both platform prebuilt
directories and `PROTOCOL_VERSION` vs `PN_UI_PROTOCOL_VERSION` agreement; use it
where both sets of committed prebuilt binaries are expected to be current.
`pyw doctor` also reports native host and prebuilt stamp freshness. Run native UI
integration tests on Windows and macOS CI runners because skips on one platform
or without PyObjC/native dylib mean those native paths were not exercised.
