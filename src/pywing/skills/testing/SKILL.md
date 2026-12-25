---
name: testing
description: Test a pywing app - headless Python command/event tests with pywing.testing.MockRuntime and pytest, frontend tests with @pywing/api/mocks (mockInvoke), type/codegen checks in CI, and manual/packaged verification of pywing apps.
---

# Testing pywing apps

Prefer headless tests for Python command logic, validation, and emitted
events; reserve launching a real window for smoke checks or packaged builds.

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
  (e.g. dicts for `BaseModel` / `TypedDict` parameters) exercises the real
  validation path.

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
  (or `pyw build --bundle dir --skip-frontend` when `dist-frontend` is current).
- Launch the produced executable and confirm startup, a round-trip
  `@command` call, and plugin features actually work.
- For plugins with native/optional deps (e.g. `updater` needing
  `pywing[updater]`), run `pyw doctor --json` first and confirm the bundle
  includes third-party packages (`[build].include_packages` if they are
  imported dynamically).
