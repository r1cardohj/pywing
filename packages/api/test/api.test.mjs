import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test, { afterEach } from "node:test";
import { fileURLToPath } from "node:url";
import vm from "node:vm";

import {
  clipboard,
  dialogs,
  getCurrentWindow,
  globalShortcut,
  invoke,
  InvokeError,
  isBridgeAvailable,
  isPluginAvailable,
  listen,
  listPlugins,
  listWindows,
  notifications,
  openWindow,
  plugin,
  plugins,
  whenBridgeReady,
} from "../dist/index.js";
import {
  BRIDGE_PROTOCOL_VERSION,
  normalizePackageVersion,
  PYWING_API_VERSION,
} from "../dist/version.js";

const __dirname = path.dirname(fileURLToPath(import.meta.url));

afterEach(() => {
  delete globalThis.window;
});

function makeHost(bridge) {
  const listeners = new Map();
  return {
    pywing: bridge,
    addEventListener(type, handler) {
      const set = listeners.get(type) ?? new Set();
      set.add(handler);
      listeners.set(type, set);
    },
    removeEventListener(type, handler) {
      listeners.get(type)?.delete(handler);
    },
    dispatchEvent(event) {
      for (const handler of Array.from(listeners.get(event.type) ?? [])) {
        handler(event);
      }
      return true;
    },
  };
}

function installMockBridge() {
  const calls = [];
  const record = (name, result) => (...args) => {
    calls.push({ name, args });
    return Promise.resolve(
      typeof result === "function" ? result(...args) : result
    );
  };
  const windowApi = new Proxy(
    {},
    {
      get(_target, prop) {
        if (prop === "then") return undefined;
        const name = String(prop);
        const results = {
          getInfo: {
            id: 1,
            label: "main",
            title: "Demo",
            bounds: { x: 1, y: 2, width: 800, height: 600 },
            visible: true,
            focused: true,
            minimized: false,
            maximized: false,
            fullscreen: false,
            decorations: true,
            resizable: true,
            always_on_top: false,
            theme: "system",
            min_size: { width: 0, height: 0 },
            max_size: { width: 0, height: 0 },
            icon: null,
          },
          getLabel: "main",
          getTitle: "Demo",
          getBounds: { x: 1, y: 2, width: 800, height: 600 },
          getPosition: { x: 1, y: 2 },
          getSize: { width: 800, height: 600 },
          getMinSize: { width: 0, height: 0 },
          getMaxSize: { width: 0, height: 0 },
          getTheme: "system",
          isMinimized: false,
          isMaximized: false,
          isFullscreen: false,
          hasDecorations: true,
          isResizable: true,
          isAlwaysOnTop: false,
          isFocused: true,
          isVisible: true,
          currentMonitor: null,
          primaryMonitor: null,
          availableMonitors: [],
          open: 2,
          list: [],
        };
        return record(
          `window.${name}`,
          Object.prototype.hasOwnProperty.call(results, name) ? results[name] : undefined
        );
      },
    }
  );
  const pluginsApi = {
    list: record("plugins.list", ["dialogs"]),
    isAvailable: record("plugins.isAvailable", (name) => name === "dialogs"),
    dialogs: new Proxy(
      {},
      {
        get(_target, prop) {
          if (prop === "then") return undefined;
          const name = String(prop);
          const results = {
            openFile: "/tmp/a.txt",
            openFiles: ["/tmp/a.txt"],
            saveFile: "/tmp/b.txt",
            pickDirectory: "/tmp",
          };
          return record(`plugins.dialogs.${name}`, results[name]);
        },
      }
    ),
    clipboard: new Proxy(
      {},
      {
        get(_target, prop) {
          if (prop === "then") return undefined;
          const name = String(prop);
          return record(`plugins.clipboard.${name}`, name === "readText" ? "hi" : undefined);
        },
      }
    ),
    notifications: new Proxy(
      {},
      {
        get(_target, prop) {
          if (prop === "then") return undefined;
          return record(`plugins.notifications.${String(prop)}`, undefined);
        },
      }
    ),
    globalShortcut: {
      register: record("plugins.globalShortcut.register", undefined),
      unregister: record("plugins.globalShortcut.unregister", undefined),
      unregisterAll: record("plugins.globalShortcut.unregisterAll", undefined),
      isRegistered: record("plugins.globalShortcut.isRegistered", true),
    },
  };
  const bridge = {
    invoke: record("invoke", (cmd, args) => ({ cmd, args })),
    listen: (event, handler) => {
      calls.push({ name: "listen", args: [event] });
      return () => calls.push({ name: "unlisten", args: [event] });
    },
    window: windowApi,
    plugins: pluginsApi,
    plugin: (name) => ({
      isAvailable: () => record("bridge.plugin.isAvailable", true)(),
      ping: (args) => record(`plugin:${name}|ping`, "pong")(args),
    }),
    runtime: {
      pywingVersion: PYWING_API_VERSION,
      protocolVersion: BRIDGE_PROTOCOL_VERSION,
    },
  };
  const host = makeHost(bridge);
  globalThis.window = host;
  return { bridge, host, calls };
}

test("invoke delegates to the injected bridge", async () => {
  const { calls } = installMockBridge();
  const result = await invoke("greet", { name: "Ada" });
  assert.deepEqual(result, { cmd: "greet", args: { name: "Ada" } });
  assert.deepEqual(calls[0], { name: "invoke", args: ["greet", { name: "Ada" }] });
});

test("invoke converts bridge errors carrying code and details into InvokeError", async () => {
  const { bridge } = installMockBridge();
  bridge.invoke = () =>
    Promise.reject(
      Object.assign(new Error("invalid command arguments"), {
        code: "validation_error",
        details: { issues: [{ path: ["req"], message: "bad" }] },
      })
    );
  await assert.rejects(invoke("move_file"), (error) => {
    assert.ok(error instanceof InvokeError);
    assert.equal(error.code, "validation_error");
    assert.deepEqual(error.details, { issues: [{ path: ["req"], message: "bad" }] });
    return true;
  });
});

test("invoke rejects when the bridge is unavailable", async () => {
  globalThis.window = {};
  assert.equal(isBridgeAvailable(), false);
  await assert.rejects(invoke("greet"), (error) => {
    assert.ok(error instanceof InvokeError);
    assert.equal(error.code, "bridge_unavailable");
    assert.match(error.message, /bridge is not available/);
    return true;
  });
});

test("invoke rejects package mismatch before delegating any command", async () => {
  const { bridge, calls } = installMockBridge();
  bridge.runtime.pywingVersion = "0.0.7";
  await assert.rejects(invoke("greet"), (error) => {
    assert.ok(error instanceof InvokeError);
    assert.equal(error.code, "version_mismatch");
    assert.equal(error.details.reason, "package_mismatch");
    assert.match(error.message, /0\.0\.7/);
    assert.match(error.message, /matching versions/);
    return true;
  });
  assert.equal(calls.length, 0);
});

test("invoke rejects protocol mismatch before delegating any command", async () => {
  const { bridge, calls } = installMockBridge();
  bridge.runtime.protocolVersion = BRIDGE_PROTOCOL_VERSION + 1;
  await assert.rejects(invoke("greet"), (error) => {
    assert.ok(error instanceof InvokeError);
    assert.equal(error.code, "version_mismatch");
    assert.equal(error.details.reason, "protocol_mismatch");
    assert.match(error.message, /protocol mismatch/);
    return true;
  });
  assert.equal(calls.length, 0);
});

test("invoke fails safely on missing or invalid version metadata", async () => {
  const invalidRuntimes = [
    undefined,
    {},
    { protocolVersion: BRIDGE_PROTOCOL_VERSION },
    { protocolVersion: "1", pywingVersion: PYWING_API_VERSION },
    { protocolVersion: BRIDGE_PROTOCOL_VERSION, pywingVersion: "not-a-version" },
  ];
  for (const runtime of invalidRuntimes) {
    const { bridge, calls } = installMockBridge();
    bridge.runtime = runtime;
    await assert.rejects(invoke("greet"), (error) => {
      assert.ok(error instanceof InvokeError);
      assert.equal(error.code, "version_mismatch");
      assert.match(error.details.reason, /^invalid_/);
      return true;
    });
    assert.equal(calls.length, 0);
  }
});

test("package version stays synchronized with package.json", () => {
  const pkg = JSON.parse(
    fs.readFileSync(path.resolve(__dirname, "../package.json"), "utf8")
  );
  assert.equal(PYWING_API_VERSION, pkg.version);
});

test("PEP 440 and npm prerelease versions compare equally", () => {
  assert.equal(normalizePackageVersion("0.1.0"), "0.1.0");
  assert.equal(normalizePackageVersion("0.1.0rc1"), "0.1.0-rc.1");
  assert.equal(normalizePackageVersion("0.1.0-rc.1"), "0.1.0-rc.1");
  assert.equal(normalizePackageVersion("0.1.0b2"), "0.1.0-b.2");
  assert.equal(normalizePackageVersion("0.1.0-beta.2"), "0.1.0-b.2");
  assert.equal(normalizePackageVersion("0.1.0-alpha.3"), "0.1.0-a.3");
  assert.equal(normalizePackageVersion("invalid"), null);
  assert.equal(normalizePackageVersion(undefined), null);
});

test("whenBridgeReady resolves immediately when bridge exists", async () => {
  installMockBridge();
  await whenBridgeReady();
});

test("whenBridgeReady waits for the pywing-ready event", async () => {
  const host = makeHost(undefined);
  globalThis.window = host;
  let resolved = false;
  const ready = whenBridgeReady(1000).then(() => {
    resolved = true;
  });
  await Promise.resolve();
  assert.equal(resolved, false);
  host.pywing = installMockBridge().bridge;
  host.dispatchEvent({ type: "pywing-ready" });
  await ready;
  assert.equal(resolved, true);
});

test("whenBridgeReady rejects on timeout", async () => {
  globalThis.window = makeHost(undefined);
  await assert.rejects(whenBridgeReady(10), (error) => {
    assert.ok(error instanceof InvokeError);
    assert.equal(error.code, "timeout");
    assert.match(error.message, /did not become ready/);
    return true;
  });
});

test("whenBridgeReady distinguishes incompatibility from readiness", async () => {
  const { bridge, calls } = installMockBridge();
  bridge.runtime.pywingVersion = "0.0.7";
  await assert.rejects(whenBridgeReady(10), (error) => {
    assert.ok(error instanceof InvokeError);
    assert.equal(error.code, "version_mismatch");
    return true;
  });
  assert.equal(calls.length, 0);
});

test("whenBridgeReady reports unsupported environments", async () => {
  globalThis.window = {};
  await assert.rejects(whenBridgeReady(10), (error) => {
    assert.ok(error instanceof InvokeError);
    assert.equal(error.code, "bridge_unavailable");
    return true;
  });
});

test("listen delegates and returns the unlisten function", () => {
  const { calls } = installMockBridge();
  const unlisten = listen("progress", () => {});
  assert.equal(typeof unlisten, "function");
  unlisten();
  assert.deepEqual(calls.map((call) => call.name), ["listen", "unlisten"]);
});

test("window handle delegates current-window methods", async () => {
  const { calls } = installMockBridge();
  const win = getCurrentWindow();
  assert.equal(await win.getLabel(), "main");
  await win.setTitle("Settings");
  await win.setPosition({ x: 10, y: 20 });
  await win.setSize(640, 480);
  await win.setMinSize({ width: 320, height: 240 });
  await win.setAlwaysOnTop(true);
  await win.setTheme("dark");
  assert.equal(await win.currentMonitor(), null);
  const names = calls.map((call) => call.name);
  assert.deepEqual(names.slice(0, 7), [
    "window.getLabel",
    "window.setTitle",
    "window.setPosition",
    "window.setSize",
    "window.setMinSize",
    "window.setAlwaysOnTop",
    "window.setTheme",
  ]);
  assert.deepEqual(calls[4].args, [{ width: 320, height: 240 }]);
});

test("window close forwards optional force option and close-requested overload", async () => {
  const { bridge, calls } = installMockBridge();
  const win = getCurrentWindow();
  await win.close();
  await win.close({ force: true });
  assert.deepEqual(calls.map((call) => [call.name, call.args]), [
    ["window.close", [undefined]],
    ["window.close", [{ force: true }]],
  ]);

  let received = null;
  bridge.listen = (event, handler) => {
    received = { event, handler };
    return () => {};
  };
  listen("close-requested", (event) => {
    event.preventDefault();
  });
  assert.equal(received.event, "close-requested");
  let prevented = false;
  received.handler({
    event: "close-requested",
    payload: { windowId: 1, label: "main" },
    defaultPrevented: false,
    preventDefault() {
      prevented = true;
    },
  });
  assert.equal(prevented, true);
});

test("openWindow and listWindows delegate to window API", async () => {
  const { calls } = installMockBridge();
  assert.equal(await openWindow({ title: "Second" }), 2);
  assert.deepEqual(await listWindows(), []);
  assert.deepEqual(calls[0].args, [{ title: "Second" }]);
  assert.equal(calls[1].name, "window.list");
});

test("plugin APIs delegate to the bridge", async () => {
  const { calls, host } = installMockBridge();
  assert.deepEqual(await listPlugins(), ["dialogs"]);
  assert.equal(await isPluginAvailable("dialogs"), true);
  assert.equal(await isPluginAvailable("nope"), false);
  assert.equal(await dialogs.openFile({ title: "Pick" }), "/tmp/a.txt");
  assert.equal(await clipboard.readText(), "hi");
  assert.equal(await notifications.send({ title: "Hi" }), undefined);
  assert.equal(
    await globalShortcut.register("Ctrl+Shift+Space", () => {}),
    undefined
  );
  assert.equal(await globalShortcut.unregister("Ctrl+Shift+Space"), undefined);
  assert.equal(await globalShortcut.isRegistered("Ctrl+Shift+Space"), true);
  assert.equal(await globalShortcut.unregisterAll(), undefined);
  const handle = plugin("my_tool");
  assert.equal(await handle.ping({ value: "x" }), "pong");
  // Keep the mock reference alive for future assertions.
  assert.ok(host.pywing === host.pywing);
  assert.ok(calls.some((call) => call.name === "plugin:my_tool|ping"));
});

test("plugins namespace aggregates the plugin helpers", async () => {
  installMockBridge();
  assert.deepEqual(await plugins.list(), ["dialogs"]);
  assert.equal(plugins.dialogs, dialogs);
  assert.equal(plugins.clipboard, clipboard);
  assert.equal(plugins.notifications, notifications);
  assert.equal(plugins.globalShortcut, globalShortcut);
});

test("package facade matches the real injected bridge.js", async () => {
  const source = fs
    .readFileSync(
      path.resolve(__dirname, "../../../src/pywing/assets/bridge.js"),
      "utf8"
    )
    .replaceAll("__PYWING_VERSION__", PYWING_API_VERSION)
    .replaceAll("__PYWING_PROTOCOL_VERSION__", String(BRIDGE_PROTOCOL_VERSION));
  const handlers = [];
  const posted = [];
  const fakeWindow = {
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
    window: fakeWindow,
    console,
    Event: class Event {
      constructor(type) {
        this.type = type;
      }
    },
    crypto: { randomUUID: () => `id-${posted.length}` },
  });
  vm.runInContext(source, context);
  globalThis.window = fakeWindow;

  const receive = (message) => handlers.forEach((handler) => handler({ data: message }));

  const greet = invoke("greet", { name: "Ada" });
  assert.equal(posted[0].cmd, "greet");
  receive({ id: posted[0].id, ok: true, result: "Hi Ada" });
  assert.equal(await greet, "Hi Ada");

  const seen = [];
  const unlisten = listen("progress", ({ payload }) => seen.push(payload));
  receive({ event: "progress", payload: { step: 1 } });
  assert.deepEqual(seen, [{ step: 1 }]);
  unlisten();

  const title = getCurrentWindow().setTitle("Settings");
  assert.equal(posted[1].cmd, "window_set_title");
  assert.deepEqual(posted[1].args, { title: "Settings", window: "__self__" });
  receive({ id: posted[1].id, ok: true, result: "ok" });
  await title;

  const pick = dialogs.openFile({ title: "Pick" });
  assert.equal(posted[2].cmd, "plugin:dialogs|open_file");
  assert.equal(posted[2].args.window, "__self__");
  receive({ id: posted[2].id, ok: true, result: "/tmp/a.txt" });
  assert.equal(await pick, "/tmp/a.txt");

  const ping = plugin("my_tool").ping({ value: "hi" });
  assert.equal(posted[3].cmd, "plugin:my_tool|ping");
  receive({ id: posted[3].id, ok: true, result: "pong:hi" });
  assert.equal(await ping, "pong:hi");
});
