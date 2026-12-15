# Packaging and size

`pyw build` produces a Nuitka **onefile** app by default (`--mode standalone`
for an uncompressed folder): an `.exe` on Windows, a single self-extracting
binary on macOS and Linux. Since the import-trimming change, only the modules
your app actually imports are bundled; `--full-package` restores the old
"whole pyw package" behavior for apps that rely on dynamic imports.

## Linux

Linux builds a plain executable (`dist/<name>-onefile`, about 8.4 MB for
hello). GTK 3 and WebKitGTK are **not** bundled — install the system packages
(`python3-gi`, `gir1.2-gtk-3.0`, `gir1.2-webkit2-4.1` or distro equivalents)
on the machine that runs the binary. Nuitka may warn about Debian `gi`
packages; that is expected.

```bash
uv run pyw build --path examples/hello   # dist/pyw-hello-onefile
./examples/hello/dist/pyw-hello-onefile
```

## macOS: single binary and `.app`

The default build is one binary, `dist/<name>-onefile` (7.64 MB for the hello
example, about the same as the Windows onefile exe). It is a plain executable
rather than an app bundle: there is no Info.plist, so launch it from a
terminal or a launcher.

For a release, `--app` wraps the build in a bundle: `dist/<name>-onefile.app`
(`onefile`, Nuitka's `app` mode) or `dist/<name>.app` (`standalone`,
`app-dist`). App bundles are what Finder launches, the Dock shows and high-DPI
rendering expects. Nuitka ad-hoc signs the bundle; sharing apps with other
Macs requires your own signing/notarization process.

Nuitka lays the bundle out like a standalone distribution: extension modules
and data files sit in the bundle uncompressed, with no self-extracting
payload. A bundle is therefore about as large as the Windows standalone folder
(27.59 MB for hello), unlike the compressed default binary.

```bash
uv run pyw build --path examples/hello          # dist/pyw-hello-onefile
uv run pyw build --path examples/hello --app    # dist/pyw-hello-onefile.app
open examples/hello/dist/pyw-hello-onefile.app
```

Nuitka's options-nanny plugin refuses to compile PyObjC's `Foundation` outside
app mode. pyw turns that plugin off for non-bundle builds, because the macOS
backend only uses system frameworks and runs without a bundle.

## What the Windows exe is made of

Measured on the hello example (standalone folder, before/after trimming):

| Component | Before | After | Trimmable? |
|---|---|---|---|
| `main.dll` (compiled Python modules) | 12.24 MB | 8.67 MB | **Yes — import trimming** |
| `libcrypto` + `libssl` (OpenSSL) | 9.11 MB | 9.11 MB | **No** (see below) |
| `python314.dll` | 6.26 MB | 6.26 MB | No (runtime) |
| Everything else (pywin32, native shim, frontend) | ~4 MB | ~4 MB | Barely matters |
| **Standalone total** | **31.63 MB** | **28.07 MB** | |
| **Onefile exe** | **8.70 MB** | **7.80 MB** | |

## Why OpenSSL cannot be removed

`import asyncio` imports `ssl` (in `asyncio.base_events`), and pyw's async
commands run on asyncio. Excluding `ssl` at package time makes `asyncio`
unimportable, so the app would not start. The ~9 MB of OpenSSL DLLs is therefore
a fixed cost of the async command model, not an optional dependency to trim.
Splitting features into plugins does not change it.

Likewise, `python314.dll` and the WebView2 runtime are fixed costs; the WebView2
runtime itself is expected to be present on the machine and is not bundled.

## Choosing onefile vs standalone

- **onefile** (default): a single ~7.8 MB exe, easiest to share. Every launch
  pays a small self-extraction cost (~0.27 s in our measurements).
- **standalone**: a folder (~28 MB) with no extraction step, slightly faster to
  start and friendlier to installers/shortcuts.

## Reproduce the numbers

```powershell
uv run --with psutil python scripts/bench/measure.py --runs 5   # startup + memory
uv run pyw build --path examples/hello                          # size of the exe
```

Startup and memory figures live in README's Performance section.
