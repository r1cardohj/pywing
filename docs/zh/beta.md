# Beta 状态与稳定性

[English](/beta) | 中文

::: danger pywing 目前是 Beta 软件
当前发布线处于 **Beta 阶段（pre-1.0，`0.0.x`）**。公开 API 都尚未冻结：Python
API、`@pywing/api` 的 JavaScript/TypeScript API、CLI 参数、配置项以及插件契约
**随时可能发生变更**，补丁版本中也可能出现不兼容修改。目前还没有弃用周期。

- 请把每次升级都当作可能不兼容的升级来对待。
- 在实际项目中锁定 `pywing` 和 `@pywing/api` 的精确版本。
- 升级前先查看 release notes / 提交历史。
:::

本页汇总发布与稳定性信息，会随着 beta 推进以及在稳定版发布前不断补充。

## 当前版本

| 包 | 版本 | 仓库 |
| --- | --- | --- |
| `pywing`（Python） | `0.0.6` | [PyPI](https://pypi.org/project/pywing/) |
| `@pywing/api`（JS/TS） | `0.0.6` | [npm](https://www.npmjs.com/package/@pywing/api) |

Python 包与前端 API 包共用版本号并一起发布，请保持两者一致。

### 锁定版本

```bash
# Python
python -m pip install "pywing==0.0.6"
# 可选：uv add "pywing==0.0.6"
```

```json
{
  "dependencies": {
    "@pywing/api": "0.0.6"
  }
}
```

## Beta 意味着什么

- **能用，但在变。** 现在就可以用 pywing 构建并发布真实应用，尤其适合原型和内部工具。
- **API 未冻结。** 名称、签名、默认值、事件名和配置项都可能在没有弃用期的情况下变化。
- **平台支持不均衡。** Windows 是首要目标；macOS 为 beta，Linux 只有范围明确且有限的 Preview 矩阵。
- **文档尚不完整。** 已提供平台矩阵、框架对比、打包和 Linux Preview 指南；
  迁移说明仍在完善。

<a id="platform-support"></a>

## 平台支持

以下是 **0.1 目标层级**，不代表当前 `0.0.x` API 已稳定。CI 覆盖和干净机器
验证是不同的证据，不能由其中一项推断另一项。

| 平台 / 0.1 层级 | WebView | 打包产物 | 自动化 CI 覆盖 | 发布验证边界 |
| --- | --- | --- | --- | --- |
| Windows — 生产试用就绪 | WebView2 | `.zip` / 安装包 | 单元测试、按路径触发的 fastbuild 冒烟、阻塞的 GUI 与打包应用 E2E | 使用[干净机器安装、升级与签名清单](/zh/windows-release)；产物目前未签名 |
| macOS — **Beta** | WKWebView | `.app` / `.dmg` / `.zip` | 单元测试、按路径触发的 fastbuild 冒烟、阻塞的打包应用 E2E；GUI 发布前人工检查 | 需要凭据的签名、公证和干净机器验证尚未在 [issue #26](https://github.com/r1cardohj/pywing/issues/26) 完成 |
| Linux — **Preview** | WebKitGTK 4.1 | 目录包 | 单元测试、按路径触发的 fastbuild 冒烟和已声明的 Ubuntu 24.04 X11 GUI 冒烟 | 仅声明 [Linux Preview 矩阵](/zh/linux-preview) 中列出的组合 |

- PR 阶段的 CI 在 **Windows、macOS 和 Ubuntu** 上运行 Python 测试套件，并在
  Ubuntu 上运行 JavaScript 包测试和 Ruff。
- Windows GUI 冒烟以及 Windows/macOS 打包 IPC/插件 E2E 均为**阻塞检查**。打包
  E2E 覆盖命令、事件、插件、配置持久化和应用干净退出。
- 构建相关的 PR 以及每次 master 推送或手动触发都会在三个平台运行 fastbuild
  冒烟。原生 shim 和 launcher 构建仍仅在 master 推送或手动触发时运行。
- 新功能优先在 Windows 上开发。Linux 是验证最少的平台，遇到问题请反馈。

<a id="known-limitations-and-release-gates"></a>

## 已知限制与发布门槛

以下摘要指向权威流程和政策，不替代这些页面：

- **Windows：** launcher、原生 DLL、ZIP 内容和安装包均未做 Authenticode
  签名；SmartScreen 可能发出警告。干净机器验证和签名检查见
  [Windows 发布清单](/zh/windows-release)。
- **macOS：** 仍为 **Beta**。未签名或 CI 构建的产物不代表已通过公证发布。
  签名、公证和干净机器验证仍在 [issue #26](https://github.com/r1cardohj/pywing/issues/26)
  中跟踪。
- **Linux：** 支持仅限已声明的 [Preview 矩阵](/zh/linux-preview)。其他发行版/
  架构和原生 Wayland 行为未验证；纯 Wayland 全局快捷键不受支持。
- **API 兼容性：** 当前 `0.0.x` 发布**没有弃用周期**。
  [0.1 API 稳定性契约](/zh/api-stability) 定义 stable、experimental、internal
  边界，以及从 `0.1.0` 开始生效的兼容政策。

## CI 合并门槛

仓库维护者必须在 `master` 分支保护规则中将下列检查名称设为必需检查。仅修改
workflow 并不能阻止合并：

- `js-package` 和 `python-lint`；
- `test (ubuntu-latest)`、`test (macos-latest)` 和 `test (windows-latest)`；
- `gui-smoke (windows-latest)` 和 `gui-smoke (ubuntu-24.04)`；
- `packaged-e2e (windows-latest)` 和 `packaged-e2e (macos-latest)`；
- `fastbuild-smoke (ubuntu-latest)`、`fastbuild-smoke (macos-latest)` 和
  `fastbuild-smoke (windows-latest)`。

`ty` 仍是信息性检查，暂不应设为必需检查。这些检查首次出现在 PR 后，应将上述
精确名称加入分支保护。只有在重复运行确认没有系统性不稳定后才应设为必需；必需
检查失败时必须修复或明确重跑，不能忽略。

fastbuild 路径过滤覆盖 CI workflow、依赖清单、原生 launcher 源码、fastbuild 与
平台代码、插件、项目模板和 fastbuild 冒烟 fixture。无关 PR 上的三个矩阵任务会
在不 checkout、不构建的情况下报告成功，因此必需检查不会一直处于等待状态，
纯文档修改也能保持轻量。

### 时长与缓存

- `setup-uv` 按 runner 和 `uv.lock` 缓存 Python 包；`setup-node` 根据两个
  JavaScript lockfile 缓存 npm 包。
- 下载的 Python 3.12 fastbuild runtime 按 OS 缓存。缓存键包含
  `fastbuild/runtime.py`，runtime 裁剪逻辑变化时会使旧缓存失效。
- 在 2026-12-21 的 master 运行中，普通测试任务约需一分钟，缓存命中时 fastbuild
  任务约需 15 秒到两分钟。普通 PR 可按约五分钟加 runner 排队时间预估；冷缓存、
  下载和 Windows 安装包覆盖会耗时更长。
- PR 并发策略会取消已被新提交取代的运行。GUI、打包 E2E 和 fastbuild 任务分别
  设置 10、20 和 30 分钟超时，避免窗口或构建卡住后耗尽默认的六小时上限。

### macOS GUI 发布前人工门槛

托管 macOS GUI 自动化尚不足以稳定地作为合并门槛。给发布打标签前，必须在具有
活动桌面会话的 macOS 机器上运行以下命令，并确认每条命令都成功退出：

```bash
uv sync --group dev
uv run python scripts/smoke_gui.py
uv run python scripts/smoke_events.py
uv run python scripts/smoke_windows.py
```

确认窗口正常渲染、命令与事件往返完成、第二个窗口能打开并响应，以及所有应用都
干净退出。在发布记录中写明提交、macOS 版本和检查结果。任何一项失败都不得打
标签。此人工门槛是对阻塞的 macOS 打包应用 E2E 的补充，而不是替代。

## 各模块稳定程度

| 模块 | 状态 | 说明 |
| --- | --- | --- |
| `pyw` CLI（`init`、`new`、`dev`） | 变化中 | 命令已可用，参数与输出可能调整 |
| Python API（`App`、窗口、命令、事件） | 变化中 | 签名与默认值可能变化 |
| `@pywing/api`（npm） | 变化中 | 与 Python 侧命令对应，随版本一起发布 |
| 插件契约（`Plugin`、entry point） | 变化中 | `Plugin` 基类、生命周期钩子及 `pywing.toml` 配置项可能变化 |
| 内置插件 | 部分可用 | 剪贴板、文件对话框、通知、单实例、全局快捷键、配置 |
| 打包（`pyw build` / fastbuild） | Beta | 包结构、支持的目标格式及配置项可能变化 |
| Python 测试宿主（`pywing.testing.MockRuntime`） | Beta | 可以使用，但未冻结 |
| 前端 Mock（`@pywing/api/mocks`） | Beta | `mockInvoke` API 仍可能变化 |
| 文档 | 建设中 | 已发布 CLI、窗口、IPC 和插件参考 |

## 快速开始

```bash
mkdir my-app && cd my-app
python -m pip install pywing
pyw init
npm install
pyw dev
```

`pyw init` 会把 Vite + `src-pywing` 脚手架写入**当前目录**，若目标文件已存在则拒绝覆盖。
若要新建子目录，请使用 `pyw new my-app`。uv 仍然是可选的。

当前可用的指南：

- [CLI 参考](/zh/cli)
- [框架对比](/zh/framework-comparison)
- [可复现基准测试](/zh/benchmarks)
- [打包与故障排查](/zh/packaging)
- [Linux Preview 支持矩阵](/zh/linux-preview)
- [Windows 干净机器安装与发布清单](/zh/windows-release)
- [窗口 API](/zh/window)
- [命令、事件与错误](/zh/ipc)
- [插件 API](/zh/plugin-api)
- [编写插件](/zh/plugins)
- [前端 Mock](/zh/frontend-mocks)

## 文档路线图

不兼容版本之间的迁移说明仍在计划中。

## 反馈

pywing 在 GitHub 上公开开发：
[github.com/r1cardohj/pywing](https://github.com/r1cardohj/pywing)。在 beta 阶段，最有价值的反馈是：

- 附带平台、`pywing` 版本和最小复现步骤的 bug 报告
- 说明你依赖了哪些 API，方便评估不兼容变更的影响
- 构建应用过程中遇到的文档缺口

欢迎提交 [issue](https://github.com/r1cardohj/pywing/issues) 或发起
[discussion](https://github.com/r1cardohj/pywing/discussions)。
