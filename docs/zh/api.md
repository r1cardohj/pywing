# API 参考

[English](/api) | [中文](/zh/api) · [快速开始](/zh/)

pywing 0.2.0 提供纯 Python 原生 UI API。顶层 `pywing` 导出核心原语、窗口/托盘/菜单类型和进程内事件；组件与复合控件位于 `pywing.ui`；插件继承 `pywing.plugins.base.Plugin` 并从 Python 直接调用方法。

## 平台可用性

- 支持平台：Windows（`sys.platform == "win32"`）和 macOS（`sys.platform == "darwin"`）。`pywing.platforms.SUPPORTED_PLATFORMS == ("win32", "darwin")`。
- Linux **不受支持**：`pywing.platforms.linux` 中 `SUPPORTED = False`（见该目录下 `UNSUPPORTED.md`）。在 Linux 上 `pyw dev` 和 `pyw build` 报不支持错误；`create_host(app)` 在 Linux 上抛出 `pywing.platforms.capabilities.NotSupportedError`。

## `pywing` 顶层导出

`pywing.__all__` 恰好是下面这组名称（外加 `"__version__"`）：

| 导出名称 | 实际来源模块 | 类型 |
| --- | --- | --- |
| `App` | `pywing.app` | 应用主类 |
| `Binding` | `pywing.ui`（`pywing.ui.signal`） | 派生响应式绑定 |
| `Button` | `pywing.ui`（`pywing.ui.elements`） | 按钮组件 |
| `Column` | `pywing.ui`（`pywing.ui.elements`） | 纵向弹性容器 |
| `Element` | `pywing.ui`（`pywing.ui.elements`） | 组件基类 |
| `For` | `pywing.ui`（`pywing.ui.structure`） | 按键协调列表结构 |
| `Icon` | `pywing.ui`（`pywing.ui.elements`） | 矢量图标组件 |
| `Menu` | `pywing.menu` | 菜单模型 |
| `MenuItem` | `pywing.menu` | 菜单项模型 |
| `NativeView` | `pywing.ui`（`pywing.ui.view`） | 窗口内容工厂包装 |
| `PointerEvent` | `pywing.ui`（`pywing.ui.events`） | 指针事件 dataclass |
| `Row` | `pywing.ui`（`pywing.ui.elements`） | 横向弹性容器 |
| `Scroll` | `pywing.ui`（`pywing.ui.elements`） | 滚动容器 |
| `Show` | `pywing.ui`（`pywing.ui.structure`） | 条件分支结构 |
| `Signal` | `pywing.ui`（`pywing.ui.signal`） | 可变响应式值 |
| `SplashOptions` | `pywing.splash` | 原生启动屏配置 |
| `Text` | `pywing.ui`（`pywing.ui.elements`） | 文本标签组件 |
| `TextInput` | `pywing.ui`（`pywing.ui.elements`） | 单行输入框 |
| `Theme` | `pywing.ui`（`pywing.ui.theme`） | 颜色/边框主题 dataclass |
| `TrayOptions` | `pywing.tray` | 托盘图标配置 |
| `VirtualList` | `pywing.ui`（`pywing.ui.structure`） | 窗口化虚拟列表容器 |
| `WindowNotFoundError` | `pywing.window` | `LookupError` 子类 |
| `WindowOptions` | `pywing.window` | 窗口配置 dataclass |
| `emit` | `pywing.events` | 在默认事件总线上发布事件 |
| `get_window` | `pywing.window_api` | 获取当前 `WindowController` |
| `on` | `pywing.events` | 在默认事件总线上订阅事件 |
| `resources_path` | `pywing.project` | 打包资源根目录路径 |
| `__version__` | `pywing` | 版本字符串 |

导出通过模块级 `__getattr__` 惰性加载。顶层 `pywing` **不导出** `command`、`middleware`、`TypedEvent`、`typed_event`、`schema`、`WebView`、`Content`、`Card`、`Switch`、`Slider`、`Select`。像 `Switch`、`Slider`、`Card`、`Modal`、`Router` 这类组件必须从 `pywing.ui` 导入。

## `App`

```python
def App(  # App.__init__ signature
    *,
    title=None,          # str | None
    width=None,          # int | None
    height=None,         # int | None
    content=None,        # NativeView | None
    debug: bool = False,
    base_dir=None,       # str | Path | None
    close_to_tray: bool = False,
    tray=None,           # TrayOptions | bool | None
    menu=None,           # Menu | None
    splash=True,         # SplashOptions | bool | None
    background=None,     # str | None, hex color
    material=None,       # str | None: glass / glass-clear / vibrancy
    background_destroy_after=None,  # float | None
    plugins=None,        # Sequence[Plugin] | None
    actions=None,        # Sequence[Action | Shortcut] | None
) -> None:
    ...
```

| 参数 | 行为说明 |
| --- | --- |
| `title`、`width`、`height` | 窗口标题与尺寸。传 `None` 时读取 `base_dir` 下 `pywing.toml` 的 `[app]` 配置，仍无则回退 `"pywing"`、`960`、`640`。 |
| `content` | `NativeView` 实例。传其它类型会抛 `TypeError`；`None` 默认为 `NativeView(lambda: Column(width="fill", height="fill"))`。保存在 `app.content` 和 `app.options.content` 中。不接受 `url=` 或 `registry=`。 |
| `debug` | 调试标志（写入 `WindowOptions.debug`；脚手架里为 `debug=os.environ.get("PYWING_DEV") == "1"`）。 |
| `base_dir` | 项目基础目录（默认 `Path.cwd()`），用于查找 `pywing.toml` 获取默认标题、尺寸、材质与插件。保存在 `app.base_dir`。 |
| `close_to_tray` | 为 `True` 时关闭主窗口改为隐藏到托盘；若 `tray` 为 `None` 会自动创建默认 `TrayOptions`。 |
| `tray` | `True` 创建 `TrayOptions(tooltip=resolved_title)`；`False`/`None` 表示不启用托盘（除非 `close_to_tray=True`）；也可传 `TrayOptions(...)`。保存在 `app.tray` 并添加到系统托盘 / 菜单栏状态项。 |
| `menu` | 可选窗口菜单 `Menu`（`app.menu`），启动时安装到原生菜单栏。 |
| `splash` | `True`（默认）创建 `SplashOptions()`；`False` 或 `None` 关闭启动屏；也可传 `SplashOptions(...)`。保存在 `app.splash`。 |
| `background` | 十六进制背景色（`"#rrggbb"` 或 `"#rgb"`），解析为 RGB 元组（`app.background_rgb`）。 |
| `material` | `"glass"`、`"glass-clear"`、`"vibrancy"` 或 `None`（回退到 `pywing.toml` 的 `[app].material`）。 |
| `background_destroy_after` | 非负有限秒数或 `None`（负数或非有限值抛 `ValueError`）。为兼容 0.1.x 签名保留；原生窗口没有 WebView 需要销毁。 |
| `plugins` | `Plugin` 实例序列，追加在从 `pywing.toml` `[plugins]` 加载的插件之后，统一放进 `app.plugins`（`PluginManager`）。 |
| `actions` | 可选的 `pywing.ui.Action` / `Shortcut` 序列（保存为 `app.actions`），原生宿主桥接挂载时会绑定其 `shortcut` 键位。不含 `trigger`/`shortcut` 的项抛 `TypeError`。 |

`App.__init__` 中的自动化集成：若设置了 `PYWING_AUTOMATION` 且值不在 `{"0", "false", "off", "no"}`（不区分大小写）内，或未设置 `PYWING_AUTOMATION` 但 `PYWING_DEV == "1"`，会自动添加一个 `AutomationPlugin`（若尚未注册过）。

方法与属性：

- `app.run(*, host_factory=None) -> None` —— 在 `win32`/`darwin` 且默认 `host_factory=None` 时运行 C++ 原生宿主入口（`pywing.host.app_runner.run_for_current_app`），阻塞直到退出。自定义 `host_factory` 是签名 `(App) -> Host` 的可调用对象（用于测试/嵌入）。Linux 默认路径抛出 `NotSupportedError`。
- `app.prepare() -> None` —— 宿主启动前的生命周期钩子（默认空实现）。
- `app.register_plugin(plugin: Plugin) -> None` —— 在 `run()` 启动前注册插件；启动开始后抛 `RuntimeError`，名称重复或非法抛 `ValueError`。
- `app.plugins: PluginManager` —— `.plugins` 属性返回全部已注册插件的元组（含 TOML 配置加载的和显式传入的，以及自动启用的 automation）。`app.options` 是 `WindowOptions` 实例。
- `app.post(fn, *args, **kwargs) -> None` —— 非阻塞地把 `fn(*args, **kwargs)` 投递到原生 UI 工作线程（回调异常记日志而不打断循环）。无活动原生会话（headless/测试）时在当前线程内联执行并正常抛出异常。
- `app.invoke(fn, *args, **kwargs) -> Any` —— 在原生 UI 工作线程执行 `fn` 并阻塞等待返回（或异常）。已在工作线程或 headless 时内联执行。
- `app.run_async(coro, *, on_error=None) -> concurrent.futures.Future` —— 把协程对象或无参协程工厂调度到进程级共享守护 asyncio 循环线程（`pywing-asyncio`）；同步调用方可用 `.result(timeout=...)` 等待结果。异常会被记录日志（如提供 `on_error` 也会回调它）。
- `app.call_later(delay: float, callback: Callable[[], Any], *, repeat: bool = False) -> Timer` —— 创建并启动一个通过 `app.post` 投递到本 `App` UI 线程的 `pywing.ui.Timer`。

## `NativeView`

```python
def NativeView(  # NativeView constructor signature
    factory: Callable[[], Element] | Element,
    theme=None,  # Theme | Signal[Theme] | Binding[Theme] | None
):
    ...
```

冻结 dataclass。`factory` 可以是返回 `Element` 树的零参数可调用对象，也可以直接是一个 `Element` 实例。`build() -> Element` 调用工厂（或直接返回静态 `Element`），若工厂返回值不是 `Element` 则抛 `TypeError`。传给 `App(content=NativeView(build))` 或 `get_window().open(..., content=NativeView(...))`。

```python
from pywing import App, NativeView, Theme
from pywing.ui import Column, Text

view = NativeView(lambda: Column(Text("Dark UI")), theme=Theme.dark())
app = App(title="Themed", content=view)
```

## 响应式状态：`Signal`、`Binding`、`combine`

### `Signal`

位于 `pywing.ui.signal.Signal`（顶层 `pywing.Signal` 亦可导入）：

```python
signal: Signal = Signal(0)  # Signal(value: T)
```

- `.value` 属性（读写；setter 调用 `.set`）、`.get() -> T`
- `.set(value: T) -> None` —— 仅当 `value != self._value` 时更新并通知监听器
- `.update(updater: Callable[[T], T]) -> T` —— 在锁内计算新值，变化时通知监听器并返回当前值
- `.map(transform: Callable[[T], U]) -> Binding[U]` —— 创建派生 `Binding`

注意：`Signal` 本身**没有公开的 `subscribe` 方法**（内部监听方法为 `_subscribe`）。请通过 `sig.map(...).subscribe(cb)` 订阅 `Binding`，或直接把 `Signal` 传给组件属性。`Signal` 读写加锁线程安全。原生宿主循环运行期间，`.value` 立即在锁内更新，而后台线程调用 `set`/`update` 的监听器通知会合并（同一 Signal 合并为最新值）并投递到原生 UI 工作线程执行——因此后台线程和 asyncio 协程可直接安全地调用 `Signal.set(...)` 驱动界面刷新。在 UI 工作线程调用或未注册原生循环 dispatcher 时，监听器保持内联同步执行。

### `Binding`

`pywing.ui.signal.Binding`（顶层 `pywing.Binding`）：

```python
binding: Binding = signal.map(transform)  # Binding(signal, transform)
```

- `.value` 属性 —— 返回 `transform(signal.value)`
- `.subscribe(callback: Callable[[U], None]) -> Callable[[], None]` —— 源值变化时以变换后的值调用回调，返回无参取消订阅函数
- `.map(transform) -> Binding` —— 继续链式派生

### `combine` 与 `themed`

这两个辅助函数不在 `pywing.ui.__all__` 中，需从子模块导入：

```python
from pywing.ui.signal import combine
from pywing.ui.theme import current_theme, set_current_theme, themed

combined = combine(a_signal_or_binding, b_signal_or_binding, lambda a, b: ...)
theme_signal = current_theme  # 全局 Signal[Theme]
set_current_theme(Theme.dark())
text_color = themed("#111827", "#f9fafb")  # 按背景亮度在浅色/深色间切换的 Binding[str]
```

## `Theme` 与窗口选项

### `Theme`

`Theme`（`pywing` 或 `pywing.ui`）是冻结 dataclass，字段如下：

- `window_background`（`"#ffffff"`）、`surface_background`（`"#ffffff"`）、`input_background`（`"#ffffff"`）
- `text_primary`（`"#111827"`）、`text_secondary`（`"#94a3b8"`）、`accent`（`"#2663eb"`）、`border`（`"#94a5b8"`）、`disabled_border`（`"#bfc7d1"`）
- `selection_background`（`"#bfdcff"`）、`scrollbar_thumb`（`"#737d858c"`）、`scrollbar_thumb_active`（`"#575e6ad9"`）
- `focus_ring_width`（`2.0`）、`border_width`（`1.0`）

类方法 `Theme.light()` 与 `Theme.dark()` 返回预设主题。配合 `NativeView(factory, theme=...)` 或 `pywing.ui.theme.set_current_theme(...)` 使用。

主题切换采用批量提交：原生主题颜色与所有 `themed()` 属性覆盖在同一帧内原子生效。`Table` 与 `TreeView` 的行背景、选中高亮和文字颜色会自动跟随当前浅色/深色主题。

### `WindowOptions` 与 `WindowNotFoundError`

`WindowOptions`（`pywing` 或 `pywing.window`）是冻结 dataclass（主要由 `App` 和 `WindowController.open` 构造）：

`title="pywing"`、`width=960`、`height=640`、`debug=False`、`close_to_tray=False`、`label=None`、`x=None`、`y=None`、`min_width=None`、`min_height=None`、`max_width=None`、`max_height=None`、`resizable=True`、`decorations=True`、`always_on_top=False`、`fullscreen=False`、`theme="system"`（`"system"`、`"light"`、`"dark"`）、`icon=None`、`material=None`（macOS 为玻璃/毛玻璃材质，Windows 映射 Acrylic/Mica）、`content: NativeView | None = None`。

`WindowNotFoundError`（`pywing` 或 `pywing.window`）继承 `LookupError`，当 `window` 指定的 `int` id 或 `str` 标签不匹配任何已打开窗口时抛出。

## Element 模型与布局

`Element` 是所有原生 UI 节点的基类：

- `element.children: tuple[Element, ...]` —— 子节点元组
- `element.properties: dict[int, Any]` —— 静态/初始原生属性值
- `element.bindings: dict[int, Binding]` —— 由原生 UI 上下文订阅的响应式绑定
- `element.handlers: dict[str, Callable]` —— Python 回调表（如 `"click"`、`"change"`、`"submit"`、`"key"`、`"pointer"`、`"scroll"`）

`pywing.ui.protocol`（推荐 `import pywing.ui.protocol as p`）导出 `NodeKind`、`EventType`、`Color`、`Length`、`Insets` 以及颜色构造 `p.color(...)` 等底层工具，供高级自定义样式使用。

### 常用布局与样式关键字参数

多数视觉组件都支持：

- 尺寸：`width`、`height`（数字、`"fill"`、`"50%"` 或 `None`）、`min_width`、`min_height`、`max_width`、`max_height`
- 弹性项：`flex_grow`（默认 `None`，支持数字或 `Signal[float]`/`Binding[float]`）、`flex_shrink`（默认 `1`）、`flex_basis`、`align_self`（默认 `"auto"`，或对齐关键字）、`margin`（数字、元组或 `Insets`）
- 容器（`Column`/`Row`/`Card` 等）：`gap`（`0`）、`padding`（`0`）、`align`（默认 `"stretch"`，可选 `"start"`、`"center"`、`"end"`、`"stretch"`）、`justify`（默认 `"start"`，还可为 `"center"`、`"end"`、`"space-between"`、`"space-around"`、`"space-evenly"` 等）、`wrap`、`align_content`、`direction`
- 外观与状态：`background`、`border_color`、`border_width`、`radius`、`opacity`、`enabled`、`visible`、`z_index`、`overlay`（作为兄弟节点之上的悬浮层）、`x`/`y`（悬浮偏移）、`cursor`（如 `"pointer"`）、`shadow`、`transition`（原生属性动画时长，毫秒）、`role`（无障碍/自动化角色字符串）

### `Column` 与 `Row`

```python
from pywing import Column, Row, Text

col = Column(
    Text("Child"),  # *children: Element | Iterable[Element]
    gap=0,
    padding=0,
    width=None,          # number, "fill", "50%" or None
    height=None,
    align="stretch",     # start | center | end | stretch
    justify="start",
    background=None,
    direction="column",
    on_click=lambda: None,
    on_key=lambda event: None,
    on_pointer=lambda event: None,
    focusable=True,
)
row = Row(Text("Child"))  # Column with direction="row"; accepts same kwargs
```

若第一个位置子参数传入的不是 `Element` 而是可迭代对象（如 `Column([a, b])`），会自动解包为子节点列表。`Column` 还支持 `anchor`、`placement`、`placement_align`、`placement_offset` 锚定弹出参数。

## `pywing.ui` 组件库

下列名称全部包含在 `pywing.ui.__all__` 中，均可通过 `from pywing.ui import ...` 导入。

### 文本与展示组件

| 组件 | 构造签名（节选）与关键参数 |
| --- | --- |
| `Text` | `Text(text: str \| Signal[str] \| Binding[str], *, font_size=16, color=None, width=None, height=None, align="left", valign="top", wrap=False, ellipsis=False, line_height=None, font_weight=None, font_family=None, selectable=False, on_pointer=None, cursor=None, ...)` —— `align`：`"left"`、`"center"`、`"right"`；`valign`：`"top"`、`"center"`；`font_weight` 数字或字重字符串。 |
| `Button` | `Button(text: str \| Signal[str] \| Binding[str] \| None = None, *, on_click: Callable[[], Any] \| None = None, action=None, font_size=14, color="#ffffff", background="#2563eb", radius=6, width=None, height=None, enabled=None, visible=True, hover_factor=None, pressed_factor=None, disabled_opacity=None, on_focus=None, on_blur=None, on_key=None, on_pointer=None, ...)` —— `on_click` 不接收参数。传入 `action=Action(...)`（或 `Shortcut`）时默认文本取 `action.label`、点击执行 `action.trigger`、`enabled` 跟随 `action.enabled_signal`；显式传 `text`/`on_click`/`enabled` 时优先。两者都不传抛 `TypeError`。 |
| `Icon` | `Icon(name: str, *, size=16, color=None, on_pointer=None, cursor=None, ...)` —— `name` 为图标名称字符串（如 `"gear"`、`"wifi"`、`"check"`、`"person"`、`"sun"`、`"globe"`）。 |
| `Image` | `Image(source: str \| Signal[str] \| Binding[str], *, width=64.0, height=64.0, radius=0.0, ...)` —— `source` 是本地图片**文件路径**（渲染器从磁盘读取，非网络 URL）。打包资源可用 `resources_path()` 定位。 |
| `RichText` | `RichText(spans: list[dict[str, Any]] \| Signal \| Binding, *, font_size=12.0, line_height=None, wrap=True, color=None, selectable=False, width="fill", height=None, ...)` —— span 字典通过 `pywing.ui.protocol.encode_spans` 编码。 |
| `ProgressBar` | `ProgressBar(value: float \| Signal[float] \| Binding \| None = None, *, track_color="#0000001a", fill_color="#007aff", width="fill", height=8.0, radius=None, ...)` |
| `Divider` | `Divider(*, color=None, thickness=1.0, inset=0.0, end_inset=0.0, margin=None, width="fill")` —— 水平分隔线。 |

### 输入与交互控件

| 组件 | 构造签名与回调约定 |
| --- | --- |
| `TextInput` | `TextInput(value: str \| Signal[str], *, on_change=None, on_submit=None, on_focus=None, on_blur=None, on_key=None, on_pointer=None, placeholder="", font_size=16, color=None, background=None, width=None, height=None, read_only=False, radius=None, border_width=None, border_color=None, ...)` —— 单行原生输入框；传入 `Signal[str]` 时双向绑定；`on_change(text: str)`，`on_submit()`（无参）。 |
| `TextArea` | `TextArea(value: str \| Signal[str] = "", *, placeholder="", on_change=None, on_submit=None, on_focus=None, on_blur=None, on_key=None, on_pointer=None, read_only=False, word_wrap=True, tab_indent=True, tab_width=4, font_size=14.0, font_family=None, line_height=None, color=None, background=None, width="fill", height=140.0, min_width=None, min_height=72.0, max_width=None, max_height=None, margin=0, flex_grow=None, flex_shrink=1, flex_basis=None, align_self="auto", enabled=True, visible=True, border_color=None, border_width=None, radius=None, transition=None, role=None)` —— 多行原生编辑器（仅从 `pywing.ui` 导出）。Enter 插入换行；传入 `on_submit` 时 `Ctrl+Enter` 触发提交；`tab_indent=True` 时 Tab/Shift+Tab 插入/减少缩进空格（否则切换焦点）；`tab_width` 取值 `1..32`。 |
| `CodeEditor` | `CodeEditor(value: str \| Signal[str] = "", *, indent_width=4, word_wrap=False, line_height=None, font_family=None, font_size=13.0, height=200.0, **kwargs)` —— 轻量等宽字体 `TextArea` 预设（macOS 默认 `Menlo`，Windows 默认 `Consolas`），默认关闭自动换行，不包含语法高亮。仅从 `pywing.ui` 导出。 |
| `TextField` | `TextField(value: Signal[str] \| str, *, label="", placeholder="", error="", on_change=None, on_submit=None, required=False, clear_error_on_change=True, font_size=14.0, height=38.0, width="fill", enabled=True, border_color=None, radius=6.0, ...)` —— 标签 + `TextInput` + 错误提示组合 `Column`；暴露 `.input`、`.value_signal`、`.error_signal`。 |
| `Switch` | 返回 `Element` 的工厂函数：`Switch(value: Signal[bool] \| bool = False, *, label="", on_change: Callable[[bool], Any] \| None = None, accent="#007aff", track_color=None, thumb_color="#ffffff", track_width=36.0, track_height=16.0, font_size=13.0, text_color=None, gap=10.0, inset=1.0, thumb_width=None, margin=0, enabled=True, width=None, transition=180.0)` —— 点击切换信号值并调用 `on_change(bool)`。 |
| `Checkbox` | 返回 `Element` 的工厂函数：`Checkbox(checked: Signal[bool] \| bool, *, label="", on_change: Callable[[bool], Any] \| None = None, color="#007aff", text_color=None, font_size=13.0, gap=8.0, margin=0, enabled=True, width=None)` —— 第一个参数 `checked` 必填。 |
| `Slider` | `Slider(value: float \| Signal[float] \| Binding[float] = 0.0, *, min=0.0, max=1.0, step=None, on_change: Callable[[float], Any] \| None = None, fill_color=None, track_color=None, width="fill", height=24.0, enabled=True, visible=True, ...)` —— 要求 `max > min`；暴露 `.value_signal`；值变化时调用 `on_change(float)`，拖动逻辑在 C++ 内完成。 |
| `Select` | `Select(options: Iterable[Any], value: Signal[Any] \| Any = None, *, placeholder="请选择", on_change=None, width=None, popup_width=None, height=28.0, font_size=13.0, accent="#007aff", text_color=None, button_color=None, popup_color=None, enabled=True, z_index=500)` —— 选项为值、`(value, label[, enabled])` 元组或 `{"value", "label", "enabled"}` 字典；暴露 `.value_signal`，选择改变时调用 `on_change(value)`。 |
| `RadioGroup` | 返回 `Column` 的工厂函数：`RadioGroup(value: Signal[Any] \| Any, options: Iterable[Any], *, on_change=None, orientation="vertical", color="#007aff", text_color="#1d1d1f", font_size=14.0, gap=10.0, item_gap=8.0, margin=0, enabled=True, width=None, error="", clear_error_on_change=True, ...)` —— `orientation` 取 `"vertical"` 或 `"horizontal"`；选项改变时调用 `on_change(value)`。 |
| `SearchField` | `SearchField(value: Signal[str] \| str = "", *, placeholder="搜索", on_change=None, on_submit=None, height=28.0, font_size=13.0, radius=None, background=None, border_color=None, icon_color=None, text_color=None, clearable=True, width="fill", enabled=True, ...)` —— 带清除按钮（触发 `on_change("")`）。 |
| `SegmentedControl` | `SegmentedControl(value: Signal[Any] \| Any = None, items: Iterable[Any] = (), *, on_change=None, accent=None, height=28.0, font_size=13.0, track_color=None, selected_color=None, text_color=None, selected_text_color=None, equal_widths=True, gap=2.0, padding=2.0, radius=None, ...)` —— `items` 格式同 `Select`；选中变化调用 `on_change(value)`。 |

`Switch` 和 `Checkbox` 若传入普通 `bool` 而不是 `Signal`，会在内部新建一个 `Signal`——如果外部需要读取状态，请自行传入 `Signal` 实例。

`TextArea` 与 `CodeEditor`（通过 `from pywing.ui import TextArea, CodeEditor` 导入，不在顶层 `pywing` 导出）基于原生编辑器实现，具备原生光标、跨行选区矩形、输入法组合态、原生撤销/重做以及内部垂直/水平滚动。`.text` / `.value` / `.value_signal` 用于读写文本（`value` 接受 `str` 或 `Signal[str]`；若 `ui()` 会重建组件，请传入持久化的 `Signal`）。编辑方法（需要已运行的原生视图，否则抛出 `RuntimeError`）：`undo() -> bool`、`redo() -> bool`、`select_all()`、`set_selection(start, end=None)`（Unicode 字符索引）、`selection() -> tuple[int, int]`、`caret_position`、`selected_text() -> str`、`insert_text(text) -> bool` / `replace_selection(text)`（一步撤销替换当前选区）、`replace_range(start, end, replacement) -> bool`、`replace_all(query, replacement, *, case_sensitive=False) -> int`（通过原生 set-text 作为一步撤销）以及 `find(query, *, start=None, case_sensitive=False, wrap=True) -> int | None`（找到后选中匹配项）。

### 布局原语（`Grid`、`Splitter`、`Stack`）

这三个组件仅从 `pywing.ui` 导出（`from pywing.ui import Grid, Splitter, Stack`）。

- `Grid(*children, columns: int, column_weights=None, row_weights=None, column_gap=8.0, row_gap=8.0, gap=None, align_items="stretch", justify_items="start", padding=0, width="fill", height=None, enabled=True, visible=True)`：
  将子组件按行优先顺序排入 `columns`（`>= 1`）列，底层使用原生 flex 行与按比例分配的 `flex_grow` 轨道。
  - `None` 表示显式占位空单元格，保留所在轨道位置；最后一行会自动补齐空单元格。
  - `column_weights`（长度等于 `columns`）与 `row_weights`（长度等于 `row_count`）必须为正数；不传 `row_weights` 时行高由内容决定。
  - `gap` 同时设置 `column_gap` 与 `row_gap`；`align_items`、`justify_items` 可选 `"start"`、`"center"`、`"end"`、`"stretch"`。
  - 暴露 `.columns`、`.row_count`、`.column_count`、`.grid_rows`（行 `Row` 元组）。

```python
Grid(Text("A"), Text("B"), None, Text("C"), columns=3, gap=12)  # 共 2 行；第 0 行第 2 列为空
```

- `Splitter(*children, orientation="horizontal", ratios=None, min_sizes=None, handle_size=6.0, handle_color="#d1d5db", handle_hover_color="#007aff", on_change=None, gap=0, padding=0, width="fill", height="fill", enabled=True, visible=True)`：
  类似 Qt `QSplitter` 的可拖拽分栏容器，支持 `N >= 2` 个窗格和 `N - 1` 个可聚焦分隔条（`role="separator"`，光标为 `resize-h`/`resize-v`）。
  - `orientation="horizontal"` 左右分栏（水平拖动）；`"vertical"` 上下分栏（垂直拖动）。
  - `ratios`（正数，自动归一化为总和 1；默认等分）通过 `.ratios_signal` 绑定各窗格的 `flex_grow`，无需重建组件树。
  - 拖动只重新分配相邻两个窗格的比例（两者之和不变），并按 `min_sizes`（默认每格 `40.0`）限制最小尺寸。分隔条上的方向键（`Left`/`Right` 或 `Up`/`Down`）每次调整 `0.02` 比例。拖动范围在按下时根据原生窗格 bounds 获取（回退为窗口客户区尺寸）。
  - 比例变化时调用 `on_change(ratios: list[float])`。属性与方法：`.ratios`（副本）、`set_ratios(values)`、`.count`、`.handle_count`、`.save_state() -> {"version": 1, "orientation": ..., "ratios": [...]}` 与 `restore_state(state) -> bool`（非法状态返回 `False` 且不修改当前比例）。

```python
splitter = Splitter(left_pane, right_pane, orientation="horizontal", ratios=[0.3, 0.7], min_sizes=[120, 160])
state = splitter.save_state()  # 可直接 JSON 序列化
splitter.restore_state(state)
```

- `Stack(*children, index=0, mode="single", spacing=0, padding=0, width="fill", height=None, enabled=True, visible=True, x=0.0, y=0.0)`：
  - `mode="single"` 类似 `QStackedLayout`/`QStackedWidget`：只有 `index` 对应的页面可见并参与布局（`visible=False` 包装层不占用布局空间，也不出现在自动化快照中）。`index` 支持 `int`、`Signal[int]`、`Binding[int]`；提供 `.index_signal`、`.index`、`.count`、`.set_index(i)`（自动夹取范围）、`.next()`、`.previous()`（到头不循环）。
  - `mode="all"` 将所有子组件放入叠加层并递增 `z_index`（类似 QML 图层堆叠）。原生非锚定 overlay 使用窗口客户区坐标，因此在大窗口内部精确摆放图层时请显式传入数值 `width`、`height` 以及 `x`/`y`。

```python
stack = Stack(page_home, page_settings, mode="single", index=0)
Button("Next", on_click=lambda: stack.next())
```

### 数据表格（`Table`、`TableColumn`、`TableModel`）

仅从 `pywing.ui` 导出（`from pywing.ui import Table, TableColumn, TableModel`）。`Table` 继承 `Column`，由表头与原生 `VirtualList` 表体组成：只物化可见行（加 `overscan`），10,000+ 行数据也能保持轻量。表头轨道包装与行单元格轨道包装共享同一 `weights_signal` 的 `flex_grow` 绑定及 `min_width` 约束，拖动调整列宽时表头与数据列始终保持像素级对齐。

- `TableColumn(key, label=None, width=1.0, min_width=48.0, sortable=True, editable=False, align="start", formatter=None, parser=None, cell=None, resizable=True)`：
  - `key` 为非空字段名。`width` 是按表格可用宽度比例分配的 flex 权重（不是固定点数）；`min_width` 为点数最小宽度（`>= 16`）。
  - `align` 取 `"start"`、`"center"`、`"end"`。`formatter(value) -> str` 自定义显示文本（默认 `None` 显示为 `""`，其余 `str(value)`）。`parser(text) -> value` 将编辑器文本解析回字段值（默认原样字符串，数值列可传 `int`/`float`）。
  - `cell(row) -> Element` 可自定义单元格内容，轨道宽度仍由 `Table` 管理。`resizable` 控制右侧 6px 拖拽手柄（`role="separator"`）。
- `TableModel(rows=(), *, key=None, search_fields=None)`：
  - `key` 为字段名、`row -> key` 可调用对象或 `None`（默认映射取 `row["id"]`、可哈希对象用自身、否则回退原始索引）。跨排序/筛选保持选择稳定时建议显式传入 `key=`。
  - `set_sort(key, ascending=None)` 设置排序（`key=None` 恢复原始顺序）；`toggle_sort(key)` 循环 升序 -> 降序 -> 取消排序。`visible_items() -> list[(row_key, row)]` 在两个方向都把 `None` 排在最后，混合类型安全排序且相等键保持原始顺序。
  - `set_filter(query)` 支持不区分大小写子串（在 `search_fields`、映射所有值或 `str(row)` 中匹配）或 `row -> bool` 谓词；空串 `""` 清除筛选。`set_filter_predicate(fn)` 设置谓词（`None` 清除）。`set_rows(rows)` 替换底层行并保留排序/筛选条件。
  - 其他接口：`subscribe(listener) -> unsubscribe`、`notify()`、`refresh()`、`row_by_key(key)`、`update_cell(row_key, col_key, value) -> bool`（写入映射键或对象属性并通知）、`.rows`（副本）、`.total_count`、`.visible_count`、`.filter_query`、`.sort_key`、`.sort_ascending`；静态方法 `field_value(row, key)` 读取映射键或对象属性。
- `Table(model_or_rows, columns, *, row_height=36.0, header_height=38.0, height=320.0, width="fill", on_select=None, on_edit=None, zebra=True, sortable=True, overscan=4, enabled=True, visible=True, padding=0, border_color=None, border_width=1.0, radius=8.0)`：
  - `model` 参数可传 `TableModel` 或可迭代行（自动创建内部 `TableModel` 并挂到 `.model`）。`columns` 元素支持 `TableColumn` 或 dict。
  - 选择：`.selected_keys`（`Signal[list]`）、`.selected_rows`（按选择顺序返回行对象）、`.select_key(key, toggle=False, extend=False)`（Ctrl/Cmd 点击切换、Shift 点击按可见顺序从锚点范围选择）、`.clear_selection()`、`.select_all(visible_only=True)`。选择变化时调用 `on_select(keys: list)`。行指针回调返回 `False` 以保留原生焦点行为。
  - 编辑：`start_edit(row_key, column_key) -> bool`（也可双击可编辑单元格触发）、`commit_edit(value=None) -> bool`、`cancel_edit()`、`.editing_cell`。编辑器为原生 `TextInput`（`placeholder="Cell editor"`），Enter 或失焦提交、Escape 取消；解析失败保持编辑状态且不修改行数据。未传 `on_edit` 时提交调用 `model.update_cell`，否则调用 `on_edit(row_key, col_key, new_value)`。
  - 其他成员：`.weights_signal`（表头与单元格共享的实时列权重列表）、`.set_sort(key, ascending=None)`、`.set_filter(query)`、`.refresh()`、`.visible_rows`、`.visible_count`、`.columns`。

```python
from pywing import NativeView, TextInput
from pywing.ui import Column, Table, TableColumn

columns = [
    TableColumn("name", label="名称", width=2.0, editable=True),
    TableColumn("size", label="大小", width=1.0, parser=int, align="end"),
]
table = Table(rows, columns, height=420)  # rows: 含 "id"、"name"、"size" 的 list[dict]
search = TextInput("", placeholder="筛选", on_change=table.set_filter)
view = NativeView(lambda: Column(search, table, width="fill", height="fill"))
```

### 树形视图（`TreeView`、`TreeNode`）

仅从 `pywing.ui` 导出（`from pywing.ui import TreeNode, TreeView`）。`TreeView(Column)` 将展开的 `TreeNode` 扁平化后交给原生 `VirtualList`，在 `role="treeitem"` 行内渲染缩进、折叠箭头单元格（`role="tree-toggle"`，使用 `chevron-down`/`chevron-right` 图标）和文本标签。

- `TreeNode(label, *, key=None, children=(), data=None, expanded=False)` — `children` 可混合传入 `TreeNode` 或 dict（键 `label`、`children`，可选 `key`/`data`/`expanded`）。dict 节点的 `data` 默认保存原始 dict；可用 `TreeNode.from_dict(d)`、`TreeNode.from_value(v)` 转换。`TreeView` 会为 `key=None` 的节点分配层级路径键（`"0"`、`"0/0"` 等）。
- `TreeView(nodes, *, row_height=32.0, indent=20.0, height=300.0, width="fill", expand_all=True, on_select=None, on_activate=None, selected_key=None, overscan=4, enabled=True, visible=True, padding=0, background=None)`：
  - `expand_all=True` 默认展开所有含子节点的项；`False` 使用各 `TreeNode.expanded` 标志。`expanded_keys` 为展开键集合的 `Signal[set]`。
  - 方法：`toggle(key)`、`expand(key)`、`collapse(key)`、`expand_all()`、`collapse_all()`、`set_selected(key)`、`activate(key)`（切换子节点展开并调用 `on_activate(node)`）。属性：`.selected_node`（`TreeNode | None`）、`.visible_count`、`.visible_nodes`、`.nodes`。
  - 选择变化时 `on_select(node: TreeNode)` 收到选中的 `TreeNode`（同时更新 `selected_key` Signal 与 `selected_node` 属性）。单击标签选中；双击标签切换展开并激活。方向键 Up/Down 移动选择（边界处夹取不越界），Left 折叠或移到父节点，Right 展开或移到第一个子节点。

```python
from pywing import NativeView
from pywing.ui import TreeView

tree = TreeView(
    [{"label": "src", "children": [{"label": "main.py"}, {"label": "ui.py"}]}],
    expand_all=True,
    on_select=lambda node: print(node.label, node.data),
)
view = NativeView(lambda: tree)
```

### 结构与滚动组件

- `Scroll(*children, orientation="vertical", width="fill", height="fill", padding=0, background=None, show_scrollbar=True, scroll_x=0.0, scroll_y=0.0, on_scroll=None, ...)` —— `orientation` 可选 `"vertical"`、`"horizontal"`、`"both"`（非法值抛 `ValueError`）；`scroll_x`/`scroll_y` 接受 `float` 或 `Signal[float]`；`on_scroll` 接收 `ScrollEvent`。传入多个子节点时内部会自动包一层 `Column`（横向时为 `Row`）。
- `Show(condition: bool | Signal[bool] | Binding[bool], when_true, when_false=None)` —— `when_true`/`when_false` 可以是 `Element`、返回 `Element | None` 的零参数工厂，或 `None`。对应透明的 `FRAGMENT` 节点，由构建器协调更新。
- `For(items: Iterable[T] | Signal[Iterable[T]] | Binding[Iterable[T]], *, key: Callable[[T], Hashable], child: Callable[[T], Element])` —— 按键协调子节点；暴露 `.values`。
- `VirtualList(items, *, item_height: float, child: Callable[[T], Element], item_gap=0.0, overscan=3, width="fill", height=240, scroll_y=0.0, on_scroll=None, padding=0, background=None, enabled=True, visible=True, role="list", ...)` —— 要求 `item_height > 0`、`overscan >= 0`；只物化可见行。

### 卡片与设置页复合组件

- `Card(*children, padding=16.0, radius=12.0, gap=0.0, background=None, border_color=None, border_width=0.0, shadow=False, width="fill", height=None, margin=0, on_click=None, ...)` —— 传入 `on_click` 时显示手型光标。
- `SettingRow(label: str | Element, control: Element | None = None, *, hint=None, leading=None, icon=None, icon_color="#8e8e93", icon_size=22.0, trailing=None, chevron=False, on_click=None, padding=(12, 11), min_height=44.0, ...)` —— 可选图标块、标题/说明文字、右侧控件 `control`/`trailing` 和箭头图标的设置行。

### 导航、悬浮层与标签页

- `Tabs(value: Signal[Any] | Any = None, items: Iterable[Any] = (), *, on_change=None, tab_width=128.0, height=40.0, font_size=14.0, accent="#007aff", text_color=None, indicator_height=2.5, indicator_inset=12.0, gap=0.0, enabled=True, width=None, ...)` —— `items` 格式同 `Select`；`on_change(value)`。
- `Sidebar(items: Iterable[Any], value: Signal[Any] | Any = None, *, on_change=None, searchable=False, search_placeholder="搜索", placeholder=None, header=None, footer=None, width=232.0, height="fill", accent="#007aff", font_size=13.0, item_height=32.0, ...)` —— 字典项可含 `key`/`label`/`icon`/`color`（参考 `examples/liquid-glass`）。开启 `searchable` 时可通过 `.search` 访问内部 `SearchField`。
- `Modal(visible: Signal[bool] | bool = False, *children, title="", on_close=None, close_on_esc=True, close_on_backdrop=True, width=460.0, scrim_color="#0f172a66", background="#ffffff", text_color="#0f172a", radius=12.0, z_index=200, transition=120.0)` —— 注意位置参数顺序：`visible` 在 `*children` 之前。方法 `open()`、`close()` 切换内部可见性信号；关闭时触发 `on_close()`。
- `Toast(*, position="bottom", closable=False, background="#1e293b", text_color="#ffffff", z_index=1000)` —— `position` 取 `"bottom"` 或 `"top"`。放入根组件树后调用 `toast.show(message, duration=2.6, kind="info")`（`kind` 可选 `"info"`、`"success"`、`"error"`、`"warning"`）和 `toast.hide()`。
- `Router(routes: dict[str, Callable[[dict[str, Any]], Element]], *, initial: str | tuple[str, dict[str, Any]], initial_params=None, on_route_change=None, on_root_back=None, width="fill", height="fill", background=None, **kwargs)` —— `routes` 必须非空，`initial` 必须是已知路由名。方法：`router.push(name, params=None, **kwargs) -> Router`、`router.replace(name, params=None, **kwargs) -> Router`、`router.back() -> bool`。属性 `router.current` 是当前路由项字典的 `Signal`。

### `pywing.ui` 中的事件 dataclass

| 类 | 字段 | 传递给 |
| --- | --- | --- |
| `KeyEvent` | `key: int`、`modifiers: int`、`repeat: bool = False` | `on_key` 回调（键码为引擎键码，如空格 `32`、回车 `13`、Esc `27`、方向键 `37`–`40`） |
| `PointerEvent` | `x: float`、`y: float`、`button: int`、`modifiers: int`、`phase: str` | `on_pointer` 回调 |
| `ScrollEvent` | `x: float`、`y: float` | `on_scroll` 回调 |

### `Action` 和 `Shortcut`（仅 `pywing.ui`）

只从 `pywing.ui` 导出（顶层 `pywing` 不导出）：

```python
from pywing.ui import Action, Shortcut

Action(
    label: str = "",
    *,
    shortcut: str | None = None,
    on_trigger: Callable[[], Any] | None = None,
    action: str | Callable[[], Any] | None = None,  # "show" | "hide" | "quit" 或回调
    icon: str | None = None,
    id: str | None = None,
    enabled: bool | Signal[bool] = True,
    checked: bool | Signal[bool] | None = None,
    visible: bool = True,
)

Shortcut(
    shortcut: str,
    on_trigger: Callable[[], Any],
    *,
    enabled: bool | Signal[bool] = True,
    label: str = "",
)  # shortcut 必填非空
```

`Action` 是普通 Python 命令对象，不是 `Element`。它提供 `id`、`label`、`submenu`（恒为 `None`）、`accelerator`（等于 `shortcut`）、`enabled`、`checked`、`visible`、`icon`、`shortcut`，以及响应式信号 `enabled_signal: Signal[bool]` 和 `checked_signal: Signal[bool] | None`。`trigger(window_ref=None)` 在隐藏或禁用时返回 `False`；传入 `on_trigger`/`action` 回调时执行并返回其原始返回值；内置 `action="show" | "hide" | "quit"` 调用 `pywing.window_api.get_window()`（`show`/`hide` 在给出 `window_ref` 时传入 `window=window_ref`）；无回调但设置了 `checked` 时切换勾选状态并返回 `True`。`set_enabled(value)` / `set_checked(value)` 用于更新信号。

使用方式：

- `App(actions=[...])` —— 无需放进菜单即可绑定窗口级快捷键，适合用 `Shortcut("Ctrl+Shift+P", callback)`。
- `Menu(items=[Action(...), ...])` —— `Action` 可直接作为叶子菜单项（自动显示快捷键提示、同步 enabled/checked 并处理点击）。也支持 `MenuItem(action=action, accelerator=...)`（合并 `item.enabled` 与 `action.enabled`）。菜单中 `Action` 的信号变化会同步到原生菜单项状态。
- `Button(action=action)` —— 默认文本取 `action.label`（显式传 `text` 可覆盖），`on_click` 默认绑定 `action.trigger`，`enabled` 默认跟随 `action.enabled_signal`（显式传 `enabled` 时尊重调用方）。通过 `App(actions=...)` 或菜单绑定的快捷键在按钮等控件获得焦点时同样生效。

异步回调：`async def` 的 `Action`/`Shortcut` `on_trigger`（以及可调用 `MenuItem(action=...)`）会自动调度到共享 asyncio 循环且 `trigger()` 返回 `True`（已处理）。同理 `async def` 组件回调也会自动调度：`on_click` 视为已处理（返回 `True`）；`on_change`/`on_submit`/`on_focus`/`on_blur`/`on_scroll` 保持原有返回值语义；`async on_key`/`on_pointer` 会被调度但返回 `False`，避免协程对象恒为真导致误吞按键/指针事件。

### `Timer` 和 `run_on_ui`（仅 `pywing.ui`）

只从 `pywing.ui` 导出（顶层 `pywing` 不导出）：

```python
from pywing.ui import Timer, run_on_ui

Timer(
    interval: float,  # 秒，有限且 >= 0（repeat=True 时必须 > 0）
    callback: Callable[[], Any] | None = None,  # 位置参数或关键字
    *,
    repeat: bool = True,
    on_timeout: Callable[[], Any] | None = None,  # callback 的替代写法（不可同时传）
    post: Callable[[Callable[[], None]], None] | None = None,  # 自定义 UI 投递函数
)
run_on_ui(fn: Callable[[], Any]) -> None
```

- `timer.start() -> Timer`（重复调用会重启，并通过代数标记使旧定时器残留 tick 失效）、`timer.stop()`（幂等）、`timer.is_active -> bool`（一次性触发后或 `stop()` 后为 `False`）、`timer.callback` / `timer.on_timeout`（可读写别名属性）。支持 `with Timer(...) as t:`（进入启动、退出停止）。
- `Timer.single_shot(delay: float, callback: Callable[[], Any]) -> Timer` 创建、启动并返回一个非重复 Timer。
- 触发路径：传入 `post`（如 `app.call_later` 用 `app.post`）时经 `post` 投递；否则若原生循环在运行则经 `run_on_ui` 投递到 UI 线程；两者皆无（headless 测试）时在定时器线程直接执行。回调返回的协程会自动调度到共享 asyncio 循环。
- `run_on_ui(fn)`：已在 UI 工作线程（或未注册原生循环 dispatcher）时内联执行 `fn`，否则非阻塞投递到原生 UI 循环。持有 `app` 引用时优先使用 `app.post` / `app.invoke`。

组件 `async def` 回调与 asyncio 任务的协程体运行在共享守护线程而非原生 UI 线程上：**不要**在其中直接调用原生窗口 API——请修改 `Signal`（自动封送回 UI 线程）或调用 `app.post` / `run_on_ui`。

键位写法（由 `pywing.ui.shortcuts.parse_shortcut` 解析）：修饰键 `Ctrl`/`Control`/`Cmd`/`Command`/`Meta`（都映射到引擎 `MOD_CTRL` 位，macOS 上 Ctrl 与 Cmd 统一）、`Shift`、`Alt`/`Option`，用 `+` 分隔（不区分大小写，如 `"Ctrl+Shift+K"`、`"Cmd+S"`、`"Alt+F4"`）。按键支持 `Escape`/`Esc`、`Enter`/`Return`、`Space`、`Tab`、`Backspace`、`Delete`/`Del`、方向键 `Left`/`Up`/`Right`/`Down`、`Home`、`End`、`PageUp`/`PageDown`、`F1`–`F24`（F1–F12 在两个平台对应 VK 键码 112–123）以及 ASCII 字母/数字/标点。

安全规则：除功能键（`F1`–`F24`）外，组合键必须包含 `Ctrl` 或 `Alt`。裸字母/数字/`Space`/方向键/`Escape` 默认抛 `ValueError`，避免劫持文本输入和控件导航（`parse_shortcut` 与 `ShortcutRouter.bind` 提供 `allow_unmodified=True` 内部开关）。`ShortcutRouter`（`pywing.ui.shortcuts`）要求修饰键精确匹配，默认忽略长按重复（`allow_repeat=True` 可开启），同一键位后注册的绑定优先（LIFO 覆盖），跳过禁用的 Action 且不消费按键；回调或 `trigger()` 返回 `False` 表示未处理并继续冒泡，其它返回值（包括 `None`）视为已消费，回调异常会记录日志并消费该按键。窗口级快捷键在应用窗口激活时生效，即使没有控件获得焦点也会经原生引擎路由；如需系统全局热键请使用 `global_shortcut` 插件。

## 菜单与托盘

### `Menu` 和 `MenuItem`（顶层 `pywing` 或 `pywing.menu`）

```python
from pywing import Menu, MenuItem

menu = Menu(items=(MenuItem("save", "Save", action=None), None))  # None = separator
default_tray = Menu.tray_default()  # Show / Hide / separator / Quit

item = MenuItem(
    id="save",
    label="Save",
    action=None,       # "show" | "hide" | "quit" | Callable[[], None] | None
    enabled=True,
    submenu=None,      # Menu | None
    accelerator=None,  # str | None, display-only hint
    checked=False,
)
```

均为冻结 dataclass。`MenuItem` 设置了 `submenu` 时忽略 `action`。`accelerator` 会去除首尾空白且不能含控制字符（否则抛 `ValueError`）；当它可解析为快捷键组合（如 `"Ctrl+S"`、`"F5"`）且所在可执行项挂到原生菜单栏时，也会通过窗口快捷键路由器触发动作；像 `"⌘S"` 这类非组合键字符串仍仅作展示。`Menu.items` 也可直接放 `pywing.ui.Action` 项（其 `shortcut` 作为提示与快捷键），`MenuItem(action=...)` 也可传 `Action`（合并 enabled/checked 状态）。`menu_display_label(item)` 对非子菜单项返回 `label + "\t" + accelerator`。

### 运行时菜单函数

从 `pywing.menu` 或 `pywing.menu_api` 导入：

- `set_checked(item_id: str, checked: bool) -> bool` —— 更新菜单勾选状态；找不到 `id` 返回 `False`；应用未运行时抛 `RuntimeError`。
- `set_enabled(item_id: str, enabled: bool) -> bool` —— 按 `id` 启用/禁用菜单项。
- `popup_menu(items, x: float | None = None, y: float | None = None) -> str | None` —— 弹出右键菜单并返回选中项 `id`（取消则返回 `None`）。`items` 为 `Menu` 或由字典（必需唯一 `id`，可选 `label`、`enabled`、`checked`、`accelerator`、`submenu`）与 `None` 分隔线组成的列表（最大嵌套深度 8）。`x`/`y` 为客户区坐标，必须同时提供或同时为 `None`。不会执行 `MenuItem.action`。

### `TrayOptions`

冻结 dataclass（`pywing` 或 `pywing.tray`）：

```python
tray = TrayOptions(tooltip="", icon=None, menu=None)  # icon: str | Path | None; menu: Menu | None
```

省略 `menu` 时宿主使用默认 Show/Hide/Quit 菜单。

### `SplashOptions`

冻结 dataclass（`pywing` 或 `pywing.splash`）：

```python
splash = SplashOptions(
    text=None,  # str | None，默认窗口标题
    subtitle="Loading…",
    image=None,
    animation=None,
    animation_fps=12.0,
)
```

## 窗口控制（`get_window()`）

`get_window()`（`pywing.get_window` 或 `pywing.window_api.get_window`）返回已安装的 `WindowController`（`pywing.platforms.base.WindowController`）。在 `App.run()` 安装控制器之前调用，返回的是 `UnboundWindowController`，其方法抛出 `RuntimeError("window is not available (App not running?)")`。

多数方法带关键字参数 `window: int | str | None = None`（`WindowRef`）：`None` 代表主窗口，`int` 为窗口 id，`str` 为窗口标签。未知 id/标签抛 `WindowNotFoundError`。

### 生命周期、窗口与几何

| 方法 | 签名摘要 |
| --- | --- |
| `show` / `hide` / `focus` | `show(window: WindowRef = None) -> None`（`hide`、`focus` 同） |
| `close` | `close(window: WindowRef = None, *, force: bool = False) -> None` |
| `quit` | `quit() -> None`（关闭所有窗口并退出事件循环） |
| `open` | `open(*, label=None, title="pywing", width=720, height=480, debug=None, x=None, y=None, min_width=None, min_height=None, max_width=None, max_height=None, resizable=True, decorations=True, always_on_top=False, fullscreen=False, theme="system", icon=None, content: NativeView \| None = None) -> int` |
| `list_windows` | `list_windows() -> list[dict[str, Any]]` |
| `get_info` / `get_label` | `get_info(*, window=None) -> dict[str, Any]` / `get_label(*, window=None) -> str` |
| `set_title` / `get_title` | `set_title(title: str, *, window=None)` / `get_title(*, window=None) -> str` |
| `set_bounds` / `get_bounds` | `set_bounds(*, x=None, y=None, width=None, height=None, window=None)` / `get_bounds(*, window=None) -> dict[str, int]` |
| `set_position` / `get_position` | `set_position(x: int, y: int, *, window=None)` / `get_position(*, window=None)` |
| `set_size` / `get_size` | `set_size(width: int, height: int, *, window=None)` / `get_size(*, window=None)` |
| `center` | `center(*, window=None) -> None` |
| `set_min_size` / `get_min_size` | `set_min_size(width: int, height: int, *, window=None)` / `get_min_size(*, window=None)` |
| `set_max_size` / `get_max_size` | `set_max_size(width: int, height: int, *, window=None)` / `get_max_size(*, window=None)` |
| `minimize` / `maximize` / `restore` | `minimize(*, window=None)` / `maximize(*, window=None)` / `restore(*, window=None)` |
| `is_minimized` / `is_maximized` | `is_minimized(*, window=None) -> bool` / `is_maximized(*, window=None) -> bool` |

### 状态、主题、显示器、截图与关闭拦截

- 全屏与窗口装饰：`set_fullscreen(fullscreen: bool, *, window=None)`、`is_fullscreen(*, window=None)`、`set_decorations(decorations: bool, *, window=None)`、`has_decorations(*, window=None)`、`set_resizable(resizable: bool, *, window=None)`、`is_resizable(*, window=None)`、`set_always_on_top(always_on_top: bool, *, window=None)`、`is_always_on_top(*, window=None)`。
- 主题与图标：`set_theme(theme: str, *, window=None)`（`"system"`、`"light"`、`"dark"`）、`get_theme(*, window=None) -> str`、`set_icon(icon: str | Path | None, *, window=None)`。
- 焦点/可见性与显示器：`is_focused(*, window=None)`、`is_visible(*, window=None)`、`current_monitor(*, window=None) -> dict | None`、`primary_monitor() -> dict | None`、`available_monitors() -> list[dict]`。
- 原生 PNG 截图：`screenshot(path: str | Path, *, window=None) -> str` —— 通过 UI 上下文把原生窗口渲染为 PNG 保存，并返回 `str(path)`。
- 关闭拦截：调用 `set_close_interception(True, window=...)` 后，关闭窗口会通过 `pywing.on` 发出 `"close-requested"` 事件（`{"window": int, "request_id": str}`）；调用 `resolve_close(request_id, allow, window=...)` 决定关闭（`allow=True`）或保留窗口（`allow=False`）。`close_to_tray=True` 会自动隐藏主窗口到托盘且不发出该事件。
- 窗口材质：在原生宿主控制器上（Windows 的 `HostWindowController` 与 macOS 的 `MacHostWindowController`），`set_material(material: str | None, *, window=None)` 接受 `"glass"`、`"glass-clear"`、`"vibrancy"` 或 `None`/`"none"`（不支持的字符串抛 `ValueError`）。该方法定义在具体宿主控制器上，不在基类 ABC 抽象方法列表里。

不存在 `execute_js` 方法，`open` 也没有 `url=` 参数。

## 进程内事件总线（`pywing.events`）

```python
from pywing.events import EventBus, emit, off, on
# 顶层的 pywing.on 与 pywing.emit 就是默认总线上的这两个函数
```

- `pywing.on(event: str, callback: Callable[[Any], None]) -> Callable[[], None]` —— 订阅并返回 `unsubscribe()` 函数。事件名为空/纯空白抛 `ValueError`，回调不可调用抛 `TypeError`。
- `pywing.emit(event: str, payload: Any = None) -> int` —— 同步以 `payload` 调用所有监听器并返回成功通知的数量。某个处理函数的异常会被 `logger.exception` 记录并跳过，不影响后续监听器。`async` 监听器返回的协程会被调度到共享 asyncio 循环，并计入通知数量。
- `off(event: str, callback: Handler) -> None`（位于 `pywing.events`，顶层 `pywing` 未导出）—— 移除匹配的回调注册。
- `EventBus()` —— 独立事件总线实例，方法 `.on(event, callback)`、`.off(event, callback)`、`.emit(event, payload=None)`、`.clear()`（清空全部监听器），内部使用 `RLock` 保证线程安全。

宿主与内置插件发布的总线事件名：

- `"close-requested"` —— 窗口启用关闭拦截时发出（`{"window": int, "request_id": str}`），用 `get_window().resolve_close(...)` 处理
- `"global-shortcut"` —— `GlobalShortcutPlugin` 在快捷键按下/松开时发出
- `"second-instance"` —— `SingleInstancePlugin` 检测到二次启动时发出
- `"updater-event"` —— `UpdaterPlugin` 状态快照变化时发出（常量 `pywing.plugins.updater.UPDATER_EVENT`）

## 外部链接与资源路径

### `pywing.shell.open_external_url`

```python
from pywing.shell import open_external_url

ok: bool = open_external_url("https://example.com")  # open_external_url(url: str) -> bool
```

通过 `webbrowser.open(url, new=2)` 在系统默认浏览器中打开 `http`、`https`（这两者要求 `netloc` 非空）或 `mailto`（要求地址路径非空）链接。成功启动返回 `True`；非法或不允许的协议、启动失败返回 `False`（不会抛出异常）。项目中没有 `pywing://` 自定义协议，也没有 `pywing.protocol` 或 `pywing.security` 模块。

### `pywing.resources_path`

`pywing.resources_path() -> Path`（顶层 `pywing`）：若环境变量 `PYWING_RESOURCES_DIR` 已设置（fastbuild 打包产物会导出它），返回该路径；否则若找到 `pywing.toml` 返回项目根目录；再否则返回 `Path.cwd()`。

## 插件 API

### `Plugin`、`PluginContext`、`PluginManager`

位于 `pywing.plugins.base`：

```python
class Plugin:
    name: str = ""

    def on_startup(self, ctx: PluginContext) -> bool | None: ...
    def on_window_ready(self, window_id: int) -> None: ...
    def on_shutdown(self) -> None: ...
    # property: services -> PlatformServices（未启动时抛 RuntimeError）
```

- `PluginContext` dataclass 字段：`app: App`、`base_dir: Path`、`services: PlatformServices`。
- `Plugin.services` 返回 `self._services`，基类 `on_startup` 会从 `ctx.services` 赋值（`PlatformServices` dataclass 含可选字段 `.dialogs`、`.clipboard`、`.notifications`、`.single_instance`、`.global_shortcut`）。`on_startup` 运行前访问 `.services` 抛 `RuntimeError("plugin is not started (is App running?)")`。若重写 `on_startup` 且不调用 `super().on_startup(ctx)`，请自行执行 `self._services = ctx.services`。
- `on_startup` 返回值：返回 `False` 在窗口出现前干净地中止启动；`True` 或 `None` 继续启动。
- `Plugin` 基类**没有 `commands()` 方法**，`PluginContext` 也**没有 `registry`**。

`PluginManager`（即 `app.plugins`）：

- `PluginManager(plugins: Iterable[Plugin] | None = None)`
- `.plugins` -> `tuple[Plugin, ...]`
- `.add(plugin)` —— 校验 `name` 非空、不含 `:` 或 `|` 且不重名；启动开始后调用抛 `RuntimeError`。
- `.startup(*, app, base_dir, services) -> bool`、`.window_ready(window_id)`、`.shutdown()`（按启动逆序执行一次关闭清理）。

在应用代码中调用插件方法时，保留传给 `App(plugins=[my_plugin])` 的实例引用，或按名称查找：

```python
plugin = next(p for p in app.plugins.plugins if p.name == "my_plugin")
plugin.my_method(...)
```

### 插件配置解析（`pywing.plugins.config`）

- `BUILTIN_PLUGINS`：内置名称到 `(module, factory_attr)` 的映射：
  - `"dialogs"` -> `pywing.plugins.dialogs:dialogs`
  - `"clipboard"` -> `pywing.plugins.clipboard:clipboard`
  - `"notifications"` -> `pywing.plugins.notifications:notifications`
  - `"single_instance"` -> `pywing.plugins.single_instance:single_instance`
  - `"global_shortcut"` -> `pywing.plugins.global_shortcut:global_shortcut`
  - `"fs"` -> `pywing.plugins.fs:fs`
  - `"updater"` -> `pywing.plugins.updater:updater`
  - `"sqlite"` -> `pywing.plugins.sqlite:sqlite`
- `BUILTIN_DESCRIPTIONS`：每个内置插件的说明文本。
- `ENTRY_POINT_GROUP = "pywing.plugins"` —— 第三方包注册的入口点组名。
- `load_configured_plugins(plugins_config: dict | None) -> list[Plugin]` —— 解析并实例化启用的插件列表。
- `[plugins]` 条目的解析顺序：
  1. `false`（或表内 `enabled = false`）-> 跳过。
  2. 含 `factory = "module:function"` 的表 -> 调用 `function(**其余选项)`（先用 `inspect.signature` 校验选项，多余选项抛 `TypeError`）。
  3. `BUILTIN_PLUGINS` 中的内置名称 -> 用其余选项调用内置工厂。
  4. 其它名称：先查已安装包中名为 `name` 的 `pywing.plugins` 入口点，再查 `pywing_plugin_<name>:create` 模块约定。若包元数据声明了 `Requires-Dist: pywing...` 兼容范围会强制执行（版本不符抛 `PluginCompatibilityError`；未安装抛 `PluginNotFoundError`；工厂导入/调用失败抛 `PluginFactoryError`）。

### 内置插件类与方法

每个内置模块还提供与类构造函数同名小写工厂函数（选项参数相同，返回 `Plugin` 实例）。

#### `dialogs` —— `DialogPlugin`（`pywing.plugins.dialogs`，工厂 `dialogs()`）

- `open_file(window=None, title=None, default_path=None, filters=None) -> str | None`
- `open_files(window=None, title=None, default_path=None, filters=None) -> list[str]`
- `save_file(window=None, title=None, default_path=None, filters=None) -> str | None`
- `pick_directory(window=None, title=None, default_path=None) -> str | None`

`filters` 为可选字典列表，形如 `[{"name": "Text files", "extensions": ["txt"]}]`（`name` 默认 `"Files"`；`extensions` 字符串会去掉开头的 `*.`）。依赖 `self.services.dialogs` 平台服务。

#### `clipboard` —— `ClipboardPlugin`（`pywing.plugins.clipboard`，工厂 `clipboard()`）

- `read_text() -> str`
- `write_text(text: str = "") -> None`

#### `notifications` —— `NotificationPlugin`（`pywing.plugins.notifications`，工厂 `notifications()`）

- `send(title: str = "", body: str = "") -> None`

#### `single_instance` —— `SingleInstancePlugin`

构造函数 / 工厂：`SingleInstancePlugin(app_id: str | None = None, on_second_instance: Callable[[dict], None] | None = None, *, activate: bool = True)`（`single_instance(...)` 相同，`activate` 仅关键字参数）。

- 在 `on_startup` 获取单实例锁；若已有实例在运行，会通知已有实例并在 `on_startup` 返回 `False`（受 `activate` 影响），使第二个进程干净退出而不显示窗口。
- 二次启动时通过 `pywing.events` 发出 `"second-instance"` 事件并调用 `on_second_instance(payload)`。

#### `global_shortcut` —— `GlobalShortcutPlugin`

构造函数 / 工厂：`GlobalShortcutPlugin(shortcuts: Sequence[str] | dict[str, str] | None = None)`（`global_shortcut(...)` 相同）。

方法：
- `register(accelerator: str) -> dict[str, Any]` —— 注册如 `"Ctrl+Alt+K"` 或 `"CmdOrCtrl+Shift+P"` 的快捷键。
- `unregister(accelerator: str) -> bool`
- `unregister_all() -> None`
- `is_registered(accelerator: str) -> bool`

快捷键触发时在 Python 事件总线上发出 `"global-shortcut"` 事件（payload 包含快捷键及按下/松开状态）。初始 `shortcuts` 列表在 `on_window_ready` 注册，`on_shutdown` 时全部注销。

#### `fs` —— `FsPlugin`（`pywing.plugins.fs`，工厂 `fs(...)`）—— 实验性沙箱文件访问

构造函数：`FsPlugin(roots: Sequence[str] | None = None, *, read=True, write=True, create_dirs=True, delete=False, max_file_bytes=8388608, max_entries=2000)` —— `roots` 中每个路径必须是已存在目录（否则抛 `ValueError`）；拒绝访问配置根目录之外的路径。

方法：`roots()`、`exists(path)`、`read_text(path)`、`write_text(path, ...)`、`read_dir(path)`、`stat(path)`、`mkdir(path, parents=False)`、`delete(path, recursive=False)`（受能力开关、大小与条目数上限约束）。

#### `sqlite` —— `SqlitePlugin`（`pywing.plugins.sqlite`，工厂 `sqlite(...)`）

构造函数：`SqlitePlugin(path: str | Path | None = None, *, app_id="pywing-app", filename="app.db", foreign_keys=True, wal=True)`。

在 `on_startup` 时打开标准库 `sqlite3` 数据库。属性与方法：`.database_path`、`open() -> sqlite3.Connection`、`connection` 属性、`close()`、`query(sql, params=None)`、`query_one(sql, params=None)`、`scalar(sql, params=None)`、`execute(sql, params=None) -> int`、`executemany(sql, seq_of_params) -> int`、`executescript(sql_script)`、`transaction()`（产出连接的事务上下文管理器）。`sqlite3` 仅在该插件启用（或在 `[build].include_stdlib` 中列出）时由 fastbuild 打包进标准库。

#### `updater` —— `UpdaterPlugin`（`pywing.plugins.updater`，工厂 `updater(...)`）

构造函数：


```python
from pywing.plugins.updater import UpdaterPlugin

updater_plugin = UpdaterPlugin(
    public_key="NH1ldZ9QI73+lKABhrDFNGV3dfmhvDtAuXj1nTbw+SI=",  # 示例 base64 Ed25519 公钥；请换成 pyw update-keygen 生成的你自己的公钥
    url="https://example.com/update-stable.json",  # required feed URL (str)
    channel="stable",
    version=None,                # str | None
    app_id=None,                 # str | None
    auto_check=False,
    check_interval_hours=24.0,   # 0.01..720
    timeout=15.0,                # 1..120 seconds
    language="auto",
    app_name=None,               # str | None
    icon=None,                   # str | None
)
```

方法（直接在 Python 中调用）：
- `open_window(auto_check: bool = True) -> int` —— 打开原生 `NativeView` 更新窗口（`label="pywing-updater"`，初始 `496x187`、不可调大小、高度自适应内容）；若已打开则聚焦已有窗口并按需触发检查。非 Windows/macOS 抛 `RuntimeError`。
- `info() -> dict[str, Any]` —— 当前公开状态快照。
- `check(user_initiated: bool = True) -> dict` —— 拉取更新源并返回最新状态。
- `download(version: str | None = None) -> dict` 和 `cancel_download() -> bool` —— 后台下载与取消。
- `install(version: str | None = None) -> dict` —— 校验并执行平台安装器/重启更新流程。
- `skip_version(version: str | None = None) -> dict`
- `set_automatic_checks(enabled: bool = True)` 和 `set_automatic_downloads(enabled: bool = True)`

状态更新会推送到原生窗口内部的 Signals，并通过 `pywing.events` 发出 `"updater-event"` 事件。

### `AutomationPlugin` 与 `PlatformServices`

- `pywing.plugins.automation.AutomationPlugin` —— 启动仅监听 `127.0.0.1` 的 socket 自动化服务，带每次启动随机 token 和位于 `~/.pywing/automation/`（或 `PYWING_AUTOMATION_HOME`）的 JSON 发现文件。启用方式：`PYWING_AUTOMATION=1`（非关闭值）、`PYWING_DEV=1`（`pyw dev` 设置）或 `App(plugins=[AutomationPlugin()])`。
- `pywing.platforms.capabilities.NotSupportedError` —— 当可选平台能力或平台（如 Linux）不可用时由后端或插件服务抛出。

## 原生测试 API（`pywing.testing`）

导出：`launch`、`E2ESession`、`E2ETimeoutError`（`pywing.testing` 从 `pywing.e2e` 重新导出）。`MockRuntime`、`InvokeError`、`mock_runtime` 已不存在。

### `launch`

```python
from pywing.testing import launch

session = launch(
    "examples/native-greeting",  # target: entry .py, project dir, or pywing.toml (str | Path)
    executable=None,              # OR built binary path instead of target
    manage_process=True,
    python=None,                  # interpreter path (default sys.executable)
    args=None,                    # Sequence[str] | None
    cwd=None,
    window=None,                  # default window id (int) or label (str)
    env=None,
    session="e2e",
    startup_timeout=45.0,
    command_timeout=20.0,
    screenshot_on_failure=True,
    screenshots_dir=None,
)  # unstarted E2ESession; start via `with session:` or session.start()
```

`target`（入口 `.py` 脚本、应用目录或 `pywing.toml`）和 `executable`（已构建二进制路径）必须二选一传入。启动子进程时使用隔离的 `PYWING_AUTOMATION_HOME` 并开启自动化。返回尚未启动的 `E2ESession`——用 `with launch(...) as app:` 会在进入时调用 `start()`、退出时调用 `close()`（也可手动调用 `.start()` 启动进程）。注意 `launch` 的签名里虽然保留了历史参数 `url`（见源码），但原生模式下不使用它，`E2ESession` 构造函数也没有 `url` 参数，请勿传入。

### `E2ESession`

| 成员 | 签名 / 说明 |
| --- | --- |
| `start` / `close` | `start() -> E2ESession`、`close() -> None` |
| `process`、`pid`、`temp_dir`、`log_path`、`runtime_dir` | 属性：子进程对象、PID、每会话工作目录（`manage_process=True` 时 `close()` 自动删除）、应用日志路径、自动化运行时目录 |
| `windows` | `windows() -> list[dict[str, Any]]` |
| `snapshot` | `snapshot(*, interactive: bool = False, full: bool = False, window: int \| str \| None = None) -> str` —— 带 `@e...` 引用的原生树文本行 |
| `find_ref` | `find_ref(text: str, *, interactive: bool = False, window=None) -> str` —— 返回快照中首个包含 `text` 的行的第一个词（`@e...` 引用）；找不到抛 `AssertionError` |
| `click` / `press` | `click(selector, *, settle=True, window=None, timeout=None) -> str` / `press(...)` —— `settle=True` 返回界面差异字符串 |
| `fill` | `fill(selector: str, value: str, *, settle=True, window=None, timeout=None) -> str` |
| `key` | `key(*keys: str, selector=None, settle=True, window=None, timeout=None) -> str` |
| `type_text` | `type_text(text: str, *, settle=True, window=None, timeout=None) -> str` |
| `text` | `text(selector: str, *, window=None, timeout=None) -> str` —— 元素文本或输入值 |
| `hover` / `wheel` / `drag` | `hover(selector=None, ...)` / `wheel(selector=None, *, dx=0.0, dy=-120.0, ...)` / `drag(selector, *, dx=80.0, dy=0.0, ...)` |
| `wait_for` | `wait_for(selector: str, *, text: str \| None = None, timeout: float = 10.0, poll: float = 0.2, window=None) -> str` —— 轮询 `text(selector)` 直到非空匹配或包含 `text`，超时抛 `E2ETimeoutError` |
| `screenshot` | `screenshot(path: str \| Path, *, window=None) -> Path` |
| `logs_tail` | `logs_tail(max_chars: int = 4000) -> str` |

`E2ETimeoutError` 继承 `TimeoutError`（启动或等待超时时抛出）。没有 `eval` 或 `wait_until`；原生选择器使用 `@e...` 引用、`role=...`、`text=...` 或可见文本/placeholder 标签。

## CLI 命令参考（`pyw` / `python -m pywing.cli`）

入口点：`pyw = "pywing.cli:main"`（也可执行 `python -m pywing.cli`）。

### 脚手架

- `pyw new NAME [--path DIRECTORY]` —— 在父目录（`--path` 指定，默认 `.`）下创建 `NAME` 文件夹。
- `pyw init [--name TEXT]` —— **没有 `--path` 选项**，直接生成到当前工作目录；若存在冲突文件拒绝写入并合并 `.gitignore`；生成 `pywing.toml`、`src-pywing/main.py` 和 agent skill stub。

### 开发与打包

- `pyw dev [--path DIRECTORY] [--reload / --no-reload]` —— 默认开启 `--reload`：`.py`、`.toml` 变化时重启 Python。非 Windows/macOS 平台报错退出（`pywing native UI currently supports Windows and macOS (Linux is unsupported)`）。
- `pyw build [--path DIRECTORY] [--bundle [dir|app|dmg|zip|installer]] [--console/--no-console] [--no-sign] [--skip-frontend]`
  - `bundle` 默认取 `[build].bundle`（默认 `"dir"`）。
  - `--console` 默认关闭（作用于 Windows 和 macOS `.app` 包）。
  - `--no-sign` 跳过 `.app`/`.dmg`/`.zip` 的 macOS 代码签名和公证。
  - `--skip-frontend` 是兼容性空操作参数。

### 插件

- `pyw plugin list [--path DIRECTORY] [--json]`
- `pyw plugin new NAME [--package] [--path DIRECTORY]`
  - 不加 `--package`：在 `src-pywing/plugins/<name>.py` 生成本地模块，并在 `pywing.toml` 写入 `[plugins.<name>]` `factory = "plugins.<name>:create"`。
  - 加 `--package`：生成独立的 `pywing-plugin-<slug>` 目录（`pyproject.toml` 带 `pywing.plugins` 入口点）。`--path` 在本地模式下指应用目录，在 `--package` 模式下指父目录。

### 自动化

组命令 `pyw automation`（在 `pyw dev` 下默认启用；也可通过 `PYWING_AUTOMATION=1` 或显式注册插件开启）。子命令通用选项：`--pid INTEGER`、`--window TEXT`（窗口 id 或标签）、`--session TEXT`（默认 `"default"`）；动作子命令另有 `--timeout TEXT`（默认 `"15s"`）和 `--settle`（click/press/fill/key/type）。

- `pyw automation list [--json]`
- `pyw automation open [--json] [--pid PID] [--window TEXT] [--session TEXT]`
- `pyw automation windows [...]`
- `pyw automation snapshot [-i/--interactive] [--full] [--json] [...]`
- `pyw automation click SELECTOR [--settle] ...`
- `pyw automation press SELECTOR [--settle] ...`
- `pyw automation fill SELECTOR TEXT... [--settle] ...`
- `pyw automation key KEYS... [--selector TEXT] [--settle] ...`（如 `Enter`、`Tab`、`Escape`、`Shift+Tab`、`CmdOrCtrl+A`）
- `pyw automation type TEXT... [--settle] ...` —— 向当前焦点元素输入文本
- `pyw automation text SELECTOR` —— 输出元素文本或输入值
- `pyw automation screenshot OUT` —— 保存原生窗口 PNG 截图
- `pyw automation close [--session TEXT] ...` —— 断开自动化会话（应用继续运行）

不存在 `pyw automation eval`。

### 诊断、skills 与更新发布

- `pyw doctor [--path DIRECTORY] [--json]` —— 只读检查 OS、Python、pip、uv、fastbuild/C++ 宿主（`pywing_host` 或 `pywing_host.exe`）、原生引擎库（`pywing_native.dylib`/`pywing_native.dll`）、构建戳/预编译新鲜度、缓存、打包配置和插件。不检查 WebView2 Runtime、Node/npm 或 GTK。
- `pyw skills [COMMAND]`：
  - 直接运行 `pyw skills` 或 `pyw skills list` —— 列出内置指南（`development`、`testing`、`automation`）。
  - `pyw skills get NAME` —— 打印指南全文。
  - `pyw skills install [PATH]` —— 把 `pywing-skills` stub 安装/更新到 `PATH`（默认 `.`）下的 `.agents` 和 `.claude` 目录。
- `pyw update-keygen [--out-dir DIRECTORY] [--force]` —— 写出 Ed25519 `pywing-update.key` 与 `pywing-update.pub`（默认目录 `~/.pywing/keys`）；未加 `--force` 时拒绝覆盖已有密钥。
- `pyw update-publish [OPTIONS]` —— 原子发布签名后的 `update-*.json` 清单与安装包到 GitHub Releases：
  支持 `--path`、`--dist-dir`、`--repo OWNER/REPO`、`--tag`（默认 `v<version>`）、`--version`、`--title`、`--body`、`--files`（可重复）、`--platform`（可重复，如 `windows/x64`）、`--draft`、`--overwrite`（仅复用未发布 draft）、`--prerelease`、`--latest`、`--target-commitish`、`--token`（或环境变量 `GITHUB_TOKEN` / `GH_TOKEN` / `gh auth token`）、`--dry-run`。

已移除的 CLI 命令和参数：`pyw types`、`pyw new --ts/--js`、`pyw init --ts/--js`、`pyw automation eval`。

## 已移除的模块与符号（请勿导入）

以下 0.1.x 模块/API 已不在 `src/pywing` 中：

- `pywing.commands`、`pywing.ipc`、`pywing.command_context`、`pywing.async_runtime`、`pywing.schema`、`pywing.typed_events`
- `pywing.protocol`（`pywing://` 处理器）、`pywing.security`（`SecurityPolicy`）、`pywing://` 链接
- `pywing.testing.MockRuntime`、`pywing.testing.InvokeError`、`pywing.testing.mock_runtime`
- `@pywing/api` JavaScript/TypeScript 包、`bridge.js`、`pyw types`、`WebView2Loader.dll` 与 `pn_host_webview_*` 原生导出
