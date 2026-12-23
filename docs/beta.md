# 0.1 status & stability

English | [中文](/zh/beta)

::: tip 0.1.0 stable release
The current release is **`0.1.0`** — the first stable pywing 0.1 release.
Stable API compatibility now follows the
[API stability contract](/api-stability). Platform tiers still differ and
artifacts are unsigned; read the [0.1.0 release notes](https://github.com/r1cardohj/pywing/blob/master/CHANGELOG.md)
for verified checks, deferred gates, and known limitations.

- No breaking changes to Stable interfaces in `0.1.x`; additive APIs and
  optional parameters are allowed.
- `0.1.x` patch releases will address bugs and release blockers found after
  `0.1.0`.
- CI success, manual release gates, and external testing are separate checks.
:::

This page is the home for release and stability information.

## Current version

| Package | Version | Registry |
| --- | --- | --- |
| `pywing` (Python) | `0.1.0` | [PyPI](https://pypi.org/project/pywing/) |
| `@pywing/api` (JS/TS) | `0.1.0` | [npm](https://www.npmjs.com/package/@pywing/api) |

Both packages carry version `0.1.0` and are released together. Unlike RC1
(which used the `rc` tag), the npm package is published under the **`latest`**
dist-tag, so `npm install @pywing/api` installs `0.1.0`.

### Pinning versions

```bash
# Python
python -m pip install "pywing==0.1.0"
# optional: uv add "pywing==0.1.0"
```

```json
{
  "dependencies": {
    "@pywing/api": "0.1.0"
  }
}
```

For an existing frontend, run
`npm install --save-exact @pywing/api@0.1.0`.

## What 0.1.0 means

- **Compatibility promise active:** Stable interfaces listed in the
  [API stability contract](/api-stability) will not break in `0.1.x`.
- **Platform coverage is uneven:** Windows is the primary target; macOS remains
  Beta and Linux has a narrowly declared Preview matrix.
- **Honest release-gate record:** two pre-tag gates were waived by maintainer
  decision for `0.1.0` — independent external-tester runs (#35) and manual
  macOS desktop GUI smoke. Both are documented, not marked complete, in the
  [0.1.0 release notes](https://github.com/r1cardohj/pywing/blob/master/CHANGELOG.md).
- **Post-0.1 roadmap:** opt-in `fs` (#55), Windows browser accelerator defaults
  (#56), richer native menus (#57), and close-request interception (#58) are
  tracked for `0.1.x`/`0.2` releases.

## Platform support

These are the **0.1 platform tiers** in effect for `0.1.0`. CI coverage,
interactive desktop smoke, and clean-machine verification are separate
columns of evidence; none should be inferred from another.

| Platform / 0.1 tier | WebView | Packaging | Automated CI coverage | Release verification boundary |
| --- | --- | --- | --- | --- |
| Windows — production-trial readiness | WebView2 | `.zip` / installer | Unit tests, filtered fastbuild smoke, blocking GUI and packaged-app E2E | Use the [clean-machine install, upgrade, and signature checklist](/windows-release); artifacts are currently unsigned |
| macOS — **Beta** | WKWebView | `.app` / `.dmg` / `.zip` | Unit tests, filtered fastbuild smoke, blocking packaged-app E2E (manual desktop GUI smoke deferred for `0.1.0`) | Unsigned and unnotarized in `0.1.0`; credentialed signing, notarization, and clean-machine validation remain unverified |
| Linux — **Preview** | WebKitGTK 4.1 | Directory bundle | Unit tests, filtered fastbuild smoke, and declared Ubuntu 24.04 X11 GUI smoke | Only the combinations in the [Linux Preview matrix](/linux-preview) are claimed |

- Pull-request CI runs the Python test suite on **Windows, macOS, and Ubuntu**,
  plus JavaScript package tests and Ruff on Ubuntu.
- Windows GUI smoke and packaged IPC/plugin E2E on Windows and macOS are
  **blocking**. The packaged E2E checks commands, events, plugins, persistence,
  and clean application shutdown.
- Fastbuild smoke runs on all three platforms for build-related pull requests
  and on every master push or manual dispatch. Native shim and launcher builds
  still run on master pushes and manual dispatches.
- Windows is where features are developed first. Linux is the least verified
  platform — expect rough edges and report issues.

## Known limitations and release gates

These summaries link to the authoritative procedures and policies rather than
replacing them:

- **Windows:** launcher, native DLL, ZIP contents, and installer are not
  Authenticode-signed; SmartScreen may warn. Follow the [Windows release
  checklist](/windows-release) for clean-machine verification and signature
  inspection.
- **macOS:** remains **Beta**. Artifacts are unsigned and unnotarized;
  signing, notarization, and clean-machine validation (#26) were explicitly
  moved out of the `0.1.0` gate. Manual desktop GUI smoke was deferred for
  `0.1.0`; macOS relies on blocking packaged-app E2E in CI.
- **Linux:** support is limited to the declared [Preview matrix](/linux-preview).
  Other distributions/architectures and native Wayland behavior are unverified;
  pure Wayland global shortcuts are unsupported.
- **Windows browser shortcuts:** WebView2's default browser accelerator keys
  are still enabled in `0.1.0` (#56), so `Ctrl+P`/`Ctrl+F`/`Ctrl+R` can trigger
  browser print/find/reload unless the page intercepts `keydown` in the capture
  phase and calls `preventDefault()`. Changing the native default is planned
  for a `0.1.x` fix.
- **API compatibility:** the compatibility policy in the
  [0.1 API stability contract](/api-stability) is active from `0.1.0`.

## CI merge gates

Repository maintainers must require the following check names in the `master`
branch protection rules. Changing the workflow alone does not prevent merging:

- `js-package` and `python-lint`;
- `test (ubuntu-latest)`, `test (macos-latest)`, and `test (windows-latest)`;
- `gui-smoke (windows-latest)` and `gui-smoke (ubuntu-24.04)`;
- `packaged-e2e (windows-latest)` and `packaged-e2e (macos-latest)`;
- `fastbuild-smoke (ubuntu-latest)`, `fastbuild-smoke (macos-latest)`, and
  `fastbuild-smoke (windows-latest)`.

The `ty` check remains informational and must not be required yet. After these
checks first appear on a pull request, add the exact names above to branch
protection. Require them only after repeated runs show no systemic flakes; a
failed required check must be fixed or explicitly rerun, not ignored.

The fastbuild path filter covers the CI workflow, dependency manifests, native
launcher sources, fastbuild and platform code, plugins, project templates, and
the fastbuild smoke fixture. On unrelated pull requests, its three matrix jobs
report success without checking out or building, so required checks do not stay
pending and documentation-only changes remain lightweight.

### Duration and caching

- `setup-uv` caches Python packages per runner using `uv.lock`; `setup-node`
  caches npm packages using both JavaScript lockfiles.
- The downloaded Python 3.12 fastbuild runtime is cached per OS. The cache key
  includes `fastbuild/runtime.py`, so changes to runtime pruning invalidate it.
- On the 2026-12-21 master run, ordinary test jobs took about one minute and
  warm fastbuild jobs took between 15 seconds and two minutes. A normal pull
  request should budget roughly five minutes plus runner queue time; cold
  caches, downloads, and Windows installer coverage can take longer.
- Pull-request concurrency cancels superseded runs. GUI, packaged E2E, and
  fastbuild jobs have 10-, 20-, and 30-minute timeouts respectively to prevent
  stalled windows or builds from consuming the default six-hour limit.

### Manual macOS GUI release gate

Hosted macOS GUI automation is not yet reliable enough to be a merge gate.
For `0.1.0`, this interactive desktop gate was **deferred by explicit
maintainer decision** (recorded in the release notes). For future releases that
enforce it, run these commands on a macOS machine with an active desktop
session and confirm that every command exits successfully:

```bash
uv sync --group dev
uv run python scripts/smoke_gui.py
uv run python scripts/smoke_events.py
uv run python scripts/smoke_windows.py
```

Confirm that the windows render, command and event round trips complete, the
second window opens and responds, and all applications exit cleanly. Record the
commit, macOS version, and results with the release. Do not tag while any of
these checks fails. This manual gate complements rather than replaces the
blocking macOS packaged-app E2E check.

## 0.1 API stability

The [API stability contract](/api-stability) is the authoritative inventory of
stable, experimental, and internal interfaces. Final `0.1.0` freezes that
boundary and starts the no-breaking-changes promise for stable APIs.

## Quick start

```bash
mkdir my-app && cd my-app
python -m pip install "pywing==0.1.0"
pyw init
npm install
pyw dev
```

`pyw init` scaffolds Vite + `src-pywing` into the **current directory** and
refuses to overwrite existing files. Use `pyw new my-app` to create a
subdirectory instead. uv remains optional.

Available guides:

- [0.1.0 release notes](https://github.com/r1cardohj/pywing/blob/master/CHANGELOG.md)
- [CLI reference](/cli)
- [Framework comparison](/framework-comparison)
- [Reproducible benchmarks](/benchmarks)
- [Packaging and troubleshooting](/packaging)
- [Linux Preview support matrix](/linux-preview)
- [Windows clean-machine install and release checklist](/windows-release)
- [Window API](/window)
- [Commands, events, and errors](/ipc)
- [Plugin API](/plugin-api)
- [Writing plugins](/plugins)
- [Frontend mocks](/frontend-mocks)

## Documentation roadmap

Migration notes between breaking releases remain planned.

## Feedback

pywing is developed in the open at
[github.com/r1cardohj/pywing](https://github.com/r1cardohj/pywing). During the RC cycle,
the most useful feedback is:

- Bug reports with platform, `pywing` version, and a minimal reproduction
- Notes on which APIs you rely on, so breaking changes hurt less
- Documentation gaps you hit while building an app

Please open an [issue](https://github.com/r1cardohj/pywing/issues) or start a
[discussion](https://github.com/r1cardohj/pywing/discussions).
