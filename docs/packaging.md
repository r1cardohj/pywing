# Packaging and size

`pyw build` produces a Nuitka **onefile** exe by default (`--mode standalone`
for an uncompressed folder). Since the import-trimming change, only the modules
your app actually imports are bundled; `--full-package` restores the old
"whole pyw package" behavior for apps that rely on dynamic imports.

## What the exe is made of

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
