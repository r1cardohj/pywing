# Frontend mocks (`@pywing/api/mocks`)

English | [中文](/zh/frontend-mocks)

Use `@pywing/api/mocks` when you want to exercise frontend code that calls
`invoke` / `listen` **without** starting the desktop shell or Python backend
(unit tests, Storybook, static preview, etc.).

This is the frontend counterpart of Tauri’s `@tauri-apps/api/mocks` `mockIPC`,
named **`mockInvoke`** to match pywing’s `invoke` API.

## Quick start

```ts
import { afterEach, expect, test } from "vitest"; // or node:test
import { mockInvoke, uninstallMockInvoke } from "@pywing/api/mocks";
import { invoke, listen } from "@pywing/api";

afterEach(() => {
  uninstallMockInvoke(); // or clearMocks()
});

test("command", async () => {
  mockInvoke((cmd, args) => {
    if (cmd === "greet") {
      return `Hello, ${(args as { name: string }).name}!`;
    }
  });

  await expect(invoke("greet", { name: "Ada" })).resolves.toBe("Hello, Ada!");
});

test("streamed events", async () => {
  const steps: number[] = [];
  mockInvoke(async (cmd, _args, { emit }) => {
    if (cmd === "stream_greet") {
      emit("greet-progress", { step: 1 });
      emit("greet-progress", { step: 2 });
      return "done";
    }
  });

  const off = listen<{ step: number }>("greet-progress", ({ payload }) => {
    steps.push(payload.step);
  });
  await expect(invoke("stream_greet")).resolves.toBe("done");
  off();
  expect(steps).toEqual([1, 2]);
});
```

## API

| Export | Role |
| --- | --- |
| `mockInvoke(handler, options?)` | Install a fake `window.pywing` and route `invoke` through `handler` |
| `installMockInvoke(...)` | Same as `mockInvoke` |
| `uninstallMockInvoke()` | Remove the mock bridge |
| `clearMocks()` | Alias for `uninstallMockInvoke` |

`handler(cmd, args, { emit })` may return a value or a `Promise`. Use `emit`
(or the returned handle’s `emit`) to push events to `listen` subscribers while
a command runs — the same pattern as Python `emit` during `stream_*` commands.

Window and plugin helpers (`getCurrentWindow()`, `plugins.dialogs`, …) go
through the same mock: they call the real bridge’s `window_*` /
`plugin:name|command` names, so one handler covers them.

Pass `{ shouldMockEvents: false }` only if you want invoke-only mocks and no
`listen` / `emit`.

## Example

The hello demo ships an app-style test that mocks the same commands as
`src-pywing/main.py`:

```bash
cd examples/hello
npm install
npm test
```

See `examples/hello/test/mock-invoke.test.mjs`.

## Notes

- The mock bridge includes matching package and bridge-protocol version metadata,
  so normal application code passes the same compatibility checks as the real shell.
  Tests may alter `window.pywing.runtime` to simulate a version mismatch.
- Always uninstall between tests when the runner reuses the same `globalThis.window`.
- For headless **Python** host tests (no WebView), see `pywing.testing.MockRuntime`
  instead — that mocks the backend, not `@pywing/api`.
