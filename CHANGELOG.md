# Changelog

## 0.1.0rc1

`0.1.0rc1` is the first release candidate for pywing 0.1. The Python package
uses PEP 440 spelling (`0.1.0rc1`); the matching frontend package uses npm
semver (`0.1.0-rc.1`) and is published with the `rc` dist-tag.

This is a prerelease, not final `0.1.0`. Pin both packages exactly. After RC1,
only release-blocking fixes are planned before the final release; the stable
API compatibility promise begins at `0.1.0`.

### Install and test from an empty directory

```bash
mkdir my-app && cd my-app
python -m pip install "pywing==0.1.0rc1"
pyw init
npm install
pyw dev
```

The scaffold pins `@pywing/api` to `0.1.0-rc.1`. For an existing frontend, run:

```bash
npm install --save-exact @pywing/api@0.1.0-rc.1
```

Do not mix the RC with `0.0.x` frontend or Python packages.

### Highlights

- A documented 0.1 public API inventory and stability contract, with lockstep
  Python/frontend version and bridge-protocol compatibility checks.
- Validated `pywing.toml` configuration, actionable `pyw doctor` diagnostics,
  and consistent plugin compatibility and failure reporting.
- Secure local-content and IPC defaults, explicit remote-content trust
  boundaries, and regression coverage for navigation and exposed commands.
- Fastbuild directory bundles with a standalone CPython runtime, dependency
  closure fixtures, extra resources, pruning controls, and Windows/macOS
  packaging formats.
- Blocking packaged-app IPC, event, plugin, persistence, and shutdown E2E
  coverage, plus declared Windows and Ubuntu GUI smoke jobs.
- Reproducible build, startup, memory, IPC, and artifact-size measurements.
- Bilingual CLI, window, IPC, plugin, packaging, troubleshooting, platform
  support, known-limitation, and framework-comparison documentation.

### Known limitations

- **Windows:** application launchers, native DLLs, ZIP contents, and installers
  are not Authenticode-signed. SmartScreen may warn. Follow the clean-machine
  checklist and record signature inspection results.
- **macOS:** remains **Beta**. Credentialed signing, notarization, Gatekeeper,
  and clean-machine release validation remain open in
  [#26](https://github.com/r1cardohj/pywing/issues/26). Unsigned or CI-built
  artifacts are not notarized releases.
- **Linux:** only the declared Preview matrix is supported. Other distributions,
  architectures, and native Wayland behavior remain unverified; pure Wayland
  global shortcuts are unsupported.
- **IPC error compatibility:** some Python command failures still reject with a
  generic frontend `Error` rather than every structured `InvokeError` code in
  the accepted contract. This is documented in the IPC reference and remains a
  pre-final compatibility fix.
- Migration notes between breaking releases remain planned.

### Release validation

Before tagging, the release merge must have green master CI and recorded
results for the manual macOS GUI smoke commands and the Windows clean-machine
checklist. Publication and at least two independent external Quickstart tests
are tracked in [#35](https://github.com/r1cardohj/pywing/issues/35).
