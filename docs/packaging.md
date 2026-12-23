# Packaging and troubleshooting guide

English | [中文](/zh/packaging)

This guide takes the maintained [`examples/hello`](https://github.com/r1cardohj/pywing/tree/master/examples/hello)
project through development, testing, packaging, installation, and diagnosis.
You do not need to read the framework source or create another demo app.

## Support tiers and machine roles

0.1 targets Windows production-trial readiness, macOS beta, and Linux Preview.
See [RC status](/beta) for the release-wide gates and the
[Linux Preview matrix](/linux-preview) for Linux's intentionally narrow scope.
macOS notarization and clean-machine signing remain a separate release gate;
unsigned local builds must not be described as notarized releases.

| Role | Required tools |
| --- | --- |
| Build machine | Python 3.12+, pip or uv, Git, Node.js/npm, and the platform dependencies below |
| Windows target | Desktop Windows with WebView2 Evergreen; no Python, Node.js, compiler, or Inno Setup |
| macOS target | A compatible macOS user session; no Python or Node.js for the bundled app |
| Linux target | GTK 3 and WebKitGTK 4.1 in an active, declared desktop session |

A default Windows build uses a prebuilt launcher and does not require MSVC.
Inno Setup 6 is needed only to produce the Windows installer. Linux bundles do
not contain GTK or WebKitGTK.

## 1. Get and check the maintained example

```bash
git clone https://github.com/r1cardohj/pywing.git
cd pywing
uv sync --group dev
npm --prefix examples/hello ci
uv run pyw doctor --path examples/hello
```

uv is optional. Without it, create a Python 3.12+ virtual environment, install
the project with `python -m pip install -e ".[dev]"`, and run `pyw` directly.
On Linux, make sure system GI bindings are visible as described in the
[Linux Preview guide](/linux-preview).

`pyw doctor` is read-only. It exits nonzero when a required check fails; read
the `fix` text instead of ignoring the failure.

## 2. Develop and test before packaging

Start Vite and the Python backend:

```bash
uv run pyw dev --path examples/hello
```

The default development mode restarts Python for backend edits and uses Vite
HMR for frontend edits. Stop other development servers if the configured strict
port is already occupied.

Run the example's frontend tests:

```bash
npm --prefix examples/hello test
```

For your own application, test Python commands with `pywing.testing.MockRuntime`
and frontend interactions with `@pywing/api/mocks`. Packaging is not a
substitute for those tests.

## 3. Build a directory artifact

From the repository root:

```bash
uv run pyw build --path examples/hello --bundle dir
```

The build runs `npm run build`, collects Python dependencies, prepares a
standalone CPython runtime, and writes the directory bundle. The default output
is:

```text
examples/hello/dist/pywing-hello-fast/
```

Use `--console` for a diagnostic Windows or macOS build that keeps a console.
Use `--skip-frontend` only when `dist-frontend` is already current; it does not
repair a missing or stale frontend.

### Platform bundle formats

| Platform | Command | Output |
| --- | --- | --- |
| Windows | `pyw build --bundle zip` | `dist/<AppName>.zip` |
| Windows | `pyw build --bundle installer` | `dist/<AppName>-setup.exe` |
| macOS | `pyw build --bundle app` | `.app` inside the directory bundle |
| macOS | `pyw build --bundle dmg` | Disk image |
| macOS / Windows | `pyw build --bundle zip` | ZIP artifact |
| Linux | `pyw build --bundle dir` | Relocatable directory artifact, subject to the Preview matrix |

For an unsigned local macOS build, add `--no-sign`. Do not use it to imply that
Gatekeeper/notarization verification has completed. Windows artifacts are
currently unsigned; follow the [Windows release checklist](/windows-release)
for installation, upgrade, and signature inspection.

## 4. Install or move the artifact

### Windows

Extract the ZIP outside the source tree, or run the installer. Install WebView2
Evergreen if the target does not have it. Follow the clean-VM, upgrade, and
uninstall procedure in the [Windows release checklist](/windows-release).

### macOS

Move the `.app` to another directory and launch it there to check that it does
not depend on the source checkout. A clean-machine notarized release requires
signing credentials and the separate macOS release verification. Until then,
record the artifact as unsigned or ad-hoc signed and keep the support claim at
beta.

### Linux

Install the GTK 3 / WebKitGTK 4.1 system dependencies and run:

```bash
./examples/hello/dist/pywing-hello-fast/pywing-hello
```

Only the combinations in the [Linux Preview matrix](/linux-preview) are
claimed. A headless artifact-execution check does not certify a packaged GUI.

Do not store user data in the installation directory on any platform. Upgrades
and uninstalls may replace or remove that directory.

## 5. Configure application resources

Stable `[app]` and `[build]` keys are listed in the
[configuration stability contract](/api-stability#cli-and-configuration). A
minimal application uses:

```toml
[app]
name = "my-app"
entry = "src-pywing/main.py"
title = "My App"
url = "pywing://localhost/"

[build]
output = "dist"
frontend_dir = "src"
frontend_dist = "dist-frontend"
before_build_command = "npm run build"
bundle = "dir"
```

Add non-Python files with `extra_resources`:

```toml
[build]
extra_resources = [
  "assets",
  { source = "config/default.json", destination = "config/default.json" },
]
```

Sources are files or directories; destinations are relative to the bundle's
resource directory and must not collide with framework internals.

Standard-library and pywin32 pruning are enabled by default. If static import
analysis misses a dynamically imported standard-library module, add it
explicitly:

```toml
[build]
include_stdlib = ["sqlite3", "email.parser"]
```

For diagnosis only, `prune_stdlib = false` or `prune_pywin32 = false` can
confirm whether pruning caused the missing module. Restore pruning and add the
precise dependency before publishing when possible.

Third-party Python dependencies are collected from declared project/plugin
requirements and by statically scanning imports in Python files. When
`[build].files` is set, only files selected by those patterns are scanned;
otherwise the project tree is scanned except `tests/`/`test/` directories and
the frontend `frontend_dir` (so `import pytest` in `tests/` does not bundle
pytest into `site-packages`). Add dynamically imported packages with
`include_packages` or drop them with `exclude_packages`.

## 6. Troubleshoot common failures

| Symptom | Remediation |
| --- | --- |
| `pywing.toml` not found | Run from the project directory or pass `--path`; do not run from `dist`. |
| Node/npm missing | Install Node.js, reopen the shell, then run `npm install` and `pyw doctor`. |
| Development port is occupied | Stop the other Vite/`pyw dev` process or change `[build].dev_url`. |
| `dist-frontend/index.html` missing | Run `npm run build` or a full `pyw build` without `--skip-frontend`; check `frontend_dist`. |
| Windows WebView2 startup failure | Install WebView2 Evergreen using the link in the error and retry. |
| Linux `gi`, GTK, or WebKit2 import failure | Install the exact GTK 3 / WebKit2 4.1 packages and use `--system-site-packages` where needed. |
| Pure Wayland global shortcut failure | This is a declared limitation; use X11 or provide an in-app alternative. |
| Packaged module missing only with pruning | Add `include_stdlib`; temporarily disable the relevant pruning flag to confirm the cause. |
| Plugin missing in the packaged app | Check `pyw plugin list --path <project> --json`, its entry point/package data, and rebuild after installation. |
| No useful packaged logs | Rebuild with `--console`, reproduce once, and preserve the output before changing other settings. |
| macOS signature/notarization failure | Separate unsigned local verification from credentialed release verification; do not claim the release gate passed. |

When reporting a problem, include the OS/release, architecture, Python and
package versions, exact command, complete error, and whether the same failure
occurs in `pyw dev` and the directory artifact.

## 7. Release checklist

- [ ] `pyw doctor` passes on the build machine.
- [ ] Frontend and Python tests pass before packaging.
- [ ] A fresh directory artifact builds successfully.
- [ ] The artifact launches after being moved away from the source tree.
- [ ] The declared target-platform dependencies are installed and recorded.
- [ ] Platform-specific install, upgrade, uninstall, and user-data persistence are checked.
- [ ] Signing claims match actual signature/notarization verification.
- [ ] Artifact names, versions, hashes, and known limitations are recorded.
