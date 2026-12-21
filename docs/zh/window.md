# 窗口 API 参考

[English](/window)

本页说明应用作者无需阅读框架源码即可调用的当前窗口 API。稳定性标记遵循
[0.1 API 稳定性契约](/zh/api-stability)。

主窗口由 `App` 和 `pywing.toml`（`title`、`width`、`height`）创建。当窗口 id
或标签无法匹配已打开窗口时，会抛出 `pywing.WindowNotFoundError`。

窗口 id 是不透明整数，只在当前进程内有效。不要把它当作原生句柄，也不要持久化。

## 创建并运行应用

稳定的 `App` 构造方式：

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

省略的 `title` / `width` / `height` / `url` 会在加载到项目时取自
`pywing.toml`。`App(close_to_tray=...)`、`tray`、`splash`、`background`、
`WindowOptions`、`TrayOptions` 和 `SplashOptions` 属于实验性接口。

## Python：`get_window()`

```python
from pywing import get_window

window = get_window()
window.set_title("Ready")
window.set_size(960, 640)
```

`get_window()` 返回进程内的窗口控制器。应用尚未运行时调用会失败。下列方法都
接受 `window=`：`None` 表示主窗口，`int` 表示窗口 id，`str` 表示标签。

### 稳定方法

| 方法 | 结果 |
| --- | --- |
| `show()`、`hide()`、`close()`、`focus()` | `None` |
| `quit()` | 关闭全部窗口并离开事件循环 |
| `get_title()` / `set_title(title)` | `str` / `None` |
| `get_bounds()` / `set_bounds(x=None, y=None, width=None, height=None)` | `{x, y, width, height}` / `None` |
| `get_position()` / `set_position(x, y)` | `{x, y}` / `None` |
| `get_size()` / `set_size(width, height)` | `{width, height}` / `None` |
| `minimize()`、`maximize()`、`restore()` | `None` |
| `is_visible()`、`is_focused()`、`is_minimized()`、`is_maximized()` | `bool` |
| `set_fullscreen(fullscreen)` / `is_fullscreen()` | `None` / `bool` |

`set_bounds` 会保留未传入的字段。坐标是屏幕像素，原点在左上角。

### 实验性 Python 窗口 API

这些接口已经存在并被示例使用，但不属于 0.1 稳定契约：

- 打开或列出窗口：`open()`、`list_windows()`、`get_info()`、`get_label()`
- 窗口外观：`center()`、最小/最大尺寸、装饰、可调整大小、置顶、主题、图标
- 显示器：`current_monitor()`、`primary_monitor()`、`available_monitors()`

稳定的多窗口契约需要单独设计句柄和定位模型。

## TypeScript：`getCurrentWindow()`

```ts
import { getCurrentWindow, whenBridgeReady } from "@pywing/api";

await whenBridgeReady();
const window = getCurrentWindow();
await window.setTitle("Ready");
await window.setSize({ width: 960, height: 640 });
```

`getCurrentWindow()` 始终作用于加载当前页面的窗口。稳定方法：

- `show`、`hide`、`close`、`focus`
- `getTitle`、`setTitle`
- `getBounds`、`setBounds`
- `getPosition`、`setPosition`
- `getSize`、`setSize`
- `minimize`、`maximize`、`restore`
- `isVisible`、`isFocused`、`isMinimized`、`isMaximized`
- `setFullscreen`、`isFullscreen`

`setPosition` 接受 `{ x, y }` 或 `(x, y)`。`setSize` 接受
`{ width, height }` 或 `(width, height)`。`setBounds` 接受部分字段
`{ x?, y?, width?, height? }`。共享类型：`Point`、`Size`、`Bounds`。

前端句柄没有 `quit()`。关闭当前窗口用 `close()`；退出整个应用需要调用使用
`get_window().quit()` 的 Python 命令。

### 实验性 TypeScript 窗口 API

`openWindow`、`listWindows`、`WindowInfo`、`OpenWindowOptions`、`Monitor`、
`Rect`，以及 `WindowHandle` 上的其余方法（`getInfo`、`getLabel`、`center`、
最小/最大尺寸、装饰、可调整大小、置顶、主题、图标、显示器）属于实验性接口。

原始 `window_*` invoke 名称属于内部接口。请调用 `@pywing/api` 提供的辅助函数。

## 配置与运行时

`[app].title`、`width`、`height` 决定主窗口的初始状态。运行时修改通过
`get_window()` 或 `getCurrentWindow()`。`[app].url` 默认为
`pywing://localhost/`，对应 `[build].frontend_dist`。远程地址和 `file:`
URL 会被拒绝，除非该来源列在 `[security] remote_origins` 中；见
[安全](/zh/security)。
