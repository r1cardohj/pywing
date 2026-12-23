import assert from "node:assert/strict";
import test, { afterEach } from "node:test";

import { menu } from "../dist/index.js";
import { mockInvoke, uninstallMockInvoke } from "../dist/mocks.js";

afterEach(() => {
  uninstallMockInvoke();
});

test("menu.setChecked and setEnabled invoke menu IPC commands", async () => {
  const calls = [];
  mockInvoke((cmd, args) => {
    calls.push([cmd, args]);
    return args.item_id !== "missing";
  });

  assert.equal(await menu.setChecked("wrap", true), true);
  assert.equal(await menu.setEnabled("save", false), true);
  assert.equal(await menu.setChecked("missing", false), false);

  assert.deepEqual(calls, [
    ["menu_set_checked", { item_id: "wrap", checked: true }],
    ["menu_set_enabled", { item_id: "save", enabled: false }],
    ["menu_set_checked", { item_id: "missing", checked: false }],
  ]);
});
