# Beta status & stability

English | [中文](/zh/beta)

::: danger pywing is Beta software
The current release line is **Beta (pre-1.0, `0.0.x`)**. Nothing in the public
API is frozen yet: Python APIs, `@pywing/api` JavaScript/TypeScript APIs, CLI
flags, configuration keys, and plugin contracts **may change at any time**,
including breaking changes in patch releases. There is no deprecation cycle
yet.

- Treat every upgrade as potentially breaking.
- Pin exact versions of `pywing` and `@pywing/api` in real projects.
- Read the release notes / commit history before bumping.
:::

This page is the placeholder home for release and stability information. It
will be expanded as the beta progresses and before a stable release.

## Current version

| Package | Version | Registry |
| --- | --- | --- |
| `pywing` (Python) | `0.0.5` | [PyPI](https://pypi.org/project/pywing/) |
| `@pywing/api` (JS/TS) | `0.0.4` | [npm](https://www.npmjs.com/package/@pywing/api) |

Prefer keeping `pywing` and `@pywing/api` in sync when both ship. This Python
release (`0.0.5`) does not bump the npm package; pin `@pywing/api` at `0.0.4`
until the next frontend API release.

### Pinning versions

```bash
# Python
uv add "pywing==0.0.5"
# or: pip install "pywing==0.0.5"
```

```json
{
  "dependencies": {
    "@pywing/api": "0.0.4"
  }
}
```

## What Beta means

- **It works, but it moves.** You can build and ship real apps with pywing
  today, especially prototypes and internal tools.
- **APIs are not frozen.** Names, signatures, defaults, event names, and
  configuration keys can change without a deprecation period.
- **Platform coverage is uneven.** Windows is the primary target; macOS and
  Linux are supported but verified less thoroughly (see below).
- **Documentation is incomplete.** This site is new and several sections are
  still placeholders.

## Platform support

| Platform | WebView | Backend | Packaging | CI coverage |
| --- | --- | --- | --- | --- |
| Windows | WebView2 | Win32 + `pywing_native.dll` | `.zip` / installer | Unit tests, fastbuild smoke, non-blocking GUI smoke |
| macOS | WKWebView | AppKit (`pyobjc`) | `.app` / `.dmg` / `.zip` | Unit tests, fastbuild smoke, non-blocking GUI smoke |
| Linux | WebKitGTK | GTK + WebKitGTK | Directory bundle | fastbuild smoke on master push; GUI tests not in CI |

- Pull-request CI runs the Python test suite on **Windows and macOS** and the
  JavaScript package tests on Linux.
- GUI smoke tests run on Windows and macOS but are currently **non-blocking**
  because hosted runners are not fully reliable for real windows.
- Windows is where features are developed first. Linux is the least verified
  platform — expect rough edges and report issues.

## Stability by area

| Area | Status | Notes |
| --- | --- | --- |
| `pyw` CLI (`init`, `new`, `dev`) | Changing | Commands exist, flags and output may change |
| Python API (`App`, windows, commands, events) | Changing | Signatures and defaults may change |
| `@pywing/api` (npm) | Changing | Mirrors Python-facing commands; versioned together |
| Plugin contract (`Plugin`, entry points) | Changing | `Plugin` base class, hooks, and `pywing.toml` keys may change |
| Built-in plugins | Partial | Clipboard, dialogs, notifications, single instance, global shortcuts, config |
| Packaging (`pyw build` / fastbuild) | Beta | Bundle layout, supported targets, and config keys may change |
| Python test host (`pywing.testing.MockRuntime`) | Beta | Stable enough to use, but not frozen |
| Frontend mocks (`@pywing/api/mocks`) | Beta | `mockInvoke` API may still change |
| Documentation | Work in progress | This site is a placeholder-first beta |

## Quick start

```bash
uv init my-app && cd my-app
uv add pywing
uv run pyw init
uv run pyw dev
```

`pyw init` scaffolds Vite + `src-pywing` into the **current directory** and
refuses to overwrite existing files. Use `uv run pyw new my-app` to create a
subdirectory instead.

Available guides in beta:

- [Writing plugins](/plugins)
- [Frontend mocks](/frontend-mocks)

## Known gaps & documentation roadmap

The following sections are planned and will be filled in here:

- CLI reference (`pyw init`, `new`, `dev`, `build`, `plugin`)
- Window API reference and window options
- Events and IPC model (commands, streaming events, error handling)
- Packaging guide (`pyw build`, `pywing.toml` `[build]` options, code signing)
- Platform capability matrix per backend
- Migration notes between breaking releases

## Feedback

pywing is developed in the open at
[github.com/r1cardohj/pywing](https://github.com/r1cardohj/pywing). During beta,
the most useful feedback is:

- Bug reports with platform, `pywing` version, and a minimal reproduction
- Notes on which APIs you rely on, so breaking changes hurt less
- Documentation gaps you hit while building an app

Please open an [issue](https://github.com/r1cardohj/pywing/issues) or start a
[discussion](https://github.com/r1cardohj/pywing/discussions).
