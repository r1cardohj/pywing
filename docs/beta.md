# 0.1 RC status & stability

English | [中文](/zh/beta)

::: warning 0.1.0 release candidate
The current package is **`0.1.0rc1`**, a prerelease candidate for `0.1.0`.
It is not the final stable release. Pin exact, matching versions of `pywing`
and `@pywing/api`, and read the [release notes](https://github.com/r1cardohj/pywing/blob/master/CHANGELOG.md)
before upgrading.

- After RC1, only release-blocking fixes are planned before `0.1.0`.
- The compatibility promise begins at final `0.1.0`, not at the RC.
- CI success, manual release gates, and external testing are separate checks.
:::

This page is the home for release and stability information.

## Current version

| Package | Version | Registry |
| --- | --- | --- |
| `pywing` (Python) | `0.1.0rc1` | [PyPI](https://pypi.org/project/pywing/) |
| `@pywing/api` (JS/TS) | `0.1.0-rc.1` | [npm](https://www.npmjs.com/package/@pywing/api) |

The packages use equivalent PEP 440 and npm prerelease spellings and are
released together. The npm package is published under the `rc` dist-tag, not
`latest`.

### Pinning versions

```bash
# Python
python -m pip install "pywing==0.1.0rc1"
# optional: uv add "pywing==0.1.0rc1"
```

```json
{
  "dependencies": {
    "@pywing/api": "0.1.0-rc.1"
  }
}
```

For an existing frontend, run
`npm install --save-exact @pywing/api@0.1.0-rc.1`.

## What RC1 means

- **Feature freeze candidate:** new feature work should wait; only
  release-blocking fixes are accepted for the RC cycle.
- **Compatibility starts at final:** the accepted 0.1 API boundary is
  documented, but its compatibility promise starts at `0.1.0`.
- **Platform coverage is uneven:** Windows is the primary target; macOS remains
  Beta and Linux has a narrowly declared Preview matrix.
- **Validation remains visible:** manual gates and external-tester results are
  tracked in [issue #35](https://github.com/r1cardohj/pywing/issues/35).
- **Documentation:** platform, comparison, packaging, and Linux Preview guides
  are available; migration notes remain in progress.

## Platform support

These are the **0.1 target tiers** for the RC, not a claim that the `0.1.0`
compatibility promise has already started. CI coverage and clean-machine
verification are separate columns of evidence; neither should be inferred from
the other.

| Platform / 0.1 tier | WebView | Packaging | Automated CI coverage | Release verification boundary |
| --- | --- | --- | --- | --- |
| Windows — production-trial readiness | WebView2 | `.zip` / installer | Unit tests, filtered fastbuild smoke, blocking GUI and packaged-app E2E | Use the [clean-machine install, upgrade, and signature checklist](/windows-release); artifacts are currently unsigned |
| macOS — **Beta** | WKWebView | `.app` / `.dmg` / `.zip` | Unit tests, filtered fastbuild smoke, blocking packaged-app E2E; manual GUI release gate | Credentialed signing, notarization, and clean-machine validation are incomplete in [issue #26](https://github.com/r1cardohj/pywing/issues/26) |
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
- **macOS:** remains **Beta**. Unsigned/CI-built artifacts do not establish a
  notarized release. Signing, notarization, and clean-machine validation remain
  open in [issue #26](https://github.com/r1cardohj/pywing/issues/26).
- **Linux:** support is limited to the declared [Preview matrix](/linux-preview).
  Other distributions/architectures and native Wayland behavior are unverified;
  pure Wayland global shortcuts are unsupported.
- **API compatibility:** `0.1.0rc1` is still a prerelease. The
  [0.1 API stability contract](/api-stability) defines the stable,
  experimental, and internal boundaries and the compatibility policy that starts
  at final `0.1.0`.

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
Before tagging a release, run these commands on a macOS machine with an active
desktop session and confirm that every command exits successfully:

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
stable, experimental, and internal interfaces. RC1 validates that boundary;
the no-breaking-changes promise for stable APIs begins at final `0.1.0`.

## Quick start

```bash
mkdir my-app && cd my-app
python -m pip install "pywing==0.1.0rc1"
pyw init
npm install
pyw dev
```

`pyw init` scaffolds Vite + `src-pywing` into the **current directory** and
refuses to overwrite existing files. Use `pyw new my-app` to create a
subdirectory instead. uv remains optional.

Available guides:

- [0.1.0rc1 release notes](https://github.com/r1cardohj/pywing/blob/master/CHANGELOG.md)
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
