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

test("menu.popup invokes menu_popup with items and optional CSS x/y", async () => {
  const calls = [];
  mockInvoke((cmd, args) => {
    calls.push([cmd, args]);
    return args.x === 99 ? null : "rename";
  });

  const items = [
    { id: "rename", label: "Rename" },
    null,
    { id: "sub", label: "More", submenu: [{ id: "child", label: "Child", checked: true }] },
  ];
  assert.equal(await menu.popup(items, { x: 12, y: 20 }), "rename");
  assert.equal(await menu.popup(items, { x: 99, y: 50 }), null);
  assert.equal(await menu.popup(items), "rename");

  assert.equal(calls[0][0], "menu_popup");
  assert.deepEqual(calls[0][1], { items, x: 12, y: 20 });
  assert.deepEqual(calls[2][1], { items });
});
