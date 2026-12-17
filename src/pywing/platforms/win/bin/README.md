# Windows native binaries

- `pywing_native.dll` / `WebView2Loader.dll` — WebView2 host shim
- `pywing-launcher.exe` — fast-bundle launcher (CI-built; no MSVC needed for
  `pyw build` when this file is present)

Rebuild the launcher locally:

```bat
scripts\build_launcher.bat
```
