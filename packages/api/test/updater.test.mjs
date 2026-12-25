import assert from "node:assert/strict";
import test from "node:test";

import { UPDATER_EVENT, updater, plugins } from "../dist/index.js";
import { PYWING_API_VERSION } from "../dist/version.js";

function installBridge() {
  const calls = [];
  const listeners = new Map();
  globalThis.window = {
    pywing: {
      invoke: (cmd, args) => {
        calls.push({ cmd, args });
        if (cmd === "plugin:updater|open_window") return Promise.resolve(77);
        if (cmd === "plugin:updater|cancel_download") return Promise.resolve(true);
        return Promise.resolve({ state: "available", availableVersion: "1.2.0" });
      },
      listen: (event, handler) => {
        listeners.set(event, handler);
        return () => listeners.delete(event);
      },
      runtime: { pywingVersion: PYWING_API_VERSION, protocolVersion: 1 },
    },
  };
  return { calls, listeners };
}

test("updater maps methods to namespaced plugin commands and snake_case args", async () => {
  const { calls } = installBridge();
  assert.equal(plugins.updater, updater);
  assert.equal(UPDATER_EVENT, "updater-event");

  await updater.info();
  await updater.check({ userInitiated: false });
  await updater.check();
  await updater.download({ version: "1.2.0" });
  await updater.download();
  assert.equal(await updater.cancelDownload(), true);
  await updater.install({ version: "1.2.0" });
  await updater.skipVersion({ version: "1.2.0" });
  await updater.setAutomaticChecks(true);
  await updater.setAutomaticDownloads(false);
  assert.equal(await updater.openWindow({ autoCheck: false }), 77);
  await updater.openWindow();

  assert.deepEqual(calls, [
    { cmd: "plugin:updater|info", args: {} },
    { cmd: "plugin:updater|check", args: { user_initiated: false } },
    { cmd: "plugin:updater|check", args: {} },
    { cmd: "plugin:updater|download", args: { version: "1.2.0" } },
    { cmd: "plugin:updater|download", args: {} },
    { cmd: "plugin:updater|cancel_download", args: {} },
    { cmd: "plugin:updater|install", args: { version: "1.2.0" } },
    { cmd: "plugin:updater|skip_version", args: { version: "1.2.0" } },
    { cmd: "plugin:updater|set_automatic_checks", args: { enabled: true } },
    { cmd: "plugin:updater|set_automatic_downloads", args: { enabled: false } },
    { cmd: "plugin:updater|open_window", args: { auto_check: false } },
    { cmd: "plugin:updater|open_window", args: {} },
  ]);
});

test("updater.onEvent subscribes and unsubscribes from updater-event", () => {
  const { listeners } = installBridge();
  const seen = [];
  const unlisten = updater.onEvent((state) => seen.push(state));
  assert.equal(typeof listeners.get("updater-event"), "function");
  listeners.get("updater-event")({ event: UPDATER_EVENT, payload: { state: "downloading", progress: 0.5 } });
  assert.deepEqual(seen, [{ state: "downloading", progress: 0.5 }]);
  unlisten();
  assert.equal(listeners.size, 0);
});
