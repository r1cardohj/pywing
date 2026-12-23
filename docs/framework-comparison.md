# Framework comparison

English | [中文](/zh/framework-comparison)

::: info Scope and method
This page compares pywing, pywebview, PyTauri, and Electron using their official
documentation or official source repositories, checked on **2026-12-22**. It
compares architecture, packaging, and documented support—not maturity rankings.
Other projects' support policies are not equivalent to pywing's release tiers.

The pywing entries describe the **0.1** release (starting at `0.1.0`); see
[0.1 status & stability](/beta) for platform tiers and known limitations.
:::

## At a glance

| Area | pywing | pywebview | PyTauri | Electron |
| --- | --- | --- | --- | --- |
| Backend language | Python 3.12+ commands, events, and plugins | Python 3.10+ application code | Python application code integrated with a Rust Tauri host through PyO3 | JavaScript or TypeScript in the Node.js main process |
| Runtime model | Python backend plus a native OS host; typed JavaScript/TypeScript frontend API | Python API creates native windows and provides JavaScript ↔ Python communication | Python runs inside a Tauri application through PyO3; the standard workflow uses a Rust compiler, while `pytauri-wheel` provides a prebuilt route | One Node.js main process controls Chromium renderer processes; preload scripts bridge renderer and main-process capabilities |
| Frontend | Vite with JavaScript/TypeScript and `@pywing/api` | HTML, CSS, and JavaScript; no particular frontend framework is required | Frontend framework is not prescribed; the tutorial uses TypeScript/JavaScript | HTML, CSS, and JavaScript/TypeScript in Chromium renderer processes |
| Web engine | System WebView2 on Windows, WKWebView on macOS, and WebKitGTK 4.1 in the declared Linux Preview | Platform backends include EdgeChromium or WinUI 3 (both WebView2) on Windows, WKWebView on macOS, and GTK WebKit2 or Qt WebEngine/QtWebKit on Linux | Uses Tauri's platform WebView: WebView2 on Windows, WKWebView on macOS, and `webkit2gtk` on Linux | Electron embeds Chromium and Node.js; it does not use the system WebView for its renderer |
| Packaging | Integrated `pyw build` / fastbuild with a pruned standalone Python runtime; directory, Windows ZIP/installer, and macOS `.app`/`.dmg`/`.zip`, subject to the platform matrix | Official freezing guide documents PyInstaller for Windows/Linux, py2app for macOS, and Nuitka as another option | Can be distributed as a Python wheel or built as a standalone Tauri application with `tauri-cli`; the standalone guide bundles `python-build-standalone` | Electron Forge is the recommended packaging/distribution tool; manual packaging with prebuilt binaries or an `asar` archive is also documented |
| Documented support scope | **Windows production-trial readiness, macOS Beta, Linux Preview** for the 0.1 target. These are pywing-specific tiers with explicit verification limits. | Official documentation lists Windows, macOS, Linux (GTK or Qt), and Android; renderer and dependency requirements vary by platform | PyTauri is an independent, community-driven Tauri binding. Confirm platform and toolchain requirements for the selected PyTauri/Tauri release; it is not officially endorsed by the Tauri project | Each release provides Windows, macOS, and Linux binaries. The Electron team supports the latest three stable major versions under its release policy |

A shared desktop OS name does not mean identical support. In particular, a
successful build, CI smoke test, signed artifact, notarized artifact, and
clean-machine installation are different verification steps.

## Architecture differences without a ranking

### Python integration

- **pywing** exposes Python commands, events, and plugins to a Vite frontend and
  includes its own fastbuild packaging path.
- **pywebview** is a Python-native window/WebView wrapper with JavaScript ↔
  Python communication and separate application-freezing tools.
- **PyTauri** connects Python to Tauri through PyO3. Its standard path includes
  the Rust/Tauri toolchain; `pytauri-wheel` changes the local compiler
  requirement, not the underlying Tauri/Rust architecture.
- **Electron** places application backend code in the Node.js main process. Its
  documented core model does not embed a Python backend.

### System WebView versus bundled Chromium

pywing and PyTauri/Tauri use the platform WebViews listed above. pywebview also
supports system WebView paths and selectable Qt backends, so engine distribution
depends on the selected backend. Electron ships its Chromium runtime with the
application. These are architectural distinctions, not by themselves evidence
about which option is preferable for a particular application.

### Packaging and release support are separate questions

A packaging command can produce an artifact without establishing installer,
signing, notarization, upgrade, or clean-machine support. Check the selected
framework version's packaging documentation and release policy separately. For
pywing, start with the [0.1 support matrix](/beta#platform-support),
[packaging guide](/packaging), and [known limitations](/beta#known-limitations-and-release-gates).

## No unmeasured performance claims

This comparison does **not** claim that any framework starts faster, uses less
memory, produces smaller artifacts, or provides higher IPC throughput. This
repository does not contain a controlled, same-application cross-framework
benchmark supporting such claims. Application code, frontend assets, runtime
configuration, and test environment can all affect those measurements.

For measurements that pywing has actually recorded, with environment and
reproduction details, see [Reproducible benchmarks](/benchmarks). Run an
equivalent workload on target systems before making a performance-based choice.

## pywing-specific decision checklist

Before selecting pywing for a 0.1 application, read:

- [Platform support matrix and CI boundaries](/beta#platform-support)
- [Known limitations and release gates](/beta#known-limitations-and-release-gates)
- [0.1 API stability and compatibility policy](/api-stability)
- [Windows clean-machine checklist](/windows-release)
- [Linux Preview matrix](/linux-preview)

macOS remains **Beta** because signing, notarization, and clean-machine release
validation are not complete; [issue #26](https://github.com/r1cardohj/pywing/issues/26)
tracks that external credential-dependent gate.

## Official sources

### pywebview

- [Introduction and platform overview](https://pywebview.flowrl.com/guide/)
- [Installation and Python/dependency requirements](https://pywebview.flowrl.com/guide/installation)
- [Web engines and renderer selection](https://pywebview.flowrl.com/guide/web_engine)
- [Freezing applications](https://pywebview.flowrl.com/guide/freezing)

### PyTauri and Tauri

- [PyTauri 0.8 overview, PyO3 relationship, and project status](https://pytauri.github.io/pytauri/0.8/)
- [Getting started and frontend/toolchain layout](https://pytauri.github.io/pytauri/0.8/usage/tutorial/getting-started/)
- [Standalone executable packaging](https://pytauri.github.io/pytauri/0.8/usage/tutorial/build-standalone/)
- [Tauri 2 WebView versions](https://v2.tauri.app/reference/webview-versions/)

### Electron

- [Process model](https://www.electronjs.org/docs/latest/tutorial/process-model)
- [Application packaging and distribution](https://www.electronjs.org/docs/latest/tutorial/application-distribution)
- [Platform support in the official repository README](https://github.com/electron/electron#platform-support)
- [Supported release policy](https://www.electronjs.org/docs/latest/tutorial/electron-timelines)

### pywing

- [RC status, support matrix, and stability](/beta)
- [Packaging and troubleshooting](/packaging)
- [Windows release procedure](/windows-release)
- [Linux Preview matrix](/linux-preview)
