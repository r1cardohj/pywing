# macOS prebuilt launchers and native UI library

CI builds `pywing-launcher-<arch>` from `native/launcher/main.cpp` and stages
them here for the PyPI wheel. `pyw build` uses these binaries when present and
only compiles locally if they are missing.

Rebuild locally:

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
