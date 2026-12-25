import assert from "node:assert/strict";
import test, { afterEach } from "node:test";

import { invoke, invokeStream, InvokeError } from "../dist/index.js";
import { mockInvoke, uninstallMockInvoke } from "../dist/mocks.js";
import { BRIDGE_PROTOCOL_VERSION, PYWING_API_VERSION } from "../dist/version.js";

afterEach(() => {
  uninstallMockInvoke();
  delete globalThis.window;
});

function installBridge(overrides = {}) {
  globalThis.window = {
    pywing: {
      runtime: { pywingVersion: PYWING_API_VERSION, protocolVersion: BRIDGE_PROTOCOL_VERSION },
      invoke: () => Promise.resolve(undefined),
      invokeStream: () => ({ async *[Symbol.asyncIterator]() {} }),
      listen: () => () => {},
      ...overrides,
    },
  };
}

test("invoke forwards InvokeOptions and normalizes coded stream errors", async () => {
  const signal = new AbortController().signal;
  let received;
  installBridge({
    invoke: (cmd, args, options) => {
      received = { cmd, args, options };
      return Promise.resolve(3);
    },
    invokeStream: () => ({
      async *[Symbol.asyncIterator]() {
        throw Object.assign(new Error("invalid item"), { code: "response_validation_error" });
      },
    }),
  });
  assert.equal(await invoke("add", { a: 1 }, { signal }), 3);
  assert.deepEqual(received, { cmd: "add", args: { a: 1 }, options: { signal } });
  await assert.rejects(async () => {
    for await (const _ of invokeStream("bad")) void _;
  }, (err) => err instanceof InvokeError && err.code === "response_validation_error");
});

test("mockInvoke supports async generator streams and closes on early break", async () => {
  let closed = false;
  mockInvoke((cmd, args) => {
    if (cmd === "count") {
      return (async function* () {
        try {
          for (let i = 0; i < (args?.count ?? 5); i++) yield i;
        } finally {
          closed = true;
        }
      })();
    }
    throw new Error("unexpected command");
  });

  const seen = [];
  for await (const item of invokeStream("count", { count: 10 })) {
    seen.push(item);
    if (item === 1) break;
  }
  assert.deepEqual(seen, [0, 1]);
  assert.equal(closed, true);
});

test("mockInvoke exposes signal and rejects pending work on abort", async () => {
  let helperSignal;
  mockInvoke((_cmd, _args, helpers) => {
    helperSignal = helpers.signal;
    return new Promise(() => {});
  });
  const ac = new AbortController();
  const pending = invoke("never", {}, { signal: ac.signal });
  await new Promise((resolve) => setTimeout(resolve, 5));
  ac.abort();
  await assert.rejects(pending, (err) => err.name === "AbortError");
  assert.equal(helperSignal.aborted, true);
});
