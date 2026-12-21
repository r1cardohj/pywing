# 命令、事件与错误

[English](/ipc)

本页说明稳定的 IPC 接口：Python 命令、前端 `invoke` / `listen`、事件和错误。
稳定性标记遵循 [0.1 API 稳定性契约](/zh/api-stability)。

应用模板只使用这些公开接口：`@command`、`emit`、`invoke`、`listen` 和
`whenBridgeReady`。

## 命令

用 `@command` 注册处理函数。普通函数和 `async def` 都可以。命令名默认是函数
名；`@command(name="...")` 可以覆盖。

```python
from pywing import command, emit

@command
def greet(name: str = "world") -> str:
    return f"Hello, {name}!"

@command
async def stream_greet(name: str = "world", steps: int = 5) -> str:
    for step in range(1, steps + 1):
        emit("greet-progress", {"step": step, "total": steps, "name": name})
    return f"Hello, {name}!"
```

前端参数是 JSON 对象，键名对应 Python 参数名。请按名称传入每一个必填参数。
不要依赖多余键、位置参数数组，或把整个对象隐式塞进单个参数；这些当前运行时
的回退行为不属于 0.1 契约。

返回值必须可 JSON 序列化（`null`、布尔、数字、字符串、数组，以及键为字符串
的对象）。应用命令名是非空字符串。`plugin:`、`window_*` 和 `__pywing_*`
为保留命名空间。

从前端调用命令：

```ts
import { invoke, whenBridgeReady } from "@pywing/api";

await whenBridgeReady();
const message = await invoke<string>("greet", { name: "Ada" });
```

`invoke(cmd, args?)` 在成功时解析为命令结果。插件命令使用
`plugin:<plugin-name>|<command-name>`，见 [插件 API](/zh/plugin-api)。

`CommandRegistry.register()`、`get()`、`names()` 可用于测试和高级组装。
`get_global_registry()`、`prepare_command()`、`call_command()`、
`run_command()` 属于内部接口。

## 事件

`emit()` 把命名事件推送给前端监听器，是 `invoke()` 的反向通道。

```python
from pywing import emit

emit("greet-progress", {"step": 1, "total": 5})
# emit(event, payload=None, *, window=None) -> bool
```

```ts
import { listen } from "@pywing/api";

const unlisten = listen<{ step: number; total: number }>(
  "greet-progress",
  ({ payload }) => {
    console.log(payload.step, payload.total);
  }
);
unlisten();
```

规则：

- 事件名是非空字符串。以 `pywing-` 开头的名称为保留命名空间。
- 投递是尽力而为，不会持久化或重放。
- 没有宿主或投递失败时，`emit()` 返回 `False`。
- `window=` 指定一个窗口 id；默认广播到所有已打开窗口。
- `listen()` 返回可重复调用的取消订阅函数。
- 跨线程的全局顺序不作保证。
- `hwnd=` 别名不属于稳定契约。

请保持 payload 可 JSON 序列化。当前宿主可能会把未知对象转成字符串；这种回退
不属于 0.1 契约。

`PywingEvent<T>` 为 `{ event: string; payload: T }`。`Unlisten` 为 `() => void`。

## 桥接就绪与版本

```ts
import {
  invoke,
  isBridgeAvailable,
  whenBridgeReady,
  InvokeError,
} from "@pywing/api";

if (!isBridgeAvailable()) {
  // 普通浏览器预览，或桥接尚未注入。
}

try {
  await whenBridgeReady();
  await invoke("greet", { name: "Ada" });
} catch (error) {
  if (error instanceof InvokeError) {
    console.error(error.code, error.message, error.details);
  }
}
```

`whenBridgeReady(timeoutMs = 5000)` 在兼容桥接存在时完成。超时、版本不匹配
或不支持的环境会以 `InvokeError` 拒绝。

Python 包与 `@pywing/api` 同步发版。规范化后的包版本必须一致，并且桥接协议
版本必须受支持。兼容性检查发生在发送第一条命令之前。

无打包器页面可以使用 `window.pywing.invoke`、`listen` 和 `plugin`。原始
`PywingBridge` 对象属于内部接口。

## 错误

`InvokeError` 是稳定的前端错误类型：

```ts
class InvokeError extends Error {
  code: string;
  details?: unknown;
}
```

`@pywing/api` 目前已经会抛出的错误码：

| 错误码 | 含义 |
| --- | --- |
| `bridge_unavailable` | 页面不在 pywing 中运行，或桥接缺失 |
| `version_mismatch` | 包版本或协议版本不兼容、缺失或无效。`details` 包含实际值和期望值 |
| `timeout` | 桥接未在时限内就绪。这不是版本不匹配 |

0.1 契约还列出了 `command_not_found`、`invalid_arguments`、`not_supported`
和 `internal_error`。在当前 `0.0.x` 运行时中，Python 命令失败时 `invoke()`
仍会以普通 `Error` 拒绝，消息为后端异常文本。不要解析这段文本。生产环境的
IPC 回复不包含 Python traceback；仅当 `App(debug=True)` 时才会附带该字段。
WebView 信任边界见 [安全](/zh/security)。

`NotSupportedError` 是 Python 侧表示缺少平台能力的异常。命令抛出它时，前端
目前会看到带有该消息的拒绝 Promise。

## JSON 数据模型

| 方向 | 结构 |
| --- | --- |
| `invoke` 参数 | 以参数名为键的对象 |
| 命令结果 | JSON 值 |
| 事件 payload | JSON 值，默认 `null` |
| 窗口几何 | 含整数 `x` / `y` / `width` / `height` 的对象 |

## 不启动窗口的测试

Python：

```python
from pywing.commands import CommandRegistry
from pywing.testing import MockRuntime

registry = CommandRegistry()
registry.register("greet", lambda name="world": f"Hello, {name}!")

with MockRuntime(registry) as runtime:
    assert runtime.invoke("greet", {"name": "Ada"}) == "Hello, Ada!"
```

稳定的 `MockRuntime` 接口：上下文管理器、`invoke()`、`events`、
`take_events()`、`clear_events()`、`listen()` 和 `InvokeError`。原始 IPC
envelope 属于实验性或内部接口。

前端测试可以使用 `@pywing/api/mocks` 的 [`mockInvoke`](/zh/frontend-mocks)。
