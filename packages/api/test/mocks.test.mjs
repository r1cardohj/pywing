import assert from "node:assert/strict";
import test, { afterEach } from "node:test";

import {
  getCurrentWindow,
  invoke,
  isBridgeAvailable,
  listen,
  openWindow,
  plugin,
  plugins,
} from "../dist/index.js";
import {
  clearMocks,
  installMockInvoke,
  mockInvoke,
  uninstallMockInvoke,
} from "../dist/mocks.js";
import { BRIDGE_PROTOCOL_VERSION, PYWING_API_VERSION } from "../dist/version.js";

afterEach(() => {
  uninstallMockInvoke();
  delete globalThis.window;
});

test("mockInvoke installs a bridge and intercepts invoke", async () => {
  mockInvoke((cmd, args) => {
    if (cmd === "greet") {
      return `Hello, ${args.name}!`;
    }
    throw new Error(`unexpected command: ${cmd}`);
  });

  assert.equal(isBridgeAvailable(), true);
  assert.deepEqual(globalThis.window.pywing.runtime, {
    pywingVersion: PYWING_API_VERSION,
    protocolVersion: BRIDGE_PROTOCOL_VERSION,
  });
  assert.equal(await invoke("greet", { name: "Ada" }), "Hello, Ada!");
});

test("installMockInvoke is an alias for mockInvoke", async () => {
  const handle = installMockInvoke((cmd) => cmd.toUpperCase());
  assert.equal(await invoke("ping"), "PING");
  handle.uninstall();
  assert.equal(isBridgeAvailable(), false);
});

test("mock invoke handler may return a Promise", async () => {
  mockInvoke(async (cmd) => {
    if (cmd === "slow") {
      await Promise.resolve();
      return 42;
    }
  });
  assert.equal(await invoke("slow"), 42);
});

test("rejected handler errors surface through invoke", async () => {
  mockInvoke(() => {
    throw new Error("nope");
  });
  await assert.rejects(invoke("x"), /nope/);
});

test("listen and emit support streamed progress events", async () => {
  const seen = [];
  mockInvoke(async (cmd, args, { emit }) => {
    if (cmd === "stream_greet") {
      const steps = Number(args?.steps ?? 0);
      for (let step = 1; step <= steps; step += 1) {
        emit("greet-progress", { step });
      }
      return `streamed ${args?.name}`;
    }
  });

  const off = listen("greet-progress", ({ payload }) => seen.push(payload));
  assert.equal(
    await invoke("stream_greet", { name: "Ada", steps: 3 }),
    "streamed Ada"
  );
  off();
  assert.deepEqual(seen, [{ step: 1 }, { step: 2 }, { step: 3 }]);
});

test("handle.emit reaches listen subscribers", async () => {
  const handle = mockInvoke(() => undefined);
  const seen = [];
  const off = listen("tick", ({ payload }) => seen.push(payload));
  handle.emit("tick", { n: 1 });
  handle.emit("tick", { n: 2 });
  off();
  handle.emit("tick", { n: 3 });
  assert.deepEqual(seen, [{ n: 1 }, { n: 2 }]);
});

test("unlisten is idempotent", () => {
  const handle = mockInvoke(() => undefined);
  const seen = [];
  const off = listen("x", ({ payload }) => seen.push(payload));
  off();
  off();
  handle.emit("x", 1);
  assert.deepEqual(seen, []);
});

test("shouldMockEvents: false disables listen and emit helpers", async () => {
  const handle = mockInvoke(() => "ok", { shouldMockEvents: false });
  assert.equal(await invoke("any"), "ok");
  assert.throws(() => listen("x", () => {}), /mock events are disabled/);
  assert.throws(() => handle.emit("x"), /mock events are disabled/);
});

test("window helpers route through mocked invoke command names", async () => {
  const calls = [];
  mockInvoke((cmd, args) => {
    calls.push({ cmd, args });
    if (cmd === "window_get_label") return "main";
    if (cmd === "window_set_title") return "ok";
    if (cmd === "window_open") return 7;
    return undefined;
  });

  const win = getCurrentWindow();
  assert.equal(await win.getLabel(), "main");
  await win.setTitle("Settings");
  assert.equal(await openWindow({ title: "Second" }), 7);
  await win.close({ force: true });
  await win.close();

  assert.equal(calls[0].cmd, "window_get_label");
  assert.equal(calls[0].args.window, "__self__");
  assert.equal(calls[1].cmd, "window_set_title");
  assert.deepEqual(calls[1].args, { title: "Settings", window: "__self__" });
  assert.equal(calls[2].cmd, "window_open");
  assert.deepEqual(calls[3].args, { force: true, window: "__self__" });
  assert.deepEqual(calls[4].args, { force: false, window: "__self__" });
});

test("plugin helpers route through mocked plugin:*|* commands", async () => {
  mockInvoke((cmd, args) => {
    if (cmd === "__pywing_plugins") return ["dialogs", "my_tool"];
    if (cmd === "plugin:dialogs|open_file") return "/tmp/a.txt";
    if (cmd === "plugin:clipboard|read_text") return "clip";
    if (cmd === "plugin:my_tool|ping") return `pong:${args?.value}`;
    throw new Error(`unexpected: ${cmd}`);
  });

  assert.deepEqual(await plugins.list(), ["dialogs", "my_tool"]);
  assert.equal(await plugins.isAvailable("dialogs"), true);
  assert.equal(await plugins.dialogs.openFile({ title: "Pick" }), "/tmp/a.txt");
  assert.equal(await plugins.clipboard.readText(), "clip");
  assert.equal(await plugin("my_tool").ping({ value: "hi" }), "pong:hi");
});

test("uninstallMockInvoke and clearMocks remove the bridge", async () => {
  mockInvoke(() => "x");
  assert.equal(isBridgeAvailable(), true);
  uninstallMockInvoke();
  assert.equal(isBridgeAvailable(), false);

  mockInvoke(() => "y");
  clearMocks();
  assert.equal(isBridgeAvailable(), false);
  await assert.rejects(invoke("y"), /bridge is not available/);
});

test("reinstalling replaces the previous mock", async () => {
  mockInvoke(() => "first");
  mockInvoke(() => "second");
  assert.equal(await invoke("any"), "second");
});

test("mockInvoke requires a function handler", () => {
  assert.throws(() => mockInvoke(null), /must be a function/);
});
