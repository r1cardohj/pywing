# 框架对比

[English](/framework-comparison) | 中文

::: info 范围与方法
本页依据各项目的官方文档或官方源码仓库，对比 pywing、pywebview、PyTauri 和
Electron，资料核对日期为 **2026-12-22**。对比内容是架构、打包方式和公开的支持政策，
不是成熟度排名。其他项目的支持政策与 pywing 的发布层级并不等价。

pywing 一栏描述的是 **0.1 目标**。当前 `0.0.x` 包仍处于 Beta 阶段；
见 [Beta 状态与稳定性](/zh/beta)。
:::

## 概览

| 范围 | pywing | pywebview | PyTauri | Electron |
| --- | --- | --- | --- | --- |
| 后端语言 | Python 3.12+ 命令、事件与插件 | Python 3.10+ 应用代码 | Python 应用代码通过 PyO3 集成到 Rust Tauri 宿主 | Node.js 主进程中的 JavaScript 或 TypeScript |
| 运行时模型 | Python 后端加原生 OS 宿主；类型化的 JavaScript/TypeScript 前端 API | Python API 创建原生窗口并提供 JavaScript ↔ Python 通信 | Python 通过 PyO3 在 Tauri 应用内运行；标准流程使用 Rust 编译器，`pytauri-wheel` 则提供预编译路径 | 一个 Node.js 主进程管理 Chromium 渲染进程；preload 脚本连接渲染进程与主进程能力 |
| 前端 | Vite、JavaScript/TypeScript 与 `@pywing/api` | HTML、CSS 和 JavaScript，不要求特定前端框架 | 不限定前端框架；教程使用 TypeScript/JavaScript | Chromium 渲染进程中的 HTML、CSS 和 JavaScript/TypeScript |
| Web 引擎 | Windows 使用系统 WebView2，macOS 使用 WKWebView，已声明的 Linux Preview 使用 WebKitGTK 4.1 | 平台后端包括 Windows 的 EdgeChromium 或 WinUI 3（均为 WebView2）、macOS 的 WKWebView，以及 Linux 的 GTK WebKit2 或 Qt WebEngine/QtWebKit | 使用 Tauri 的平台 WebView：Windows 的 WebView2、macOS 的 WKWebView、Linux 的 `webkit2gtk` | Electron 内嵌 Chromium 和 Node.js；其渲染器不使用系统 WebView |
| 打包 | 集成的 `pyw build` / fastbuild 使用精简的独立 Python 运行时；目录包、Windows ZIP/安装包和 macOS `.app`/`.dmg`/`.zip`，以平台矩阵为准 | 官方 freezing 指南记录了 Windows/Linux 的 PyInstaller、macOS 的 py2app，以及另一种选择 Nuitka | 可作为 Python wheel 分发，或通过 `tauri-cli` 构建独立 Tauri 应用；独立应用指南会打包 `python-build-standalone` | 官方推荐 Electron Forge 作为打包/分发工具，也记录了使用预编译二进制或 `asar` 归档的手工打包方式 |
| 公开支持范围 | 0.1 目标为 **Windows production-trial readiness（生产试用就绪）、macOS Beta、Linux Preview**。这些是 pywing 自有层级，带有明确的验证边界 | 官方文档列出 Windows、macOS、Linux（GTK 或 Qt）和 Android；渲染器与依赖要求因平台而异 | PyTauri 是独立的社区驱动 Tauri 绑定。应按选定的 PyTauri/Tauri 版本确认平台和工具链要求；它未获得 Tauri 项目的官方背书 | 每个发布版本提供 Windows、macOS 和 Linux 二进制。按其发布政策，Electron 团队支持最新三个稳定主版本 |

桌面 OS 名称相同不代表支持程度相同。尤其要区分：构建成功、CI 冒烟、
产物签名、产物公证和干净机器安装是不同的验证步骤。

## 架构差异，而非排名

### Python 集成

- **pywing** 向 Vite 前端暴露 Python 命令、事件和插件，并自带 fastbuild 打包路径。
- **pywebview** 是 Python 原生的窗口/WebView 封装，提供 JavaScript ↔ Python
  通信，并使用独立的应用 freezing 工具。
- **PyTauri** 通过 PyO3 将 Python 接入 Tauri。标准路径包含 Rust/Tauri 工具链；
  `pytauri-wheel` 改变的是本机编译器要求，而不是底层 Tauri/Rust 架构。
- **Electron** 将应用后端代码放在 Node.js 主进程中。其公开的核心模型不内嵌
  Python 后端。

### 系统 WebView 与捆绑 Chromium

pywing 和 PyTauri/Tauri 使用上表列出的平台 WebView。pywebview 也支持系统
WebView 路径和可选的 Qt 后端，因此引擎分发方式取决于所选后端。Electron 则随
应用附带 Chromium 运行时。这些是架构差异，本身不能证明某个选项更适合特定应用。

### 打包与发布支持是两个问题

打包命令能生成产物，不等于已经支持安装、签名、公证、升级或干净机器部署。
应分别检查所选框架版本的打包文档和发布政策。pywing 可从
[0.1 支持矩阵](/zh/beta#platform-support)、[打包指南](/zh/packaging) 和
[已知限制](/zh/beta#known-limitations-and-release-gates) 开始。

## 不作未实测的性能声明

本对比**不声称**任何框架启动更快、内存更少、产物更小或 IPC 吞吐量更高。
本仓库没有可支撑这些结论的受控、同一应用跨框架基准测试。应用代码、前端
资源、运行时配置和测试环境都可能影响测量结果。

pywing 已实际记录并附带环境与复现说明的数据见[可复现基准测试](/zh/benchmarks)。
基于性能做选择之前，请在目标系统上运行等价工作负载。

## pywing 选型检查清单

在 0.1 应用中选用 pywing 前，请阅读：

- [平台支持矩阵与 CI 边界](/zh/beta#platform-support)
- [已知限制与发布门槛](/zh/beta#known-limitations-and-release-gates)
- [0.1 API 稳定性与兼容政策](/zh/api-stability)
- [Windows 干净机器检查清单](/zh/windows-release)
- [Linux Preview 矩阵](/zh/linux-preview)

macOS 仍保持 **Beta**，因为签名、公证和干净机器发布验证尚未完成；
[issue #26](https://github.com/r1cardohj/pywing/issues/26) 跟踪这项依赖外部凭据的门槛。

## 官方来源

### pywebview

- [介绍与平台概览](https://pywebview.flowrl.com/guide/)
- [安装以及 Python/依赖要求](https://pywebview.flowrl.com/guide/installation)
- [Web 引擎与渲染器选择](https://pywebview.flowrl.com/guide/web_engine)
- [应用 freezing](https://pywebview.flowrl.com/guide/freezing)

### PyTauri 与 Tauri

- [PyTauri 0.8 概览、PyO3 关系与项目状态](https://pytauri.github.io/pytauri/0.8/)
- [入门以及前端/工具链布局](https://pytauri.github.io/pytauri/0.8/usage/tutorial/getting-started/)
- [独立可执行文件打包](https://pytauri.github.io/pytauri/0.8/usage/tutorial/build-standalone/)
- [Tauri 2 WebView 版本](https://v2.tauri.app/reference/webview-versions/)

### Electron

- [进程模型](https://www.electronjs.org/docs/latest/tutorial/process-model)
- [应用打包与分发](https://www.electronjs.org/docs/latest/tutorial/application-distribution)
- [官方仓库 README 中的平台支持](https://github.com/electron/electron#platform-support)
- [受支持版本政策](https://www.electronjs.org/docs/latest/tutorial/electron-timelines)

### pywing

- [Beta 状态、支持矩阵与稳定性](/zh/beta)
- [打包与故障排查](/zh/packaging)
- [Windows 发布流程](/zh/windows-release)
- [Linux Preview 矩阵](/zh/linux-preview)
