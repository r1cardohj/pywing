# Window API reference

English | [中文](/zh/window)

This page documents the current-window APIs application authors can call
without reading framework source. Labels follow the
[0.1 API stability contract](/api-stability).

The primary window is created from `App` and `pywing.toml` (`title`, `width`,
`height`). `pywing.WindowNotFoundError` is raised when a window id or label
does not match an open window.

Window ids are opaque integers, valid only for the current process. Do not
treat them as native handles or persist them.

## Create and run an app

Stable `App` construction:

```python
from pywing import App

app = App(
    base_dir=ROOT,
    debug=False,
    title=None,
    width=None,
    height=None,
    url=None,
    menu=None,
    plugins=None,
)
app.register_plugin(plugin)
app.run()
```

Omitted `title` / `width` / `height` / `url` come from `pywing.toml` when a
project is loaded. `App(close_to_tray=...)`, `tray`, `splash`, `background`,
`WindowOptions`, `TrayOptions`, and `SplashOptions` are experimental.

## Python: `get_window()`

```python
from pywing import get_window

window = get_window()
window.set_title("Ready")
window.set_size(960, 640)
```

`get_window()` returns the process window controller. Calls raise until the app
is running. Every method below accepts `window=` to target a window: `None` is
the primary window, an `int` is a window id, and a `str` is a label.

### Stable methods

| Method | Result |
| --- | --- |
| `show()`, `hide()`, `close()`, `focus()` | `None` |
| `quit()` | Close every window and leave the event loop |
| `get_title()` / `set_title(title)` | `str` / `None` |
| `get_bounds()` / `set_bounds(x=None, y=None, width=None, height=None)` | `{x, y, width, height}` / `None` |
| `get_position()` / `set_position(x, y)` | `{x, y}` / `None` |
| `get_size()` / `set_size(width, height)` | `{width, height}` / `None` |
| `minimize()`, `maximize()`, `restore()` | `None` |
| `is_visible()`, `is_focused()`, `is_minimized()`, `is_maximized()` | `bool` |
| `set_fullscreen(fullscreen)` / `is_fullscreen()` | `None` / `bool` |

`set_bounds` leaves omitted fields unchanged. Coordinates are screen pixels
with a top-left origin.

### Experimental Python window APIs

These exist and are used by demos, but they are not part of the 0.1 stable
contract:

- Opening or listing windows: `open()`, `list_windows()`, `get_info()`,
  `get_label()`
- Chrome: `center()`, min/max size, decorations, resizable, always-on-top,
  theme, icon
- Monitors: `current_monitor()`, `primary_monitor()`, `available_monitors()`

A future stable multi-window contract needs a dedicated handle and targeting
model.

## TypeScript: `getCurrentWindow()`

```ts
import { getCurrentWindow, whenBridgeReady } from "@pywing/api";

await whenBridgeReady();
const window = getCurrentWindow();
await window.setTitle("Ready");
await window.setSize({ width: 960, height: 640 });
```

`getCurrentWindow()` always targets the window that loaded the page. Stable
methods:

- `show`, `hide`, `close`, `focus`
- `getTitle`, `setTitle`
- `getBounds`, `setBounds`
- `getPosition`, `setPosition`
- `getSize`, `setSize`
- `minimize`, `maximize`, `restore`
- `isVisible`, `isFocused`, `isMinimized`, `isMaximized`
- `setFullscreen`, `isFullscreen`

`setPosition` accepts `{ x, y }` or `(x, y)`. `setSize` accepts
`{ width, height }` or `(width, height)`. `setBounds` accepts a partial
`{ x?, y?, width?, height? }`. Shared types: `Point`, `Size`, `Bounds`.

The frontend handle has no `quit()`. Use `close()` for the current window, or
call a Python command that uses `get_window().quit()`.

### Experimental TypeScript window APIs

`openWindow`, `listWindows`, `WindowInfo`, `OpenWindowOptions`, `Monitor`,
`Rect`, and the extra `WindowHandle` methods (`getInfo`, `getLabel`, `center`,
min/max size, decorations, resizable, always-on-top, theme, icon, monitors)
are experimental.

Raw `window_*` invoke names are internal. Call the `@pywing/api` helpers
instead.

## Configuration vs runtime

`[app].title`, `width`, and `height` set the initial primary window. Runtime
changes go through `get_window()` or `getCurrentWindow()`. `[app].url` defaults
to `pywing://localhost/`, which serves `[build].frontend_dist`. Remote and
`file:` URLs are refused unless the origin is listed in
`[security] remote_origins`; see [Security](/security).
