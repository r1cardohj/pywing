/**
 * Example app-author test: exercise hello command wrappers with
 * `mockInvoke` from `@pywing/api/mocks` — no desktop shell, no Python.
 */
import assert from "node:assert/strict";
import test, { afterEach } from "node:test";

import { mockInvoke, uninstallMockInvoke } from "@pywing/api/mocks";
import {
  greet,
  quitApp,
  slowGreet,
  streamGreet,
} from "../src/commands.js";

afterEach(() => {
  uninstallMockInvoke();
});

/** Stand-in for the hello `src-pywing/main.py` commands. */
function installHelloBackend() {
  return mockInvoke(async (cmd, args, { emit }) => {
    switch (cmd) {
      case "greet":
        return `Hello, ${args?.name ?? "world"}! (from Python)`;
      case "slow_greet": {
        const delay = Math.max(0, Number(args?.delay_ms ?? 0));
        if (delay) {
          await new Promise((resolve) => setTimeout(resolve, Math.min(delay, 5)));
        }
        return `Hello, ${args?.name ?? "world"}! (async, ${args?.delay_ms}ms)`;
      }
      case "stream_greet": {
        const name = args?.name ?? "world";
        const steps = Math.max(1, Number(args?.steps ?? 5));
        for (let step = 1; step <= steps; step += 1) {
          emit("greet-progress", { step, total: steps, name });
        }
        return `Hello, ${name}! (streamed ${steps} events)`;
      }
      case "quit_app":
        return "ok";
      default:
        throw new Error(`unexpected command: ${cmd}`);
    }
  });
}

test("greet uses mockInvoke like the real hello backend", async () => {
  installHelloBackend();
  assert.equal(await greet("Ada"), "Hello, Ada! (from Python)");
});

test("slowGreet resolves through the mocked async command", async () => {
  installHelloBackend();
  assert.equal(
    await slowGreet("Ada", 1),
    "Hello, Ada! (async, 1ms)"
  );
});

test("streamGreet receives streamed greet-progress events", async () => {
  installHelloBackend();
  const progress = [];
  const result = await streamGreet("Ada", 3, (payload) => progress.push(payload));
  assert.equal(result, "Hello, Ada! (streamed 3 events)");
  assert.deepEqual(progress, [
    { step: 1, total: 3, name: "Ada" },
    { step: 2, total: 3, name: "Ada" },
    { step: 3, total: 3, name: "Ada" },
  ]);
});

test("quitApp is intercepted by the mock handler", async () => {
  installHelloBackend();
  assert.equal(await quitApp(), "ok");
});
