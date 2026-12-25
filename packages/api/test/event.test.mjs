import assert from "node:assert/strict";
import test, { afterEach } from "node:test";

import { event } from "../dist/index.js";
import { PYWING_API_VERSION } from "../dist/version.js";

afterEach(() => {
  delete globalThis.window;
});

function installEventBridge() {
  const handlers = new Map();
  const unlistenCalls = [];
  globalThis.window = {
    pywing: {
      runtime: { pywingVersion: PYWING_API_VERSION, protocolVersion: 1 },
      listen(name, cb) {
        if (!handlers.has(name)) handlers.set(name, new Set());
        handlers.get(name).add(cb);
        let active = true;
        return () => {
          if (!active) return;
          active = false;
          unlistenCalls.push(name);
          handlers.get(name)?.delete(cb);
        };
      },
    },
  };
  function fire(name, payload) {
    for (const cb of [...(handlers.get(name) ?? [])]) {
      cb({ event: name, payload });
    }
  }
  return { handlers, unlistenCalls, fire };
}

test("typed event on passes payload directly and supports unlisten", () => {
  const bridge = installEventBridge();
  const h = event("progress");
  assert.equal(h.name, "progress");

  const seen = [];
  const off = h.on((p) => seen.push(p));
  bridge.fire("progress", { done: 1, total: 3 });
  assert.deepEqual(seen, [{ done: 1, total: 3 }]);

  off();
  off();
  bridge.fire("progress", { done: 2, total: 3 });
  assert.equal(seen.length, 1);
  assert.equal(bridge.unlistenCalls.length, 1);
});

test("typed event once fires at most once and can be unsubscribed early", () => {
  const bridge = installEventBridge();
  const h = event("once-test");

  const first = [];
  const offFirst = h.once((p) => first.push(p));
  bridge.fire("once-test", "a");
  bridge.fire("once-test", "b");
  bridge.fire("once-test", "c");
  assert.deepEqual(first, ["a"]);
  assert.ok(bridge.unlistenCalls.includes("once-test"));
  assert.equal(typeof offFirst, "function");
  offFirst();

  const early = [];
  const cancelEarly = h.once((p) => early.push(p));
  cancelEarly();
  bridge.fire("once-test", "never");
  assert.deepEqual(early, []);
});

test("typed event validates names and handlers", () => {
  assert.throws(() => event(""), TypeError);
  installEventBridge();
  const h = event("x");
  assert.throws(() => h.on(null), TypeError);
  assert.throws(() => h.once(123), TypeError);

  delete globalThis.window;
  assert.throws(() => h.on(() => {}));
});

test("typed event works with mockInvoke handle.emit", async () => {
  const { mockInvoke, uninstallMockInvoke } = await import("../dist/mocks.js");
  try {
    const handle = mockInvoke(async (cmd) => {
      if (cmd === "start") {
        handle.emit("task-progress", { done: 5, total: 10 });
        return true;
      }
      return false;
    });
    const seen = [];
    const off = event("task-progress").on((p) => seen.push(p.done));
    const { invoke } = await import("../dist/core.js");
    assert.equal(await invoke("start"), true);
    off();
    assert.deepEqual(seen, [5]);
  } finally {
    uninstallMockInvoke();
  }
});
