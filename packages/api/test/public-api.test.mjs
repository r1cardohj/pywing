import assert from "node:assert/strict";
import test from "node:test";

import * as api from "../dist/index.js";
import * as mocks from "../dist/mocks.js";

const stableExports = [
  "clipboard",
  "dialogs",
  "getCurrentWindow",
  "invoke",
  "InvokeError",
  "isBridgeAvailable",
  "isPluginAvailable",
  "listen",
  "listPlugins",
  "notifications",
  "plugin",
  "plugins",
  "whenBridgeReady",
].sort();

const experimentalExports = [
  "UPDATER_EVENT",
  "event",
  "fs",
  "globalShortcut",
  "invokeStream",
  "listWindows",
  "menu",
  "openWindow",
  "updater",
].sort();

test("public exports match the 0.1 stability inventory", () => {
  assert.deepEqual(
    Object.keys(api).sort(),
    [...stableExports, ...experimentalExports].sort()
  );
  for (const name of stableExports) {
    assert.ok(api[name] !== undefined, `missing stable export: ${name}`);
  }
});

test("mock exports distinguish stable helpers from compatibility aliases", () => {
  assert.deepEqual(Object.keys(mocks).sort(), [
    "clearMocks",
    "installMockInvoke",
    "mockInvoke",
    "uninstallMockInvoke",
  ]);
  assert.equal(typeof mocks.mockInvoke, "function");
  assert.equal(typeof mocks.uninstallMockInvoke, "function");
});

test("current-window stable methods remain available", () => {
  const stableMethods = [
    "show",
    "hide",
    "close",
    "focus",
    "getTitle",
    "setTitle",
    "getBounds",
    "setBounds",
    "getPosition",
    "setPosition",
    "getSize",
    "setSize",
    "minimize",
    "maximize",
    "restore",
    "isVisible",
    "isFocused",
    "isMinimized",
    "isMaximized",
    "setFullscreen",
    "isFullscreen",
  ];
  const windowHandle = api.getCurrentWindow();
  for (const name of stableMethods) {
    assert.equal(typeof windowHandle[name], "function", `missing WindowHandle.${name}`);
  }
});
