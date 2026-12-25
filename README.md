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

English | [中文](README.zh-CN.md)

pywing is a lightweight desktop app framework in Python instead of Rust: a Vite frontend with a Python backend using native OS APIs and the system WebView (WebView2 on Windows, WKWebView on macOS, WebKitGTK on Linux). `pyw build` packages apps with fastbuild into a pruned standalone Python runtime. Wheels ship prebuilt native launchers, so packaging does not need a local C++ toolchain.

- **Platform notes:** Windows is the primary target; macOS is Beta; Linux support is Preview (Ubuntu 24.04 X11 / WebKitGTK 4.1). Windows and macOS artifacts are unsigned by default.

## Quick start

```bash
python -m pip install pywing
mkdir my-app && cd my-app
pyw init
npm install
pyw dev
```

To create a subdirectory in one step: `pyw new my-app` (then `cd my-app && pyw dev`). Frontend templates default to strict TypeScript with generated typed IPC clients (`--js` for plain JavaScript).

## Documentation

- [Quickstart](docs/index.md) (English) · [快速开始](docs/zh/index.md)（中文）
- [API reference](docs/api.md) (English) · [API 参考](docs/zh/api.md)（中文）
- [Release notes & known limitations](CHANGELOG.md)
- Docs site source lives in [`docs/`](docs/) (`cd docs && npm install && npm run dev`).
