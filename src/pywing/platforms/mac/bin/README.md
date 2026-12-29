# macOS prebuilt host, launchers, and native UI library

`pywing_host` is the C++ host executable for `pyw dev` and `pyw build` on
macOS. It embeds CPython in-process and is shipped as `Contents/MacOS/<name>` in
`.app` bundles. CI builds it with `scripts/build_host.sh` and stages it here for
the PyPI wheel. When the binary is missing in a source checkout, `pyw dev` and
`pyw build` run `scripts/build_host.sh` automatically.

Rebuild locally (requires Xcode Command Line Tools):

```bash
scripts/build_host.sh
# Optional: build and copy directly into the package bin directory for wheel builds:
scripts/build_host.sh src/pywing/platforms/mac/bin/pywing_host
```

`pywing-launcher-<arch>` is the legacy launcher from `native/launcher/main.cpp`
kept for older workflows; `pyw dev` and `pyw build` on macOS use `pywing_host`.

Rebuild the legacy launcher locally:

```bash
scripts/build_launcher.sh
```

`pywing_native.dylib` is the native UI shim used by `NativeView` windows on
macOS. It contains the Metal renderer (CAMetalLayer + Metal shaders), the
CoreText text rasterizer and the AppKit `NSTextInputClient` view used for
mouse/keyboard input and IME composition. It is built from
`native/pywing_ui.cpp`, `native/ui/ui_engine.cpp` and
`native/ui/metal_renderer.mm`.

Rebuild locally (requires Xcode Command Line Tools):

```bash
scripts/build_native.sh
```
