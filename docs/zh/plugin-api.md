# 插件 API 参考

[English](/plugin-api)

本页是插件接口参考。脚手架、打包和发布见 [编写插件](/zh/plugins)。稳定性标记
遵循 [0.1 API 稳定性契约](/zh/api-stability)。

## 基类

```python
from pywing.plugins.base import Plugin, PluginContext

class MyPlugin(Plugin):
    name = "my_plugin"

    def commands(self) -> dict:
        return {"ping": self.ping}

    def ping(self, value: str = "") -> str:
        return f"pong:{value}" if value else "pong"

def create(**options) -> Plugin:
    return MyPlugin(**options)
```

`name` 必须是非空字符串，且不能包含 `:` 或 `|`。命令会注册为
`plugin:<name>|<command>`。

`create(**options) -> Plugin` 是工厂约定。选项来自 `[plugins.<name>]`，其中
`enabled` 和 `factory` 由 pywing 自行消费。

## 生命周期 hook

| Hook | 时机 | 稳定行为 |
| --- | --- | --- |
| `on_startup(ctx)` | 创建第一个窗口之前 | 返回 `False` 会中止启动且不创建窗口。已启动的插件按注册逆序关闭。 |
| `on_window_ready(window_id)` | 窗口 WebView 挂载且桥接注入之后 | 异常只记录日志，不会破坏窗口。 |
| `on_shutdown()` | 事件循环退出时 | 按注册逆序调用。某个插件失败不会跳过其余插件。 |

这些 hook 都是可选的。`Plugin.on_startup()` 会把 `ctx.services` 存到
`self._services`。如果覆盖了 `on_startup()` 并且要使用 `self.services`，请先
调用 `super().on_startup(ctx)`（或从 `ctx.services` 赋值）。0.1 契约将
`PluginContext.services` 列为稳定接口。

`PluginContext` 字段：

| 字段 | 稳定性 | 含义 |
| --- | --- | --- |
| `base_dir` | 稳定 | 项目根目录 |
| `services` | 稳定 | 平台能力服务 |
| `app` | 实验性 | `App` 实例 |
| `registry` | 内部 / 实验性 | 命令注册表 |

`PluginManager` 属于内部接口。

## 平台服务

启动之后，`self.services` 提供：

| 服务 | 方法 | 稳定性 |
| --- | --- | --- |
| `dialogs` | `open_file`、`open_files`、`save_file`、`pick_directory` | 稳定 |
| `clipboard` | `read_text`、`write_text` | 稳定 |
| `notifications` | `send` | 稳定 |
| `single_instance` | `acquire`、`release` | 稳定 |
| `global_shortcut` | 注册 / 取消注册 | 实验性 |

后端无法提供某项能力时，对应服务可能为 `None`。请抛出
`pywing.platforms.capabilities.NotSupportedError`，不要在插件代码中导入系统
模块。

## 配置与解析

```toml
[plugins]
clipboard = true
dialogs = false

[plugins.single_instance]
app_id = "com.example.app"
activate = true

[plugins.my_tool]
factory = "plugins.my_tool:create"
```

已配置名称的解析顺序：

1. 显式 `factory = "module:attribute"`
2. 同名内置插件
3. `pywing.plugins` entry point
4. `pywing_plugin_<name>:create` 模块约定

开发模式、`pyw plugin list`、`pyw doctor` 和 fastbuild 共用这一解析结果。
禁用的插件（`false` 或 `enabled = false`）不会加载。

插件包对 `pywing` 的依赖声明就是兼容性声明。存在元数据时，不兼容范围会在导入
前抛出 `PluginCompatibilityError`。缺少元数据表示尚未验证，并不等于不兼容。

| 错误 | 含义 |
| --- | --- |
| `PluginNotFoundError` | 没有内置插件、entry point、约定模块或 factory 目标 |
| `PluginCompatibilityError` | 声明的 pywing 范围无效，或不包含当前版本 |
| `PluginFactoryError` | factory 缺失、不可调用、抛错，或没有返回 `Plugin` |
| `TypeError` | 选项与 factory 签名不匹配 |
| `NotSupportedError` | 插件或能力在当前平台不可用 |

这些错误位于 `pywing.plugins.config`，`NotSupportedError` 除外。

## 内置插件

按名称启用内置插件。新脚手架默认不配置它们。

| 插件 | 前端（`@pywing/api`） | 说明 |
| --- | --- | --- |
| `dialogs` | `dialogs.openFile`、`openFiles`、`saveFile`、`pickDirectory` | 稳定 |
| `clipboard` | `clipboard.readText`、`writeText` | 稳定 |
| `notifications` | `notifications.send` | 稳定 |
| `single_instance` | 事件 `second-instance` | 稳定。选项：`app_id`、`activate` |
| `global_shortcut` | `plugins.globalShortcut` | 实验性 |
| `config` | — | 实验性 / 内部 |

```ts
import { clipboard, dialogs, notifications, whenBridgeReady } from "@pywing/api";

await whenBridgeReady();
await clipboard.writeText("copied");
const path = await dialogs.openFile({
  title: "Open",
  filters: [{ name: "Text", extensions: ["txt"] }],
});
await notifications.send({ title: "pywing", body: path ?? "cancelled" });
```

`FileFilter` 为 `{ name, extensions }`。`DialogOptions` 接受 `title`、
`defaultPath`、`filters`。`DirectoryOptions` 接受 `title`、`defaultPath`。
`NotificationOptions` 接受 `title`、`body`。`notifications.send` 也可以直接
传入字符串正文。

## 前端辅助函数

```ts
import {
  plugin,
  listPlugins,
  isPluginAvailable,
  invoke,
} from "@pywing/api";

await invoke("plugin:my_tool|ping", { value: "hi" });

const myTool = plugin<{ ping(args?: { value?: string }): Promise<string> }>(
  "my_tool"
);
await myTool.ping({ value: "hi" });
await myTool.isAvailable();
await listPlugins();
await isPluginAvailable("my_tool");
```

`plugin(name)` 返回代理，其方法会调用 `plugin:<name>|<command>`。
`isAvailable()` 报告该插件是否已加载。`plugins` 是聚合命名空间；其中的
`globalShortcut` 仍为实验性接口。

## 发现命令

使用 [`pyw plugin new`](/zh/cli) 和 [`pyw plugin list`](/zh/cli)。插件包声明：

```toml
[project.entry-points."pywing.plugins"]
github = "pywing_plugin_github:create"
```
