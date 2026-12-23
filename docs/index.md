---
layout: home

hero:
  name: pywing
  text: Desktop apps in Python with the system WebView
  tagline: 0.1.0 stable — Python backend, Vite frontend, system WebView.
  image:
    src: /mascot.png
    alt: pywing mascot
  actions:
    - theme: brand
      text: RC status & stability
      link: /beta
    - theme: alt
      text: CLI reference
      link: /cli
    - theme: alt
      text: Writing plugins
      link: /plugins
    - theme: alt
      text: GitHub
      link: https://github.com/r1cardohj/pywing

features:
  - title: System WebView
    details: WebView2 on Windows, WKWebView on macOS, WebKitGTK on Linux — no bundled browser.
  - title: Python backend
    details: Define async commands and emit events from Python 3.12+, with native OS APIs.
  - title: Vite frontend
    details: Typed @pywing/api bindings, plus mockInvoke for frontend tests without the desktop shell.
  - title: Lightweight packaging
    details: pyw build bundles a pruned standalone Python runtime via fastbuild.
---

::: tip 0.1.0 stable release
**`pywing==0.1.0` and `@pywing/api@0.1.0`** are the first stable 0.1 release:
the [API compatibility promise](/api-stability) for Stable interfaces now
applies. Platform tiers differ (Windows production-trial, macOS Beta, Linux
Preview); read the release notes for unsigned artifacts and deferred gates.

See [0.1 status & stability](/beta) for support tiers and release gates.
:::

## Quick start

```bash
mkdir my-app && cd my-app
python -m pip install "pywing==0.1.0"
pyw init
npm install
pyw dev
```

`pyw init` scaffolds Vite + `src-pywing` into the **current directory** (and
refuses to overwrite existing files). To create a subdirectory instead:
`pyw new my-app`. uv is optional (`uv add "pywing==0.1.0"` / `uv run pyw init`).

## Documentation

### Support and project policies

- [0.1.0 release notes](https://github.com/r1cardohj/pywing/blob/master/CHANGELOG.md)
- [0.1 platform support matrix](/beta#platform-support) — Windows production-trial readiness, macOS Beta, and Linux Preview, with CI boundaries
- [Known limitations and release gates](/beta#known-limitations-and-release-gates)
- [0.1 API stability and compatibility policy](/api-stability)
- [Framework comparison](/framework-comparison) — pywing, pywebview, PyTauri, and Electron, without unmeasured performance claims

### Guides and API reference

- [CLI reference](/cli) — `init`, `new`, `dev`, `build`, `plugin`, `doctor`
- [Packaging and troubleshooting](/packaging)
- [Linux Preview support matrix](/linux-preview)
- [Windows clean-machine and release checklist](/windows-release)
- [Window API](/window)
- [Commands, events, and errors](/ipc)
- [Security](/security)
- [Plugin API](/plugin-api)
- [Reproducible benchmarks](/benchmarks)
- [Writing plugins](/plugins)
- [Frontend mocks](/frontend-mocks)
