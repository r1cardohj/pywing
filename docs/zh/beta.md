# 0.1 状态与稳定性

[English](/beta) | 中文

::: tip 0.1.0 正式版
当前版本是 **`0.1.0`**——首个 0.1 正式版。Stable API 的兼容承诺自现在起
遵循 [API 稳定性契约](/zh/api-stability)。各平台支持层级仍有差异，产物未做
代码签名；已验证与豁免的门槛、已知限制请阅读
[0.1.0 发布说明](https://github.com/r1cardohj/pywing/blob/master/CHANGELOG.md)。

- `0.1.x` 内不破坏 Stable 接口；允许新增可选参数和增量 API。
- `0.1.x` 补丁版本将修复 `0.1.0` 后发现的缺陷与发布阻塞问题。
- CI、人工发布门槛和外部测试是不同的验证环节。
:::

本页汇总发布与稳定性信息。

## 当前版本

| 包 | 版本 | 仓库 |
| --- | --- | --- |
| `pywing`（Python） | `0.1.0` | [PyPI](https://pypi.org/project/pywing/) |
| `@pywing/api`（JS/TS） | `0.1.0` | [npm](https://www.npmjs.com/package/@pywing/api) |

两个包版本号同为 `0.1.0` 并同步发布。与 RC1（使用 `rc` 标签）不同，正式版
npm 包发布在 **`latest`** dist-tag 下，直接 `npm install @pywing/api` 即会安装 `0.1.0`。

### 锁定版本

```bash
# Python
python -m pip install "pywing==0.1.0"
# 可选：uv add "pywing==0.1.0"
```

```json
{
  "dependencies": {
    "@pywing/api": "0.1.0"
  }
}
```

已有前端项目可运行 `npm install --save-exact @pywing/api@0.1.0`。

## 0.1.0 意味着什么

- **兼容承诺生效：** [API 稳定性契约](/zh/api-stability) 中列出的 Stable
  接口在 `0.1.x` 内不会破坏兼容。
- **平台支持不均衡：** Windows 是首要目标；macOS 仍为 Beta，Linux 只有范围
  明确且有限的 Preview 矩阵。
- **发布门槛记录公开：** `0.1.0` 有两项预发布前门槛经维护者决定豁免——独立
  外部测试者实测（#35）和 macOS 桌面交互 GUI 冒烟。两者均在
  [0.1.0 发布说明](https://github.com/r1cardohj/pywing/blob/master/CHANGELOG.md)
  中如实记录，未标记为已完成。
- **后续路线：** 可选 `fs` 插件（#55）、Windows 浏览器加速键默认值（#56）、
  原生菜单增强（#57）和关闭拦截（#58）计划在 `0.1.x`/`0.2` 版本中提供。

<a id="platform-support"></a>

## 平台支持

以下是 `0.1.0` 生效的 **0.1 平台层级**。CI 覆盖、桌面交互冒烟和干净机器
验证是不同的证据，不能互相推断。

| 平台 / 0.1 层级 | WebView | 打包产物 | 自动化 CI 覆盖 | 发布验证边界 |
| --- | --- | --- | --- | --- |
| Windows — 生产试用就绪 | WebView2 | `.zip` / 安装包 | 单元测试、按路径触发的 fastbuild 冒烟、阻塞的 GUI 与打包应用 E2E | 使用[干净机器安装、升级与签名清单](/zh/windows-release)；产物目前未签名 |
| macOS — **Beta** | WKWebView | `.app` / `.dmg` / `.zip` | 单元测试、按路径触发的 fastbuild 冒烟、阻塞的打包应用 E2E（`0.1.0` 豁免桌面交互冒烟） | `0.1.0` 未签名也未公证；签名、公证与干净机器验证仍未验证 |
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
- **macOS：** 仍为 **Beta**。产物未签名、未公证；签名、公证与干净机器验证
  （#26）已明确移出 `0.1.0` 门槛。桌面交互冒烟在 `0.1.0` 中豁免，macOS 依赖
  CI 中阻塞的打包应用 E2E。
- **Linux：** 支持仅限已声明的 [Preview 矩阵](/zh/linux-preview)。其他发行版/
  架构和原生 Wayland 行为未验证；纯 Wayland 全局快捷键不受支持。
- **Windows 浏览器快捷键：** `0.1.0` 中 WebView2 默认浏览器加速键仍开启
  （#56），页面若未在 `keydown` 捕获阶段调用 `preventDefault()`，`Ctrl+P`、
  `Ctrl+F`、`Ctrl+R` 可能触发浏览器打印/查找/刷新。原生默认值修复计划在
  `0.1.x` 补丁中提供。
- **API 兼容性：** [0.1 API 稳定性契约](/zh/api-stability) 定义的兼容政策自
  `0.1.0` 正式生效。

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

托管 macOS GUI 自动化尚不足以稳定地作为合并门槛。`0.1.0` 的这项桌面交互
门槛经维护者决定**显式豁免**（已在发布说明中记录）。对于后续执行该门槛的
版本，必须在具有活动桌面会话的 macOS 机器上运行以下命令，并确认每条命令都
成功退出：

```bash
uv sync --group dev
uv run python scripts/smoke_gui.py
uv run python scripts/smoke_events.py
uv run python scripts/smoke_windows.py
```

确认窗口正常渲染、命令与事件往返完成、第二个窗口能打开并响应，以及所有应用都
干净退出。在发布记录中写明提交、macOS 版本和检查结果。任何一项失败都不得打
标签。此人工门槛是对阻塞的 macOS 打包应用 E2E 的补充，而不是替代。

## 0.1 API 稳定性

[API 稳定性契约](/zh/api-stability) 是 stable、experimental、internal 接口的
权威清单。`0.1.0` 正式版冻结这一边界，稳定 API 的不破坏变更承诺同步生效。

## 快速开始

```bash
mkdir my-app && cd my-app
python -m pip install "pywing==0.1.0"
pyw init
npm install
pyw dev
```

`pyw init` 会把 Vite + `src-pywing` 脚手架写入**当前目录**，若目标文件已存在则拒绝覆盖。
若要新建子目录，请使用 `pyw new my-app`。uv 仍然是可选的。

当前可用的指南：

- [0.1.0 发布说明](https://github.com/r1cardohj/pywing/blob/master/CHANGELOG.md)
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
[github.com/r1cardohj/pywing](https://github.com/r1cardohj/pywing)。在 RC 阶段，最有价值的反馈是：

- 附带平台、`pywing` 版本和最小复现步骤的 bug 报告
- 说明你依赖了哪些 API，方便评估不兼容变更的影响
- 构建应用过程中遇到的文档缺口

欢迎提交 [issue](https://github.com/r1cardohj/pywing/issues) 或发起
[discussion](https://github.com/r1cardohj/pywing/discussions)。
