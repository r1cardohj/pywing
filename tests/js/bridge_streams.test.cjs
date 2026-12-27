const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const packageVersion = require(path.join(
  __dirname, "..", "..", "packages", "api", "package.json"
)).version;

const source = fs.readFileSync(
  path.join(__dirname, "..", "..", "src", "pywing", "assets", "bridge.js"),
  "utf8"
)
  .replaceAll("__PYWING_VERSION__", packageVersion)
  .replaceAll("__PYWING_PROTOCOL_VERSION__", "1");

function createBridge() {
  const handlers = [];
  const posted = [];
  const windowListeners = new Map();
  const window = {
    dispatchEvent: () => true,
    addEventListener(type, cb) {
      if (!windowListeners.has(type)) windowListeners.set(type, new Set());
      windowListeners.get(type).add(cb);
    },
    chrome: {
      webview: {
        addEventListener: (type, cb) => {
          if (type === "message") handlers.push(cb);
        },
        postMessage: (raw) => posted.push(JSON.parse(raw)),
      },
    },
  };
  const context = vm.createContext({
    window,
    console: { error: () => {} },
    Event: class Event { constructor(type) { this.type = type; } },
    crypto: { randomUUID: (() => { let i = 0; return () => `stream-${++i}`; })() },
  });
  vm.runInContext(source, context);
  return {
    pywing: window.pywing,
    posted,
    receive: (message) => handlers.forEach((cb) => cb({ data: message })),
    emitWindow(type) {
      for (const cb of windowListeners.get(type) || []) cb({ type });
    },
  };
}

async function main() {
  {
    const bridge = createBridge();
    const ac = new AbortController();
    const reason = new Error("user stopped");
    const pending = bridge.pywing.invoke("slow", { x: 1 }, { signal: ac.signal });
    assert.equal(bridge.posted.length, 1);
    const id = bridge.posted[0].id;
    ac.abort(reason);
    await assert.rejects(pending, (err) => err === reason);
    assert.deepEqual(bridge.posted[1], { type: "pywing.cancel", id });
    bridge.receive({ id, ok: true, result: "too late" });

    const already = new AbortController();
    already.abort(reason);
    await assert.rejects(
      bridge.pywing.invoke("slow", {}, { signal: already.signal }),
      (err) => err === reason
    );
    assert.equal(bridge.posted.length, 2);
  }

  {
    const bridge = createBridge();
    const stream = bridge.pywing.invokeStream("tokens", { n: 3 });
    const start = bridge.posted[0];
    assert.equal(start.stream, true);
    assert.equal(start.stream_credits, 32);
    bridge.receive({ type: "pywing.stream", id: start.id, event: "next", value: "a" });
    bridge.receive({ type: "pywing.stream", id: start.id, event: "next", value: "b" });
    bridge.receive({ type: "pywing.stream", id: start.id, event: "end" });
    const seen = [];
    for await (const item of stream) seen.push(item);
    assert.deepEqual(seen, ["a", "b"]);
    const credits = bridge.posted.filter((m) => m.type === "pywing.stream.credit");
    assert.equal(credits.length, 2);
    assert.deepEqual(credits.map((m) => m.count), [1, 1]);
  }

  {
    const bridge = createBridge();
    const stream = bridge.pywing.invokeStream("forever");
    const id = bridge.posted[0].id;
    bridge.receive({ type: "pywing.stream", id, event: "next", value: 1 });
    bridge.receive({ type: "pywing.stream", id, event: "next", value: 2 });
    const seen = [];
    for await (const item of stream) {
      seen.push(item);
      if (item === 1) break;
    }
    assert.deepEqual(seen, [1]);
    assert.deepEqual(bridge.posted.find((m) => m.type === "pywing.cancel"), {
      type: "pywing.cancel",
      id,
    });
  }

  {
    const bridge = createBridge();
    const ac = new AbortController();
    const stream = bridge.pywing.invokeStream("slow-stream", {}, { signal: ac.signal });
    const id = bridge.posted[0].id;
    const nextPromise = stream[Symbol.asyncIterator]().next();
    ac.abort();
    await assert.rejects(nextPromise, (err) => err.name === "AbortError");
    assert(bridge.posted.some((m) => m.type === "pywing.cancel" && m.id === id));
  }

  {
    const bridge = createBridge();
    const stream = bridge.pywing.invokeStream("bad-stream");
    const id = bridge.posted[0].id;
    bridge.receive({
      type: "pywing.stream",
      id,
      event: "error",
      error: "bad arguments",
      code: "validation_error",
      details: { issues: [{ path: ["x"] }] },
    });
    await assert.rejects(
      stream[Symbol.asyncIterator]().next(),
      (err) => err.code === "validation_error" && err.details.issues.length === 1
    );
  }

  {
    const bridge = createBridge();
    const stream = bridge.pywing.invokeStream("page");
    const id = bridge.posted[0].id;
    const pageInvoke = bridge.pywing.invoke("also-page");
    bridge.emitWindow("pagehide");
    const cancels = bridge.posted.filter((m) => m.type === "pywing.cancel");
    assert(cancels.some((m) => m.id === id));
    await assert.rejects(pageInvoke, /navigating away/);
    await assert.rejects(stream[Symbol.asyncIterator]().next(), /navigating away/);
  }
}

main().catch((err) => {
  console.error(err);
  process.exitCode = 1;
});
