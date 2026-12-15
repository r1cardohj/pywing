# Cross-platform design

pyw is **Windows-first, not Windows-only**. The backend is pluggable; this
document is the contract a new platform must satisfy and the rules that keep
the public layer portable.

## Layers

```
Public API (platform-neutral)
  App, @command, emit, get_window(), Menu/TrayOptions, SplashOptions,
  WindowOptions, pyw.listen()/invoke()/window.* in the frontend
        │
        ▼
Backend contract
  platforms.create_host(app) -> Host            (platforms/__init__.py)
  Host.run()                                     (platforms/base.py)
  WindowController: lifecycle, geometry, state, chrome
    (show/hide/close/focus/quit/open, bounds/size/position, min/max,
     minimize/maximize/fullscreen, decorations/resizable/always-on-top,
     theme/icon, list_windows/get_info)           (platforms/base.py)
  events transport: (window id | None, message)  (events.py)
  dev reload channel                             (devprotocol.py)
        │
        ▼
Backends (one package per OS)
  platforms/win/   Win32 + native WebView2 COM shim (no CLR)
  platforms/mac/   AppKit + WKWebView through PyObjC
  platforms/linux/ GTK 3 + WebKitGTK through PyGObject
```

## Rules

1. **No OS-specific imports outside `pyw/platforms/<name>/`.** That includes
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
| `pyw://` resource loading (or an equivalent app URL) | inside the host | `on_web_resource_requested` |
| `request_ui_reload(root)` for `pyw dev` | `devprotocol.request_ui_reload` dispatch | `platforms/win/dev.py` |
| Packaging (Nuitka/PyInstaller/briefcase flags) | `cli.py` build command | `--include-module=win32*` etc. |

The frontend contract (`bridge.js`: `invoke`, `listen`, `pyw.window.*`, message
envelopes) is identical across platforms; only the transport underneath
changes. `pyw.window.*` calls send the reserved `window: "__self__"` argument,
which each host rewrites to the calling window's id before routing the command.

## Platform notes

- **macOS**: implemented with AppKit/WKWebView through PyObjC. A
  `WKURLSchemeHandler` serves `pyw://` assets; `WKScriptMessageHandler` receives
  invokes and `evaluateJavaScript` delivers replies/events. All native calls are
  marshalled to the main run loop (window operations synchronously when a
  return value is needed). Static resources, multiple windows, native menus,
  status-bar tray and dev reload are supported. Window geometry is converted
  between AppKit's bottom-left screen coordinates and the API's top-left
  coordinates. Animated splash GIFs are decoded in Python and stepped on the
  main run loop at `animation_fps`; the status-item click opens its menu.
- **Windows**: Win32 window operations (geometry, min/max tracking via
  `WM_GETMINMAXINFO`, fullscreen, decorations, always-on-top, theme, icons) are
  queued onto the UI thread through `Win32WindowController` and drained from
  `WM_PYW_WIN_OP`.
- **Linux**: GTK 3 + WebKitGTK (`gi.repository.Gtk` / `WebKit2`) through
  system PyGObject. A custom `pyw://` URI scheme serves packaged assets;
  `UserContentManager` script messages receive invokes and
  `evaluate_javascript` delivers replies/events. Window ops are marshalled
  onto the GTK main loop. Native menus and a `Gtk.StatusIcon` tray are
  supported when the desktop provides them. Animated splash GIFs are not
  stepped yet (static image / text splash only). Packaging via Nuitka on
  Linux is experimental compared with Windows/macOS.

Unsupported platforms fail in `create_host` with a pointer here rather than
letting an OS-specific import fail later.
