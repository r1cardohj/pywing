<p align="center">
  <img src="https://raw.githubusercontent.com/r1cardohj/pywing/master/docs/public/logo.svg" width="96" height="96" alt="pywing logo">
</p>

# pywing

[![CI](https://github.com/r1cardohj/pywing/actions/workflows/ci.yml/badge.svg?branch=master)](https://github.com/r1cardohj/pywing/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/pywing.svg)](https://pypi.org/project/pywing/)
[![npm](https://img.shields.io/npm/v/@pywing/api.svg)](https://www.npmjs.com/package/@pywing/api)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-blue.svg)](pyproject.toml)
[![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20macOS%20%7C%20Linux-lightgrey.svg)](#)

[English](README.md) | 中文

pywing 是一个使用 Python（而不是 Rust）构建的轻量级跨平台桌面应用框架：采用 Vite 前端 + Python 后端，直接调用系统原生 API 和系统 WebView（Windows 上为 WebView2，macOS 上为 WKWebView，Linux 上为 WebKitGTK）。`pyw build` 通过 fastbuild 打包为精简的独立 Python 运行时（目录包、macOS `.app`/`.dmg`/`.zip`，或 Windows `.zip`/安装包），运行时同样保持轻量。Wheel 会附带 CI 预编译的原生 launcher，因此默认打包不需要本机 C++ 工具链（缺少预编译文件时仍可回退到本地编译）。

> **0.1.0 正式版已发布：** Stable API 兼容承诺正式生效。各平台层级不同（Windows 生产试用就绪、macOS Beta、Linux Preview），产物未做代码签名；已验证与豁免的发布门槛见 [0.1.0 发布说明](CHANGELOG.md)。

## 0.1 支持与框架选型

0.1 的目标是 **Windows 生产试用就绪、macOS Beta、Linux Preview**。各层级的验证边界不同；CI 通过不等于干净机器发布认证。

- [0.1.0 发布说明](CHANGELOG.md)
- [平台支持矩阵与 CI 覆盖](docs/zh/beta.md#platform-support)
- [已知限制与发布门槛](docs/zh/beta.md#known-limitations-and-release-gates)
- [0.1 API 稳定性与兼容政策](docs/zh/api-stability.md)
- [与 pywebview、PyTauri、Electron 的客观对比](docs/zh/framework-comparison.md)

## QuickStart

```bash
uv init my-app && cd my-app
uv add "pywing==0.1.0"
uv run pyw init
uv run pyw dev
```

`pyw init` 会把 Vite + `src-pywing` 脚手架写入**当前目录**（若目标文件已存在则拒绝覆盖）。若要新建子目录，可用：`uv run pyw new my-app`。

CLI、窗口、IPC 与插件参考：[`docs/zh/cli.md`](docs/zh/cli.md)、[`docs/zh/window.md`](docs/zh/window.md)、[`docs/zh/ipc.md`](docs/zh/ipc.md)、[`docs/zh/plugin-api.md`](docs/zh/plugin-api.md)

插件开发指南：[编写 pywing 插件](docs/zh/plugins.md)

构建、安装与故障排查：[打包指南](docs/zh/packaging.md)。Linux 仅支持经过有限验证的 [Preview](docs/zh/linux-preview.md)。

不启动桌面壳的前端测试：[前端 Mock](docs/zh/frontend-mocks.md)（`@pywing/api/mocks` 的 `mockInvoke`）

构建、启动、内存与 IPC 实测基线：[可复现基准测试](docs/zh/benchmarks.md)

文档站（VitePress，0.1 RC）：源码位于 [`docs/`](docs/)，本地预览：`cd docs && npm install && npm run dev`。
