# 编写 pywing 插件

接口细节见 [插件 API](/zh/plugin-api)。一个 pywing 插件由两部分组成：

- 后端：继承 `pywing.plugins.base.Plugin` 的 Python 类
- 前端（可选）：通过 `@pywing/api` 调用插件命令的一层 JS/TS wrapper

插件的两种创建方式：

| 使用场景 | 命令 | 产物 |
|---|---|---|
| 只供当前应用使用的本地插件 | `pyw plugin new my-tool` | `src-pywing/plugins/my_tool.py` + 自动写入 `pywing.toml` |
| 可复用、可发布给其他应用的插件 | `pyw plugin new my-tool --package` | `pywing-plugin-my-tool/` 仓库：Python 后端包 + `js/` npm 前端包 |

## 快速开始：可分发插件包

```bash
pyw plugin new github --package
cd pywing-plugin-github
python -m pip install -e .   # Python 后端；也可以用 uv pip install -e .
cd js
npm install
npm run build                # TypeScript 前端包
```

生成的仓库结构：

```text
pywing-plugin-github/
  pyproject.toml
  README.md
  .gitignore
  src/pywing_plugin_github/
    __init__.py
  js/
    package.json
    tsconfig.json
    src/index.ts
```

Python 后端发布到 PyPI；`js/` 是标准的 TypeScript npm 包，依赖 `@pywing/api`，
发布到 npm。生成的 npm 包名默认是 `pywing-plugin-github`，发布前可以按需要改成
自己的 npm scope 或名字。

`pyproject.toml` 中声明了插件入口：

```toml
[project]
name = "pywing-plugin-github"
version = "0.1.0"
requires-python = ">=3.12"
dependencies = ["pywing>=0.1.0rc1,<0.2"]

[project.entry-points."pywing.plugins"]
github = "pywing_plugin_github:create"
```

把插件包安装到**运行 `pyw` 和构建应用所使用的同一个 Python 环境**，然后在应用的
`pywing.toml` 中按名字启用：

```toml
[plugins]
github = true
```

pywing 会通过名为 `github` 的 `pywing.plugins` entry point 找到已安装的插件包（在
冻结构建中如果没有 entry point 元数据，会回退到
`pywing_plugin_github:create` 命名约定）。不需要填写 `factory` 路径。

### 兼容性声明

`pywing` 依赖同时也是插件的兼容性声明。当包元数据可用时，开发模式、
`pyw plugin list` 和 fastbuild 会执行同一个版本约束。声明不兼容时，会在导入
插件前抛出 `PluginCompatibilityError`。

没有声明表示兼容性尚未验证，不代表不兼容；这也保证缺少分发元数据的 frozen
构建仍可使用命名约定回退。本地 `factory = "module:function"` 插件没有包兼容性
元数据。

### 解析失败

插件加载使用不同的错误类别：

- `PluginNotFoundError`：没有已安装的 entry point 或命名约定模块，或者解析到的
  包缺少对应模块。
- `PluginCompatibilityError`：pywing 版本声明无效，或不包含当前运行版本。
- `PluginFactoryError`：工厂无法导入、不可调用、执行时抛出异常，或没有返回
  `Plugin` 实例。
- `TypeError`：配置选项与工厂函数签名不匹配。
- `NotSupportedError`：插件或其所需能力在当前平台不可用。

表格里的其他配置会作为关键字参数传给工厂函数：

```toml
[plugins.github]
token = "ghp_..."
enabled = true
```

`enabled` 由 pywing 消费，其余键会传给 `create(**options)`。

`pyw build` 会解析插件模块并自动把它收进 fastbuild 打包产物，不需要手动配置。

在应用里安装前端包并导入类型化函数：

```bash
npm install pywing-plugin-github
```

```ts
import { ping } from "pywing-plugin-github";

await ping("hi");
```

完整的可运行示例（插件仓库包含 Python 后端 + `js/` npm 前端，应用演示选项和事件）见
[`examples/package-plugin-demo`](https://github.com/r1cardohj/pywing/tree/master/examples/package-plugin-demo)。

## 插件契约

一个最小插件：

```python
from __future__ import annotations

from typing import Any

from pywing.events import emit
from pywing.plugins.base import Plugin, PluginContext


class GithubPlugin(Plugin):
    name = "github"

    def __init__(self, token: str | None = None) -> None:
        super().__init__()
        self.token = token

    def commands(self) -> dict[str, Any]:
        return {"ping": self.ping, "fetch_repo": self.fetch_repo}

    def on_startup(self, ctx: PluginContext) -> bool | None:
        super().on_startup(ctx)  # 把 ctx.services 保存到 self.services
        return True

    def on_window_ready(self, window_id: int) -> None:
        emit("github-ready", {"window": window_id})

    def on_shutdown(self) -> None:
        pass

    def ping(self, value: str = "") -> str:
        return f"pong:{value}" if value else "pong"

    async def fetch_repo(self, repo: str) -> dict[str, Any]:
        emit("github-progress", {"repo": repo, "step": 1})
        return {"repo": repo, "ok": True}


def create() -> Plugin:
    return GithubPlugin()
```

### 命令

- `commands()` 返回“短命令名 -> 可调用对象”的映射，最终注册为
  `plugin:<插件名>|<命令名>`。
- 前端传来的参数会作为关键字参数传入；返回值必须是可 JSON 序列化的对象；
  抛出异常会变成前端 Promise 的 reject。
- 支持普通函数和 `async def` 协程。

### 生命周期 hook

| Hook | 调用时机 | 说明 |
|---|---|---|
| `on_startup(ctx)` | 第一个窗口创建之前 | 使用 `self.services` 前先调用 `super().on_startup(ctx)`；返回 `False` 可中止启动且不创建窗口（例如单实例的次实例） |
| `on_window_ready(window_id)` | 某个窗口的 WebView 挂载、bridge 注入之后 | 异常只记录日志，不会影响窗口 |
| `on_shutdown()` | 应用事件循环退出时 | 按插件注册的逆序清理资源 |

`PluginContext` 提供：

```python
ctx.app        # App 实例
ctx.registry   # 命令注册表
ctx.base_dir   # 项目根目录
ctx.services   # 平台能力服务
```

### 平台能力服务

`self.services` 包含当前平台提供的：

- `dialogs`：`open_file`、`open_files`、`save_file`、`pick_directory`
- `clipboard`：`read_text`、`write_text`
- `notifications`：`send`
- `single_instance`：`acquire`、`release`

某些平台不支持的能力会是 `None`，应通过
`pywing.platforms.capabilities.NotSupportedError` 向前端暴露明确错误。公共插件代码
应保持平台无关，不要直接 import `win32*`、`AppKit`、`gi` 等平台专用模块。

### 事件

Python 端发送事件：

```python
from pywing.events import emit

emit("github-progress", {"repo": "r1cardohj/pywing", "step": 1})
```

前端接收：

```ts
import { listen } from "@pywing/api";

const unlisten = listen<{ repo: string; step: number }>(
  "github-progress",
  ({ payload }) => console.log(payload)
);
```

`listen` 返回幂等的取消订阅函数，记得在组件卸载或 `useEffect` cleanup 中调用。

## 前端接入

`@pywing/api` 是基础前端 API 包；`pyw new` 生成的新应用已经带有这个依赖。

插件的 `js/` npm 包是一个普通 TypeScript 包，内部调用 `@pywing/api`，对外导出类型化
函数：

```ts
// 插件里的 js/src/index.ts
import { invoke } from "@pywing/api";

export function ping(value: string = ""): Promise<string> {
  return invoke("plugin:github|ping", { value });
}
```

应用代码直接从 npm 包 import：

```ts
import { ping } from "pywing-plugin-github";

await ping("hi");
```

TypeScript 类型、版本管理、tree-shaking 和打包全部使用标准 npm 工具链，没有生成文件
或需要复制的 wrapper。

如果某个插件没有提供前端包，也可以自己声明接口，通过通用 `plugin` 代理调用：

```ts
import { invoke, plugin } from "@pywing/api";

const pong = await invoke<string>("plugin:github|ping", { value: "hi" });

interface GithubCommands {
  ping(args?: { value?: string }): Promise<string>;
}
const github = plugin<GithubCommands>("github");
await github.ping({ value: "hi" });
```

没有打包器的纯静态项目仍然可以使用注入的全局对象：

```js
window.pywing.invoke("plugin:github|ping", { value: "hi" });
window.pywing.plugin("github").ping({ value: "hi" });
```

## 应用内本地插件

只在当前应用内使用的插件不需要 `--package`：

```bash
pyw plugin new my-tool
```

会生成：

```text
src-pywing/plugins/my_tool.py
src/plugins/my_tool.js        # 或使用 --ts / 项目有 tsconfig.json 时生成 .ts
```

TypeScript wrapper 从 `@pywing/api` 导入 `invoke`（与可发布插件包一致）。
`pyw new` / `pyw init` 生成的新应用已依赖该包，不再附带 `pywing.d.ts` 环境声明文件。

并在 `pywing.toml` 追加：

```toml
[plugins.my_tool]
factory = "plugins.my_tool:create"
```

应用内逻辑用本地插件；需要版本管理、pip/uv 安装或发布到 PyPI 时用 `--package`。

## 配置参考

```toml
# 内置插件开关，以及已安装的插件包
[plugins]
clipboard = true
dialogs = false
github = true

# 内置插件选项
[plugins.single_instance]
app_id = "com.example.app"
activate = true

# 已安装插件包的选项
[plugins.github]
token = "..."

# 应用内本地插件或显式 factory
[plugins.my_tool]
factory = "plugins.my_tool:create"
```

插件也可以写 `enabled = false` 禁用；禁用的插件不会加载，也不会被 `pyw build` 打进包。
`factory` 只用于应用内本地插件或需要手动指定模块的场景；安装的插件包按名字自动解析。

### 内置全局快捷键

内置的 `global_shortcut` 插件用于注册系统级快捷键：

```toml
[plugins.global_shortcut]
enabled = true
# 可选：在第一个窗口就绪时自动注册
# shortcuts = ["CommandOrControl+Shift+Space"]
```

```ts
import { plugins, whenBridgeReady } from "@pywing/api";

await whenBridgeReady();
await plugins.globalShortcut.register(
  "CommandOrControl+Shift+Space",
  (event) => {
    // event: { shortcut: string, id: number, state: "Pressed" | "Released" }
    if (event.state === "Pressed") {
      console.log(event.shortcut, event.id);
    }
  }
);
await plugins.globalShortcut.register(["Ctrl+Alt+K", "Ctrl+Alt+L"], (event) => {
  console.log(event.shortcut, event.state);
});
await plugins.globalShortcut.isRegistered("CommandOrControl+Shift+Space");
await plugins.globalShortcut.unregister("CommandOrControl+Shift+Space");
await plugins.globalShortcut.unregisterAll();
```

`register` 支持单个快捷键字符串或字符串数组，注册完成后返回 `Promise<void>`；
handler 只接收对应注册项的 `Pressed`/`Released` 事件。底层 `global-shortcut`
事件也可以通过 `listen("global-shortcut", ...)` 收到同样的 payload。

快捷键支持 `Ctrl`/`Control`、`Alt`/`Option`、`Shift`、
`Command`/`Cmd`/`Super`/`Win`/`Meta`、`CommandOrControl`/`CmdOrCtrl`，以及字母、数字、
`F1`–`F24` 和常见命名按键（`Space`、`Enter`、`Tab`、`Escape`、方向键、`PageUp`、
`PageDown` 等）。Linux 全局快捷键需要 X11；纯 Wayland 会返回
`NotSupportedError`。X11/XWayland 路径只是尽力兼容，不代表原生 Wayland 支持。
详见 [Linux Preview 矩阵](/zh/linux-preview)。

## 测试与发布

1. 以 editable 方式安装后端包：
   ```bash
   python -m pip install -e ./pywing-plugin-github
   ```
2. 构建前端包：
   ```bash
   cd ./pywing-plugin-github/js
   npm install
   npm run build
   ```
3. 在测试应用中从本地目录安装前端包（或使用 `npm link`），并在 `pywing.toml` 注册后端。
4. 运行 `pyw dev`，从前端调用命令和事件验证。
5. 运行 `pyw build`，确认打包后的应用里插件也正常。

发布 Python 后端：

```bash
python -m build
twine upload dist/*
# 可选：uv build && uv publish
```

发布 npm 前端包：

```bash
cd js
npm publish --access public
```

请保留 `pyproject.toml` 里的 `[project.entry-points."pywing.plugins"]` 表，它是
pywing 工具发现插件名称和后端工厂的依据。前端 TypeScript 包放在 `js/` 下，作为独立
的 npm 产物发布。
