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

本页是发布与稳定性信息的占位页，会随着 beta 推进以及在稳定版发布前不断补充。

## 当前版本

| 包 | 版本 | 仓库 |
| --- | --- | --- |
| `pywing`（Python） | `0.0.5` | [PyPI](https://pypi.org/project/pywing/) |
| `@pywing/api`（JS/TS） | `0.0.4` | [npm](https://www.npmjs.com/package/@pywing/api) |

两者有新版本时请尽量保持一致。本次 Python 发布（`0.0.5`）未 bump npm 包；
在下一次前端 API 发布前请继续锁定 `@pywing/api` 为 `0.0.4`。

### 锁定版本

```bash
# Python
uv add "pywing==0.0.5"
# 或：pip install "pywing==0.0.5"
```

```json
{
  "dependencies": {
    "@pywing/api": "0.0.4"
  }
}
```

## Beta 意味着什么

- **能用，但在变。** 现在就可以用 pywing 构建并发布真实应用，尤其适合原型和内部工具。
- **API 未冻结。** 名称、签名、默认值、事件名和配置项都可能在没有弃用期的情况下变化。
- **平台支持不均衡。** Windows 是首要目标；macOS 与 Linux 已支持，但验证程度较低（见下表）。
- **文档尚不完整。** 本站刚上线，不少章节仍是占位内容。

## 平台支持

| 平台 | WebView | 后端 | 打包产物 | CI 覆盖 |
| --- | --- | --- | --- | --- |
| Windows | WebView2 | Win32 + `pywing_native.dll` | `.zip` / 安装包 | 单元测试、fastbuild 冒烟、非阻塞 GUI 冒烟 |
| macOS | WKWebView | AppKit（`pyobjc`） | `.app` / `.dmg` / `.zip` | 单元测试、fastbuild 冒烟、非阻塞 GUI 冒烟 |
| Linux | WebKitGTK | GTK + WebKitGTK | 目录包 | 仅在 master 推送时跑 fastbuild 冒烟；GUI 测试未进入 CI |

- PR 阶段的 CI 在 **Windows 和 macOS** 上运行 Python 测试套件，在 Linux 上运行
  JavaScript 包测试。
- GUI 冒烟测试在 Windows 和 macOS 上运行，但目前是**非阻塞**的，因为托管 runner
  对真实窗口的支持并不完全可靠。
- 新功能优先在 Windows 上开发。Linux 是验证最少的平台，遇到问题请反馈。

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
| 文档 | 建设中 | 本站目前是占位优先的 beta 版本 |

## 快速开始

```bash
uv init my-app && cd my-app
uv add pywing
uv run pyw init
uv run pyw dev
```

`pyw init` 会把 Vite + `src-pywing` 脚手架写入**当前目录**，若目标文件已存在则拒绝覆盖。
若要新建子目录，请使用 `uv run pyw new my-app`。

当前可用的指南：

- [编写插件](/zh/plugins)
- [前端 Mock](/zh/frontend-mocks)

## 已知缺口与文档路线图

以下章节仍在计划中，后续会补到这里：

- CLI 参考（`pyw init`、`new`、`dev`、`build`、`plugin`）
- 窗口 API 参考与窗口配置
- 事件与 IPC 模型（命令、流式事件、错误处理）
- 打包指南（`pyw build`、`pywing.toml` 的 `[build]` 配置、代码签名）
- 各平台后端的能力对照表
- 不兼容版本之间的迁移说明

## 反馈

pywing 在 GitHub 上公开开发：
[github.com/r1cardohj/pywing](https://github.com/r1cardohj/pywing)。在 beta 阶段，最有价值的反馈是：

- 附带平台、`pywing` 版本和最小复现步骤的 bug 报告
- 说明你依赖了哪些 API，方便评估不兼容变更的影响
- 构建应用过程中遇到的文档缺口

欢迎提交 [issue](https://github.com/r1cardohj/pywing/issues) 或发起
[discussion](https://github.com/r1cardohj/pywing/discussions)。
