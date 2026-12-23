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

pywing is a lightweight, cross-platform desktop app framework built in Python instead of Rust: a Vite frontend with a Python backend using native OS APIs and the system WebView (WebView2 on Windows, WKWebView on macOS, WebKitGTK on Linux). `pyw build` packages apps with fastbuild into a pruned standalone Python runtime (directory, macOS `.app`/`.dmg`/`.zip`, or Windows `.zip`/installer) and stays lightweight at runtime. Wheels ship CI-built native launchers, so packaging does not need a local C++ toolchain by default (compile-from-source remains a fallback).

> **0.1.0 is out:** the Stable API compatibility policy is now in effect. Platform tiers vary (Windows production-trial, macOS Beta, Linux Preview) and artifacts are unsigned; see the [0.1.0 release notes](CHANGELOG.md) for verified gates and deferred checks.

## 0.1 support and framework choices

The 0.1 target is **Windows production-trial readiness, macOS Beta, and Linux Preview**. These tiers have different verification boundaries; a green CI job is not a clean-machine release certification.

- [0.1.0 release notes](CHANGELOG.md)
- [Platform support matrix and CI coverage](docs/beta.md#platform-support)
- [Known limitations and release gates](docs/beta.md#known-limitations-and-release-gates)
- [0.1 API stability and compatibility policy](docs/api-stability.md)
- [Objective comparison with pywebview, PyTauri, and Electron](docs/framework-comparison.md)

## QuickStart

```bash
uv init my-app && cd my-app
uv add "pywing==0.1.0"
uv run pyw init
uv run pyw dev
```

`pyw init` scaffolds Vite + `src-pywing` into the **current directory** (refuses if those files already exist). To create a subdirectory instead: `uv run pyw new my-app`.

CLI, window, IPC, and plugin references: [`docs/cli.md`](docs/cli.md), [`docs/window.md`](docs/window.md), [`docs/ipc.md`](docs/ipc.md), [`docs/plugin-api.md`](docs/plugin-api.md)

Plugin guide: [Writing plugins](docs/plugins.md)

Build, install, and troubleshoot an app: [Packaging guide](docs/packaging.md). Linux is a narrowly verified [Preview](docs/linux-preview.md).

Frontend tests without the desktop shell: [Frontend mocks](docs/frontend-mocks.md) (`mockInvoke` from `@pywing/api/mocks`)

Measured build, startup, memory, and IPC baseline: [Reproducible benchmarks](docs/benchmarks.md)

Docs site (VitePress, 0.1 RC): source lives in [`docs/`](docs/). Preview locally with `cd docs && npm install && npm run dev`.
