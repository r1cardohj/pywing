# API

[English](/api) | [中文](/zh/api)

## Python（`import pywing`）

### `App(...)`

```python
App(*, title=None, width=None, height=None, url=None, debug=False,
    base_dir=None, registry=None, close_to_tray=False, tray=None,
    menu=None, splash=True, background=None, plugins=None)
```

能找到项目 `pywing.toml` 时，多数参数默认取自 toml 配置。

| 参数 | 类型 / 默认值 | 说明 |
| --- | --- | --- |
| `title` | `str` / toml `app.title` | 窗口标题。 |
| `width`, `height` | `int` / `960`, `640` | 初始窗口宽高。 |
| `url` | `str` / toml `app.url` | 默认 `pywing://localhost/`（加载 `frontend_dist`）；`pyw dev` 时自动换成 Vite 地址。 |
| `debug` | `bool` / `False` | 允许打开 WebView DevTools，错误回复附带 traceback。 |
| `base_dir` | `str \| Path` / 当前目录 | 包含 `pywing.toml` 的项目目录。 |
| `plugins` | `Sequence[Plugin]` | 额外注册的插件实例（会与 toml `[plugins]` 合并）。 |
| `menu` | `Menu` | 原生窗口菜单栏（Windows）。 |
| `tray` | `bool \| TrayOptions` | 启用系统托盘图标；`True` 使用默认 Show/Hide/Quit 菜单。 |
| `close_to_tray` | `bool` / `False` | 关闭窗口时隐藏到托盘而不是退出。 |
| `splash` | `bool \| SplashOptions` / `True` | 前端加载完成前显示启动画面。 |
| `background` | `str` | 窗口背景色十六进制（如 `"#ffffff"`），减少白屏闪烁。 |
| `registry` | `CommandRegistry` | 自定义命令注册表（默认用全局注册表）。 |

方法：
- `app.run()`：创建原生窗口并阻塞运行直到退出。
- `app.register_plugin(plugin)`：在 `run()` 前注册插件。

`app.options` 是 `WindowOptions` 实例（experimental，frozen dataclass）。
在 Windows 上，`WindowOptions.browser_accelerator_keys` 在非调试模式下默认是
`False`：不会触发浏览器式的打印/查找/原生刷新等快捷键行为，同时页面仍能收到
DOM `keydown`。当 `App(debug=True)` 时会保持开启，以便 F12 / `Ctrl+Shift+I` 能
正常打开 DevTools。如需为非调试窗口恢复浏览器默认行为，在 `app.run()` 前替换：

```python
from dataclasses import replace

app.options = replace(app.options, browser_accelerator_keys=True)
```

该原生设置依赖 WebView2 的 `ICoreWebView2Settings3`；非常旧的 Runtime 或旧版
native shim 不支持时按非致命回退处理。macOS 和 Linux 后端会忽略此字段。

### `@command`

```python
from pywing import command

@command
def greet(name: str = "world") -> str: ...

@command(name="my.custom_name")
async def fetch_data(url: str): ...
```

- 把 Python 函数注册为命令，默认命令名等于函数名，也可用 `@command(name="...")` 指定。
- 前端 `invoke(cmd, args)` 传来的 `args`（dict）**按参数名绑定**给函数参数，未传的用默认值。若恰好只差一个参数且 `args` 非空，会把整个 `args` dict 传给该参数（适合 `def create(item: dict)`）。
- `async def` 在 asyncio 事件循环执行；普通 `def` 在工作线程执行。
- 函数抛异常时，前端 `invoke()` 会以普通 `Error` 拒绝，message 为 `str(exc)`（仅 `App(debug=True)` 时附带 `traceback` 字段）。注意不要在异常信息里泄露敏感内部细节。

### `emit(event, payload=None, *, window=None, hwnd=None) -> bool`

向前端 `listen(event, ...)` 推送可 JSON 序列化的 `payload`。默认广播到所有窗口，传 `window`（窗口 id）或 `hwnd` 可定向发送。可跨线程安全调用。

### 菜单与托盘

`Menu(items=(..., None, ...))` — 有序菜单项，元素为 `None` 时表示分隔线。`Menu.tray_default()` 返回默认 Show/Hide/Quit 菜单。

`MenuItem(id, label, action=None, enabled=True, submenu=None)`（frozen dataclass）：

| 字段 | 说明 |
| --- | --- |
| `id` | 唯一标识字符串。 |
| `label` | 显示文字。 |
| `action` | `"quit"`、`"show"`、`"hide"`，或无参 Python 回调函数；父菜单可省略。 |
| `enabled` | 是否可点击。 |
| `submenu` | 嵌套 `Menu`，作为下级菜单。 |
| `accelerator` | 叶子菜单项上的快捷键提示文字（如 `"Ctrl+S"`），仅显示、不绑定任何快捷键：Windows 上右对齐显示，Linux GTK 追加在文字后面。 |
| `checked` | 叶子菜单项初始勾选标记（`bool`，默认 `False`），Windows / macOS / Linux 都会显示。运行时可用 `set_checked` / `menu.setChecked` 更新。 |

`TrayOptions(tooltip="", icon=None, menu=None)`：`icon` 为图标文件路径；`menu` 默认是 `Menu.tray_default()`。

```python
from pywing import App, TrayOptions

App(
    tray=TrayOptions(tooltip="My App"),
    close_to_tray=True,
).run()
```

`accelerator` 是纯显示提示（拒绝控制字符，父菜单忽略），目前支持 Windows 和 Linux；macOS 暂未启用（原生 `keyEquivalent` 会同时绑定并触发菜单动作，留待后续单独设计）。快捷键处理仍需前端自行实现（见快速开始的捕获阶段示例）。运行时动态修改菜单文字 label 暂不支持。

#### 运行时菜单更新（`set_checked` / `set_enabled`）

通过 `MenuItem.id` 在 Python 或前端 JS（`@pywing/api` 的 experimental `menu` 命名空间）更新**窗口菜单栏**项的勾选与启用态：

```python
from pywing.menu import set_checked, set_enabled

set_checked("wrap", False)     # 找到并更新返回 True；找不到该 id 返回 False
set_enabled("save", False)
```

```js
import { menu } from "@pywing/api";

await menu.setChecked("wrap", true);   // 返回 boolean（找到为 true）
await menu.setEnabled("save", true);
// 等价 IPC：await invoke("menu_set_checked", { item_id: "wrap", checked: true });
```

- Python 与 JS 调用都**线程安全**：底层原生修改会投递到 UI 线程执行——无论你在 UI 线程的菜单 `action` 回调里直接调，还是在后台 Python 线程里调，都不会死锁或跨线程操作原生对象。
- 返回值：找到该 `id` 并更新返回 `True`，未找到返回 `False`（不抛异常）。`id` 为空或非字符串抛 `ValueError`；应用未运行时从 Python 调用抛 `RuntimeError`。
- 作用范围：当前作用于主窗口的菜单栏（暂不含托盘右键菜单）。Linux GTK 下 `set_checked` 对原生勾选框控件生效，初始为普通 `Gtk.MenuItem`（初始 `checked=False`）的项在 Linux 上返回 `False`；Windows 与 macOS 支持任意叶子项更新勾选状态。

#### 右键上下文弹出菜单（`popup` / `popup_menu`）

弹出原生右键菜单并返回选中项的 `id`（用户按 Esc 或点外部取消则返回 `null` / `None`）。支持 **Windows、macOS 和 Linux** 三个平台。

```js
import { menu } from "@pywing/api";

// 在 contextmenu 事件里：可以传 e.clientX / e.clientY，也可以都不传（默认鼠标光标处）。
window.addEventListener("contextmenu", async (e) => {
  e.preventDefault();
  const picked = await menu.popup(
    [
      { id: "rename", label: "重命名", accelerator: "F2" },
      null, // 分隔线
      { id: "enabled", label: "启用开关", checked: true },
      { id: "more", label: "更多", submenu: [{ id: "export", label: "导出" }] },
    ],
    { x: e.clientX, y: e.clientY } // 不传 options（或不传 x/y）则弹在鼠标光标处
  );
  if (picked === "rename") {
    // 在这里处理选中动作
  }
});
```

```python
from pywing.menu import popup_menu

picked = popup_menu(
    [{"id": "ok", "label": "确定"}, None, {"id": "del", "label": "删除"}],
    # x=120, y=80  # 可选 CSS 客户区坐标；不传则使用鼠标光标位置
)
```

规则与行为说明：
- 菜单项为 `{ id, label, enabled?, checked?, accelerator?, submenu? }`（`null` / `None` 表示分隔线），Python 端也可以直接传 `pywing.Menu` 对象。所有 `id` 必须是非空字符串且**整棵树内唯一**（含子菜单内的 id）；空列表或空子菜单会抛 `ValueError`。
- **弹出菜单绝不自动执行 `MenuItem.action`**——底层会强制清空 `action`，避免选中后 Python 回调和前端逻辑执行两遍。由调用方根据返回的 `id`（或取消时的 `None` / `null`）处理。
- 坐标：不传 `x`/`y`（或两者都省略）时弹在当前鼠标光标处；成对传入时为 `event.clientX` / `event.clientY`（相对 WebView 客户区的 CSS 像素，host 会按各平台坐标系（客户区原点 + DPI 缩放 / 视图坐标 / GTK 根窗口坐标）自动换算）。只传一个抛 `ValueError`。
- 右键菜单项内支持原生 `checked` 勾选和 `enabled` 置灰（`accelerator` 提示文字在 Windows 和 Linux 上显示）。JS 侧 `await menu.popup(...)` 永远不会卡住 WebView 页面：Windows 在 UI 线程运行 `TrackPopupMenu` 模态循环；macOS 在 AppKit 主线程运行 `popUpMenuPositioningItem`；Linux GTK 的 `menu.popup` 本身是异步的，通过完成信号返回结果（工作线程调用方在 Event 上等待、GTK 主循环照常运行；在 GTK 主线程直接同步调用 Python 接口时运行有上限时间的嵌套事件循环）。

### Python 侧窗口控制

`from pywing import get_window` 获取主窗口控制器（`show`、`hide`、`close`、`set_title`、`set_size` 等）。多窗口或前端界面按钮控制窗口时，更推荐用前端 `getCurrentWindow()`。`close(window=..., force=False)` 默认会触发窗口关闭拦截（见下文 `close-requested`）；传 `force=True` 时跳过拦截与 `close_to_tray` 直接销毁窗口。

### 辅助函数

- `resources_path() -> Path`：打包后返回资源目录（`extra_resources` 的目标根目录），开发环境返回项目根目录。
- `from pywing.project import resolve_app_root`：用 `resolve_app_root(Path(__file__).resolve())` 计算 `base_dir`，开发和打包后都能正确定位 `pywing.toml`。

## JavaScript（`@pywing/api`）

从 `@pywing/api` 统一导入（子路径 `@pywing/api/core`、`/event`、`/window`、`/plugins`、`/mocks` 也可用）。

### 命令与事件

| 导出 | 签名 | 说明 |
| --- | --- | --- |
| `invoke` | `invoke<T>(cmd: string, args?: object): Promise<T>` | 调用 Python `@command` 或 `plugin:<name>\|<method>`。 |
| `listen` | `listen<T>(event, cb): () => void`（`"close-requested"` 有专用重载） | `cb` 收到 `{ event, payload }`；返回取消监听函数。关闭事件用法见下文。 |
| `whenBridgeReady` | `whenBridgeReady(timeoutMs = 5000): Promise<void>` | 原生 bridge 注入后 resolve；失败抛 `InvokeError`（code 为 `"bridge_unavailable"` 或 `"timeout"`）。 |
| `isBridgeAvailable` | `isBridgeAvailable(): boolean` | 同步判断是否在原生 WebView bridge 环境中。 |
| `InvokeError` | `class InvokeError extends Error { code }` | 用于 bridge/版本检查错误；Python 命令执行失败时 reject 的是普通 `Error`。 |

### 窗口 API

`getCurrentWindow(): WindowHandle` — 控制当前页面所在窗口（方法均返回 `Promise`）：

- **生命周期：** `show()`、`hide()`、`close(options?: { force?: boolean })`、`focus()`
- **标题与信息：** `setTitle(title)`、`getTitle()`、`getInfo()`、`getLabel()`、`isVisible()`、`isFocused()`
- **位置尺寸：** `getBounds()` / `setBounds({x?, y?, width?, height?})`、`getPosition()` / `setPosition(x, y)`、`getSize()` / `setSize(w, h)`、`center()`、`getMinSize()` / `setMinSize(...)`、`getMaxSize()` / `setMaxSize(...)`
- **窗口状态：** `minimize()`、`maximize()`、`restore()`、`isMinimized()`、`isMaximized()`、`setFullscreen(flag)` / `isFullscreen()`
- **外观行为：** `setDecorations(flag)` / `hasDecorations()`、`setResizable(flag)` / `isResizable()`、`setAlwaysOnTop(flag)` / `isAlwaysOnTop()`、`setTheme("light" | "dark" | "system")` / `getTheme()`、`setIcon(pathOrNull)`
- **显示器：** `currentMonitor()`、`primaryMonitor()`、`availableMonitors()`

其他窗口函数：
- `openWindow(options?): Promise<number>`：打开新窗口，resolve 为窗口数字 id。常用参数 `{ label?, title?, width?, height?, url?, x?, y?, debug?, resizable?, decorations? }`（其他参数如 `min_width`、`always_on_top` 是 snake_case）。多窗口目前验证较少，建议优先单窗口架构。
- `listWindows(): Promise<WindowInfo[]>`

#### 拦截窗口关闭（`close-requested`）

通过 `listen("close-requested", handler)` 拦截当前窗口的关闭请求（标题栏 X、Alt+F4、macOS `Cmd+W`、窗口菜单 Close、程序化 `close()`）：

- 注册了该事件的 listener 后，原生关闭会被暂缓；`handler` 收到 `CloseRequestedEvent`（`payload` 为 `{ windowId, label }`，另有 `defaultPrevented` 和 `preventDefault()`）。`listen` 针对 `"close-requested"` 提供了 TypeScript 重载，回调参数会自动推导为 `CloseRequestedEvent`。
- **`preventDefault()` 必须在 `handler` 同步执行阶段调用。** 同步分发结束后 bridge 会自动把决定发回宿主：调用过 `preventDefault()` 则本次关闭取消，否则本次关闭继续执行。未调用 `preventDefault()` 的正常关闭不需要额外写代码。
- 需要弹自定义确认框（如“保存 / 不保存 / 取消”）时：先同步调用 `event.preventDefault()` 保住窗口，等用户在异步 UI 中做出选择后，再调用 `getCurrentWindow().close({ force: true })` 真正关闭。`force: true` 会绕过 `close-requested` 监听器，避免再次触发确认死循环。
- 没注册 `close-requested` listener 时，关闭行为与之前完全一致；最后一个 listener `unlisten()` 后会关闭该窗口的拦截。若已有 pending 请求尚未回执，重复点 X 会被合并；一次取消完成后下一次关闭请求会生成新的请求。
- **`close_to_tray` 优先级更高：** 开启后非强制点 X 仍是隐藏到托盘，不触发 `close-requested`。`close({ force: true })` 同时绕过 `close-requested` 和 `close_to_tray`。
- **应用级退出暂不触发此事件：** `quit()` / Python `get_window().quit()`、macOS `Cmd+Q`、托盘 Quit 目前仍会直接退出，不做未保存确认。

示例（`openUnsavedModal` / `saveAll` 为应用自己的 HTML 弹窗与保存函数；不建议依赖 `window.confirm()`，macOS WKWebView 未启用脚本确认面板）：

```js
import { listen, getCurrentWindow } from "@pywing/api";

let dirty = false; // 编辑器内容变更时设为 true

const unlisten = listen("close-requested", (event) => {
  if (!dirty) return; // 无未保存修改：正常关闭

  event.preventDefault(); // 同步取消本次关闭，先保住窗口
  openUnsavedModal().then(async (choice) => {
    // choice: "save" | "discard" | "cancel"
    if (choice === "cancel") return;
    if (choice === "save") await saveAll();
    dirty = false;
    await getCurrentWindow().close({ force: true });
  });
});

// 页面/组件销毁时调用 unlisten() 取消监听。
```

相关类型 `CloseWindowOptions`、`CloseRequestedPayload`、`CloseRequestedEvent` 均从 `@pywing/api` 导出（仅类型）。前端单元测试可用 `@pywing/api/mocks` 的 `mockInvoke` 模拟 `window_close` 等命令。

### 内置插件

推荐在 `pywing.toml` 中启用（无需写 Python 代码）：

```toml
[plugins]
dialogs = true
clipboard = true
notifications = true
single_instance = true
global_shortcut = true
```

也可以用 Python 代码注册：`App(plugins=[dialogs(), clipboard(), ...])`（工厂函数在 `pywing.plugins.<name>` 下，例如 `from pywing.plugins.dialogs import dialogs`）。

| toml 中的名字 | 前端导入 | 方法 / 事件 |
| --- | --- | --- |
| `dialogs` | `dialogs` | `openFile(opts?)`、`openFiles(opts?)`、`saveFile(opts?)`、`pickDirectory(opts?)`，返回选中的路径（用户取消返回 `null`）。`opts` 支持 `{ title?, defaultPath?, filters?: [{ name, extensions: ["py", "txt"] }] }`。**注意对话框只返回路径，不读写文件内容。** |
| `clipboard` | `clipboard` | `readText(): Promise<string>`、`writeText(text): Promise<void>` |
| `notifications` | `notifications` | `send("标题")` 或 `send({ title: "标题", body: "正文" })` |
| `global_shortcut` | `globalShortcut`（注意驼峰） | `register("Ctrl+Shift+K", (e) => ...)`（或传数组）、`unregister(...)`、`unregisterAll()`、`isRegistered(key)`。`e` 为 `{ shortcut, id, state: "Pressed" \| "Released" }`，一次性操作建议只在 `state === "Pressed"` 时触发。Linux 下仅支持 X11。 |
| `single_instance` | 用 `listen` 监听 | 二次启动时聚焦已有窗口并触发 `"second-instance"` 事件，payload 为 `{ args: string[], cwd: string }`。自定义 Python 回调：`App(plugins=[single_instance(on_second_instance=cb)])`。 |
| `fs`（Experimental） | `fs`（也可 `plugins.fs`） | 可选启用的沙箱文件读写，默认关闭且必须配置 `roots`，见下节。 |

辅助函数：`plugins.list()` / `listPlugins()` 返回已启用插件名列表，`plugins.isAvailable(name)` / `isPluginAvailable(name)` 判断插件是否可用；`plugins.dialogs` 等属性与单独导入的 `dialogs` 是同一个对象。

### 沙箱 fs 文件插件（Experimental）

`fs` 默认不启用，且**默认全拒绝**：启用时如果没配 `roots`，任何文件都访问不了。后端只用 Python 标准库。

```toml
[plugins.fs]
roots = ["/path/to/notes"]   # 允许访问的根目录（绝对路径），必须已存在
read = true                  # 默认 true
write = true                 # 默认 true
create_dirs = true           # 默认 true（writeText 的 createParents 也要求它为 true）
delete = false               # 默认 false
max_file_bytes = 8388608     # 默认 8 MiB，readText / writeText 都受此限制
max_entries = 2000           # readDir 默认最大返回条数
```

也可以在 Python 里显式注册：`from pywing.plugins.fs import fs` → `App(plugins=[fs(roots=[...])])`。

前端方法（从 `@pywing/api` 导入 `fs`；参数选项用驼峰，返回 dict 的字段用下划线如 `is_dir`、`is_file`、`mtime`）：

| 方法 | 返回 | 说明 |
| --- | --- | --- |
| `fs.readDir(path, { recursive?, maxEntries? })` | `FsEntry[]` | 排序后的 `{ name, path, is_dir, size, mtime }`。不按名字过滤目录，但跳过指向根目录外的符号链接。 |
| `fs.exists(path)` / `fs.stat(path)` | `boolean` / `FsStat` | 同样做根目录校验（根外路径抛权限错误，不会用 `false` 泄露信息）。 |
| `fs.readText(path)` | `FsTextFile` `{ path, name, content, size, mtime }` | 严格 UTF-8；拒绝二进制（含 NUL）和超过大小限制的文件。 |
| `fs.writeText(path, content, { expectedMtime?, createParents? })` | `FsWriteResult` | 原子写入（同目录临时文件 + `os.replace`）；传入 `expectedMtime` 且磁盘 mtime 不一致时拒绝覆盖；`createParents` 需要 `create_dirs` 权限。 |
| `fs.mkdir(path, { parents? })` | `FsStat` | 需要 `create_dirs` 权限。 |
| `fs.delete(path, { recursive? })` | `{ path, deleted }` | 需要 `delete = true`（默认关闭）；**永远禁止删除配置的根目录本身**；非空目录必须传 `recursive: true`。 |

安全要点：
- 所有路径（`..`、绝对路径、符号链接及父目录）都会先解析真实路径，必须在 `roots` 内。根外访问一律拒绝。
- **前端不能在运行时自己扩大 `roots`。** 如果根目录来自用户设置，请在 Python 端创建插件时读入配置；不要写一个把前端任意输入路径直接加进 `roots` 的无校验命令。
- 测试可用 Python `MockRuntime`（`App(plugins=[fs(roots=[...])])`）或前端 `mockInvoke`。
- 如果用通用动态代理 `plugin("fs")`，方法名原样拼接命令名，必须写下划线形式 `plugin("fs").read_text({ path })`（不能写 `.readText`）。日常推荐用上面的 `fs` 类型化接口。

与 `dialogs` 组合的安全示例（用户选中的路径必须仍落在配置的 `roots` 内）：

```js
import { dialogs, fs } from "@pywing/api";

const path = await dialogs.openFile({
  filters: [{ name: "Markdown / 文本", extensions: ["md", "txt"] }],
});
if (path) {
  const file = await fs.readText(path); // 若不在配置的 roots 内会被拒绝
  await fs.writeText(path, file.content + "\n", { expectedMtime: file.mtime });
}
```

### 自定义与本地插件

在现有项目中运行 `pyw plugin new my-tool`，会自动生成 `src-pywing/plugins/my_tool.py`、前端封装 `src/plugins/my_tool.js`（或 `.ts`），并在 `pywing.toml` 写入 `factory` 配置。

手动写一个 `Plugin` 子类也很简单：

```python
# src-pywing/plugins/notes.py
from pywing.plugins.base import Plugin

class NotesPlugin(Plugin):
    name = "notes"

    def commands(self):
        return {"ping": self.ping}

    def on_startup(self, ctx) -> bool:
        return True

    def ping(self, value: str = "") -> str:
        return f"pong: {value}"

def create() -> Plugin:
    return NotesPlugin()
```

在 `pywing.toml` 注册：

```toml
[plugins.notes]
factory = "plugins.notes:create"
# 这张表里的其他键会作为关键字参数传给 create(**options)
```

前端通过 `plugin("notes")` 或直接 `invoke` 调用：

```js
import { plugin, invoke } from "@pywing/api";

const notes = plugin("notes");
const reply = await notes.ping({ value: "hi" });   // 实际命令名 plugin:notes|ping
// 等价写法：await invoke("plugin:notes|ping", { value: "hi" });
```

`Plugin` 生命周期：
- `commands()` → `dict[str, callable]`：命令字典，统一挂载到 `plugin:<name>|<方法名>`。
- `on_startup(ctx) -> bool | None`：主窗口创建前执行；`ctx` 含 `app`、`registry`、`base_dir`、`services`；返回 `False` 中止启动。
- `on_window_ready(window_id)`：每个窗口 webview 挂载完成后执行。
- `on_shutdown()`：退出时按注册反序执行清理。

可安装到环境的第三方插件包只需在 `pyproject.toml` 声明 `pywing.plugins` entry point，然后在应用 `pywing.toml` 写 `[plugins] 插件名 = true` 即可。`pyw plugin list` 可查看解析结果，`pyw build` 会自动把插件打进安装包。

### 前端单元测试（`@pywing/api/mocks`）

不启动桌面壳也能测试前端逻辑：

```js
import { mockInvoke, uninstallMockInvoke } from "@pywing/api/mocks";

mockInvoke(async (cmd, args) => {
  if (cmd === "add") return Number(args?.a) + Number(args?.b);
  throw new Error(`unexpected ${cmd}`);
});
// 测试结束后：uninstallMockInvoke();
```

`mockInvoke(handler, options?)` 安装 mock bridge（默认也支持模拟事件总线）；用 `uninstallMockInvoke()` 卸载、`clearMocks()` 清理状态。

## `pywing.toml` 配置速查

| 小节 | 常用键 |
| --- | --- |
| `[app]` | `name`、`entry`（默认 `src-pywing/main.py`）、`title`、`width`、`height`、`url`、`frontend_dir` |
| `[security]` | `remote_origins`：允许加载并调用 IPC 的 https 来源列表（默认空，最严格） |
| `[plugins]` | `dialogs` / `clipboard` / `notifications` / `single_instance` / `global_shortcut` 设为 `true`；或 `[plugins.fs]` 配 `roots = [...]` 和权限项；或 `[plugins.<name>]` 指定 `factory = "模块:工厂函数"` 及自定义参数 |
| `[build]` | `output`（默认 `dist`）、`frontend_dir`（`src`）、`frontend_dist`（`dist-frontend`）、`dev_url`、`before_dev_command`、`before_build_command`、`bundle`（`dir`/`zip`/`app`/`dmg`/`installer`）、`files`（支持 `!` 排除的 glob）、`extra_resources`（路径字符串或 `{ source, destination }`）、`include_packages`、`exclude_packages`、`icon`、`publisher` |

配置或环境有疑问时先运行 `pyw doctor`（加 `--json` 输出结构化结果）。
