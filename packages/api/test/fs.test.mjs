import assert from "node:assert/strict";
import test, { afterEach } from "node:test";

import { fs, isPluginAvailable, plugin, plugins } from "../dist/index.js";
import { mockInvoke, uninstallMockInvoke } from "../dist/mocks.js";

afterEach(() => {
  uninstallMockInvoke();
});

test("fs namespace is exposed on top level and plugins", () => {
  assert.equal(plugins.fs, fs);
  for (const name of [
    "readDir",
    "exists",
    "stat",
    "readText",
    "writeText",
    "mkdir",
    "delete",
  ]) {
    assert.equal(typeof fs[name], "function", `missing fs.${name}`);
  }
});

test("fs methods invoke plugin:fs commands with snake_case IPC args", async () => {
  const calls = [];
  mockInvoke((cmd, args) => {
    calls.push([cmd, args]);
    return { ok: true, cmd };
  });

  await fs.readDir("/ws", { recursive: true, maxEntries: 25 });
  await fs.readDir("/ws");
  await fs.exists("/ws/a.txt");
  await fs.stat("/ws/a.txt");
  await fs.readText("/ws/a.txt");
  await fs.writeText("/ws/a.txt", "hello", {
    expectedMtime: 123.5,
    createParents: true,
  });
  await fs.writeText("/ws/b.txt", "plain");
  await fs.mkdir("/ws/new", { parents: true });
  await fs.delete("/ws/a.txt", { recursive: true });

  assert.deepEqual(calls, [
    [
      "plugin:fs|read_dir",
      { path: "/ws", recursive: true, max_entries: 25 },
    ],
    ["plugin:fs|read_dir", { path: "/ws" }],
    ["plugin:fs|exists", { path: "/ws/a.txt" }],
    ["plugin:fs|stat", { path: "/ws/a.txt" }],
    ["plugin:fs|read_text", { path: "/ws/a.txt" }],
    [
      "plugin:fs|write_text",
      {
        path: "/ws/a.txt",
        content: "hello",
        expected_mtime: 123.5,
        create_parents: true,
      },
    ],
    [
      "plugin:fs|write_text",
      { path: "/ws/b.txt", content: "plain" },
    ],
    ["plugin:fs|mkdir", { path: "/ws/new", parents: true }],
    ["plugin:fs|delete", { path: "/ws/a.txt", recursive: true }],
  ]);
});

test("fs backend errors reject cleanly for callers and mockInvoke", async () => {
  mockInvoke(() => {
    throw new Error("path is outside configured fs roots: /etc/passwd");
  });
  await assert.rejects(
    fs.readText("/etc/passwd"),
    /outside configured fs roots/
  );
});

test("fs is reachable via plugin('fs') and isPluginAvailable('fs')", async () => {
  mockInvoke((cmd, args) => {
    if (cmd === "__pywing_plugins") return ["fs"];
    if (cmd === "plugin:fs|read_text") {
      return { path: args.path, name: "a.txt", content: "ok", size: 2, mtime: 1 };
    }
    throw new Error(`unexpected command ${cmd}`);
  });

  assert.equal(await isPluginAvailable("fs"), true);
  assert.equal(await isPluginAvailable("dialogs"), false);
  const dynamicFs = plugin("fs");
  const result = await dynamicFs.read_text({ path: "/ws/a.txt" });
  assert.equal(result.content, "ok");
});
