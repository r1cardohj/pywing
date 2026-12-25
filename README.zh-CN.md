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

pywing 是一个使用 Python（而不是 Rust）构建的轻量级桌面应用框架：Vite 前端 + Python 后端，直接调用系统 API 和系统自带 WebView（Windows 为 WebView2，macOS 为 WKWebView，Linux 为 WebKitGTK）。`pyw build` 通过 fastbuild 把应用打包成精简的独立 Python 运行时。Wheel 自带预编译 launcher，默认打包不需要本机 C++ 工具链。

- **平台说明：** Windows 为首要目标；macOS 为 Beta；Linux 仅支持有限 Preview（Ubuntu 24.04 X11 / WebKitGTK 4.1）。Windows 和 macOS 产物默认未签名。

## 快速开始

```bash
python -m pip install pywing
mkdir my-app && cd my-app
pyw init
npm install
pyw dev
```

直接新建子目录可用：`pyw new my-app`（然后 `cd my-app && pyw dev`）。脚手架默认生成严格 TypeScript 与类型化 IPC 客户端（传 `--js` 则生成纯 JavaScript）。

## 文档

- [快速开始](docs/zh/index.md) · [Quickstart (EN)](docs/index.md)
- [API 参考](docs/zh/api.md) · [API reference (EN)](docs/api.md)
- [发布说明与已知限制](CHANGELOG.md)
- 文档站源码在 [`docs/`](docs/)，本地预览：`cd docs && npm install && npm run dev`。
