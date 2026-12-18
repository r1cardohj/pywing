# 前端 Mock（`@pywing/api/mocks`）

[English](/frontend-mocks) | 中文

当你想在**不启动**桌面壳或 Python 后端的情况下，测试调用 `invoke` / `listen`
的前端代码时（单元测试、Storybook、静态预览等），使用 `@pywing/api/mocks`。

这是 Tauri `@tauri-apps/api/mocks` 的 `mockIPC` 对应能力；公开 API 命名为
**`mockInvoke`**，与 pywing 的 `invoke` 一致。

## 快速开始

```ts
import { afterEach, expect, test } from "vitest"; // 或 node:test
import { mockInvoke, uninstallMockInvoke } from "@pywing/api/mocks";
import { invoke, listen } from "@pywing/api";

afterEach(() => {
  uninstallMockInvoke(); // 或 clearMocks()
});

test("command", async () => {
  mockInvoke((cmd, args) => {
    if (cmd === "greet") {
      return `Hello, ${(args as { name: string }).name}!`;
    }
  });

  await expect(invoke("greet", { name: "Ada" })).resolves.toBe("Hello, Ada!");
});

test("streamed events", async () => {
  const steps: number[] = [];
  mockInvoke(async (cmd, _args, { emit }) => {
    if (cmd === "stream_greet") {
      emit("greet-progress", { step: 1 });
      emit("greet-progress", { step: 2 });
      return "done";
    }
  });

  const off = listen<{ step: number }>("greet-progress", ({ payload }) => {
    steps.push(payload.step);
  });
  await expect(invoke("stream_greet")).resolves.toBe("done");
  off();
  expect(steps).toEqual([1, 2]);
});
```

## API

| 导出 | 作用 |
| --- | --- |
| `mockInvoke(handler, options?)` | 安装假的 `window.pywing`，把 `invoke` 交给 `handler` |
| `installMockInvoke(...)` | 与 `mockInvoke` 相同 |
| `uninstallMockInvoke()` | 移除 mock bridge |
| `clearMocks()` | `uninstallMockInvoke` 的别名 |

`handler(cmd, args, { emit })` 可以返回值或 `Promise`。用 `emit`（或返回句柄上的
`emit`）向 `listen` 订阅者推送事件，对应 Python 端在 `stream_*` 命令里 `emit`
的用法。

窗口与插件 helper（`getCurrentWindow()`、`plugins.dialogs` 等）也会走同一套 mock：
它们使用真实 bridge 的 `window_*` / `plugin:name|command` 命令名，一个 handler
即可覆盖。

仅当你只要 mock `invoke`、不要 `listen` / `emit` 时，再传
`{ shouldMockEvents: false }`。

## 示例

hello 示例自带一个应用侧测试，mock 的是与 `src-pywing/main.py` 相同的命令：

```bash
cd examples/hello
npm install
npm test
```

见 `examples/hello/test/mock-invoke.test.mjs`。

## 说明

- mock bridge 默认携带匹配的包版本和 bridge 协议版本，因此应用代码会像在真实
  桌面壳中一样通过兼容性检查。测试可以修改 `window.pywing.runtime` 来模拟版本
  不兼容。
- 测试跑完后若复用同一个 `globalThis.window`，务必在 `afterEach` 里 uninstall。
- 无 WebView 的 **Python** 宿主侧测试请用 `pywing.testing.MockRuntime`——那是后端
  mock，不是 `@pywing/api`。
