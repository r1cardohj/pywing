---
layout: home

hero:
  name: pywing
  text: 用 Python 和系统 WebView 构建桌面应用
  tagline: 0.1 候选发布版本 — 请锁定相互匹配的 Python 与前端包版本。
  image:
    src: /mascot.png
    alt: pywing 吉祥物
  actions:
    - theme: brand
      text: RC 状态与稳定性
      link: /zh/beta
    - theme: alt
      text: CLI 参考
      link: /zh/cli
    - theme: alt
      text: 编写插件
      link: /zh/plugins
    - theme: alt
      text: GitHub
      link: https://github.com/r1cardohj/pywing

features:
  - title: 系统 WebView
    details: Windows 上使用 WebView2，macOS 上使用 WKWebView，Linux 上使用 WebKitGTK，不打包浏览器内核。
  - title: Python 后端
    details: 在 Python 3.12+ 中定义异步命令、发送事件，并直接调用系统原生 API。
  - title: Vite 前端
    details: 类型化的 @pywing/api 绑定，以及无需桌面壳即可测试前端的 mockInvoke。
  - title: 轻量打包
    details: pyw build 通过 fastbuild 打包精简的独立 Python 运行时。
---

::: warning 0.1 候选发布版本
**`0.1.0rc1` 是预发布候选版本，不是最终 `0.1.0`。** 请锁定相互匹配的 Python
与 `@pywing/api` 精确版本。正式版前计划只接受阻塞发布的修复；兼容承诺从
`0.1.0` 开始生效。

支持层级与发布门槛见 [RC 状态与稳定性](/zh/beta)。
:::

## 快速开始

```bash
mkdir my-app && cd my-app
python -m pip install "pywing==0.1.0rc1"
pyw init
npm install
pyw dev
```

`pyw init` 会把 Vite + `src-pywing` 脚手架写入**当前目录**（若目标文件已存在则拒绝覆盖）。
若要新建子目录，可用：`pyw new my-app`。uv 是可选的（`uv add "pywing==0.1.0rc1"` /
`uv run pyw init`）。

## 文档

### 支持与项目政策

- [0.1.0rc1 发布说明](https://github.com/r1cardohj/pywing/blob/master/CHANGELOG.md)
- [0.1 平台支持矩阵](/zh/beta#platform-support) — Windows 生产试用就绪、macOS Beta、Linux Preview，以及 CI 边界
- [已知限制与发布门槛](/zh/beta#known-limitations-and-release-gates)
- [0.1 API 稳定性与兼容政策](/zh/api-stability)
- [框架对比](/zh/framework-comparison) — pywing、pywebview、PyTauri 和 Electron，不含未实测的性能声明

### 指南与 API 参考

- [CLI 参考](/zh/cli) — `init`、`new`、`dev`、`build`、`plugin`、`doctor`
- [打包与故障排查](/zh/packaging)
- [Linux Preview 支持矩阵](/zh/linux-preview)
- [Windows 干净机器与发布清单](/zh/windows-release)
- [窗口 API](/zh/window)
- [命令、事件与错误](/zh/ipc)
- [安全](/zh/security)
- [插件 API](/zh/plugin-api)
- [可复现基准测试](/zh/benchmarks)
- [编写插件](/zh/plugins)
- [前端 Mock](/zh/frontend-mocks)
