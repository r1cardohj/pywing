// Behavior tests for the real bridge.js, run in a Node VM with a fake WebView2.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const packageVersion = require(path.join(
  __dirname,
  "..",
  "..",
  "packages",
  "api",
  "package.json"
)).version;

const source = fs
  .readFileSync(
    path.join(__dirname, "..", "..", "src", "pywing", "assets", "bridge.js"),
    "utf8"
  )
  .replaceAll("__PYWING_VERSION__", packageVersion)
  .replaceAll("__PYWING_PROTOCOL_VERSION__", "1");

function createBridge(platform = "webview2", documentStub = null) {
  const handlers = [];
  const posted = [];
  const errors = [];
  const readySnapshots = [];
  const window = {
    dispatchEvent: () => readySnapshots.push({ ...window.pywing.runtime }),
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
        pywing: { postMessage: (raw) => posted.push(JSON.parse(raw)) },
      },
    };
  }
  const context = vm.createContext({
    window,
    ...(documentStub ? { document: documentStub } : {}),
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
    pywing: window.pywing,
    posted,
    errors,
    readySnapshots,
    receive: (data) => {
      if (platform === "webkit") window.__pywingReceive(data);
      else handlers.forEach((handler) => handler({ data }));
    },
  };
}

async function main() {
  // Compatibility metadata is installed before the ready event fires.
  {
    const bridge = createBridge();
    assert.equal(bridge.pywing.runtime.pywingVersion, packageVersion);
    assert.equal(bridge.pywing.runtime.protocolVersion, 1);
    assert.deepEqual(bridge.readySnapshots, [
      { pywingVersion: packageVersion, protocolVersion: 1 },
    ]);
  }

  // listen() must be a real bridge API, not a proxied command call.
  {
    const bridge = createBridge();
    const seen = [];
    bridge.pywing.listen("progress", (event) => seen.push(event));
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
    const unlisten = bridge.pywing.listen("tick", () => {
      count += 1;
    });
    bridge.receive({ event: "tick" });
    unlisten();
    unlisten();
    bridge.receive({ event: "tick" });
    assert.equal(count, 1);
  }

  // Events arriving before DOMContentLoaded with no listener are buffered and
  // flushed in order on DOMContentLoaded; leftovers without listeners drop.
  {
    let domReadyCb = null;
    const doc = {
      readyState: "loading",
      addEventListener(type, cb) {
        if (type === "DOMContentLoaded") domReadyCb = cb;
      },
    };
    const bridge = createBridge("webview2", doc);
    const early = [];
    const orphans = [];
    bridge.receive({ event: "early", payload: { n: 1 } });
    bridge.receive({ event: "early", payload: { n: 2 } });
    bridge.receive({ event: "orphan", payload: { n: 99 } });
    assert.equal(early.length, 0);

    // A listener registered before DOMContentLoaded receives immediate events
    // without waiting for flush, and buffered ones flush on DOMContentLoaded.
    bridge.pywing.listen("early", (ev) => early.push(ev.payload.n));
    assert.equal(early.length, 0);

    // Already-subscribed events bypass the pre-DOM buffer immediately.
    bridge.pywing.listen("live", (ev) => early.push(ev.payload.n));
    bridge.receive({ event: "live", payload: { n: 50 } });
    assert.deepEqual(early, [50]);

    assert.equal(typeof domReadyCb, "function");
    doc.readyState = "interactive";
    domReadyCb();
    assert.deepEqual(early, [50, 1, 2]);

    // After DOM ready, late listeners do not receive leftover orphans, and new
    // unlistened events drop immediately (unlisten semantics unchanged).
    assert.equal(orphans.length, 0); // buffered "orphan" had no listener at flush time
    bridge.receive({ event: "late-unheard", payload: { n: 100 } });
    bridge.pywing.listen("late-unheard", (ev) => orphans.push(ev.payload));
    assert.equal(orphans.length, 0); // post-DOM unlistened events are not buffered
  }

  // Pre-DOM backlog is bounded (keeps newest 500 messages).
  {
    let domReadyCb = null;
    const doc = {
      readyState: "loading",
      addEventListener(_type, cb) {
        domReadyCb = cb;
      },
    };
    const bridge = createBridge("webview2", doc);
    for (let i = 0; i < 510; i += 1) {
      bridge.receive({ event: "cap", payload: { i } });
    }
    const got = [];
    bridge.pywing.listen("cap", (ev) => got.push(ev.payload.i));
    domReadyCb();
    assert.equal(got.length, 500);
    assert.equal(got[0], 10);
    assert.equal(got[499], 509);
  }

  // Events are scoped by name; unknown events are ignored.
  {
    const bridge = createBridge();
    let count = 0;
    bridge.pywing.listen("a", () => {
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
    bridge.pywing.listen("tick", () => {
      throw new Error("boom");
    });
    bridge.pywing.listen("tick", () => {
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
    const unlisten = await bridge.pywing.listen("tick", () => {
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
    bridge.pywing.listen("greet", () => {
      events += 1;
    });
    const promise = bridge.pywing.invoke("greet", { name: "world" });
    assert.equal(bridge.posted[0].cmd, "greet");
    bridge.receive({ id: bridge.posted[0].id, ok: true, result: "hi" });
    assert.equal(await promise, "hi");
    assert.equal(events, 0);

    const failing = bridge.pywing.invoke("greet", {});
    bridge.receive({ id: bridge.posted[1].id, ok: false, error: "nope" });
    await assert.rejects(failing, /nope/);

    const invalid = bridge.pywing.invoke("move_file", {});
    bridge.receive({
      id: bridge.posted[2].id,
      ok: false,
      error: "invalid command arguments",
      code: "validation_error",
      details: { issues: [{ path: ["req", "path"], message: "missing" }] },
    });
    await assert.rejects(invalid, (err) => {
      assert.equal(err.name, "InvokeError");
      assert.equal(err.code, "validation_error");
      assert.deepEqual(err.details, {
        issues: [{ path: ["req", "path"], message: "missing" }],
      });
      return true;
    });
  }

  // WKWebView uses the same invoke/listen contract through messageHandlers.pywing.
  {
    const bridge = createBridge("webkit");
    const seen = [];
    bridge.pywing.listen("progress", (event) => seen.push(event.payload));
    const promise = bridge.pywing.greet({ name: "mac" });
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
    assert.throws(() => bridge.pywing.listen("tick", null), /must be a function/);
    assert.throws(() => bridge.pywing.listen("", () => {}), /non-empty string/);
  }

  // close-requested enables native interception on first subscribe and disables
  // on last unsubscribe; preventDefault() is synchronous and answers once.
  {
    const bridge = createBridge();
    const sentByCmd = (cmd) => bridge.posted.filter((m) => m.cmd === cmd);
    assert.equal(sentByCmd("window_set_close_interception").length, 0);

    const seen = [];
    const unlisten1 = bridge.pywing.listen("close-requested", (event) => {
      seen.push(event);
      event.preventDefault();
    });
    assert.deepEqual(sentByCmd("window_set_close_interception").map((m) => m.args), [
      { window: "__self__", enabled: true },
    ]);
    const unlisten2 = bridge.pywing.listen("close-requested", (event) => {
      assert.equal(event.defaultPrevented, true);
      assert.deepEqual(JSON.parse(JSON.stringify(event.payload)), {
        windowId: 42,
        label: "main",
      });
    });
    assert.equal(sentByCmd("window_set_close_interception").length, 1);

    bridge.receive({
      event: "close-requested",
      payload: { windowId: 42, label: "main", requestId: "req-1" },
    });
    const decisions = sentByCmd("window_close_decision");
    assert.equal(decisions.length, 1);
    assert.deepEqual(decisions[0].args, {
      window: "__self__",
      request_id: "req-1",
      allow: false,
    });
    assert.equal(seen.length, 1);
    assert.equal(seen[0].defaultPrevented, true);
    assert.equal(seen[0].payload.requestId, undefined);

    unlisten1();
    unlisten1();
    assert.equal(sentByCmd("window_set_close_interception").length, 1);
    unlisten2();
    unlisten2();
    assert.deepEqual(sentByCmd("window_set_close_interception").map((m) => m.args), [
      { window: "__self__", enabled: true },
      { window: "__self__", enabled: false },
    ]);
  }

  // Without a synchronous preventDefault (or with zero local listeners after a
  // page reload), close-requested allows the pending close to proceed.
  {
    const bridge = createBridge();
    bridge.receive({
      event: "close-requested",
      payload: { windowId: 7, label: "main", requestId: "stale-page" },
    });
    assert.deepEqual(
      bridge.posted.filter((m) => m.cmd === "window_close_decision").map((m) => m.args),
      [{ window: "__self__", request_id: "stale-page", allow: true }]
    );

    bridge.pywing.listen("close-requested", () => {
      throw new Error("listener boom");
    });
    bridge.pywing.listen("close-requested", () => {});
    bridge.receive({
      event: "close-requested",
      payload: { windowId: 7, label: "main", requestId: "req-2" },
    });
    const decisions = bridge.posted.filter((m) => m.cmd === "window_close_decision");
    assert.equal(decisions.length, 2);
    assert.equal(decisions[1].args.allow, true);
    assert.equal(bridge.errors.length, 1);
  }

  // window.close() stays unforced by default and accepts { force: true }.
  {
    const bridge = createBridge();
    const closeCalls = () =>
      bridge.posted.filter((m) => m.cmd === "window_close");
    const plain = bridge.pywing.window.close();
    assert.deepEqual(closeCalls()[0].args, { force: false, window: "__self__" });
    bridge.receive({ id: closeCalls()[0].id, ok: true, result: "ok" });
    await plain;

    const forced = bridge.pywing.window.close({ force: true });
    assert.deepEqual(closeCalls()[1].args, { force: true, window: "__self__" });
    bridge.receive({ id: closeCalls()[1].id, ok: true, result: "ok" });
    await forced;
  }

  // pywing.window.* calls are real invoke commands scoped to the calling window.
  {
    const bridge = createBridge();
    const last = () => bridge.posted[bridge.posted.length - 1];
    const reply = (result) => bridge.receive({ id: last().id, ok: true, result });

    const titlePromise = bridge.pywing.window.setTitle("Settings");
    assert.equal(last().cmd, "window_set_title");
    assert.deepEqual(last().args, { title: "Settings", window: "__self__" });
    reply("ok");
    assert.equal(await titlePromise, undefined);

    const showPromise = bridge.pywing.window.show();
    assert.equal(last().cmd, "window_show");
    assert.deepEqual(last().args, { window: "__self__" });
    reply("ok");
    assert.equal(await showPromise, undefined);

    const boundsPromise = bridge.pywing.window.getBounds();
    assert.equal(last().cmd, "window_get_bounds");
    reply({ x: 10, y: 20, width: 800, height: 600 });
    const bounds = await boundsPromise;
    assert.equal(bounds.x, 10);
    assert.equal(bounds.y, 20);
    assert.equal(bounds.width, 800);
    assert.equal(bounds.height, 600);

    const partial = bridge.pywing.window.setBounds({ x: 5 });
    assert.equal(last().cmd, "window_set_bounds");
    assert.deepEqual(last().args, { x: 5, window: "__self__" });
    reply("ok");
    await partial;

    const sizeObject = bridge.pywing.window.setSize({ width: 640, height: 480 });
    assert.equal(last().cmd, "window_set_size");
    assert.deepEqual(last().args, { width: 640, height: 480, window: "__self__" });
    reply("ok");
    await sizeObject;

    const sizeArgs = bridge.pywing.window.setMinSize(320, 240);
    assert.equal(last().cmd, "window_set_min_size");
    assert.deepEqual(last().args, { width: 320, height: 240, window: "__self__" });
    reply("ok");
    await sizeArgs;

    const positionObject = bridge.pywing.window.setPosition({ x: 30, y: 40 });
    assert.equal(last().cmd, "window_set_position");
    assert.deepEqual(last().args, { x: 30, y: 40, window: "__self__" });
    reply("ok");
    await positionObject;

    const positionValues = bridge.pywing.window.setPosition(7, 8);
    assert.deepEqual(last().args, { x: 7, y: 8, window: "__self__" });
    reply("ok");
    await positionValues;

    const fullscreen = bridge.pywing.window.setFullscreen(true);
    assert.equal(last().cmd, "window_set_fullscreen");
    assert.deepEqual(last().args, { fullscreen: true, window: "__self__" });
    reply("ok");
    await fullscreen;

    const theme = bridge.pywing.window.setTheme("dark");
    assert.equal(last().cmd, "window_set_theme");
    assert.deepEqual(last().args, { theme: "dark", window: "__self__" });
    reply("ok");
    await theme;

    const top = bridge.pywing.window.setAlwaysOnTop(true);
    assert.equal(last().cmd, "window_set_always_on_top");
    assert.deepEqual(last().args, { always_on_top: true, window: "__self__" });
    reply("ok");
    await top;

    const icon = bridge.pywing.window.setIcon(null);
    assert.equal(last().cmd, "window_set_icon");
    assert.deepEqual(last().args, { window: "__self__" });
    reply("ok");
    await icon;

    const openPromise = bridge.pywing.window.open({ title: "Second", width: 300 });
    assert.equal(last().cmd, "window_open");
    assert.deepEqual(last().args, { title: "Second", width: 300 });
    reply(2);
    assert.equal(await openPromise, 2);

    const listPromise = bridge.pywing.window.list();
    assert.equal(last().cmd, "window_list");
    assert.deepEqual(last().args, {});
    reply([]);
    assert.deepEqual(await listPromise, []);

    const focused = bridge.pywing.window.isFocused();
    assert.equal(last().cmd, "window_is_focused");
    reply(true);
    assert.equal(await focused, true);

    const label = bridge.pywing.window.getLabel();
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
    const currentPromise = bridge.pywing.window.currentMonitor();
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

    const primaryPromise = bridge.pywing.window.primaryMonitor();
    assert.equal(last().cmd, "window_primary_monitor");
    assert.deepEqual(last().args, {});
    reply(rawMonitor);
    assert.equal((await primaryPromise).name, "DISPLAY1");

    const availablePromise = bridge.pywing.window.availableMonitors();
    assert.equal(last().cmd, "window_available_monitors");
    reply([rawMonitor]);
    const available = await availablePromise;
    assert.equal(available.length, 1);
    assert.equal(available[0].scaleFactor, 1.5);

    // null (window not on any monitor) passes through unchanged.
    const nonePromise = bridge.pywing.window.currentMonitor();
    reply(null);
    assert.equal(await nonePromise, null);
  }

  // Built-in plugin wrappers use Tauri-style plugin:<name>|<command> keys.
  {
    const bridge = createBridge();
    const last = () => bridge.posted[bridge.posted.length - 1];
    const reply = (result) => bridge.receive({ id: last().id, ok: true, result });

    const listPromise = bridge.pywing.plugins.list();
    assert.equal(last().cmd, "__pywing_plugins");
    assert.deepEqual(last().args, {});
    reply(["dialogs", "clipboard"]);
    assert.deepEqual(await listPromise, ["dialogs", "clipboard"]);

    const availablePromise = bridge.pywing.plugins.isAvailable("dialogs");
    assert.equal(last().cmd, "__pywing_plugins");
    reply(["dialogs", "clipboard"]);
    assert.equal(await availablePromise, true);

    const missingPromise = bridge.pywing.plugins.isAvailable("notifications");
    assert.equal(last().cmd, "__pywing_plugins");
    reply(["dialogs", "clipboard"]);
    assert.equal(await missingPromise, false);

    const openPromise = bridge.pywing.plugins.dialogs.openFile({
      title: "Pick",
      defaultPath: "C:/tmp",
      filters: [{ name: "Text", extensions: ["txt"] }],
    });
    assert.equal(last().cmd, "plugin:dialogs|open_file");
    assert.deepEqual(last().args, {
      title: "Pick",
      default_path: "C:/tmp",
      filters: [{ name: "Text", extensions: ["txt"] }],
      window: "__self__",
    });
    reply("C:/tmp/a.txt");
    assert.equal(await openPromise, "C:/tmp/a.txt");

    const openFilesPromise = bridge.pywing.plugins.dialogs.openFiles();
    assert.equal(last().cmd, "plugin:dialogs|open_files");
    assert.deepEqual(last().args, { window: "__self__" });
    reply(["a", "b"]);
    assert.deepEqual(await openFilesPromise, ["a", "b"]);

    const savePromise = bridge.pywing.plugins.dialogs.saveFile({
      default_path: "x.txt",
    });
    assert.equal(last().cmd, "plugin:dialogs|save_file");
    assert.deepEqual(last().args, { default_path: "x.txt", window: "__self__" });
    reply(null);
    assert.equal(await savePromise, null);

    const dirPromise = bridge.pywing.plugins.dialogs.pickDirectory({
      title: "Dir",
    });
    assert.equal(last().cmd, "plugin:dialogs|pick_directory");
    assert.deepEqual(last().args, { title: "Dir", window: "__self__" });
    reply("C:/dir");
    assert.equal(await dirPromise, "C:/dir");

    const readPromise = bridge.pywing.plugins.clipboard.readText();
    assert.equal(last().cmd, "plugin:clipboard|read_text");
    assert.deepEqual(last().args, {});
    reply("hello");
    assert.equal(await readPromise, "hello");

    const writePromise = bridge.pywing.plugins.clipboard.writeText("hello");
    assert.equal(last().cmd, "plugin:clipboard|write_text");
    assert.deepEqual(last().args, { text: "hello" });
    reply(null);
    assert.equal(await writePromise, undefined);

    const notePromise = bridge.pywing.plugins.notifications.send({
      title: "Hi",
      body: "There",
    });
    assert.equal(last().cmd, "plugin:notifications|send");
    assert.deepEqual(last().args, { title: "Hi", body: "There" });
    reply(null);
    assert.equal(await notePromise, undefined);

    const shortcutEvents = [];
    const registerPromise = bridge.pywing.plugins.globalShortcut.register(
      "Ctrl+Shift+Space",
      (event) => shortcutEvents.push(event)
    );
    assert.equal(last().cmd, "plugin:global_shortcut|register");
    assert.deepEqual(last().args, { accelerator: "Ctrl+Shift+Space" });
    reply({ shortcut: "Ctrl+Shift+Space", id: 123 });
    assert.equal(await registerPromise, undefined);

    bridge.receive({
      event: "global-shortcut",
      payload: { shortcut: "Ctrl+Shift+Space", id: 123, state: "Pressed" },
    });
    bridge.receive({
      event: "global-shortcut",
      payload: { shortcut: "Other+Key", id: 9, state: "Pressed" },
    });
    bridge.receive({
      event: "global-shortcut",
      payload: { shortcut: "Ctrl+Shift+Space", id: 123, state: "Released" },
    });
    assert.deepEqual(shortcutEvents, [
      { shortcut: "Ctrl+Shift+Space", id: 123, state: "Pressed" },
      { shortcut: "Ctrl+Shift+Space", id: 123, state: "Released" },
    ]);

    const isRegisteredPromise =
      bridge.pywing.plugins.globalShortcut.isRegistered("Ctrl+Shift+Space");
    assert.equal(last().cmd, "plugin:global_shortcut|is_registered");
    assert.deepEqual(last().args, { accelerator: "Ctrl+Shift+Space" });
    reply(true);
    assert.equal(await isRegisteredPromise, true);

    const unregisterPromise = bridge.pywing.plugins.globalShortcut.unregister(
      "Ctrl+Shift+Space"
    );
    assert.equal(last().cmd, "plugin:global_shortcut|unregister");
    assert.deepEqual(last().args, { accelerator: "Ctrl+Shift+Space" });
    reply(true);
    assert.equal(await unregisterPromise, undefined);
    bridge.receive({
      event: "global-shortcut",
      payload: { shortcut: "Ctrl+Shift+Space", id: 123, state: "Pressed" },
    });
    assert.equal(shortcutEvents.length, 2);

    const batchEvents = [];
    const batchPromise = bridge.pywing.plugins.globalShortcut.register(
      ["Ctrl+A", "Ctrl+B"],
      (event) => batchEvents.push(event)
    );
    assert.equal(last().cmd, "plugin:global_shortcut|register");
    assert.deepEqual(last().args, { accelerator: "Ctrl+A" });
    reply({ shortcut: "Ctrl+A", id: 1 });
    await new Promise((resolve) => setTimeout(resolve, 0));
    assert.equal(last().cmd, "plugin:global_shortcut|register");
    assert.deepEqual(last().args, { accelerator: "Ctrl+B" });
    reply({ shortcut: "Ctrl+B", id: 2 });
    assert.equal(await batchPromise, undefined);
    bridge.receive({
      event: "global-shortcut",
      payload: { shortcut: "Ctrl+B", id: 2, state: "Pressed" },
    });
    assert.equal(batchEvents.length, 1);
    assert.equal(batchEvents[0].state, "Pressed");

    const allPromise = bridge.pywing.plugins.globalShortcut.unregisterAll();
    assert.equal(last().cmd, "plugin:global_shortcut|unregister_all");
    assert.deepEqual(last().args, {});
    reply(null);
    assert.equal(await allPromise, undefined);
    bridge.receive({
      event: "global-shortcut",
      payload: { shortcut: "Ctrl+B", id: 2, state: "Released" },
    });
    assert.equal(batchEvents.length, 1);

    await assert.rejects(
      bridge.pywing.plugins.globalShortcut.register("Ctrl+X", null),
      /handler must be a function/
    );
    await assert.rejects(
      bridge.pywing.plugins.globalShortcut.register([], () => {}),
      /must not be empty/
    );
  }

  // Generic pywing.plugin(name) proxy maps methods to plugin:<name>|<command>.
  {
    const bridge = createBridge();
    const last = () => bridge.posted[bridge.posted.length - 1];
    const reply = (result) => bridge.receive({ id: last().id, ok: true, result });
    const myTool = bridge.pywing.plugin("my_tool");

    const pingPromise = myTool.ping({ value: "hi" });
    assert.equal(last().cmd, "plugin:my_tool|ping");
    assert.deepEqual(last().args, { value: "hi" });
    reply("pong:hi");
    assert.equal(await pingPromise, "pong:hi");

    const helloPromise = myTool.hello();
    assert.equal(last().cmd, "plugin:my_tool|hello");
    assert.deepEqual(last().args, {});
    reply("ok");
    assert.equal(await helloPromise, "ok");

    const availablePromise = myTool.isAvailable();
    assert.equal(last().cmd, "__pywing_plugins");
    assert.deepEqual(last().args, {});
    reply(["my_tool"]);
    assert.equal(await availablePromise, true);

    const missingPromise = myTool.isAvailable();
    reply([]);
    assert.equal(await missingPromise, false);

    assert.throws(() => bridge.pywing.plugin(""), /non-empty string/);
  }

  console.log("bridge.js event tests passed");
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
