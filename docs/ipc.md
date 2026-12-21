# Commands, events, and errors

English | [中文](/zh/ipc)

This page documents the stable IPC surface: Python commands, frontend
`invoke` / `listen`, events, and errors. Stability labels follow the
[0.1 API stability contract](/api-stability).

The application template uses only this public surface: `@command`, `emit`,
`invoke`, `listen`, and `whenBridgeReady`.

## Commands

Register a handler with `@command`. Sync and `async def` functions both work.
The command name defaults to the function name; `@command(name="...")`
overrides it.

```python
from pywing import command, emit

@command
def greet(name: str = "world") -> str:
    return f"Hello, {name}!"

@command
async def stream_greet(name: str = "world", steps: int = 5) -> str:
    for step in range(1, steps + 1):
        emit("greet-progress", {"step": step, "total": steps, "name": name})
    return f"Hello, {name}!"
```

Frontend arguments are a JSON object. Keys bind to Python parameter names.
Pass every required argument by name. Do not rely on extra keys, positional
arrays, or implicit conversion of a whole object into one parameter; those
current-runtime fallbacks are not part of the 0.1 contract.

Return values must be JSON-serializable (`null`, booleans, numbers, strings,
arrays, and objects with string keys). Application command names are non-empty
strings. `plugin:`, `window_*`, and `__pywing_*` are reserved.

Call a command from the frontend:

```ts
import { invoke, whenBridgeReady } from "@pywing/api";

await whenBridgeReady();
const message = await invoke<string>("greet", { name: "Ada" });
```

`invoke(cmd, args?)` resolves with the command result. Plugin commands use
`plugin:<plugin-name>|<command-name>`; see the [plugin API](/plugin-api).

`CommandRegistry.register()`, `get()`, and `names()` are stable for tests and
advanced assembly. `get_global_registry()`, `prepare_command()`,
`call_command()`, and `run_command()` are internal.

## Events

`emit()` pushes a named event to frontend listeners. It is the outbound
counterpart of `invoke()`.

```python
from pywing import emit

emit("greet-progress", {"step": 1, "total": 5})
# emit(event, payload=None, *, window=None) -> bool
```

```ts
import { listen } from "@pywing/api";

const unlisten = listen<{ step: number; total: number }>(
  "greet-progress",
  ({ payload }) => {
    console.log(payload.step, payload.total);
  }
);
unlisten();
```

Rules:

- Event names are non-empty strings. Names beginning with `pywing-` are
  reserved.
- Delivery is best-effort and not persisted or replayed.
- `emit()` returns `False` when no host is attached or delivery fails.
- `window=` targets one window id; the default broadcasts to every open window.
- `listen()` returns an idempotent unsubscribe function.
- Cross-thread global ordering is not guaranteed.
- The `hwnd=` alias is not part of the stable contract.

Keep payloads JSON-serializable. Current hosts may stringify unknown objects;
that fallback is not a 0.1 contract.

`PywingEvent<T>` is `{ event: string; payload: T }`. `Unlisten` is `() => void`.

## Bridge readiness and versions

```ts
import {
  invoke,
  isBridgeAvailable,
  whenBridgeReady,
  InvokeError,
} from "@pywing/api";

if (!isBridgeAvailable()) {
  // Plain browser preview, or the bridge is not injected yet.
}

try {
  await whenBridgeReady();
  await invoke("greet", { name: "Ada" });
} catch (error) {
  if (error instanceof InvokeError) {
    console.error(error.code, error.message, error.details);
  }
}
```

`whenBridgeReady(timeoutMs = 5000)` resolves when a compatible bridge exists.
It rejects with `InvokeError` on timeout, version mismatch, or an unsupported
environment.

The Python package and `@pywing/api` are released in lockstep. Normalized
package versions must match, and the bridge protocol version must be supported.
Compatibility is checked before the first command is sent.

No-bundler pages may use `window.pywing.invoke`, `listen`, and `plugin`. The
raw `PywingBridge` object is internal.

## Errors

`InvokeError` is the stable frontend error type:

```ts
class InvokeError extends Error {
  code: string;
  details?: unknown;
}
```

Codes that `@pywing/api` already raises:

| Code | Meaning |
| --- | --- |
| `bridge_unavailable` | The page is not running inside pywing, or the bridge is missing |
| `version_mismatch` | Package or protocol versions are incompatible, missing, or invalid. `details` includes actual and expected values |
| `timeout` | The bridge did not become ready in time. This is not a version mismatch |

The 0.1 contract also names `command_not_found`, `invalid_arguments`,
`not_supported`, and `internal_error`. On the current `0.0.x` runtime, a
failed Python command still rejects `invoke()` with a generic `Error` whose
message is the backend exception text. Do not parse that text. Production
IPC replies omit Python tracebacks; `traceback` is included only when
`App(debug=True)`. See [Security](/security) for the WebView trust boundary.

`NotSupportedError` is the Python exception for a missing platform capability.
When a command raises it, the frontend currently sees a rejected promise with
that message.

## JSON data model

| Direction | Shape |
| --- | --- |
| `invoke` args | Object keyed by parameter name |
| Command result | JSON value |
| Event payload | JSON value, default `null` |
| Window geometry | Objects with integer `x` / `y` / `width` / `height` |

## Testing without a window

Python:

```python
from pywing.commands import CommandRegistry
from pywing.testing import MockRuntime

registry = CommandRegistry()
registry.register("greet", lambda name="world": f"Hello, {name}!")

with MockRuntime(registry) as runtime:
    assert runtime.invoke("greet", {"name": "Ada"}) == "Hello, Ada!"
```

Stable `MockRuntime` APIs: context manager, `invoke()`, `events`,
`take_events()`, `clear_events()`, `listen()`, and `InvokeError`. Raw IPC
envelopes are experimental or internal.

Frontend tests can use [`mockInvoke`](/frontend-mocks) from `@pywing/api/mocks`.
