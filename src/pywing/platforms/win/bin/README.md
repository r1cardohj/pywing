# Windows native binaries

- `pywing_host.exe` — C++ host executable for `pyw dev` and fastbuild bundles;
  loads CPython dynamically from `--python-home`, `PYWING_HOST_PYTHON_HOME`, or
  the bundle `runtime/` directory
- `pywing_native.dll` / `WebView2Loader.dll` — native UI / WebView2 shim used when
  running `App.run()` directly from a Python interpreter

Rebuild locally (MSVC only; no Python headers or libraries needed):

```bat
scripts\build_native.bat
scripts\build_host.bat src\pywing\platforms\win\bin\pywing_host.exe
```
