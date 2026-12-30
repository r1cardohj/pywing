---
name: testing
description: Test a pywing app - real-window end-to-end tests with pywing.testing.launch and pytest, headless command/event tests with MockRuntime, frontend tests with @pywing/api/mocks, type/codegen checks in CI, and packaged verification.
---

# Testing pywing apps

Choose the right layer:

- `MockRuntime` (headless, no window): fast unit tests of `@command` logic,
  input validation, and emitted events. Use for the bulk of backend tests.
- `pyw automation` (real WebView or native window): agent-style real-window
  snapshots, refs, click/fill/key actions and screenshots. Native UI apps should
  set `[app] ui = "native"` and use `pyw automation` for live verification.
- `pywing.testing.launch` (real WebView or native UI window): Python E2E tests
  using the same automation driver as `pyw automation`. It starts and cleans up
  the app and attaches UI snapshots, logs and screenshots on test failure.

## Real-window E2E tests with `pywing.testing.launch`

`launch` starts the app's entry script or executable as a child process in an
isolated automation runtime directory (so tests never connect to a developer's
`pyw dev` window and parallel tests don't collide), waits until an automation
snapshot works, and yields an `E2ESession`. It works with both WebView and Native
UI windows and requires a desktop session; skip on headless CI runners unless a
display server is available.

```python
from pywing.testing import launch

def test_greet_end_to_end():
    with launch("src-pywing/main.py") as app:  # or launch(".") to read pywing.toml
        app.fill("input#name", "Ada")          # settle=True by default; returns diff text
        app.click("button#greet", settle=True)
        assert "Hello, Ada" in app.text("#greeting")
        app.screenshot("artifacts/greet.png")   # returns Path; Windows/macOS/Linux
```

Native example (works with `ui = "native"` and `App(content=NativeView(...))`):

```python
def test_native_greeting():
    with launch("examples/native-greeting", startup_timeout=20.0) as app:
        app.fill("text=Enter your name", "Ada")
        app.click("Greet")
        assert app.wait_for("Hello, Ada!", text="Hello, Ada!") == "Hello, Ada!"
        app.screenshot("artifacts/native-greet.png")
```

`target` is a Python entry script (like `src-pywing/main.py`) or a project
directory / `pywing.toml` path. For Vite-backed apps whose frontend isn't
built to `dist-frontend/`, either run Vite (`npm run dev`) and pass
`url="http://127.0.0.1:5173"` (loopback URLs only — sets `PYWING_DEV_URL`),
or test against a built frontend.

For **packaged binaries** (e.g. a fastbuild `dir` bundle `.exe`), pass
`executable=` instead of `target`, and pass `manage_process=False` when the
test must verify the app exits on its own (and leaves no residual launcher or
backend processes):
- With `manage_process=False`, `close()` / `with` exit only **detaches** — it
  never sends WM_CLOSE or terminates the process and never deletes
  `app.temp_dir` (app.log / discovery) while the app may still be running.
  The test itself waits for process exit (e.g. `app.process.wait(timeout=...)`)
  or kills it on cleanup and removes `app.temp_dir` afterwards.

Multi-window timing tip: `get_window().open()` returns a window id/hwnd before
its webview HTML has finished loading. Before acting on a newly opened window,
wait for an element of that page to exist (`text=None` waits for presence only):
`app.wait_for("#app-root", window=new_id, timeout=20)`. On failure, diagnostic
notes and the failure screenshot target the window of the most recent action.

Methods on the yielded `E2ESession`:

- Queries: `snapshot(interactive=False, full=False) -> str` (ref-tagged tree,
  also sets the diff baseline), `find_ref(text) -> str` (`"@eN"` for the first
  line containing substring `text`), `text(selector) -> str` (input `.value`
  or element text; works with `@ref`, `key=...`, or CSS selectors),
  `eval(expr) -> Any` (JS in page, returns Python value, `await` supported),
  `windows() -> list[dict]`, `logs_tail(n) -> str`.
- Actions (all accept `settle=True` default, `window=...` override, `timeout=...`;
  with `settle=True` they return the `- / +` diff string so you can assert on it):
  `click(sel)`, `press(sel)`, `fill(sel, value)`, `key(*keys, selector=...)`
  (e.g. `app.key("Enter", "CmdOrCtrl+A")`), `type_text(text)`.
- Window selection: pass `window=` (id or label) to `launch` for a session
  default; any method's `window=` overrides it for that call only.
- Native selectors: `@eN` refs, `role=button`, `text=Greet`, or label text.
  Native `fill`/`key`/`type_text`/`wait_for`/`screenshot` use native input and D3D
  capture. `eval()` and `wait_until()` are WebView-only because they run JS.
- Explicit waits (prefer these over `time.sleep` in tests):
  `wait_for(selector, text="expected substring", timeout=10.0)` works for both
  WebView and Native; `wait_until("jsTruthyExpr", timeout=10.0)` is WebView-only.
- Failure diagnostics are automatic on exception inside `with launch(...)`:
  the last UI snapshot and `app.log` tail are attached to `exc.__notes__`
  (pytest prints them in the failure report), and a failure screenshot is
  saved to `test-results/` by default (`screenshots_dir=` overrides,
  `screenshot_on_failure=False` disables). Child processes and temp discovery
  dirs are always cleaned up on exit.

## Backend: MockRuntime (no webview needed)

`pywing.testing.MockRuntime` drives the real `CommandRegistry` / `IpcRouter`
and async runtime without opening a native window or webview. It supports
sync and async `@command` handlers, validation errors, events, and plugins.

Use a `CommandRegistry` per test so handlers do not leak between tests.
`@command` registers into a **global** registry by default
(`pywing.commands.get_global_registry()`); either import a fresh registry
with `CommandRegistry()` and `registry.register("name", fn)` in tests, or
pass `app=...` / use the global registry deliberately (importing the entry
module registers its `@command` functions globally). Read
`pywing/commands.py` and `pywing/testing.py` if unsure.

Self-contained example:

```python
import pytest
from pywing.commands import CommandRegistry
from pywing.events import emit
from pywing.testing import InvokeError, MockRuntime

def greet(name: str = "world") -> str:
    return f"Hello, {name}!"

async def stream_greet(steps: int = 3) -> str:
    for i in range(1, steps + 1):
        emit("greet-progress", {"step": i})
    return f"streamed {steps}"

@pytest.fixture
def registry():
    reg = CommandRegistry()
    reg.register("greet", greet)
    reg.register("stream_greet", stream_greet)
    return reg

def test_greet_and_stream_events(registry):
    with MockRuntime(registry) as rt:
        assert rt.invoke("greet", {"name": "Ada"}) == "Hello, Ada!"
        assert rt.invoke("stream_greet", {"steps": 3}) == "streamed 3"
        assert [e["payload"]["step"] for e in rt.take_events("greet-progress")] == [1, 2, 3]

def test_invalid_arguments_raise_invoke_error(registry):
    with MockRuntime(registry) as rt:
        with pytest.raises(InvokeError):
            rt.invoke("greet", {"name": ["not", "a", "string"]})
```

Notes and gotchas:

- To test the app's real handlers from `src-pywing/main.py` (a hyphenated
  directory that is not a normal Python package), insert `src-pywing` into
  `sys.path` in a fixture and `import main` (or load it with
  `importlib.util.spec_from_file_location`). Importing the entry module runs
  its `@command` decorators into `get_global_registry()`; to avoid cross-test
  pollution, register the imported functions onto a fresh `CommandRegistry`
  per test.
- `rt.invoke(name, args)` returns the unwrapped result or raises
  `InvokeError` on failure; `rt.invoke_reply(name, args)` returns the full
  reply dict (`{"ok": ..., "result"/"error": ...}`) when asserting exact wire
  error payloads.
- `rt.events` records emitted event envelopes in order; filter with
  `rt.take_events("event-name")` or clear between steps with `rt.clear_events()`.
- `MockRuntime` runs `async def` handlers to completion via its async
  runtime, so tests of async commands stay synchronous test functions.
- Verify typed parameter conversion too: passing wire-compatible values
  (e.g. dicts for `@schema` / `TypedDict` parameters) exercises the real
  conversion path.

## Frontend: typed client with mocks

`@pywing/api/mocks` (export subpath `./mocks`) provides `mockInvoke` and
mock bridge helpers so frontend code can run outside a native window. When
testing modules that import generated `api`, note generated functions call
`invoke` from `@pywing/api` under the hood; configure the mock bridge or
inject dependencies rather than monkey-patching ES module exports. Check
`packages/api/src/mocks.ts` for exact exports in the installed
`@pywing/api` version.

## Checks before merge / release

Run with the project's environment:

1. `pytest -q` (or `uv run pytest -q`) for Python tests.
2. `pyw types --check` (or `pyw types --check --module <extra>` when commands
   span extra modules) so CI fails if `src/generated/pywing.ts` is stale.
3. `npm run typecheck` (scaffolded TS projects) to catch type drift between
   Python signatures and frontend callers.
4. `npm run build` when frontend bundling changed.

## Packaged verification (fastbuild)

A dev run can pass while a packaged build fails (missing dynamic imports,
`prune_stdlib` / `prune_pywin32` removing a module, missing resources). When
changing dependencies, plugins, packaging settings, or updater logic:

- Build a directory bundle for a fast check: `pyw build --bundle dir`
  (or `pyw build --bundle dir --skip-frontend` when `dist-frontend` is current; `ui = "native"` projects never need frontend assets).
- Launch the produced executable and confirm startup, a round-trip
  `@command` call, and plugin features actually work.
- For plugins with native/optional deps (e.g. `updater` needing
  `pywing[updater]`), run `pyw doctor --json` first and confirm the bundle
  includes third-party packages (`[build].include_packages` if they are
  imported dynamically).
