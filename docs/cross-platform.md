# Cross-platform design

pauri is **Windows-first, not Windows-only**. The backend is pluggable; this
document is the contract a new platform must satisfy and the rules that keep
the public layer portable.

## Layers

```
Public API (platform-neutral)
  App, @command, emit, get_window(), Menu/TrayOptions, SplashOptions,
  WindowOptions, pauri.listen()/invoke() in the frontend
        │
        ▼
Backend contract
  platforms.create_host(app) -> Host            (platforms/__init__.py)
  Host.run()                                     (platforms/base.py)
  WindowController: show / hide / quit / open    (platforms/base.py)
  events transport: (window id | None, message)  (events.py)
  dev reload channel                             (devprotocol.py)
        │
        ▼
Backends (one package per OS)
  platforms/win/   Win32 + native WebView2 COM shim (no CLR)
  platforms/mac/   (planned) WKWebView
  platforms/linux/ (planned) WebKitGTK
```

## Rules

1. **No OS-specific imports outside `pauri/platforms/<name>/`.** That includes
   `win32*`, `pythoncom`, `ctypes` bindings, AppKit and GTK. Guarded by
   `tests/test_platform_contract.py`, which scans the public modules.
2. **Window ids, not handles.** Public APIs take an `int` window id. On Windows
   it is the HWND; other backends assign their own. `emit(..., hwnd=)` remains
   only as a deprecated alias for `window=`.
3. **Native objects stay inside the backend.** `Native`, GDI+ and the splash
   renderer are Windows implementation details. `SplashOptions`,
   `WindowOptions`, `Menu` and `TrayOptions` are plain data and must stay so.
4. **Degrade, don't explode.** A backend that lacks a capability (custom URL
   scheme, background color, animated splash) should log and fall back rather
   than fail app startup.
5. **Lazy imports.** Backends are imported inside `create_host`, so a
   platform's native dependencies are only required on that platform.

## What a new backend must implement

| Piece | Where it plugs in | Windows reference |
|---|---|---|
| `Host.run()` — window creation, event loop, WebView lifecycle | `platforms/<os>/host.py` | `platforms/win/host.py` |
| `WindowController` + `install_window_controller()` | `platforms/<os>/window_controller.py` | `platforms/win/window_controller.py` |
| Event transport passed to `EMITTER.set_transport()` | inside the host | `queue_ipc_reply` in `host.py` |
| `pauri://` resource loading (or an equivalent app URL) | inside the host | `on_web_resource_requested` |
| `request_ui_reload(root)` for `pauri dev` | `devprotocol.request_ui_reload` dispatch | `platforms/win/dev.py` |
| Packaging (Nuitka/PyInstaller/briefcase flags) | `cli.py` build command | `--include-module=win32*` etc. |

The frontend contract (`bridge.js`: `invoke`, `listen`, message envelopes) is
identical across platforms; only the transport underneath changes.

## Platform notes

- **macOS**: WKWebView via PyObjC, or a small Objective-C/C shim mirroring
  `native/pauri_native.cpp`. `WKURLSchemeHandler` maps to the Windows custom
  scheme work; `emit` and IPC map to `evaluateJavaScript` and
  `WKScriptMessageHandler`.
- **Linux**: WebKitGTK through GObject Introspection (`gi.repository.WebKit`),
  with `webkit://` scheme registration and `evaluate_javascript`.

Neither is implemented yet; `create_host` raises `NotImplementedError` with a
pointer here rather than letting an OS-specific import fail later.
