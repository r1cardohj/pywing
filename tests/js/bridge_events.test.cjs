// Behavior tests for the real bridge.js, run in a Node VM with a fake WebView2.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = fs.readFileSync(
  path.join(__dirname, "..", "..", "src", "pyw", "assets", "bridge.js"),
  "utf8"
);

function createBridge(platform = "webview2") {
  const handlers = [];
  const posted = [];
  const errors = [];
  const window = {
    dispatchEvent: () => {},
  };
  if (platform === "webview2") {
    window.chrome = {
      webview: {
        addEventListener: (type, handler) => {
          if (type === "message") handlers.push(handler);
        },
        postMessage: (raw) => posted.push(JSON.parse(raw)),
      },
    };
  } else {
    window.webkit = {
      messageHandlers: {
        pyw: { postMessage: (raw) => posted.push(JSON.parse(raw)) },
      },
    };
  }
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
    pyw: window.pyw,
    posted,
    errors,
    receive: (data) => {
      if (platform === "webkit") window.__pywReceive(data);
      else handlers.forEach((handler) => handler({ data }));
    },
  };
}

async function main() {
  // listen() must be a real bridge API, not a proxied command call.
  {
    const bridge = createBridge();
    const seen = [];
    bridge.pyw.listen("progress", (event) => seen.push(event));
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
    const unlisten = bridge.pyw.listen("tick", () => {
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
    bridge.pyw.listen("a", () => {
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
    bridge.pyw.listen("tick", () => {
      throw new Error("boom");
    });
    bridge.pyw.listen("tick", () => {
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
    const unlisten = await bridge.pyw.listen("tick", () => {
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
    bridge.pyw.listen("greet", () => {
      events += 1;
    });
    const promise = bridge.pyw.invoke("greet", { name: "world" });
    assert.equal(bridge.posted[0].cmd, "greet");
    bridge.receive({ id: bridge.posted[0].id, ok: true, result: "hi" });
    assert.equal(await promise, "hi");
    assert.equal(events, 0);

    const failing = bridge.pyw.invoke("greet", {});
    bridge.receive({ id: bridge.posted[1].id, ok: false, error: "nope" });
    await assert.rejects(failing, /nope/);
  }

  // WKWebView uses the same invoke/listen contract through messageHandlers.pyw.
  {
    const bridge = createBridge("webkit");
    const seen = [];
    bridge.pyw.listen("progress", (event) => seen.push(event.payload));
    const promise = bridge.pyw.greet({ name: "mac" });
    assert.equal(bridge.posted[0].cmd, "greet");
    bridge.receive({ event: "progress", payload: { step: 1 } });
    bridge.receive(JSON.stringify({ id: bridge.posted[0].id, ok: true, result: "hi" }));
    assert.equal(await promise, "hi");
    assert.equal(seen[0].step, 1);
  }

  // Malformed input is rejected instead of becoming a command.
  {
    const bridge = createBridge();
    // Errors come from the VM realm, so match messages instead of prototypes.
    assert.throws(() => bridge.pyw.listen("tick", null), /must be a function/);
    assert.throws(() => bridge.pyw.listen("", () => {}), /non-empty string/);
  }

  // pyw.window.* calls are real invoke commands scoped to the calling window.
  {
    const bridge = createBridge();
    const last = () => bridge.posted[bridge.posted.length - 1];
    const reply = (result) => bridge.receive({ id: last().id, ok: true, result });

    const titlePromise = bridge.pyw.window.setTitle("Settings");
    assert.equal(last().cmd, "window_set_title");
    assert.deepEqual(last().args, { title: "Settings", window: "__self__" });
    reply("ok");
    assert.equal(await titlePromise, undefined);

    const showPromise = bridge.pyw.window.show();
    assert.equal(last().cmd, "window_show");
    assert.deepEqual(last().args, { window: "__self__" });
    reply("ok");
    assert.equal(await showPromise, undefined);

    const boundsPromise = bridge.pyw.window.getBounds();
    assert.equal(last().cmd, "window_get_bounds");
    reply({ x: 10, y: 20, width: 800, height: 600 });
    const bounds = await boundsPromise;
    assert.equal(bounds.x, 10);
    assert.equal(bounds.y, 20);
    assert.equal(bounds.width, 800);
    assert.equal(bounds.height, 600);

    const partial = bridge.pyw.window.setBounds({ x: 5 });
    assert.equal(last().cmd, "window_set_bounds");
    assert.deepEqual(last().args, { x: 5, window: "__self__" });
    reply("ok");
    await partial;

    const sizeObject = bridge.pyw.window.setSize({ width: 640, height: 480 });
    assert.equal(last().cmd, "window_set_size");
    assert.deepEqual(last().args, { width: 640, height: 480, window: "__self__" });
    reply("ok");
    await sizeObject;

    const sizeArgs = bridge.pyw.window.setMinSize(320, 240);
    assert.equal(last().cmd, "window_set_min_size");
    assert.deepEqual(last().args, { width: 320, height: 240, window: "__self__" });
    reply("ok");
    await sizeArgs;

    const positionObject = bridge.pyw.window.setPosition({ x: 30, y: 40 });
    assert.equal(last().cmd, "window_set_position");
    assert.deepEqual(last().args, { x: 30, y: 40, window: "__self__" });
    reply("ok");
    await positionObject;

    const positionValues = bridge.pyw.window.setPosition(7, 8);
    assert.deepEqual(last().args, { x: 7, y: 8, window: "__self__" });
    reply("ok");
    await positionValues;

    const fullscreen = bridge.pyw.window.setFullscreen(true);
    assert.equal(last().cmd, "window_set_fullscreen");
    assert.deepEqual(last().args, { fullscreen: true, window: "__self__" });
    reply("ok");
    await fullscreen;

    const theme = bridge.pyw.window.setTheme("dark");
    assert.equal(last().cmd, "window_set_theme");
    assert.deepEqual(last().args, { theme: "dark", window: "__self__" });
    reply("ok");
    await theme;

    const top = bridge.pyw.window.setAlwaysOnTop(true);
    assert.equal(last().cmd, "window_set_always_on_top");
    assert.deepEqual(last().args, { always_on_top: true, window: "__self__" });
    reply("ok");
    await top;

    const icon = bridge.pyw.window.setIcon(null);
    assert.equal(last().cmd, "window_set_icon");
    assert.deepEqual(last().args, { window: "__self__" });
    reply("ok");
    await icon;

    const openPromise = bridge.pyw.window.open({ title: "Second", width: 300 });
    assert.equal(last().cmd, "window_open");
    assert.deepEqual(last().args, { title: "Second", width: 300 });
    reply(2);
    assert.equal(await openPromise, 2);

    const listPromise = bridge.pyw.window.list();
    assert.equal(last().cmd, "window_list");
    assert.deepEqual(last().args, {});
    reply([]);
    assert.deepEqual(await listPromise, []);

    const focused = bridge.pyw.window.isFocused();
    assert.equal(last().cmd, "window_is_focused");
    reply(true);
    assert.equal(await focused, true);

    const label = bridge.pyw.window.getLabel();
    assert.equal(last().cmd, "window_get_label");
    reply("main");
    assert.equal(await label, "main");

    // Monitors follow Tauri's JS shape (workArea / scaleFactor camelCase).
    const rawMonitor = {
      name: "DISPLAY1",
      position: { x: 0, y: 0 },
      size: { width: 1920, height: 1080 },
      work_area: {
        position: { x: 0, y: 40 },
        size: { width: 1920, height: 1040 },
      },
      scale_factor: 1.5,
    };
    const currentPromise = bridge.pyw.window.currentMonitor();
    assert.equal(last().cmd, "window_current_monitor");
    assert.deepEqual(last().args, { window: "__self__" });
    reply(rawMonitor);
    const current = await currentPromise;
    assert.equal(current.name, "DISPLAY1");
    // Monitor objects come from the VM realm, so compare via JSON.
    assert.deepEqual(
      JSON.parse(JSON.stringify(current)),
      {
        name: "DISPLAY1",
        position: { x: 0, y: 0 },
        size: { width: 1920, height: 1080 },
        workArea: {
          position: { x: 0, y: 40 },
          size: { width: 1920, height: 1040 },
        },
        scaleFactor: 1.5,
      }
    );
    assert.equal(current.position.x, 0);
    assert.equal(current.scaleFactor, 1.5);

    const primaryPromise = bridge.pyw.window.primaryMonitor();
    assert.equal(last().cmd, "window_primary_monitor");
    assert.deepEqual(last().args, {});
    reply(rawMonitor);
    assert.equal((await primaryPromise).name, "DISPLAY1");

    const availablePromise = bridge.pyw.window.availableMonitors();
    assert.equal(last().cmd, "window_available_monitors");
    reply([rawMonitor]);
    const available = await availablePromise;
    assert.equal(available.length, 1);
    assert.equal(available[0].scaleFactor, 1.5);

    // null (window not on any monitor) passes through unchanged.
    const nonePromise = bridge.pyw.window.currentMonitor();
    reply(null);
    assert.equal(await nonePromise, null);
  }

  console.log("bridge.js event tests passed");
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
