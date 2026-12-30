# 快速开始

[English](/) | [中文](/zh/)

pywing 用 **Python 后端 + Web 前端** 构建桌面应用，界面由**系统自带 WebView** 渲染（Windows 为 WebView2，macOS 为 WKWebView，Linux 为 WebKitGTK），不打包 Chromium。后端用 `@command` 暴露 Python 函数，前端用 `invoke()` 调用。

## 环境要求

- **Python 3.12+**、**Node.js 20+**。
- **Windows 10/11**（WebView2，一般系统已预装）—— 首要支持平台。
- **macOS**（WKWebView）—— Beta。没有 Apple Developer 证书时可用 `pyw build --no-sign` 打包未签名应用。
- **Linux（Preview）** —— 仅支持 Ubuntu 24.04 x86_64、X11、WebKitGTK 4.1，打包格式为目录包。先装系统库；若 venv 里 `import gi` 失败，加上 `--system-site-packages` 重建虚拟环境：

  ```bash
  sudo apt install python3-gi gir1.2-gtk-3.0 gir1.2-webkit2-4.1
  python3 -m venv --system-site-packages .venv
  ```

## 1. 创建并运行应用

```bash
python -m pip install pywing
mkdir my-app && cd my-app
pyw init
npm install
pyw dev
```

也可以直接新建子目录：`pyw new my-app`（首次 `pyw dev` 若缺少 `node_modules` 会自动执行 `npm install`）。**脚手架默认生成严格 TypeScript + 类型安全 IPC 模板**（`src/main.ts`、`tsconfig.json`、预生成的 `src/generated/pywing.ts`，直接调用生成的 `api`/`events`）；传 `--js`（或显式 `--ts`）可切换回纯 JavaScript。

- `pyw dev` 会启动 Vite 开发服务器并以调试模式打开原生窗口。前端修改热更新；修改 `src-pywing/` 下的 Python 文件会自动重启后端（加 `--no-reload` 可关闭）。

常用命令：

| 命令 | 作用 |
| --- | --- |
| `pyw init` | 在当前目录生成脚手架（默认 TypeScript，`--js` 生成 JavaScript；已有同名文件时拒绝覆盖）。 |
| `pyw new my-app` | 在 `./my-app` 子目录生成脚手架（默认 `--ts`，可选 `--js`）。 |
| `pyw dev` | 启动 Vite + 桌面窗口，后端代码改动自动重载。 |
| `pyw build` | 执行前端构建并用 fastbuild 打包到 `dist/`。 |
| `pyw build --bundle zip` | 打包为 `.zip`（Windows 支持 `dir`/`zip`/`installer`；macOS 支持 `app`/`dmg`/`zip`）。 |
| `pyw build --bundle installer` | Windows Inno Setup 安装包（需安装 Inno Setup 6）。 |
| `pyw doctor` | 检查 WebView、GTK、工具链和配置（`--json` 输出 JSON）。 |
| `pyw skills` | 列出当前 pywing 版本自带的 agent 指南（`pyw skills get <name>` 打印全文）。 |
| `pyw skills install` | 向 `.agents/skills` 和 `.claude/skills` 安装或更新 `pywing-skills` skill 入口。 |
| `pyw automation` | 驱动运行中的 pywing 应用（DOM 快照、点击/输入/按键/读取文本、`--settle` diff、执行 JS、截图）。 |

## 2. 目录结构

```text
my-app/
├── pywing.toml          # 应用、插件和打包配置
├── src-pywing/
│   └── main.py          # Python 入口（由 [app] entry 指定）
├── src/                 # 前端源码（Vite 入口）
│   ├── main.ts          # 前端入口（--js 时为 main.js）
│   └── generated/pywing.ts  # pyw types 生成的类型化 api / events
├── index.html
├── package.json
└── .agents/skills/pywing-skills/  # 以及 .claude/skills/pywing-skills/SKILL.md
```

`pyw build` 把前端构建到 `dist-frontend/`，运行时通过 `pywing://localhost/` 加载。

脚手架还会安装一个很小的 `pywing-skills` agent skill 入口（分别给读取 `.agents/skills` 的工具和 Claude Code 用），引导 agent 执行 `pyw skills` 按需读取指南。指南本身打包在安装的 `pywing` 里，始终与项目使用的 pywing 版本一致。已有项目可在项目根目录运行 `pyw skills install` 补装或更新入口，不会改动其它自定义 skill 或 `.claude/settings.json`。

### 从脚本或 agent 驱动运行中的应用

`pyw dev` 默认开启仅监听本地回环地址的自动化桥（其它方式启动可设置 `PYWING_AUTOMATION=1`，`PYWING_AUTOMATION=0` 强制关闭）。`pyw automation snapshot` 把窗口 DOM 输出为 `@e1`、`@e2` 短引用，`click`/`fill`/`press`/`key`/`type`/`text` 按引用操作，`--settle` 等 DOM 稳定后只打印变化的 diff。`eval` 执行 JS 并返回 JSON；`screenshot out.png` 保存 webview 截图（支持 Windows/macOS/Linux）。每次启动使用随机 token，发现文件位于 `~/.pywing/automation/`；打包后的正式应用除非显式开启否则不会监听。完整说明见 `pyw skills get automation`。

在 pytest 中做真实窗口端到端测试可直接用 `from pywing.testing import launch`：`with launch("src-pywing/main.py") as app:` 会在隔离目录启动真实应用并等待 automation 快照可用，同时支持 WebView 和 Native UI 窗口。`fill`/`click`/`press`/`key`/`type_text`/`text`/`screenshot` 和 `wait_for` 在两种窗口上都可使用；`eval` 和 `wait_until` 仅用于 WebView。Native 选择器支持 `@eN` 引用、`role=...`、`text=...` 或文本标签。断言失败时会自动保存截图，并在异常 `notes` 中附上最后的 UI 快照与日志尾部。Native 项目在 `pywing.toml` 的 `[app]` 下设置 `ui = "native"`。

## 3. 编写 Python 命令并推送事件

编辑 `src-pywing/main.py`：

```python
import asyncio
from pathlib import Path
from pywing import App, command, emit
from pywing.project import resolve_app_root

ROOT = resolve_app_root(Path(__file__).resolve())

@command
def add(a: int, b: int) -> int:
    return a + b

@command
async def count_to(n: int = 5) -> str:
    for i in range(1, n + 1):
        await asyncio.sleep(0.2)
        emit("progress", {"current": i, "total": n})
    return "done"

if __name__ == "__main__":
    App(base_dir=ROOT).run()
```

- 前端调用 `invoke("add", { a: 2, b: 3 })`，参数**按参数名匹配**；未传的参数使用函数默认值。
- 普通 `def` 和 `async def` 都支持。普通 `def` 会在工作线程执行，阻塞式文件/网络 IO 不会卡住窗口；`emit()` 可跨线程调用。
- 返回值需可 JSON 序列化（dict、list、字符串、数字、布尔、`None`）。

## 4. 前端调用后端与监听事件

在 `src/main.js`（或 `.ts`）中：

```js
import { invoke, listen } from "@pywing/api";

const sum = await invoke("add", { a: 2, b: 3 }); // 5

const stop = listen("progress", (event) => {
  console.log(event.payload.current, "/", event.payload.total);
});

// 取消监听：stop();
```

### 可取消的类型化异步流（Experimental）

把命令写成标注 `AsyncIterator[T]` 的异步生成器，`pyw types` 会生成返回 `AsyncIterable<T>` 的客户端。它支持 `{ signal }`、提前 `break` 取消以及有界 credit 背压：

```python
from collections.abc import AsyncIterator
from pywing import command, current_command_ctx

@command
async def tokens(text: str) -> AsyncIterator[str]:
    for word in text.split():
        current_command_ctx.raise_if_cancelled()
        yield word + " "
```

```ts
import { api } from "./generated/pywing";

const ac = new AbortController();
for await (const token of api.tokens({ text: "hello streaming" }, { signal: ac.signal })) {
  console.log(token);
  // break 同样会取消 Python 并执行生成器 try/finally 清理
}
```

普通命令可给生成的 TS 客户端最后一个可选参数传 `{ signal }`，或直接用 `invoke(cmd, args, { signal })`。命令内部可通过 `current_command_ctx` 读取 `window_id`、`call_id`、`cancellation_token` 和 `raise_if_cancelled()`，无需把它加进业务参数；`@app.middleware` / `@middleware` 注册 `(next_call)` 中间件。同步工作线程协作取消与流的详细语义见 [API 参考](/zh/api)。

## 5. 配置文件 `pywing.toml`

`pyw init` 生成的默认配置即可直接用。常用字段：

```toml
[app]
name = "my-app"
entry = "src-pywing/main.py"
title = "My App"
width = 960
height = 640
url = "pywing://localhost/"

# 按名称启用内置插件（完整列表见 API 文档）
[plugins]
dialogs = true
clipboard = true
notifications = true

# 仅当需要加载远程 https 页面时配置。列入的 origin 能调用所有 Python 命令，
# 只加入完全信任的来源。
# [security]
# remote_origins = ["https://app.example.com"]

[build]
frontend_dir = "src"
frontend_dist = "dist-frontend"
bundle = "dir"              # "dir", "zip", "app", "dmg", "installer"
# files = ["pywing.toml", "src-pywing/**", "dist-frontend/**"]
# include_packages = []     # 动态 import 额外需要打入的包
# extra_resources = ["assets"]
# publisher = "Your Company"
```

- **依赖收集：** fastbuild 会扫描随包发布的 Python 文件中的 `import`。设置了 `[build].files` 时只扫描匹配文件；未设置时跳过 `tests/` 和前端目录。动态导入的包写进 `include_packages`。
- **附带资源：** `extra_resources` 里的文件会复制到资源目录，Python 中用 `from pywing import resources_path`，然后 `resources_path() / "assets" / "logo.png"` 读取。

## 6. 原生菜单示例

菜单项可以直接执行 Python 回调，也可以用 `emit()` 通知前端：

```python
from pywing import App, Menu, MenuItem, emit

menu = Menu(items=(
    MenuItem("file", "File", submenu=Menu(items=(
        MenuItem("save", "Save", action=lambda: emit("menu", {"action": "save"})),
        None,  # 分隔线
        MenuItem("quit", "Quit", action="quit"),
    ))),
))
App(menu=menu).run()
```

## 已知限制与小提示

- **Windows 浏览器快捷键：** 非调试模式下，原生后端默认已关闭 WebView2 的浏览器加速键（`Ctrl+P` 打印、`Ctrl+F` 查找、`Ctrl+R`/`F5` 刷新），页面 `keydown` 正常收到这些键。调试模式保持开启以便 F12 / `Ctrl+Shift+I` 打开 DevTools。如果运行在非常旧的不支持该设置的 WebView2 Runtime 上，或你用 `browser_accelerator_keys=True` 主动恢复，可在捕获阶段自行拦截：

  ```js
  window.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && ["p", "f", "s"].includes(e.key.toLowerCase())) {
      e.preventDefault();
      e.stopPropagation();
    }
  }, true);
  ```
- **命令报错：** Python 命令抛异常时，`invoke()` 会以普通 `Error` 拒绝，message 是异常文本。直接 `try/catch` 展示给用户即可，不要去解析字符串内容。
- **未签名提示：** Windows 安装包/exe 默认未签名（SmartScreen 可能提示）；没有 Apple 证书时 macOS 产物也未签名、未公证。
- **关闭窗口确认：** 目前关闭窗口会直接退出，没有“未保存修改”拦截回调。

下一步：完整接口见 [API 参考](/zh/api)。
