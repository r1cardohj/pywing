<p align="center">
  <img src="https://raw.githubusercontent.com/r1cardohj/pywing/master/docs/public/logo.svg" width="96" height="96" alt="pywing logo">
</p>

# pywing

[![CI](https://github.com/r1cardohj/pywing/actions/workflows/ci.yml/badge.svg?branch=master)](https://github.com/r1cardohj/pywing/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/pywing.svg)](https://pypi.org/project/pywing/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-blue.svg)](pyproject.toml)
[![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20macOS-lightgrey.svg)](#支持平台)

[English](README.md) | 中文

pywing 是一个面向 **Windows 和 macOS 的纯原生 Python 桌面 UI 框架**。自绘的 C++ 宿主程序（`pywing_host`）和原生 UI 引擎（`pywing_native`，macOS 使用 Metal 渲染，Windows 使用 DirectComposition / Win32）负责窗口与控件的绘制；界面与应用逻辑全部用 Python 编写：`App` 渲染由 Python 组件树构成的 `NativeView`。

WebView 运行时、HTML/JS 前端桥接层以及 `@command`/IPC 层均已被**移除**——应用不需要 Vite，不需要 Node.js，也没有 `@pywing/api` npm 包。

## 核心特性

- **纯自绘原生界面** —— C++ 宿主内嵌 CPython，硬件加速原生渲染与原生窗口外观。
- **响应式纯 Python UI** —— `NativeView(factory)` 构建 `Element` 组件树；`Signal` / `Binding` 直接驱动原生控件属性更新。
- **丰富的组件库 `pywing.ui`** —— 布局容器、按钮、输入框、开关、滑块、下拉选择、模态框、Toast、标签页、侧边栏、卡片、虚拟列表和栈式路由 `Router`。
- **原生桌面能力** —— 窗口菜单与托盘菜单（`Menu` / `MenuItem`）、系统托盘（`TrayOptions`）、原生启动屏（`SplashOptions`）、通过 `get_window()` 进行多窗口控制，以及窗口材质 `material`（macOS 液态玻璃 / 毛玻璃，Windows Acrylic / Mica）。
- **直接 Python 方法调用的插件** —— `Plugin` 生命周期钩子 + 直接调用 Python 方法；内置文件对话框、剪贴板、系统通知、单实例、全局快捷键、沙箱文件系统、SQLite 以及带**原生更新窗口**的签名更新器。
- **免本地 C++ 工具链打包** —— PyPI wheel 自带带源码哈希构建戳的预编译原生二进制；`pyw build`（fastbuild）直接产出独立可运行的应用包。
- **原生自动化与 E2E 测试** —— `pyw automation` 命令行与 `pywing.testing.launch` 可按引用（ref）、角色（role）、文本或标签直接驱动原生控件。

## 支持平台

| 平台 | 状态 | 渲染器与说明 |
| --- | --- | --- |
| Windows 10/11 (x64) | ✓ 支持 | Win32 C++ 宿主 + DirectComposition 原生渲染器；`pywing_host.exe` + `pywing_native.dll` |
| macOS 11+ (arm64 / x86_64) | ✓ 支持 | AppKit C++ 宿主 + Metal 原生渲染器；`pywing_host` + `pywing_native.dylib`；运行时无需 pyobjc |
| Linux | ✗ **不支持** | 仅为占位包（`pywing.platforms.linux` 中 `SUPPORTED = False`，并附 `UNSUPPORTED.md`） |

**Linux 不受支持。** `pywing.platforms.linux` 仅作为明确标记为不支持的占位目录保留。在 Linux 上运行 `pyw dev` 和 `pyw build` 会直接报错（`pywing native UI currently supports Windows and macOS (Linux is unsupported)`），`App.run()` 在该平台抛出 `NotSupportedError`。

## 环境要求

- **Python >= 3.12**（Windows x64 或 macOS arm64/x86_64）。
- **uv**（推荐）或 **pip**，用于安装 `pywing`。
- 应用本身**不需要** Node.js、npm、前端打包器、WebView2 SDK 或 pyobjc。
- 只有从源码重新构建 C++ 宿主/引擎时才需要本地编译器（普通应用打包不需要）：Windows 需要 MSVC（`scripts/build_host.bat`、`scripts/build_native.bat`），macOS 需要 Xcode 命令行工具 `clang++`（`scripts/build_host.sh`、`scripts/build_native.sh`）。

## 快速开始

### 1. 安装并生成项目

使用 `uv`（推荐）：

```bash
uv tool install pywing        # 或在项目中作为依赖安装：uv add pywing
pyw new my-app
cd my-app
pyw dev
```

使用 pip：

```bash
python -m pip install pywing
pyw new my-app
cd my-app
pyw dev
```

若要在当前目录直接生成项目，运行 `pyw init`（可选参数 `--name TEXT`）。两者生成的都是纯 Python 原生工程——没有 `package.json`，也没有前端构建步骤：

- `pywing.toml`（`ui = "native"`，入口为 `src-pywing/main.py`）
- `src-pywing/main.py`（开箱即用的原生计数器示例，包含 `Signal`、`Switch`、`Slider`）
- `.gitignore`，以及 `.agents/skills/pywing-skills` 和 `.claude/skills/pywing-skills` 下与版本匹配的 agent skills

`pyw dev` 启动原生 C++ 宿主，并在 `.py` 或 `.toml` 文件变化时自动重启 Python 应用（加 `--no-reload` 可关闭自动重启）。可用 `--path <dir>` 指定项目目录。

### 2. 最小纯 Python 应用

每个应用就是一个调用 `App(content=NativeView(factory)).run()` 的 Python 脚本：

```python
from pywing import App, Button, Column, NativeView, Row, Signal, Text

count = Signal(0)


def build_counter():
    return Column(
        Text("Counter", font_size=28, font_weight=700),
        Text(count.map(lambda n: f"Count: {n}"), font_size=18, color="#2563eb"),
        Row(
            Button("Increment", on_click=lambda: count.update(lambda n: n + 1)),
            Button("Reset", on_click=lambda: count.set(0), background="#475569"),
            gap=12,
            align="center",
        ),
        gap=16,
        padding=32,
        align="center",
        justify="center",
        width="fill",
        height="fill",
    )


if __name__ == "__main__":
    App(
        title="My Counter",
        width=480,
        height=320,
        content=NativeView(build_counter),
        splash=False,
    ).run()
```

保存为 `main.py` 后用 `python main.py` 运行，或者把 `pywing.toml` 的 `[app].entry` 指向它再执行 `pyw dev`。如果不传 `content`，`App()` 会默认创建一个空的 `NativeView`（内部为空 `Column`），`app.content` 保存当前配置的 `NativeView`。

## 核心概念

### `NativeView` 与 `pywing`、`pywing.ui` 的分工

`NativeView(factory, theme=None)` 包装一个返回 `Element` 树的零参数可调用对象（或直接传入一个 `Element`），以及可选的 `Theme`（也可以是 `Theme` 的 `Signal`/`Binding`）。

顶层 `pywing` 仅导出核心原语（即 `pywing.__all__` 和 `__version__`）：

`App`、`Binding`、`Button`、`Column`、`Element`、`For`、`Icon`、`Menu`、`MenuItem`、`NativeView`、`PointerEvent`、`Row`、`Scroll`、`Show`、`Signal`、`SplashOptions`、`Text`、`TextInput`、`Theme`、`TrayOptions`、`VirtualList`、`WindowNotFoundError`、`WindowOptions`、`emit`、`get_window`、`on`、`resources_path`。

新增和复合组件**只**放在 `pywing.ui` 中（例如 `from pywing.ui import Switch, Slider`），包括 `TextField`、`Checkbox`、`RadioGroup`、`Switch`、`Slider`、`Select`、`ProgressBar`、`Image`、`RichText`、`Modal`、`Toast`、`Router`、`Tabs`、`Card`、`Divider`、`SettingRow`、`SegmentedControl`、`SearchField`、`Sidebar`，以及 `KeyEvent`、`ScrollEvent`。

顶层 `pywing` **不再**导出 `command`、`middleware`、`TypedEvent`、`schema`、`WebView`、`Content`、`Card`、`Switch`、`Slider` 等名称。

### `Signal`、`Binding` 与组件回调

`Signal(value)` 保存响应式值（`signal.value`、`signal.get()`、`signal.set(v)`、`signal.update(fn)`）。把 `Signal` 或 `Binding` 直接传给组件属性（`Text`、`Button`、`visible`、`enabled` 等）即可自动同步到原生控件。

`signal.map(fn)` 返回一个 `Binding`，其 `.value` 是变换后的值，`.subscribe(callback)` 返回取消订阅函数。可用 `pywing.ui.signal.combine(a, b, fn)` 组合两个信号/绑定。

交互组件直接接收 Python 回调：

- `Button("保存", on_click=save)`（`on_click` 为无参可调用对象）
- `TextInput(text_signal, on_change=..., on_submit=..., placeholder="...")`（传入 `Signal[str]` 时双向绑定）
- `Switch(enabled, label="Wi-Fi", on_change=...)` —— `on_change` 参数为 `bool`
- `Checkbox(checked_signal, label="记住我", on_change=...)` —— `on_change` 参数为 `bool`
- `Slider(volume, min=0, max=100, on_change=...)` —— `on_change` 参数为 `float`
- `Select(options, value=choice_signal, on_change=...)` —— 选项可以是值、`(value, label)` 元组或 `{"value", "label", "enabled"}` 字典
- `Column(..., on_click=..., on_key=..., on_pointer=...)` —— `PointerEvent` 含 `x`、`y`、`button`、`modifiers`、`phase`；`KeyEvent` 含 `key`（整数键码）、`modifiers`、`repeat`

条件与集合结构组件会在信号变化时进行原生协调更新：

```python
from pywing.ui import For, VirtualList
from pywing import Show, Text

# 条件变化时切换分支
Show(visible_signal, lambda: Text("显示中"), lambda: Text("已隐藏"))

# 按键协调的子列表与原生窗口化的长列表
For(items_signal, key=lambda row: row["id"], child=lambda row: Text(row["title"]))
VirtualList(items_signal, item_height=32, child=lambda row: Text(row["title"]), height=240)
```

### 进程内 Python 事件总线

用于 Python 组件与插件之间的解耦通知（例如全局快捷键、第二次启动实例事件），使用线程安全的同步 `EventBus`：

```python
import pywing
from pywing.events import EventBus, off

unsubscribe = pywing.on("my-event", lambda payload: print("got", payload))
count = pywing.emit("my-event", {"n": 1})  # 返回收到通知的处理函数数量
unsubscribe()                              # 或：off("my-event", handler)

local_bus = EventBus()  # 独立事件总线实例
```

回调接收单个 `payload` 参数；某个处理函数的异常会被记录日志并与其它订阅者隔离。

### 菜单、托盘、启动屏与窗口控制

`Menu(items)` 包含若干 `MenuItem`（用 `None` 表示分隔线）。`MenuItem.action` 可以是 `"show"`、`"hide"`、`"quit"`，也可以是无参 Python 回调；`submenu=Menu(...)` 表示子菜单。`MenuItem.accelerator` 只是**展示用**快捷键文本提示（如 `"Ctrl+S"`），本身不会注册或路由键盘快捷键。

传给 `App(menu=Menu(...))` 作为窗口菜单栏；传 `tray=True` 或 `tray=TrayOptions(tooltip=..., icon=..., menu=...)` 显示托盘图标（省略 `menu` 时默认 Show / Hide / Quit）。`close_to_tray=True` 在关闭窗口时改为隐藏到托盘并自动启用托盘图标。`splash=True`（默认）显示原生启动屏，也可传 `SplashOptions(text=..., subtitle=..., image=..., animation=..., animation_fps=...)` 或 `splash=False`。

运行时菜单函数位于 `pywing.menu_api`（也从 `pywing.menu` 导出）：`set_checked(item_id, checked)`、`set_enabled(item_id, enabled)`、`popup_menu(items, x=None, y=None)`（返回选中项 `id`，取消则返回 `None`；`x`/`y` 是可选的客户区坐标，需同时提供）。

`get_window()` 返回当前原生 `WindowController`。大多数方法接受 `window=None`（主窗口）、窗口整数 `id`（`open` 的返回值）或窗口标签 `str`（找不到时抛 `WindowNotFoundError`）：

- 生命周期与焦点：`show`、`hide`、`close(force=False)`、`focus`、`quit`、`minimize`、`maximize`、`restore`、`center`
- 新建窗口：`win_id = get_window().open(label="settings", title="Settings", width=640, height=480, content=NativeView(build_settings))` —— `open` 接收 `content`（`NativeView`）与窗口参数，**没有** `url=` 参数
- 属性与几何：`set_title`/`get_title`、`set_bounds(x=..., y=..., width=..., height=...)`、`get_bounds`、`set_position`、`get_position`、`set_size`、`get_size`、`set_min_size`、`set_max_size`、`set_theme`/`get_theme`（`"system"`、`"light"`、`"dark"`）、`set_resizable`、`set_fullscreen`、`set_decorations`、`set_always_on_top`、`set_icon`
- 查询与截图：`list_windows()`、`get_info()`、`get_label()`、`current_monitor()`、`primary_monitor()`、`available_monitors()`、`screenshot(path)`（保存原生 PNG）
- 关闭拦截：`set_close_interception(True)` 和 `resolve_close(request_id, allow)`（`close_to_tray` 也基于该机制）
- 窗口材质：`get_window().set_material("glass")`（原生宿主控制器提供，`"none"`/`None` 关闭材质）

在 `App.run()` 安装控制器之前调用上述操作会抛出 `RuntimeError`。

### 窗口材质 `material`

可通过 `App(material=...)` 或 `pywing.toml` 的 `[app].material` 设置，也可在运行时调用 `get_window().set_material(...)` 修改。可选值：`"glass"`、`"glass-clear"`、`"vibrancy"`（或 `None`/`"none"` 恢复不透明默认）。通常把根容器背景设为带透明度的颜色（如 `"#ffffffb8"`）以透出材质效果。

- **macOS：** 在 **macOS 26+** 上，`"glass"` 与 `"glass-clear"` 使用 `NSGlassEffectView`（液态玻璃，样式分别为 0 和 1）；旧版 macOS 回退为 `NSVisualEffectView`（`NSVisualEffectMaterialUnderWindowBackground`）。`"vibrancy"` 使用 `NSVisualEffectView`（`NSVisualEffectMaterialSidebar`）。内容视图会延伸到标题栏区域（`FullSizeContentView` + 透明标题栏）。
- **Windows：** `"glass"` 使用带中等色调的 Acrylic 毛玻璃（`0x60FFFFFF`），`"glass-clear"` 使用低色调 Acrylic（`0x12FFFFFF`），`"vibrancy"` 请求 Mica 系统背景（`kBackdropMainWindow`）并在不可用时回退 Acrylic。在 Windows 上 `"glass"`/`"glass-clear"` 走的是 Win32 accent policy 而非 Mica。

完整示例见 `examples/liquid-glass`（可实时切换材质的设置窗口）。

### 插件：直接调用 Python 方法

插件继承 `pywing.plugins.base.Plugin`：

```python
from pywing.plugins.base import Plugin

class GreeterPlugin(Plugin):
    name = "greeter"

    def on_startup(self, ctx) -> bool:   # ctx.app、ctx.base_dir、ctx.services
        # self.services（dialogs、clipboard、notifications 等）在此处就绪
        return True                    # 返回 False 可中止启动且不显示窗口

    def on_window_ready(self, window_id: int) -> None:
        pass

    def on_shutdown(self) -> None:
        pass

    def greet(self, name: str) -> str:
        return f"Hello, {name}!"
```

基类契约**没有 `commands()` 方法**，也没有 `ctx.registry` 或 IPC 命令路由。直接在 Python 代码中调用插件方法——保留传给 `App(plugins=[greeter])` 的实例引用，或通过 `app.plugins.plugins` 查找：

```python
from pywing import App
from pywing.plugins.dialogs import DialogPlugin

dialogs = DialogPlugin()  # 也可使用工厂函数 dialogs()
app = App(content=..., plugins=[dialogs])
# 在应用启动后的回调中：
path = dialogs.open_file(title="Choose a file")
# 或按名称在已配置/注册的插件中查找：
same = next(p for p in app.plugins.plugins if p.name == "dialogs")
```

`PluginManager`（`app.plugins`）要求插件 `name` 非空且唯一（不能含 `:` 或 `|`），按顺序在窗口创建前调用 `on_startup`，UI 上下文就绪后调用 `on_window_ready`，退出时逆序调用 `on_shutdown`。额外插件可在 `App.run()` 之前通过 `app.register_plugin(p)` 注册。

#### `pywing.toml` 中的内置插件

在 `[plugins]` 中写 `name = true`（或 `false` 禁用），或使用 `[plugins.name]` 选项表（可带 `enabled = true/false`；第三方/本地插件可写 `factory = "module:create"`）：

| 名称 | 类 / 工厂函数 | 选项与 Python 方法 |
| --- | --- | --- |
| `dialogs` | `DialogPlugin` / `dialogs()` | `open_file(...)`、`open_files(...)`、`save_file(...)`、`pick_directory(...)` |
| `clipboard` | `ClipboardPlugin` / `clipboard()` | `read_text()`、`write_text(text)` |
| `notifications` | `NotificationPlugin` / `notifications()` | `send(title, body="")` |
| `single_instance` | `SingleInstancePlugin` / `single_instance(...)` | `app_id`、`on_second_instance` 回调、`activate`（默认 `True`）；触发 `"second-instance"` 事件 |
| `global_shortcut` | `GlobalShortcutPlugin` / `global_shortcut(...)` | `shortcuts` 列表；`register(accelerator)`、`unregister(accelerator)`、`unregister_all()`、`is_registered(accelerator)`；触发 `"global-shortcut"` 事件 |
| `fs` | `FsPlugin` / `fs(...)` | `roots`（须已存在的目录）、`read`/`write`/`create_dirs`/`delete` 开关、`max_file_bytes`、`max_entries`；`read_text`、`write_text`、`read_dir`、`stat`、`exists`、`mkdir`、`delete`（实验性沙箱） |
| `updater` | `UpdaterPlugin` / `updater(...)` | `public_key`、`url`（更新源地址）、`channel`、`auto_check`、`check_interval_hours`、`timeout`、`language`（签名需要 `cryptography`） |
| `sqlite` | `SqlitePlugin` / `sqlite(...)` | `path` 或 `app_id`/`filename`、`foreign_keys`、`wal`；`query`、`query_one`、`scalar`、`execute`、`executemany`、`executescript`、`transaction`、`open`、`close` |

第三方或本地插件在 `pywing.toml` 中的解析规则：

- `name = true` 先查已安装包中 `pywing.plugins` 入口点组，其次查找 `pywing_plugin_<name>:create` 模块约定。若包元数据声明了 `Requires-Dist: pywing...`，加载时会强制检查版本兼容范围。
- `[plugins.name]` 下写 `factory = "plugins.name:create"` 可指定任意本地 `module:function` 工厂；表内其余键会作为关键字参数传给工厂函数。

用 CLI 脚手架创建插件：

- `pyw plugin new my_tool` —— 在 `src-pywing/plugins/my_tool.py` 生成插件（含 `MyToolPlugin` 与 `create()`），并向 `pywing.toml` 追加 `[plugins.my_tool] factory = "plugins.my_tool:create"`。
- `pyw plugin new my_tool --package` —— 生成独立可 pip 安装的 `pywing-plugin-my-tool` 目录，包含带 `[project.entry-points."pywing.plugins"]` 的 `pyproject.toml`；执行 `pip install -e .` 安装后，在应用 `[plugins]` 下写 `my_tool = true` 即可。
- `pyw plugin list [--json]` —— 列出内置插件与当前项目插件配置。

#### 全局快捷键与单实例

```python
import pywing
from pywing.plugins.global_shortcut import GlobalShortcutPlugin
from pywing.plugins.single_instance import SingleInstancePlugin

gs = GlobalShortcutPlugin(shortcuts=["Ctrl+Shift+P"])
si = SingleInstancePlugin(on_second_instance=lambda payload: print("second launch", payload))

app = App(content=..., plugins=[gs, si])

# 启动后的回调中：
gs.register("Ctrl+Alt+K")
pywing.on("global-shortcut", lambda payload: print("shortcut:", payload))
# payload 包含快捷键状态（"Pressed"/"Released"）等信息
pywing.on("second-instance", lambda payload: print("activated by second instance", payload))
```

#### 更新器（仅原生窗口）

`UpdaterPlugin` 在 Windows 和 macOS 上都使用**原生 `NativeView` 更新窗口**——没有网页更新页，也没有 `pywing://` 自定义协议。

```toml
[plugins.updater]
public_key = "..."   # 运行 pyw update-keygen 生成
url = "https://github.com/OWNER/REPO/releases/latest/download/update-stable.json"
channel = "stable"
auto_check = false
```

也可以直接向 `App(plugins=[...])` 传入 `UpdaterPlugin(public_key=..., url=...)`。保留插件实例引用并调用其 Python 方法：

```python
# 打开（或聚焦已打开的）原生更新窗口，并按需自动检查更新：
updater.open_window(auto_check=True)

# 或在自己的界面/菜单回调中手动驱动更新流程：
state = updater.info()                 # 当前状态字典
updater.check(user_initiated=True)     # 拉取并校验更新源
updater.download()                     # 下载安装包/更新产物
updater.install()                      # 安装并重启流程
updater.cancel_download()
updater.skip_version()
```

状态快照会推送到原生窗口内部的 Signals，同时通过 Python 事件总线以 `"updater-event"` 发布（`pywing.on("updater-event", handler)`）。先用 `pyw build --bundle installer`（Windows，需安装 Inno Setup 6 `ISCC.exe`）或 `pyw build --bundle dmg`/`zip`/`app`（macOS）构建安装包/产物，用 `pyw update-keygen [--out-dir DIR]` 生成 Ed25519 签名密钥，再用 `pyw update-publish` 原子地上传到 GitHub Release（支持 `--repo OWNER/REPO`、`--dry-run`、`--draft`、`--prerelease` 等参数）。

### 打开外部链接

用 `pywing.shell` 在系统默认浏览器中打开外部链接：

```python
from pywing.shell import open_external_url

ok = open_external_url("https://example.com")   # 启动成功返回 True
```

仅允许 `http`、`https`、`mailto` 协议，其它协议返回 `False`。`pywing://` 自定义协议处理器、`protocol.py`、`security.py`、`SecurityPolicy` 和 `[security].remote_origins` 均已移除。

## `pywing.toml` 配置

`pyw dev`、`pyw build`、`pyw doctor` 以及 `App(base_dir=...)` 会读取 `pywing.toml`（后者用于获取默认 `title`、`width`、`height`、`material` 和插件配置）。`ui` 默认 `"native"`，且必须等于 `"native"`（写成 `ui = "web"` 会抛配置错误）。[app] 或 [build] 中的未知键会产生警告。

### `[app]`

| 键 | 默认值 | 说明 |
| --- | --- | --- |
| `name` | 项目目录名 | 应用/包名称 |
| `entry` | `"src-pywing/main.py"` | Python 入口脚本（相对项目根目录） |
| `title` | `[app].name` | 默认窗口标题（`App(title=...)` 优先） |
| `width` | `960` | 默认窗口宽度（100–10000 像素） |
| `height` | `640` | 默认窗口高度（100–10000 像素） |
| `ui` | `"native"` | 必须为 `"native"`（唯一支持的 UI 模式） |
| `material` | 未设置 | 默认窗口材质（`"glass"`、`"glass-clear"`、`"vibrancy"`） |
| `bundle_id` | 未设置 | macOS Bundle 标识（`CFBundleIdentifier`） |

已移除、不再读取的键：`url`、`frontend_dir`、`frontend_dist`、`dev_url`、`before_dev_command`、`before_build_command` 以及 `[security]` 表。`icon` 不属于 `[app]` 字段；应用图标用 `[build].icon` 配置，运行时窗口/托盘图标可用 `WindowOptions.icon` 或 `TrayOptions.icon`。

### `[build]`

| 键 | 默认值 | 说明 |
| --- | --- | --- |
| `output` | `"dist"` | 打包输出目录 |
| `bundle` | `"dir"` | 打包格式：`"dir"`、`"app"`、`"dmg"`、`"zip"`、`"installer"` |
| `artifact_name` | 项目名 | 生成产物的基础文件名 |
| `icon` | 内置默认图标 | 应用图标路径 |
| `files` | `()` | 额外复制进包的文件/glob |
| `extra_resources` | `()` | 额外资源项（运行时通过 `pywing.resources_path()` 定位） |
| `include_packages` / `exclude_packages` | `()` | 强制包含/排除的 Python 包 |
| `extras` | `()` | fastbuild 额外依赖组 |
| `hookspath` / `runtime_hooks` | `()` | 额外 hook 搜索路径与启动时运行的 Python 钩子脚本 |
| `precompile` | `true` | 打包时预编译 Python 源码 |
| `bytecode_only` | `true` | 预编译时仅分发 `.pyc` 字节码（不含 `.py` 源码） |
| `prune_stdlib` | `true` | 按静态导入图裁剪未用到的标准库模块 |
| `include_stdlib` / `exclude_stdlib` | `()` | 强制保留/强制排除的 stdlib 模块 |
| `prune_pywin32` | `true` | 在 Windows 上裁剪未用到的 pywin32 模块 |
| `after_pack` / `after_sign` | `()` | 打包后/签名后执行的钩子命令 |
| `publisher` | 未设置 | Windows exe 与安装包中的发布者/公司元数据 |
| `sign` | `true` | 启用 macOS 代码签名 |
| `signing_identity` | 未设置时 ad-hoc 签名 | 签名身份字符串，如 `"Developer ID Application: Name (TEAMID)"` |
| `hardened_runtime` | 指定签名身份时 `true`，否则 `false` | macOS Hardened Runtime |
| `entitlements` | 未设置 | macOS entitlements plist 文件路径 |
| `notarize` | `false` | 将签名后的 macOS 包提交 Apple 公证 |
| `notarize_keychain_profile` | 未设置 | `notarytool` keychain profile 名称 |

`[plugins]` 保存插件开关与选项表（见上文）。`pyw update-publish` 也会读取 `[plugins.updater]` 中的选项（`url`、`public_key`、`version` 等）来确定版本号与更新源地址。

## 打包（`pyw build`）

`pyw build` 使用 fastbuild 把应用打包成精简的独立 Python 运行时，包含你的 Python UI 代码和 C++ 原生宿主/引擎。打包过程不需要本地 C++ 编译器，也不执行前端构建。

```bash
pyw build                              # 使用 [build].bundle（默认 "dir"）
pyw build --bundle app                 # macOS .app 包
pyw build --bundle dmg                 # macOS DMG 磁盘映像
pyw build --bundle zip                 # macOS 或 Windows zip 压缩包
pyw build --bundle installer           # Windows Inno Setup 安装包（需安装 Inno Setup 6）
pyw build --console                    # 附带控制台窗口（Windows 或 macOS .app）
pyw build --no-sign                    # 跳过 macOS 代码签名与公证
```

参数说明：

- `--path DIRECTORY` —— 包含 `pywing.toml` 的项目目录。
- `--bundle [dir|app|dmg|zip|installer]` —— 覆盖 `[build].bundle`。`app` 和 `dmg` 仅支持 macOS；`installer` 仅支持 Windows；`dir`（绿色文件夹）和 `zip` 同时支持 Windows 和 macOS。
- `--console / --no-console` —— 是否附带控制台窗口（默认 `no-console`，作用于 Windows 与 macOS `.app`）。
- `--no-sign` —— 跳过 `.app`/`.dmg`/`.zip` 的 macOS 签名与公证。默认 `sign = true` 且未指定 `signing_identity` 时，macOS 上使用 ad-hoc 签名。
- `--skip-frontend` —— **兼容性空操作**（no-op），仅为兼容仍传入该参数的旧脚本保留；原生应用从不执行前端构建。

## CLI 命令一览

- `pyw new NAME [--path DIR]` —— 在子目录 `NAME`（或 `DIR` 下）创建纯原生 Python 脚手架。
- `pyw init [--name TEXT]` —— 在当前目录生成脚手架（先 `cd` 到目标目录）。若存在冲突文件会拒绝写入，并合并 `.gitignore`。
- `pyw dev [--path DIR] [--reload/--no-reload]` —— 以开发模式启动 C++ 原生宿主，`.py`/`.toml` 变化时自动重启 Python（默认开启）。在源码仓库中会自动重编缺失或过期的本地 `pywing_host`。
- `pyw build ...` —— fastbuild 打包（见上）。
- `pyw plugin list [--path DIR] [--json]` / `pyw plugin new NAME [--package] [--path DIR]` —— 查看或生成插件脚手架。
- `pyw automation ...` —— 驱动正在运行的原生应用（见下）。
- `pyw doctor [--path DIR] [--json]` —— 只读检查操作系统平台、Python/pip/uv、C++ 宿主（`pywing_host`/`pywing_host.exe`）、原生引擎库（`pywing_native.dylib`/`pywing_native.dll`）、本地/预编译二进制的构建戳新鲜度、打包配置与插件配置。**不会**检查 WebView2 Runtime、Node/npm 或 Linux GTK 依赖。
- `pyw skills`、`pyw skills list`、`pyw skills get NAME`（如 `development`、`testing`、`automation`）、`pyw skills install [PATH]` —— 列出或打印与当前 pywing 版本匹配的 agent 指南，或把 `pywing-skills` stub 安装到 `.agents` 和 `.claude` 目录（`pyw new`/`pyw init` 会自动安装）。
- `pyw update-keygen [--out-dir DIR] [--force]` —— 生成 Ed25519 密钥对（`pywing-update.key` / `pywing-update.pub`，默认目录 `~/.pywing/keys`）。
- `pyw update-publish ...` —— 将签名后的更新清单与安装包原子地上传到 GitHub Release（`--repo`、`--tag`、`--version`、`--dist-dir`、`--platform`、`--draft`、`--prerelease`、`--dry-run`、`--token` 等）。

`pyw types` 以及脚手架的 `--ts`/`--js` 参数均已**移除**。

## 原生测试与自动化

### 命令行实时自动化（`pyw automation`）

自动化由 `AutomationPlugin` 提供，在 `pyw dev`（`PYWING_DEV=1`）或 `PYWING_AUTOMATION=1` 下自动启用（也可显式传 `App(plugins=[AutomationPlugin()])`）；`PYWING_AUTOMATION=0` 可强制关闭。打包后的应用默认不监听，除非显式开启。服务仅绑定 `127.0.0.1`，使用每次启动随机生成的 token，发现文件位于 `~/.pywing/automation/`（可用 `PYWING_AUTOMATION_HOME` 覆盖）。

子命令：`list [--json]`、`open`（附加 `--session`）、`windows`、`snapshot`（`-i/--interactive`、`--full`、`--json`）、`click`、`press`、`fill SELECTOR TEXT...`、`key`、`type`、`text`、`screenshot OUT`、`close`（断开自动化会话，应用继续运行）。多数命令支持 `--pid`、`--window`、`--session`、`--timeout`；动作命令支持 `--settle` 等待界面稳定并打印自上次快照以来的差异。**没有 `eval` 子命令**（任意 JS 执行已随 WebView 一并移除）。

选择器面向**原生控件树**，不是浏览器 DOM/CSS 选择器。原生驱动支持以下形式：

- `snapshot` 返回的引用：`@e1`（或 `e1`）
- `role=<角色>`（例如 `role=button`）
- `text=<文本>`（匹配文本或值）
- 普通可见标签文本（如 `"Increment"`）

```bash
pyw automation list
pyw automation snapshot -i --pid <PID>
pyw automation click "Increment" --pid <PID> --settle
pyw automation screenshot /tmp/counter.png --pid <PID>
```

### Python E2E 测试（`pywing.testing`）

`pywing.testing` 导出 `launch`、`E2ESession` 和 `E2ETimeoutError`（`MockRuntime`、`InvokeError`、`mock_runtime` 已移除）：

```python
from pywing.testing import launch

def test_counter_increments():
    with launch("examples/native-counter") as app:
        # target 可以是项目目录、pywing.toml 或入口 .py 脚本
        app.click("Increment")
        value = app.wait_for("Count", text="1", timeout=10.0)
        assert "1" in value
        app.screenshot("counter-after.png")
```

`launch(target=None, *, executable=None, manage_process=True, python=None, args=None, cwd=None, window=None, env=None, session="e2e", startup_timeout=45.0, command_timeout=20.0, screenshot_on_failure=True, screenshots_dir=None)` 在独立子进程和隔离的 `PYWING_AUTOMATION_HOME` 中启动应用（也可通过 `executable=` 启动已打包二进制）。`E2ESession` 方法包括：

- `windows()`、`snapshot(interactive=False, full=False)`、`find_ref(text)`（返回匹配行的 `@e...` 引用）
- `click(selector)`、`press(selector)`、`hover(...)`、`wheel(...)`、`drag(...)`（`settle=True` 时返回界面差异字符串）
- `fill(selector, value)`、`key(*keys, selector=None)`、`type_text(text)`、`text(selector)`
- `wait_for(selector, text=None, timeout=10.0, poll=0.2)` —— 轮询直到文本/值匹配，超时抛 `E2ETimeoutError`
- `screenshot(path)`、`logs_tail(max_chars=4000)`、`start()`、`close()`，以及 `process`、`pid`、`temp_dir`、`log_path` 属性

在 `with launch(...)` 块中测试抛异常时，会自动记录快照和日志尾部上下文并保存失败截图。`E2ESession` 上没有 `eval` 或 `wait_until`。

## 示例

仓库 `examples/` 下保留的所有示例都是纯原生 Python 应用（用 `pyw dev examples/<name>` 或 `pyw dev --path examples/<name>` 运行）：

| 目录 | 内容亮点 |
| --- | --- |
| [`examples/native-counter`](examples/native-counter) | 最小 `Signal` + `Button` 弹性布局计数器 |
| [`examples/native-greeting`](examples/native-greeting) | 问候应用基础布局 |
| [`examples/native-gallery`](examples/native-gallery) | 原生组件与布局画廊 |
| [`examples/native-polls`](examples/native-polls) | 多页面投票应用（`pages.py`、`store.py`、`widgets.py`） |
| [`examples/native-primitives`](examples/native-primitives) | 原生基础图元、资源图片与悬浮层标签页 |
| [`examples/native-showcase`](examples/native-showcase) | `pywing.ui` 组件综合展示 |
| [`examples/liquid-glass`](examples/liquid-glass) | macOS 系统设置风格窗口，实时切换 `material`（`glass`、`glass-clear`、`vibrancy`） |

旧的 `hello`、`react-demo`、`vue-demo`、`webview-host`、`window-demo`、`monitor-demo` 以及各类 WebView `*-demo` 示例均已删除。

## 从源码参与开发

克隆仓库并使用 `uv`（或 editable venv）：

```bash
uv sync
```

### 预编译原生二进制与构建戳

`uv build` 构建的是**纯 Python wheel**，其中打包了预编译的 C++ 宿主和原生 UI 引擎二进制：

- Windows：`pywing_host.exe` 和 `pywing_native.dll`（`src/pywing/platforms/win/bin/`）
- macOS：`pywing_host` 和 `pywing_native.dylib`（`src/pywing/platforms/mac/bin/`）

原生二进制内嵌源码哈希构建戳（`pywing-build:...`，由 `scripts/write_build_stamp.py` 写入 `pywing_build_stamp.h`），哈希输入包括 `native/include`、`native/ui`、`native/host`、`native/pywing_ui.cpp`、`native/pywing_native.cpp`、`src/pywing/ui/protocol.py` 以及原生构建脚本。运行时 `HostUiContext` 会校验二进制协议版本和源码构建戳；若二进制不匹配或过期，会抛出 `NativeUiError` 并附带重新构建指引。

使用 `scripts/native_prebuilt_check.py` 校验或重建预编译二进制：

```bash
python scripts/native_prebuilt_check.py verify   # 严格构建戳校验（CI 中使用）
python scripts/native_prebuilt_check.py build    # 通过官方脚本重建宿主与原生 UI 库
```

`.github/workflows/native-prebuilt.yml` 会在涉及原生源码的 PR 上执行严格构建戳检查，也支持 `workflow_dispatch` 指定 `commit_prebuilt=true`，在 Windows/macOS runner 上重新构建并提交更新后的二进制。`publish.yml` 在发布 PyPI wheel 前也会校验预编译戳（只发布 PyPI wheel——npm 发布已移除）。

### 本地重新构建 C++ 二进制

```bash
# macOS（clang++ + Xcode 命令行工具）
scripts/build_native.sh      # 默认构建 universal2 dylib（可用 ARCHS="arm64" 只编当前架构）
scripts/build_host.sh src/pywing/platforms/mac/bin/pywing_host

# Windows（在 “x64 Native Tools Command Prompt for VS” 中运行，使用 MSVC cl）
scripts\build_native.bat
scripts\build_host.bat
```

在源码仓库中，`pyw dev` 会自动重建缺失或源码已过期的本地 `pywing_host`，`pyw doctor` 也会报告本地宿主与打包预编译二进制的构建戳新鲜度。

### 运行测试

```bash
# Python 测试套件（tests/ 下的单元/集成测试）
python -m pytest -q

# 无界面 C++ 原生 UI 引擎测试（编译并运行 native/tests/ui_engine_test.cpp）
python scripts/test_native_engine.py
```

Python 开发依赖（`pytest`、`psutil`、`ruff`、`ty`、`cryptography`）位于 `dev` 依赖组（`uv sync` 会安装）。Agent 指南打包在 `src/pywing/skills/`，可通过 `pyw skills` 查看。

## 从 0.1.x 迁移

0.2.0 移除了 WebView 渲染、`@command`/`invoke` IPC、`pyw types`、`@pywing/api`、`MockRuntime`、`pywing://` 自定义协议以及 Linux 支持，并引入了 `NativeView` + `pywing.ui` 组件、插件 Python 直接调用和纯原生打包。破坏性变更详情与逐步迁移对照代码见 `CHANGELOG.md` 的 [0.2.0 迁移指南](CHANGELOG.md#020---unreleased)。

## 文档

- [快速开始](docs/index.md)（英文） · [快速开始与概念](docs/zh/index.md)（中文）
- [API 参考](docs/api.md)（英文） · [API 参考](docs/zh/api.md)（中文）
- [发布说明与迁移指南](CHANGELOG.md)
- 文档站源码在 [`docs/`](docs/)（本地构建：`cd docs && npm install && npm run docs:build`，或预览 `npm run dev`）。文档网站本身用 VitePress 构建，但 pywing 应用不使用 Vite 或 WebView。
