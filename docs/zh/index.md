---
layout: home

hero:
  name: pywing
  text: 用 Python 和系统 WebView 构建桌面应用
  tagline: Beta 版本 — API 随时可能发生不兼容变更，且不会提前通知。
  image:
    src: /mascot.png
    alt: pywing 吉祥物
  actions:
    - theme: brand
      text: Beta 状态与稳定性
      link: /zh/beta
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

::: danger Beta 软件
**pywing 目前处于 Beta 阶段。** 本站介绍的都是预发布软件：公开 API（Python 与
`@pywing/api`）可能在任何版本（包括补丁版本）中被重命名、移除或以不兼容的方式修改。
请在实际项目中锁定精确版本，并做好升级时修改代码的准备。

当前稳定程度见 [Beta 状态与稳定性](/zh/beta)。
:::

## 快速开始

```bash
uv init my-app && cd my-app
uv add pywing
uv run pyw init
uv run pyw dev
```

`pyw init` 会把 Vite + `src-pywing` 脚手架写入**当前目录**（若目标文件已存在则拒绝覆盖）。
若要新建子目录，可用：`uv run pyw new my-app`。

## 文档状态

本文档站刚刚上线，内容仍在逐步补充。目前可用的页面有
[Beta 状态与稳定性](/zh/beta)、[0.1 API 稳定性](/zh/api-stability)、
[编写插件](/zh/plugins)、[前端 Mock](/zh/frontend-mocks)。更多指南（CLI、窗口 API、事件、打包）正在计划中。
