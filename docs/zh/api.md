# API

[English](/api) | [中文](/zh/api)

## Python（`import pywing`）

### `App(...)`

```python
App(*, title=None, width=None, height=None, url=None, debug=False,
    base_dir=None, registry=None, close_to_tray=False, tray=None,
    menu=None, splash=True, background=None, background_destroy_after=None,
    plugins=None)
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
| `splash` | `bool \| SplashOptions` / `True` | 启动 Splash，仅显示在**主窗口**直到前端加载完成（二级 `open()` 弹窗不显示）。 |
| `background` | `str` | 窗口背景色十六进制（如 `"#ffffff"`），减少白屏闪烁。 |
| `background_destroy_after` | `float \| None` / `None` | Windows：窗口隐藏或最小化后，等待多少秒销毁 WebView。`None` 会挂起 WebView 并保留页面状态；设置延迟可释放更多内存，但恢复时会重新加载页面。 |
| `registry` | `CommandRegistry` | 自定义命令注册表（默认用全局注册表）。 |

在 Windows 上，窗口隐藏或最小化时会同时隐藏、挂起 WebView2，并切换到低内存目标；
显示或恢复窗口时恢复运行。启用 `background_destroy_after` 后，恢复窗口会重建
WebView 并重新加载页面，需要保留的前端状态应由应用自行持久化。

方法：
- `app.run()`：创建原生窗口并阻塞运行直到退出。
- `app.register_plugin(plugin)`：在 `run()` 前注册插件。

`app.options` 是 `WindowOptions` 实例（experimental，frozen dataclass）。
`App()` 在未传 `content=` 和 `url=` 时默认创建空 `NativeView`（`Column(width="fill", height="fill")`）；`pyw new` 默认生成 `ui = "native"` 的纯 Python 项目（无 Vite/npm）。新增设置类组件只在 `pywing.ui` 导出，顶层 `pywing` 不导出。
在 macOS 上，`WindowOptions.material` / `App(material=...)` / `pywing.toml` 的
`[app].material` 可开启整窗背景材质：`"glass"` 使用 `NSGlassEffectView`（macOS 26+
为 Regular Liquid Glass，更低版本自动降级为 `NSVisualEffectView`），`"glass-clear"`
在支持时使用 Clear 玻璃样式，`"vibrancy"` 使用 `NSVisualEffectView`。开启后窗口
变为非不透明，内容延伸到透明标题栏区域（开启 `fullSizeContentView`，隐藏标题栏
分隔线和窗口标题文字，因此界面顶部需留出红黄绿按钮的安全间距），`WKWebView`
也会变透明（HTML 的 `body` 需设置透明背景）。根容器不要画不透明的 `background`，
否则会盖住玻璃。其他平台会忽略该选项。运行时控制器也提供 `set_material(material)`
方法，传 `"none"` 或 `None` 可关闭材质。

原生设置类组件（`pywing.ui`）：`Card`（圆角主题表面分组容器）、`Divider`（`inset` 可缩进左端
以对齐文字）、`SettingRow`（左侧可选图标徽标或自定义组件 + 标题/副说明，右侧控件/箭头）、
`SegmentedControl`（胶囊轨道分段选择器，`accent=None` 时默认原生白胶囊样式，传入 `accent` 则为
强调色选中样式，支持 `←`/`→` 方向键切换，`role="radiogroup"`）、`SearchField`（带放大镜图标和
内嵌清空按钮的圆角搜索框）、`Sidebar`（分组导航项、彩底矢量图标块或自定义 `icon` 组件、
`searchable` 搜索过滤、`badge` 计数红点与 `trailing` 扩展槽、支持 `↑`/`↓` 方向键切换选中项）。
`Text` 现已支持响应式 `font_weight`（传 `Signal`/`Binding`）和 `padding` 参数。新增内置矢量
`Icon` 图标包括 `search`、`wifi`、`bluetooth`、`globe`、`battery`、`gear`、`sun`、`moon`、
`display`、`sound`、`bell`、`lock`、`person`、`menu`、`wallpaper`、`accessibility`、`hourglass`、
`info`、`drive`、`chevron-left`。新增引擎原生 `Slider` 滑块组件（6pt 轨道、20×16pt 扁圆椭圆白圆头、支持 `min`/`max`/`step`、
C++ 原生平滑拖动并派发浮点 change 事件、方向键/Home/End 键盘调节、`role="slider"` 与
`numeric_value` 上报）。`Switch` 默认尺寸更新为本机实测 Liquid Glass 比例（36×16pt 轨道、
21×14pt 椭圆圆头、1pt inset、关闭 `#dcdcdc` 磨砂灰、开启 `#007aff`）。`Select` 默认改为紧凑无边框的
文字 + 小胶囊箭头按钮，展开后是与原生一致的菜单样式（24pt 选项行高、6pt 菜单内边距、左侧勾选槽、
`#007aff` 选中条配白勾白字、宽度按最长选项自适应），展开时触发按钮本身保持原样不变蓝。 `Select`、`Switch`、`Tabs`、`Checkbox`、`TextField` 的默认颜色
现在跟随当前引擎主题（通过 `set_theme` / `NativeView(theme=...)` 更新），深色主题下自动切换为
深色配色；显式传入的颜色参数仍然优先于主题默认值。
在 Windows 上，未指定 `icon` 时窗口与默认托盘图标使用内置的 pywing logo；可用
`icon` / `setIcon` 指定其他 `.ico`，`setIcon(null)` 恢复默认图标。打包后的 `.exe`
默认也嵌入该 logo（可通过 `[build].icon` 自定义覆盖）。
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
- 参数注解属于支持的类型子集（基础类型/容器/`Union`/`Literal`/`Enum`、`@schema`/`@dataclass` 或 `TypedDict`）时，参数会在进入 handler 前转换；结构转换失败时 `invoke` 以 `InvokeError` 拒绝（`code: "validation_error"`，字段错误详情在 `details.issues`）。返回值统一序列化为 JSON，不按返回注解做运行时校验。详见下文「类型安全 IPC 与代码生成（Experimental）」。

### `emit(event, payload=None, *, window=None, hwnd=None) -> bool`

向前端 `listen(event, ...)` 推送可 JSON 序列化的 `payload`。默认广播到所有窗口，传 `window`（窗口 id）或 `hwnd` 可定向发送。可跨线程安全调用。没有挂载窗口宿主时返回 `False`（静默丢弃而不抛异常）。想要带类型声明和源头 payload 校验的事件可用 `typed_event(...)`（见类型安全 IPC 小节）。

启动与页面就绪前的事件缓冲（Windows / macOS / Linux 三端一致，对 `emit`、`typed_event` 和插件事件都生效）：

- **页面加载完成之前**：host 会把外发的推送事件（不带 `"id"` 的消息；`invoke` 命令回复**永远不会**被延迟）放进按窗口隔离的有序队列（每窗上限 200 条，超限淘汰最旧），在页面加载完成（WebView2 `navigation_completed`、WKWebView `didFinishNavigation`、WebKit `LoadEvent.FINISHED`）并重新注入 bridge 后按顺序冲刷送达。页面导航/重载会把 ready 标志重新置回 False，重载期间发出的事件同样会被暂存；窗口关闭时会丢弃该窗口未送出的早发队列。
- **bridge 收到早于 DOMContentLoaded 的消息**：`bridge.js` 还会缓存最多 500 条在 `document.readyState === "loading"` 期间到达、且当时没有监听者的普通推送事件（`close-requested` 除外），在 `DOMContentLoaded`（模块脚本执行完毕后）按顺序投递给已注册的监听者。
- **DOM ready 之后**：没有监听者的事件恢复原有的立即丢弃语义——`unlisten()` 之后再次订阅不会收到迟到的补发。在 host 的 `EMITTER` transport 尚未挂载前的极早期 emit 仍返回 `False` 并丢弃。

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
| `event`（Experimental） | `event<T>(name: string): { name, on(cb), once(cb) }` | 类型化事件句柄（供生成的 `events` 对象使用，也可直接调用）：`on`/`once` 的回调参数直接是 `payload`，均返回取消订阅函数。 |
| `whenBridgeReady` | `whenBridgeReady(timeoutMs = 5000): Promise<void>` | 原生 bridge 注入后 resolve；失败抛 `InvokeError`（code 为 `"bridge_unavailable"` 或 `"timeout"`）。 |
| `isBridgeAvailable` | `isBridgeAvailable(): boolean` | 同步判断是否在原生 WebView bridge 环境中。 |
| `InvokeError` | `class InvokeError extends Error { code: string; details?: unknown }` | bridge/版本检查错误、类型安全 IPC 参数转换失败（`code: "validation_error"`）时抛出此类；其他 Python 命令异常仍 reject 普通 `Error`。 |

### 类型安全 IPC 与代码生成（Experimental）

`pyw types` 在独立的子进程里加载 app 模块并读取 `@command` 函数的 Python 类型注解，生成一个 TypeScript 模块（模型 type alias、`PywingCommandMap` 类型和一组类型化客户端函数 `api`），让 `tsc` 在编译期检查命令名、参数结构和返回值类型，不再靠手写 `invoke<T>("...")` 断言。

1. 写带类型注解的 Python 命令：

```python
from dataclasses import field
from pywing import command, schema

@schema
class MoveArgs:
    path: str = field(metadata={"description": "目标路径"})
    dry_run: bool = False

@schema
class MoveResult:
    ok: bool
    message: str

@command
def move_file(args: MoveArgs) -> MoveResult:
    # handler 里拿到的 args 是已经转换好的真实 MoveArgs dataclass 实例
    return MoveResult(ok=True, message=f"checked {args.path}")
```

2. 生成前端封装并使用 `api`：

```bash
pyw types                       # 生成 src/generated/pywing.ts（或 [ipc].types_out 指定路径）
pyw types --check               # CI 检查：文件缺失或过期时报错退出，不改写文件
pyw types --out src/lib/ipc.ts  # 指定输出路径（相对项目根目录）
pyw types --stdout              # 直接输出到 stdout
pyw types --module extra_cmds   # 额外导入包含 @command 的其他 Python 模块（可重复）
```

```ts
import { api } from "./generated/pywing";

const result = await api.moveFile({ args: { path: "a.txt", dry_run: true } });
// result 自动推导为 MoveResult 类型，无需手写 invoke<...> 泛型断言
// 编译报错：await api.moveFile({ args: { path: 123 } });
```

- **`pyw dev` 与 `pyw build` 自动生成**：只要生成目标文件已经存在（也就是你至少手动跑过一次 `pyw types`），或者在 `pywing.toml` 里显式配置了 `[ipc].auto_generate = true`，`pyw dev` 和 `pyw build` 就会自动重新生成。配置 `auto_generate = false` 或给命令加 `--no-types` 可临时关闭。没有生成文件也没配置开启的普通应用完全不受影响。
  - `pyw dev` 在启动时先跑一次（`--reload` 和 `--no-reload` 都会），随后在后端 Python 源码变更触发重启前先重新生成；**只有生成内容有变化时才写文件**（LF 换行），避免没变的类型文件反复触发前端 Vite 刷新。开发期遇到临时写坏的注解或类型错误只打印警告日志（`types generation skipped` / `python-change hook failed`），保留上一次的 `.ts` 文件并继续 dev 会话不中断。`--no-reload` 模式没有监听循环，只在启动时生成一次。
  - `pyw build` 会在执行 `before_build_command`（Vite 构建）**之前**重新生成，保证打进前端包的 TS 是最新的；生成失败或 `[ipc]` 配置写错会直接中止构建并报清晰错误提示（可传 `--no-types` 跳过），不会把过期类型悄悄打包进应用。
- **命名规则**：客户端函数名为 **camelCase**（`read_file` → `api.readFile`；本身已是驼峰的保持原样）；**参数键严格保持 Python 形参名**（通常是 snake_case，如 `max_results`），因为 Python 按形参名绑关键字参数。模型类型名取 Python 类名（`export type MoveArgs = { ... }`）。同步 `def` 和 `async def` 统一生成返回 `Promise<R>` 的函数；`-> None` 映射为 `Promise<void>`。
- **命令发现**：在子进程里把 `pywing.toml` 的 `[app].entry` 所在目录加入 `sys.path` 并加载入口模块（加上 `--module` 指定的额外模块），筛选源码文件位于项目根目录内的 `@command` 函数（排除框架内建窗口/菜单命令、`plugin:...` 插件命令）。模块顶层副作用与 `pyw dev` 导入时一致，因此业务逻辑请放在 `if __name__ == "__main__":` 保护块内。生成文件统一 LF 换行，Windows/Linux 跑 `--check` 结果一致。
- **支持的类型子集**（TS 生成与运行时转换共用一套规则）：
  - `str`/`int`/`float`/`bool`/`None` → `string`/`number`/`number`/`boolean`/`null`；有默认值的参数映射为可选属性（`foo?: T`）。
  - `list[T]` → `Array<T>`（裸 `list` → `Array<unknown>`）、`dict[str, V]` → `Record<string, V>`（裸 `dict` → `Record<string, unknown>`）、定长/变长 tuple、`Union` / `T | None`、`Literal[...]`、字符串或整数 `Enum`、`@schema`/`@dataclass`（支持默认值和 `default_factory`）以及 `TypedDict`（区分必填/可选键）。`Annotated[T, ...]` 渲染为 `T`，metadata 不增加运行时约束。
  - `Path`、`datetime`、`date`、`UUID` 在传输层为 `string`。显式 `Any` 映射为 `unknown`（绝不生成 `any`）。
  - **宁可显式报错也不静默降级**：不支持的注解（如 `set[T]` 或任意自定义类）、参数里的 `*args`/`**kwargs`、非字符串/整数值的枚举、冲突的 camelCase 函数名或同名不同类模型都会报错并指明具体命令。未标注类型的参数映射为 `unknown`。
  - schema 类可以使用 `field(metadata={"description": "..."})`，description 会输出为 JSDoc。`@schema` 是带 PyWing 标记的标准 dataclass 装饰器，不需要模型基类或额外依赖。同时支持 `@schema` 和 `@schema(...)`，后者将 `slots=True`、`kw_only=True`、`frozen=True` 等关键字参数透传给 `dataclasses.dataclass`。`init=False` 字段在生成的 TypeScript 中为可选。
- **前向引用解析**：`@command` 和 `typed_event` 在声明执行、局部名称仍在作用域内时解析并缓存参数/payload 及嵌套模型的字段注解。支持同一作用域内的局部类型、自引用和互相引用模型。无法解析的注解会抛出包含字段名的 `TypedIpcError`，不会退回原始字符串或静默跳过转换。
- **运行时转换与序列化**：
  - 按签名绑定并 `apply_defaults()` 后，根据 Python 类型注解对支持的参数做结构转换：字典转为 `@schema`/`@dataclass` 实例，嵌套容器递归转换，`Enum`、`Path`、`datetime`、`date`、`UUID` 还原为对应对象。缺少必填 dataclass 字段或模型/容器结构不合法时会产生转换错误。默认值和 `default_factory` 由 dataclass 构造器处理，dataclass 和 `TypedDict` 输入中的额外字段都会被忽略。`init=False` 字段在输入时忽略，输出经 `to_wire()` 时仍会包含。转换最大深度为 64，超过后返回结构化错误。
  - 标量（`str`/`int`/`float`/`bool`）原样传递，不做严格类型检查或字符串到数字的强制转换。`Literal` 会匹配字面值；`TypedDict` 保持字典，只递归转换已知字段并检查必填键。Union 优先采用精确匹配（None、字面量、已有模型实例、精确标量类型），再做结构转换，并在容器等兜底分支之前优先选择 schema/dataclass 分支。最高优先级仍有多个不同分支同时匹配时，返回 `ambiguous union value` 错误，不再静默选择第一个。`Any` 和未标注参数原样透传；`set[T]`、`dict[int, ...]` 等不支持的注解会产生转换错误。
  - codegen 与运行时共用注解值范围：`dict` 键必须是 `str`，`Enum` 的值必须全为 `str` 或全为 `int`（不能为布尔），`Literal` 值只能是 `str`/`int`/`bool`。`Annotated[T, ...]` 始终按 `T` 转换并忽略 metadata。
  - 转换失败时 `IpcRouter` 返回 `code: "validation_error"` 和 `details: { issues: [{ path, message }] }`：原生 `window.pywing.invoke` reject 带 `.code`/`.details` 的 `Error`；`@pywing/api` 的 `invoke` 会把它们包装成 `InvokeError`（可用 `instanceof InvokeError` 判断）。其他命令异常仍按原样 reject 普通 `Error`（除非带有 `code`）。
  - **返回值只序列化、不做 schema 校验**：所有返回值都交给 `to_wire()`，将 dataclass、`Enum.value`、dict、list/tuple/set、`Path`、`datetime`/`date`、`UUID` 转成 JSON 兼容结构。返回注解只用于 TypeScript 类型生成，不会为返回字典补默认值，也不会过滤多余字段；请只返回适合暴露给前端的字段。
  - **依赖与打包**：typed IPC 只使用 Python 标准库。`pywing` 和 fastbuild 都不会为了类型化命令或事件安装、打包第三方模型/校验运行时；业务相关的校验由命令代码显式执行。
**类型化事件（`typed_event` + `events`）**——参考 mygo 的 `NewEvent[T]`（Experimental）：

1. 在模块顶层用 payload 类型声明事件，发送时直接调事件对象方法：

```python
# events.py（或直接放在 main.py 顶层）
from pywing import schema, typed_event

@schema
class ProgressInfo:
    done: int
    total: int
    name: str = ""

# 导出文件时发送（这行注释会被提取成生成 TS 里的 JSDoc）
ExportProgress = typed_event("export-progress", ProgressInfo)

# 广播到所有窗口（先转换并序列化 payload）：
ExportProgress.broadcast({"done": 1, "total": 10, "name": "a.txt"})
# 或定向发到指定窗口：
ExportProgress.emit(ProgressInfo(done=5, total=10), window=window_id)
```

2. 运行 `pyw types`——当项目里声明了至少一个类型化事件时，生成的模块还会额外导出 `events` 对象：

```ts
import { events } from "./generated/pywing";

const off = events.exportProgress.on((p) => {
  // p 自动推导为 ProgressInfo 类型 -> { done: number; total: number; name: string }
  bar.value = p.done / p.total;
});
// once() 最多触发一次；两者都返回取消订阅函数：
const offOnce = events.exportProgress.once((p) => console.log(p.total));
offOnce();
off();
```

- **声明规则与重名处理**：`typed_event(name, payload_type)` 把事件注册进全局事件表并返回 `TypedEvent` 对象。名称必须是无首尾空白和控制字符的非空字符串；`"pywing:"` 前缀以及框架内建事件名（`close-requested`、`updater-event`、`second-instance`、`pywing-ready`）保留禁用。**同名但 payload 类型不同会直接抛 `TypedIpcError`**；同名且 payload 类型一致时**幂等复用**返回已有实例（按模块名 + 类限定名比较，Python 模块 `reload` 或测试重复加载模块不会误报冲突）。
- **源头转换 payload**：`TypedEvent.emit(payload, *, window=None, hwnd=None)` 使用与命令参数相同的注解转换器转换 payload，再用 `to_wire()` 序列化，最后才调用底层 `pywing.emit`。匹配的普通 dict 会变成 schema/dataclass 实例，已有实例可直接传入；`payload_type=Any` 时只做 `to_wire` 序列化。结构无法转换的 payload 会**在后端抛出 `CommandValidationError`，不会发送到任何窗口**；标量则遵循参数的原样透传规则。返回值是 `bool`（未挂载窗口宿主时为 `False`，与 `pywing.emit` 一致）。`broadcast(payload)` 等价于向所有窗口广播。
- **生成的 `events` 对象**：key 为 camelCase（`export-progress`、`export_progress`、`export:progress` 都会生成 `exportProgress`；`_`、`-`、`:`、空格等分隔符都视作单词边界），两个事件名映射到同一个 key 会在生成时报错。payload 类型复用与命令相同的模型 `type` 别名和映射规则（同一模型同时用于命令和事件只生成一次定义）。声明语句上方紧邻的 `#` 注释会被提取为 JSDoc。只收集位于项目根目录内源码文件声明的事件（发现机制与 `@command` 相同），若声明在其他模块且入口未导入可传 `--module`。没有声明任何类型化事件时，生成文件不包含 `events` 块，也不会 import `event`。
- **`@pywing/api` 的 `event<T>(name)` 工具**：基于底层 `listen` 返回 `{ name, on, once }`（因此也能直接配合 `@pywing/api/mocks` 的 `mockInvoke` handle `.emit` 写测试）。`on(cb)` 直接把 `payload` 传给回调并返回 `Unlisten`；`once(cb)` 第一次收到后自动退订，也返回可在触发前提前取消的 `Unlisten`。已从顶层包和 `@pywing/api/event` 子路径导出（Experimental）。

- **当前边界**：自定义字段别名、运行时约束 metadata 和 TS 值域 branded 类型暂不支持；`pyw types` 已为 `@command`（含类型化异步流）生成 `api`、为 `typed_event` 生成 `events`；`plugin:...` 插件命名空间类型与前端到后端的源流属于后续工作。页面 DOM 就绪前发出的早期事件现在已由 host 与 bridge 两层缓存并在页面就绪时投递（见 `emit` 小节），DOM ready 之后未监听事件仍按原语义丢弃。

### 可取消调用、类型化异步流、命令上下文与中间件（Experimental）

生成的客户端函数接受末尾可选参数 `options?: InvokeOptions`（无业务参数的命令只有 `options?`），可传 `{ signal }` 取消：

```ts
const ac = new AbortController();
const pending = api.slowTask({ input: "large" }, { signal: ac.signal });
ac.abort();
await pending; // 抛出 signal.reason（默认是 AbortError）
```

原始 `invoke(cmd, args, { signal })` 行为相同。取消会立即移除前端 pending 项并忽略迟到回复。页面导航、`pagehide`、关闭窗口和应用关闭也会取消后端工作。cancel 和 credit 消息只能操作发送窗口自己拥有的调用。

后端**异步生成器**命令标注 `AsyncIterator[T]`、`AsyncIterable[T]` 或 `AsyncGenerator[T, S]` 返回类型后就是类型化流。`T` 用于 TypeScript 生成；发送时与普通返回值一样通过 `to_wire()` 序列化，不做运行时 schema 校验。未写返回注解的异步生成器会被 `pyw types` 拒绝。

```python
from collections.abc import AsyncIterator
from pywing import command, current_command_ctx, schema

@schema
class Token:
    text: str
    done: bool = False

@command
async def generate(text: str) -> AsyncIterator[Token]:
    for word in text.split():
        current_command_ctx.raise_if_cancelled()
        yield Token(text=word + " ")
```

```ts
const ac = new AbortController();
let output = "";
for await (const token of api.generate({ text: "typed streams" }, { signal: ac.signal })) {
  output += token.text;
  if (output.length > 100) break; // 取消并关闭 Python 生成器
}
```

也可以直接调用 `invokeStream<T>(cmd, args, { signal })`。使用 `mockInvoke` 时让 mock handler 返回 `AsyncIterable`，并提供 `helpers.signal`。

流的规则：

- 元素按顺序且按调用隔离投递，不与 `emit()` 事件或其他流混淆。全部元素之后发送 `end`。
- 使用 credit 背压：bridge 初始有 32 个 credit，每消费一项补一个。后端只按可用 credit 发送，最多额外预取 1 个元素用于结束检测。
- `break`、`iterator.return()`、`AbortSignal`、导航/卸载和关闭窗口都会取消并关闭生成器。本地取消不发重复错误；外部中止抛出 `signal.reason`。
- 参数转换失败返回 `code: "validation_error"`。生成器自身异常以普通错误消息结束流，没有单独的流元素 schema 校验错误码。
- 普通调用返回异步迭代器会提示改用 `invokeStream`；用 `invokeStream` 调用非迭代器命令会以明确错误结束流。

`current_command_ctx` 是上下文代理，不占命令参数；在命令处理之外访问会抛 `RuntimeError`。它提供 `window_id`、`call_id`、`cancellation_token`、`metadata`、`cancelled`、`cancel()`、`raise_if_cancelled()`、`wait_cancelled()`。`CancellationToken` 提供 `is_cancelled`、`cancel()`、`raise_if_cancelled()`、`await wait_cancelled()`。

`async def` 通过取消 asyncio task 来取消。普通 `def` 在工作线程运行，Python 无法强杀线程：前端立即结束，业务代码需自行检查 token 并退出。`contextvars` 上下文会传入工作线程。

中间件可按 registry 或 App 注册，支持 `def` 或 `async def`，接收一个最多调用一次的 `next_call`；重复调用会抛出 `RuntimeError`：

```python
import time
from pywing import App, current_command_ctx

app = App()

@app.middleware
async def timing(next_call):
    started = time.perf_counter()
    try:
        return await next_call()
    finally:
        print(current_command_ctx.call_id, time.perf_counter() - started)
```

也可使用全局 `@middleware`（或 `middleware(fn)`）、`registry.middleware(...)`、`registry.use(...)`。中间件在参数转换后执行，覆盖同一 registry 的命令。对流来说 `next_call()` 拿到异步迭代器后即返回；生成器生命周期的清理放在 `try/finally` 中，`current_command_ctx` 在整个生成器期间有效。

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
| `updater`（Experimental） | `updater`（也可 `plugins.updater`） | 签名自动更新与内置 Sparkle 风格更新窗口：`updater.openWindow()` 或 `updater.check()`，支持检查、下载、跳过版本、原地升级与重启（Windows Inno / macOS `.app` zip），见下节。 |
| `sqlite` | `invoke("plugin:sqlite\|query")` 等，或 Python `from pywing.plugins.sqlite import sqlite` | 可选启用的标准库 SQLite 插件（支持参数化 `query`/`query_one`/`execute`/`execute_script` 命令与 Python 侧 `transaction()`）。默认落在 `user_data_dir(app_id)` 下，仅在配置启用时才把 `sqlite3` 打入产物。 |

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

### `updater` 自动更新插件（Experimental）

`updater` 是官方可选插件，提供 **Ed25519 签名更新清单构建、`update-keygen` 密钥工具、类型化检查/下载/安装接口，以及内置的 Sparkle 风格默认更新窗口**（布局和交互对齐 mygo / Sparkle）。当前一键安装支持 **Windows Inno Setup 安装版**和 **macOS `.app` ZIP 压缩包**；检查、验签和下载接口跨平台可用。

安装可选加密依赖（仅启用该插件的应用会在 `pyw build` 时把 `cryptography` 等依赖打进安装包，其他应用不打包）：

```bash
pip install "pywing[updater]"
```

1. 生成 Ed25519 密钥对：

```bash
pyw update-keygen
# 或指定输出目录：pyw update-keygen --out-dir ./local-keys
```

默认写到 **`~/.pywing/keys/`（项目目录外，避免误提交）**，生成 `pywing-update.key`（私钥）和 `pywing-update.pub`（公钥）。文件已存在时拒绝覆盖（除非传 `--force` 轮换密钥——轮换后旧 App 不会再信任新密钥签的清单）。私钥内容**不会打印到终端**。公钥是 32 字节原始 Ed25519 公钥的 base64（44 字符）。

2. 在 `pywing.toml` 配置并构建可更新安装包：

```toml
[build]
bundle = "installer"   # Windows 一键安装用 "installer"；macOS 用 "zip"（.app 压缩包）

[plugins.updater]
url = "https://github.com/you/my-app/releases/latest/download/"  # feed 目录 URL，须以 / 结尾（会自动补）
public_key = "..."      # 必填，pyw update-keygen 输出的公钥 base64
channel = "stable"      # 默认 stable；字母数字开头，可含 . _ -
version = "0.2.0"       # 可选 PEP 440 版本；默认读 pyproject.toml [project].version
# app_id = "com.example.myapp"  # 可选覆盖信任标识；默认读 app.bundle_id / 包内构建信息
# app_name = "My App"           # 可选窗口中显示的应用名；默认用应用标题
# icon = "assets/icon.png"      # 可选窗口左上角 64px 图标（相对应用目录或绝对路径）
# auto_check = false            # 后台自动检查（默认 false，推荐先用菜单手动触发）
# check_interval_hours = 24     # 后台检查间隔（小时，0.01~720，默认 24）
# timeout = 15                  # 网络超时秒数（1~120，默认 15）
# language = "auto"             # "auto"（跟随系统，支持 en / zh-CN）| "en" | "zh-CN"
```

- `url` 必须是 **https**（仅本地测试允许 loopback `http://127.0.0.1/localhost/[::1]`），不能带账号密码、query 或 fragment。它作为 feed 的**目录基础 URL**，客户端将请求 `<url>update-<platform>-<arch>.json`。
- `pywing.toml` 会被打进 App 包，因此**只允许放公钥等公开配置，绝不能写私钥**。构建时的签名私钥只从环境变量读取（不随包分发）：
  - `PYWING_UPDATE_PRIVATE_KEY`：私钥的 base64 内容（推荐放 CI Secret）；
  - `PYWING_UPDATE_PRIVATE_KEY_FILE`：私钥 `.key` 文件路径（适合本机构建），优先级低于上面的内联变量；
  - `PYWING_UPDATE_REQUIRE_KEY=1`（或 `true`）：要求必须提供私钥，缺失时让构建直接失败。默认不配置私钥时，本地构建正常产出安装包并打印跳过签名清单的日志。
- 构建时还会校验**私钥推导出的公钥与 `public_key` 完全一致**，防止密钥配错导致安装后验签失败。`pyw build --bundle installer`（Windows）会在 `dist/` 额外生成 **`update-windows-x64.json`**；`pyw build --bundle zip`（macOS）会在 `dist/` 生成 **`update-macos-arm64.json`** 或 **`update-macos-x64.json`** 以及对应的 `<name>.zip`。`bundle` 为其他格式（`app`、`dmg`、`dir`）时暂跳过更新清单并打印原因；若开启了 `updater` 但本次构建无私钥/格式不支持，也会清理 `dist/` 里旧的过期清单，避免旧签名留在新安装包旁边。
- 清单与安装包采用事务性替换（先在临时 staging 目录签好名再替换正式产物）：签名出错时保留旧的安装包和旧清单不动。
- 构建器还会在包内 `app/updater-info.json` 写入构建时的 `{ version, app_id, channel, platform, arch, launcher, app_name }`，使打包后的插件无需依赖 `pyproject.toml` 就能读取当前安装版本与启动器名；该文件包含在 `build-manifest.json` 的文件哈希清单里。若不用 TOML 而在代码里 `App(plugins=[updater(...)])` 注册，因 fastbuild 静态配置看不到插件表，请在 `[build]` 显式加 `include_packages = ["cryptography"]`（推荐直接用 `[plugins.updater]` TOML 配置以自动收集依赖）。

3. 签名清单格式与防重放设计：

- 文件字段：`schema`（`1`）、`app_id`（取 `app.bundle_id` 或构建默认标识）、`channel`、`platform`（`windows` / `macos`）、`arch`（`x64` / `arm64`）、`version`（规范化 PEP 440）、`published_at`（UTC ISO 时间）、`kind`（`"inno-installer"` 或 `"macos-app-zip"`）、`url`（产物文件名，默认如 `demo-setup.exe` 或 `demo.zip`，固定文件名配合 GitHub `releases/latest/download/` 不会变）、`size`（字节数）、`sha256`（小写 hex）、可选 `notes`（构建器自动从项目根 `CHANGELOG.md` 的 `## <version>` 或 `## [version]` 小节提取，最长 12000 字符）和 `signature`（base64 编码的 64 字节 Ed25519 签名）。
- 签名消息为 `"pywing-update-manifest-v1\n"`（域分隔前缀）+ 去掉 `signature` 字段后的 **canonical JSON**（键排序、紧凑分隔符、UTF-8、禁止 NaN/Inf）字节。`app_id`、`channel`、`platform`、`arch`（以及 `notes` 等所有非 signature 字段）都参与签名，防止跨应用、跨平台、跨频道、防回滚篡改或跨平台重放。
- 默认产物名为 Windows `<name>-setup.exe`、macOS `<name>.zip`（可用 `[build].artifact_name` 覆盖，清单 `url` 随之使用实际文件名），把安装包/zip 和对应的 `update-<platform>-<arch>.json` 一起上传到 GitHub Release 即可通过固定 URL 下载。传输强制 **HTTPS**（仅 loopback HTTP 例外），下载后还有 **SHA-256 与字节数双重校验**，Windows `signtool` / macOS `codesign` 与公证（如配置）可叠加保护；macOS 正式分发建议保持默认签名开启并按需开启 `notarize`。

4. 发布到 GitHub Releases（`pyw update-publish`）：

当 `[plugins.updater]` 配置 `url = "https://github.com/OWNER/REPO/releases/latest/download/"` 时，客户端会以该目录 URL 为基准拼出 `update-<platform>-<arch>.json` 和清单里的相对安装包文件名，而 GitHub 会自动把 `releases/latest/download/<文件名>` 重定向到最新正式版 Release 的同名附件。用 `pyw update-publish` 把安装包和签名清单发布到同一个 GitHub Release 即可：

```bash
# 1) 本地预检（验签、app_id/channel、tag 与版本一致、安装包 sha256/size），不联网、不需要 token：
pyw update-publish --repo OWNER/REPO --dry-run

# 2) 先配置 PYWING_UPDATE_PRIVATE_KEY（或 PYWING_UPDATE_PRIVATE_KEY_FILE）完成签名构建，再发布：
pyw update-publish --repo OWNER/REPO
```

- **草稿原子发布**：`update-publish` 先创建一个**未发布的草稿 Release**（或传 `--overwrite` 时复用已有草稿），**先上传安装包和 `--files` 二进制附件**，**最后上传校验过的 `update-*.json` 清单**，逐个确认上传结果为 `state: "uploaded"` 且字节数一致后，才把 Release 转为 `draft: false`（正式版同时设 `make_latest: "true"`）。由于 GitHub 的 `releases/latest` 不包含草稿，客户端永远不会拿到上传到一半的更新。
- **GitHub 边缘缓存提示**：发布后 GitHub API 的 `/releases/latest` 立即指向新版，但 `releases/latest/download/<asset>` 的重定向在 GitHub CDN 边缘有约 **2 分钟缓存**（实测约 2 分钟切换）。刚发布后的 1~2 分钟内检查更新可能仍拿到上一个版本的清单；旧清单同样是合法签名的，只会显示“已是最新版本”，不会发生回滚或下到半成品的问题。
- **失败恢复与不可变保护**：如果中途上传失败，草稿会保持未发布状态留在 GitHub 上（`releases/latest` 不受影响）。排除原因后加 `--overwrite` 重新执行即可在同一个草稿上续传（同名旧附件会先删再传）。**已正式发布的 Release 永远不会被修改**（即使加 `--overwrite` 也会拒绝），发新版本请用新版本号。
- **任何网络请求之前的本地预检**：`dist/` 下每个 `update-*.json` 都必须通过 `[plugins.updater].public_key` 验签、匹配 `app_id` 和 `channel`、文件名与签名的 `platform`/`arch` 一致、清单版本与发布版本一致；`url` 指向的安装包必须存在于 `dist/` 且 SHA-256 和字节数匹配。tag 默认 `v<version>` 且必须匹配版本号（自定义 `--tag` 也会校验）。清单只能从 `dist/` 自动发现并验签，不能通过 `--files` 绕过；`--files` 用于上传额外的 checksum 等附件（不允许重名文件）。
- **仓库与凭证推断**：`--repo` 缺省依次取 `updater.url` 的 github.com 地址推断（避免 CI 环境注入的 `GITHUB_REPOSITORY` 盖过项目配置的发布地址）→ `GITHUB_REPOSITORY` 环境变量（`updater.url` 为自建域名时回退使用）→ `git remote get-url origin`。Token 依次取 `--token` → `GITHUB_TOKEN` → `GH_TOKEN` → `gh auth token`（本机已 `gh auth login` 时直接复用）。GitHub Enterprise 可通过 `GITHUB_API_URL` 环境变量（或 Python API 的 `api_url`/`upload_url` 参数）支持。
- **其他参数**：`--path`（项目目录）、`--dist-dir`、`--platform windows/x64` 或 `macos/arm64`（过滤特定平台/架构清单；缺省发布 `dist/` 下全部 `update-*.json`——矩阵多平台 CI 构建时，建议先把各平台产物下载汇总到一个目录，再由单个 job 调一次 `update-publish`，避免并发抢同一个 Release）、`--draft`（传完后保留为草稿不发布）、`--prerelease`（默认按 PEP 440 预发布版本自动判断；预发布不会标为 latest，与 GitHub 行为一致）、`--latest`、`--title`、`--body`（默认取 `CHANGELOG.md` 的 `## <version>` 小节，其次用清单 `notes`）和 `--target-commitish`（新建 tag 指向的分支或 commit SHA）。
- 底层只用标准库 `urllib`，不要求本机安装 `gh` CLI，也不引入额外依赖。

应用仓库可参考下面的 `.github/workflows/release.yml`（推送 `v*` tag 自动构建签名并发布 Release）：

```yaml
name: Release
on:
  push:
    tags: ["v*"]
permissions:
  contents: write
jobs:
  release:
    runs-on: windows-latest   # windows-latest 已内置 Inno Setup 6
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v5
      - uses: actions/setup-node@v4
        with:
          node-version: "22"
      - run: npm ci
      - name: Build signed installer and manifest
        env:
          PYWING_UPDATE_PRIVATE_KEY: ${{ secrets.PYWING_UPDATE_PRIVATE_KEY }}
          PYWING_UPDATE_REQUIRE_KEY: "1"
        run: uv run --extra updater pyw build --bundle installer
      - name: Publish GitHub Release
        env:
          GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}
        run: uv run pyw update-publish --repo ${{ github.repository }} --target-commitish ${{ github.sha }}
```

5. 前端类型化接口（`import { updater, UPDATER_EVENT } from "@pywing/api"`，Experimental，也可从 `plugins.updater` 访问）：

```js
import { updater, UPDATER_EVENT } from "@pywing/api";

// 打开内置默认更新窗口（若已打开则聚焦；autoCheck 默认 true 时由窗口自动发起检查）
const winId = await updater.openWindow({ autoCheck: true });

// 也可以用自定义 UI 自己驱动；所有方法都 resolve 为 UpdaterState 状态快照
// （网络/验签/哈希等业务失败 resolve 为 state: "error" 且带 error 字段，而不是 reject）
const s = await updater.check({ userInitiated: true });
if (s.state === "available") {
  // await updater.download(); await updater.install();  // 或在默认窗口点“安装更新”
}

const unlisten = updater.onEvent((state) => {
  // state.state: idle | checking | available | downloading | downloaded |
  //              installing | up-to-date | cancelled | error
  // state.progress: 0~1 或 null；state.speedBytesPerSec: 下载速度
});
// 或直接用 listen(UPDATER_EVENT, ...)（UPDATER_EVENT === "updater-event"）
```

| 方法 | 说明 |
| --- | --- |
| `updater.info()` | 返回当前 `UpdaterState` 快照（含配置、版本、`availableVersion`、`notes`、`progress`、`speedBytesPerSec`、`downloadedBytes/totalBytes`、`skippedVersion`、`automaticChecks`、`automaticDownloads`、`strings` 等）。 |
| `updater.check({ userInitiated?: boolean })` | 拉取 `<url>update-<platform>-<arch>.json`（≤ 1 MiB），先 Ed25519 验签再校验字段；绑定当前 `app_id`、`channel`、`platform`、`arch`，并用 PEP 440 拒绝不比当前新的版本（防回滚）。`userInitiated` 默认 `true`：手动检查会忽略已跳过的版本；后台检查传 `false` 时遇到已跳过版本显示已最新，更高版本仍提示。每次新检查开始即清空旧的待下载/已下载目标，验签或网络失败不会残留旧安装包。 |
| `updater.openWindow({ autoCheck?: boolean })` | 打开或聚焦内置更新窗口（不可拉伸、自动居中并按有无发布说明切换紧凑状态尺寸与 620×440 发布说明尺寸）。返回窗口 id（重复调用已存在窗口时聚焦；`autoCheck=true` 时后台再触发一次手动检查）。 |
| `updater.download({ version?: string })` | 下载最近一次 `check` 验证通过的资产（**不接受调用方传任意 URL 或本地路径**）。流式写入 `.part` 临时文件并校验大小与 SHA-256 后原子改名；本地已有同哈希缓存文件直接复用。支持 `cancelDownload()` 中断并清理 `.part`。 |
| `updater.cancelDownload()` | 取消正在进行的下载；未在下载返回 `false`。 |
| `updater.install({ version?: string })` | 安装已下载并二次 SHA-256 复核通过的 `.exe` 或 `.zip`。支持打包后的 **Windows Inno 安装版**和 **macOS `.app` 包**（需符合 `Contents/Resources/launcher.conf` + `Info.plist` 布局、含 `updater-info.json` 且 `.app` 所在父目录可写）；开发目录、未打包构建或不支持的类型返回 `state: "error"`。成功后进入 `installing` 状态并在约 0.6 秒后正常退出旧应用。 |
| `updater.skipVersion({ version?: string })` | 把当前/指定版本记入用户偏好（存于用户数据目录 `pywing-updater/.../preferences.json`），后台检查不再提示该版本，但更新的版本仍会提示。 |
| `updater.setAutomaticChecks(enabled)` / `updater.setAutomaticDownloads(enabled)` | 读写持久化的“后台自动检查”与“自动下载”偏好。后台自动检查仅在启用后运行（非 dev 会话启动 10 秒后进行，间隔 `check_interval_hours`）。 |
| `updater.onEvent(cb)` | 订阅状态/进度事件，返回取消订阅函数；等价 `listen(UPDATER_EVENT, (e) => cb(e.payload))`。 |

Python 侧同名方法（snake_case 参数如 `user_initiated` / `auto_check`）挂在插件实例上，也可用 `invoke("plugin:updater|check", { user_initiated: true })` 调用；测试可用 `MockRuntime`（插件会正常启动生命周期）。

6. 内置默认更新窗口（参考 mygo / Sparkle 交互）：

- 纯平面对话框（Windows 白底、深色模式自动适配），左侧 64px 应用图标（默认内置更新图标，可用 `icon` 配置应用图标，或 `icon.png` 资源），右侧依次为**粗体标题**、自然语言版本说明（如“`{app} {version} 现已推出，你当前的版本是 {current}。要现在安装吗？`”）、进度条（下载态显示 `已下载 / 总大小` 和速度明细）、小字错误详情、**更新说明：标签 + 白底 1px 细边框内部滚动面板**（支持安全 Markdown 行解析：标题字号、列表符号、代码块、引用、粗体与行内代码，全部用 DOM `textContent` 渲染），以及发布说明视图下的“以后自动下载并安装更新”复选框。
- 按钮布局与快捷键与 Sparkle 一致：左下角“跳过这个版本”；右侧“稍后提醒我”（Escape 取消键）和蓝色主按钮“安装更新”（Enter 默认键）；下载/检查中右侧为“取消”（关闭窗口并中断下载）；安装中取消按钮置灰；“已是最新版本！/更新出错！”显示单个“好”按钮（Enter/Esc 均关闭）。窗口有发布说明时客户区约 640×480，无发布说明的更新提示约 520×224，普通状态视图约 520×156~192，状态切换自动调整外框并居中（Windows 按物理像素边框差换算不受 DPI 缩放影响，macOS 在外框尺寸上额外补偿 28pt 标准标题栏高度）。
- 语言 `language = "auto"` 默认跟随系统：中文环境自动显示简体中文文案与“软件更新”窗口标题，其他环境显示英文；也可显式指定 `"en"` 或 `"zh-CN"`。英文与简中文案与 mygo updater 原文对齐。
- 窗口运行在受信 `pywing://localhost/__pywing_updater__/index.html` 保留路径（由框架资源目录提供，不会覆盖应用同名文件；`..`/编码穿越一律拒绝），CSP 为 `default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'none'`（无内联脚本、禁用页面直接联网），远程 `notes` 只能作为纯文本进入 DOM，不能执行脚本。

7. 安装与重启机制：

Windows（Inno 原地升级）：

- 安装前再次计算已下载 `.exe` 的 SHA-256 与大小，不匹配立即拒绝。
- 插件启动一个脱离 App 目录的隐藏 **PowerShell helper**（`-EncodedCommand` 传 UTF-16LE base64 脚本，不走磁盘临时脚本文件，避免路径编码问题）：先等待旧 App 进程退出（超时 60 秒仍未退出则写日志退出，不强杀），再同步运行 `ISCC` 生成的安装包（`/SP- /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /CLOSEAPPLICATIONS /LOG=...`）。
- Inno 安装器的 `[Setup]` 模板已显式开启 `CloseApplications=yes`，沿用固定 AppId 原地覆盖升级（0.1.0 已验证 Inno 升级保留 `%APPDATA%` 用户数据）。安装器退出码为 `0` 或 `3010` 时 helper 拉起安装目录中的新启动器（如 `<InstallDir>\<name>.exe`）；非零则保留退出码供诊断，不启动半成品。

macOS（`.app` zip 原地替换）：

- 安装前再次校验 SHA-256 与大小，要求当前 `.app` 的 `CFBundleIdentifier` 与签名清单 `app_id` 一致，且 `.app` 父目录可写（在 DMG 挂载卷或 App Translocation 只读路径中运行的应用会明确报错拒绝）。
- 外部独立的 `/bin/sh` helper（以 `start_new_session=True` 脱离会话启动，路径全部通过位置参数 argv 传入脚本，绝不拼进 shell 命令文本）等待旧 App 进程退出（最多 60 秒，识别僵尸进程 `Z*` 状态为已退出，避免父进程未及时回收导致卡死），然后用 `/usr/bin/ditto -x -k` 解压 zip（完整保留符号链接、权限与代码签名）到**目标 `.app` 同级目录**下的临时目录，保证后续移动都在同一文件系统内、走原子 `rename(2)`。
- 替换前先校验压缩包内恰好只有一个 `.app`、其 `CFBundleIdentifier` 与已安装包一致；若存在 `Contents/_CodeSignature` 则运行 `codesign --verify --deep --strict` 验签，并清除 `com.apple.quarantine` 属性。
- 替换时先把旧 `.app` `mv` 到备份目录，再把新 `.app` `mv` 到原路径，然后 `/usr/bin/open` 重启。若 `open` 失败会自动把旧包移回原位恢复并重新打开。完成后清理 helper 脚本、解压残留和旧包备份。用户配置和数据在 `.app` 外的 `~/Library/...` 目录，不受影响。

诊断文件位于下载缓存目录（Windows 默认 `%LOCALAPPDATA%/pywing-updater/<app_id>/downloads/<version>/`，macOS 默认 `~/Library/Application Support/pywing-updater/<app_id>/downloads/<version>/`，可用环境变量 `PYWING_UPDATER_DATA_DIR` 覆盖根目录）：`install-result.log`（成功为 `0` 或 Inno 退出码；失败为 `app-still-running` 或 `extract-failed` / `bundle-id-mismatch` / `codesign-verification-failed` / `relaunch-failed-restored` 等标识）以及 `inno-setup.log` / `macos-install.log`。

8. Python 底层验签与版本工具（`from pywing.update_manifest import ...`）：

```python
from pywing.update_manifest import verify_manifest, is_newer_version, UpdateManifestError

verified = verify_manifest(
    manifest_dict,                 # 解析后的 JSON dict（格式化空白不影响验签）
    public_key_b64,                # 信任根公钥
    expected_app_id="com.pywing.demo",  # 可选绑定参数：channel/platform/arch 同理
    expected_platform="windows",
    expected_arch="x64",
)   # 失败抛 UpdateManifestError；先验签再做字段语义校验

if is_newer_version(verified["version"], current_version):  # PEP 440 比较，非法版本抛 UpdateManifestError
    ...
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
| `[app]` | `name`、`entry`（默认 `src-pywing/main.py`）、`title`、`width`、`height`、`url`、`ui`（`web`/`native`）、`material`（macOS `glass`/`glass-clear`/`vibrancy`）、`frontend_dir` |
| `[security]` | `remote_origins`：允许加载并调用 IPC 的 https 来源列表（默认空，最严格） |
| `[plugins]` | `dialogs` / `clipboard` / `notifications` / `single_instance` / `global_shortcut` 设为 `true`；或 `[plugins.fs]` 配 `roots = [...]` 和权限项；或 `[plugins.updater]` 配 `public_key`、`url`、`channel`、`version`、`app_id`、`app_name`、`icon`、`auto_check`、`language`（Experimental，见上文）；或 `[plugins.<name>]` 指定 `factory = "模块:工厂函数"` 及自定义参数 |
| `[ipc]` | `types_out`：`pyw types` 输出路径（相对项目根目录，默认 `src/generated/pywing.ts`）；`auto_generate`（bool）：`pyw dev` / `pyw build` 自动重新生成开关（默认在输出文件已存在时开启） |
| `[build]` | `output`（默认 `dist`）、`frontend_dir`（`src`）、`frontend_dist`（`dist-frontend`）、`dev_url`、`before_dev_command`、`before_build_command`、`bundle`（`dir`/`zip`/`app`/`dmg`/`installer`）、`files`（支持 `!` 排除的 glob）、`extra_resources`（路径字符串或 `{ source, destination }`）、`include_packages`、`exclude_packages`、`icon`、`publisher` |

配置或环境有疑问时先运行 `pyw doctor`（加 `--json` 输出结构化结果）。
