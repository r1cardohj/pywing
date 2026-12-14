// Behavior tests for the real bridge.js, run in a Node VM with a fake WebView2.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = fs.readFileSync(
  path.join(__dirname, "..", "..", "src", "pauri", "assets", "bridge.js"),
  "utf8"
);

function createBridge() {
  const handlers = [];
  const posted = [];
  const errors = [];
  const window = {
    chrome: {
      webview: {
        addEventListener: (type, handler) => {
          if (type === "message") handlers.push(handler);
        },
        postMessage: (raw) => posted.push(JSON.parse(raw)),
      },
    },
    dispatchEvent: () => {},
  };
  const context = vm.createContext({
    window,
    // Keep listener failures out of the test output.
    console: { error: (...args) => errors.push(args) },
    Event: class Event {
      constructor(type) {
        this.type = type;
      }
    },
    crypto: { randomUUID: () => `id-${posted.length}` },
  });
  vm.runInContext(source, context);
  return {
    pauri: window.pauri,
    posted,
    errors,
    receive: (data) => handlers.forEach((handler) => handler({ data })),
  };
}

async function main() {
  // listen() must be a real bridge API, not a proxied command call.
  {
    const bridge = createBridge();
    const seen = [];
    bridge.pauri.listen("progress", (event) => seen.push(event));
    assert.equal(bridge.posted.length, 0);

    bridge.receive({ event: "progress", payload: { step: 1 } });
    bridge.receive(JSON.stringify({ event: "progress", payload: { step: 2 } }));
    assert.equal(seen.length, 2);
    assert.equal(seen[0].event, "progress");
    assert.equal(seen[1].payload.step, 2);
  }

  // Unsubscribe is idempotent and stops delivery.
  {
    const bridge = createBridge();
    let count = 0;
    const unlisten = bridge.pauri.listen("tick", () => {
      count += 1;
    });
    bridge.receive({ event: "tick" });
    unlisten();
    unlisten();
    bridge.receive({ event: "tick" });
    assert.equal(count, 1);
  }

  // Events are scoped by name; unknown events are ignored.
  {
    const bridge = createBridge();
    let count = 0;
    bridge.pauri.listen("a", () => {
      count += 1;
    });
    bridge.receive({ event: "b" });
    bridge.receive({ event: "a" });
    assert.equal(count, 1);
  }

  // A throwing subscriber must not silence the others.
  {
    const bridge = createBridge();
    let count = 0;
    bridge.pauri.listen("tick", () => {
      throw new Error("boom");
    });
    bridge.pauri.listen("tick", () => {
      count += 1;
    });
    bridge.receive({ event: "tick" });
    assert.equal(count, 1);
    assert.equal(bridge.errors.length, 1);
  }

  // Awaiting listen() works too (Tauri-style call sites).
  {
    const bridge = createBridge();
    let count = 0;
    const unlisten = await bridge.pauri.listen("tick", () => {
      count += 1;
    });
    bridge.receive({ event: "tick" });
    unlisten();
    assert.equal(count, 1);
  }

  // invoke() replies still settle promises and never reach listeners.
  {
    const bridge = createBridge();
    let events = 0;
    bridge.pauri.listen("greet", () => {
      events += 1;
    });
    const promise = bridge.pauri.invoke("greet", { name: "world" });
    assert.equal(bridge.posted[0].cmd, "greet");
    bridge.receive({ id: bridge.posted[0].id, ok: true, result: "hi" });
    assert.equal(await promise, "hi");
    assert.equal(events, 0);

    const failing = bridge.pauri.invoke("greet", {});
    bridge.receive({ id: bridge.posted[1].id, ok: false, error: "nope" });
    await assert.rejects(failing, /nope/);
  }

  // Malformed input is rejected instead of becoming a command.
  {
    const bridge = createBridge();
    // Errors come from the VM realm, so match messages instead of prototypes.
    assert.throws(() => bridge.pauri.listen("tick", null), /must be a function/);
    assert.throws(() => bridge.pauri.listen("", () => {}), /non-empty string/);
  }

  console.log("bridge.js event tests passed");
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
