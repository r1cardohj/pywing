# 快速开始

[English](/) | [中文](/zh/) · [API 参考](/zh/api)

pywing 是一个面向 **Windows 和 macOS 的纯原生 Python 桌面 UI 框架**。应用通过 C++ 宿主程序（`pywing_host`）和原生 UI 引擎（`pywing_native`，macOS 使用 Metal 渲染，Windows 使用 DirectComposition/Win32）绘制自绘的原生控件。界面（`NativeView` 与 `pywing.ui` 组件）和业务逻辑（`App`）全部用 Python 编写。

框架内**没有 WebView 运行时**，没有 HTML/JS 前端桥接层，也没有 `@command`/IPC 层。`@pywing/api`、`bridge.js`、`pyw types` 和 `pywing://` 自定义协议均已被移除。（pywing 的文档网站本身用 VitePress 构建，这与 pywing 应用的渲染方式无关。）

## 支持平台

| 平台 | 状态 | 说明 |
| --- | --- | --- |
| Windows 10/11 (x64) | ✓ 支持 | `pywing_host.exe` + `pywing_native.dll`；Win32 宿主 + DirectComposition 渲染器 |
| macOS 11+ (arm64 / x86_64) | ✓ 支持 | `pywing_host` + `pywing_native.dylib`；AppKit + Metal；运行时无需 pyobjc |
| Linux | ✗ **不支持** | `pywing.platforms.linux` 仅为占位目录（`SUPPORTED = False`），附 `UNSUPPORTED.md` |

**Linux 不受支持。** 在 Linux 上执行 `pyw dev` 和 `pyw build` 会失败并提示 `pywing native UI currently supports Windows and macOS (Linux is unsupported)`；调用 `App.run()` 会抛出 `NotSupportedError`。

## 环境要求

- 在 Windows 10/11 或 macOS 11+ 上运行 **Python >= 3.12**。
- **uv**（推荐）或 **pip**。
- 应用不需要 Node.js、npm、前端打包器、WebView2 Runtime SDK 或 pyobjc。从源码编译 C++ 宿主/引擎二进制时，Windows 另需 MSVC，macOS 另需 Xcode Command Line Tools。

## 创建并运行应用

### 使用 `uv`

```bash
uv tool install pywing
pyw new my-app
cd my-app
pyw dev
```

或在已有 Python 项目中 `uv add pywing`，然后用 `uv run pyw ...` 调用。

### 使用 pip

```bash
python -m pip install pywing
pyw new my-app
cd my-app
pyw dev
```

- `pyw new <name> [--path DIR]` 新建子目录 `<name>`（指定 `--path` 时在 `DIR` 下创建）。
- `pyw init [--name TEXT]` 在当前目录生成脚手架（需先 `cd` 到目标目录）。若存在冲突文件会拒绝写入，并自动合并 `.gitignore`。

两个命令只生成纯 Python 原生文件：

- `pywing.toml`（含 `ui = "native"`，`entry = "src-pywing/main.py"`）
- `src-pywing/main.py` —— 使用 `Signal`、`Button`、`Switch`、`Slider` 的计数器示例
- `.gitignore` 以及 `.agents/skills/pywing-skills`、`.claude/skills/pywing-skills` 下的 agent skill stub

`--ts` / `--js` 前端选项已移除。

### 开发模式（`pyw dev`）

`pyw dev [--path DIR] [--reload/--no-reload]` 启动原生 C++ 宿主运行你的入口脚本。默认开启 `--reload`，当 `.py` 或 `.toml` 文件改变时自动重启 Python 应用。不会启动 Vite 开发服务器，也不执行 `npm install`。

## 从零写一个最小应用

新建一个目录并保存下面的 `main.py`，直接执行 `python main.py`（或者配好 `pywing.toml` 后用 `pyw dev` 运行）：

```python
from pywing import App, Button, Column, NativeView, Row, Signal, Text

count = Signal(0)


def build_counter():
    return Column(
        Text("Flex Counter", font_size=24, font_weight=700),
        Text(count.map(lambda n: f"Count {n}"), font_size=18, color="#2563eb"),
        Row(
            Button("Increment", on_click=lambda: count.update(lambda n: n + 1)),
            Button("Reset", on_click=lambda: count.set(0), background="#475569"),
            gap=12,
            width="fill",
        ),
        gap=16,
        padding=24,
        width="fill",
        height="fill",
        background="#f1f5f9",
    )


if __name__ == "__main__":
    App(
        title="pywing flex counter",
        width=640,
        height=360,
        content=NativeView(build_counter),
        splash=False,
    ).run()
```

`App(content=None)` 同样合法：默认把 `app.content` 设为 `NativeView(lambda: Column(width="fill", height="fill"))`。全部 `App` 参数（`title`、`width`、`height`、`debug`、`base_dir`、`close_to_tray`、`tray`、`menu`、`splash`、`background`、`material`、`background_destroy_after`、`plugins`）见 [API 参考](/zh/api)。

## 核心概念

### 1. `NativeView` 与组件树

`NativeView(factory, theme=None)` 接收一个返回 `Element` 树的零参数工厂函数（或直接传一个 `Element`）。工厂在窗口创建时构建声明式组件树；`pywing.ui` 中 `Element` 子类对应原生节点，部分复合控件（如 `Switch`、`Checkbox`）是返回 `Element` 的轻量工厂函数。

布局容器使用弹性布局（flex）参数：

- `Column(*children, gap=..., padding=..., width=..., height=..., align=..., justify=..., background=..., ...)` —— 纵向弹性容器（子节点可直接位置参数传入，也可传入一个列表/元组）。
- `Row(*children, **kwargs)` —— 横向 `Column`（`direction="row"`）。
- 尺寸值：数字（点/像素）、`"fill"`（填满剩余空间）或 `"50%"` 字符串。`align` 取 `"start" | "center" | "end" | "stretch"`；`justify` 还支持 `"space-between"`、`"space-around"` 等。
- 其它常用布局属性：`margin`、`min_width`、`max_width`、`flex_grow`、`flex_shrink`、`flex_basis`、`wrap`、`radius`、`border_color`、`border_width`、`opacity`、`visible`、`enabled`。

`padding` 与 `margin` 接受数字、元组（1、2 或 4 个值）或 `pywing.ui.protocol.Insets`。

### 2. 响应式状态：`Signal` 与 `Binding`

```python
from pywing import Signal
from pywing.ui.signal import combine

count = Signal(0)
label = count.map(lambda n: f"Count: {n}")  # Binding[str]
unsub = label.subscribe(lambda text: print("label is now", text))

count.set(5)
count.update(lambda n: n + 1)
assert count.value == 6

# 组合两个信号/绑定派生新 Binding
summary = combine(count, Signal(True), lambda n, on: f"{n} ({'on' if on else 'off'})")
```

把 `Signal` 或 `Binding` 传给可绑定属性即可自动更新原生控件，例如 `Text(count.map(str))`、`Button(count.map(lambda n: f"Add ({n})"))`、`Column(visible=open_signal)`。原生属性绑定会订阅信号变化并直接更新 C++ 视图，无需重建整个窗口。

关于 `Signal` 与 `Binding` 的方法差异：

- `Signal` 公开 `.value`（可读写属性）、`.get()`、`.set(value)`、`.update(fn)` 和 `.map(fn)`。
- `Binding`（由 `.map()` 或 `combine()` 返回）公开 `.value`、`.map(fn)` 和 `.subscribe(callback) -> 取消订阅函数`。若要直接订阅某个 `Signal` 的变化，使用 `sig.map(lambda x: x).subscribe(cb)`，或直接把信号绑定到组件属性上。

主题：`Theme.light()` 和 `Theme.dark()`（从 `pywing` 或 `pywing.ui` 导入）可通过 `NativeView(factory, theme=...)` 设置；全局主题感知颜色可用 `pywing.ui.theme.set_current_theme(Theme.dark())` 和 `themed(light, dark)`。

### 3. 结构与列表：`Show`、`For`、`VirtualList`、`Scroll`

用结构组件处理条件和列表内容，原生协调器会管理子树和信号订阅的销毁与复用：

```python
from pywing import Column, For, Show, Signal, Text, VirtualList

items = Signal([{"id": 1, "title": "First"}])
logged_in = Signal(False)

view = Column(
    Show(logged_in, lambda: Text("Welcome back"), lambda: Text("Please sign in")),
    For(items, key=lambda item: item["id"], child=lambda item: Text(item["title"])),
    VirtualList(
        items,
        item_height=32,
        item_gap=4,
        child=lambda item: Text(item["title"]),
        height=240,
    ),
)
```

- `Show(condition, when_true, when_false=None)` —— 分支可以是 `Element` 实例、返回 `Element`（或 `None`）的零参数可调用对象，或 `None`。
- `For(items, *, key, child)` —— 按 `key(item)` 协调子项 `child(item) -> Element`。
- `VirtualList(items, *, item_height, child, item_gap=0.0, overscan=3, height=240, ...)` —— 原生定高窗口化列表，只实例化可见行。

### 4. 输入控件与回调

所有交互直接在 Python 回调里处理，没有任何 IPC 序列化：

```python
from pywing import Button, Signal, Text, TextInput
from pywing.ui import Checkbox, RadioGroup, SegmentedControl, Select, Slider, Switch, TextField

name = Signal("")
wifi = Signal(True)
agreed = Signal(False)
volume = Signal(30.0)
flavor = Signal("vanilla")
size = Signal("m")

widgets = [
    TextInput(name, placeholder="Your name", on_change=lambda s: print(s), on_submit=lambda: print(name.value)),
    TextField(name, label="Display name", placeholder="Required", required=True),
    Switch(wifi, label="Wi-Fi", on_change=lambda on: print("wifi", on)),
    Checkbox(agreed, label="Accept terms", on_change=lambda on: print("agreed", on)),
    Slider(volume, min=0, max=100, step=1, on_change=lambda v: print("volume", v)),
    Select(["Small", ("m", "Medium"), {"value": "l", "label": "Large"}], value=size, on_change=lambda v: print("size", v)),
    RadioGroup(flavor, [("vanilla", "Vanilla"), ("choc", "Chocolate")], on_change=lambda v: print("flavor", v)),
    SegmentedControl(size, [("s", "S"), ("m", "M"), ("l", "L")], on_change=lambda v: print("seg", v)),
    Button("Submit", on_click=lambda: print(name.value)),
]
```

`Select`、`RadioGroup`、`Tabs`、`SegmentedControl` 和 `Sidebar` 的选项格式相同：纯值、`(value, label)` 或 `(value, label, enabled)` 元组，或 `{"value": ..., "label": ..., "enabled": ...}` 字典。

`pywing.ui` 中的悬浮层与导航组件：

- `Modal(visible_signal, *children, title="...", on_close=..., close_on_esc=True, close_on_backdrop=True)` —— 提供 `modal.open()` / `modal.close()` 方法。
- `Toast(position="bottom", closable=False, ...)` —— 放进根组件树（建议放在最后），调用 `toast.show("已保存", kind="success", duration=2.6)`（`kind` 支持 `"info"`、`"success"`、`"error"`、`"warning"`）或 `toast.hide()`。
- `Router({name: factory}, initial="home")` —— 栈式页面路由，`factory(params)` 返回 `Element`；用 `router.push("detail", params={...})`、`router.replace(...)`、`router.back()` 导航。
- `Tabs(value, items, on_change=...)`、`Sidebar(items, value=..., searchable=True, header=..., on_change=...)` —— 示例见 `examples/native-showcase` 和 `examples/liquid-glass`。

### 5. 进程内 Python 事件总线

`pywing.on` / `pywing.emit` 用于 Python 组件、后台线程与插件之间的解耦通知，同步派发且线程安全：

```python
import pywing

unsubscribe = pywing.on("refresh-requested", lambda payload: print(payload))
pywing.emit("refresh-requested", {"source": "menu"})
unsubscribe()
```

也可从 `pywing.events` 导入 `off(event, callback)` 和独立的 `EventBus()` 实例（方法 `.on()`、`.off()`、`.emit()`、`.clear()`）。

### 6. 窗口材质（液态玻璃 / Acrylic / Mica）

通过 `App(material="glass")`、`pywing.toml` 中 `[app] material = "glass"` 设置，或运行时调用 `get_window().set_material("glass")` 修改。可选值：`"glass"`、`"glass-clear"`、`"vibrancy"`，或 `None`/`"none"`（关闭材质）。

- **macOS：** `"glass"` 和 `"glass-clear"` 在 macOS 26+ 上创建 `NSGlassEffectView`（样式分别为 0 和 1），在更早版本回退到 `NSVisualEffectView`（`NSVisualEffectMaterialUnderWindowBackground`）。`"vibrancy"` 使用 `NSVisualEffectMaterialSidebar` 的 `NSVisualEffectView`。标题栏变为透明并启用 `FullSizeContentView`，内容延伸到标题栏后方（注意给左上角红黄绿灯按钮预留顶部内边距——`examples/liquid-glass` 给侧栏留了 56pt 顶部内边距）。
- **Windows：** `"glass"` 使用中等色调 Acrylic（`0x60FFFFFF`），`"glass-clear"` 使用低色调 Acrylic（`0x12FFFFFF`），`"vibrancy"` 请求 Mica 背景（`kBackdropMainWindow`）并在不可用时回退 Acrylic。

根容器背景建议使用半透明颜色（如 `"#ffffffb8"`、`"#00000040"`）以透出模糊材质。

### 7. 菜单、托盘、启动屏与多窗口控制

```python
from pywing import App, Menu, MenuItem, TrayOptions, get_window

file_menu = Menu((
    MenuItem("new", "New", action=lambda: print("new"), accelerator="Ctrl+N"),
    MenuItem("save", "Save", action=None, enabled=False),
    None,  # 分隔线
    MenuItem("quit", "Quit", action="quit"),
))

tray_menu = Menu.tray_default()  # Show / Hide / 分隔线 / Quit

app = App(
    title="Menus Demo",
    content=...,
    menu=Menu((MenuItem("file", "File", submenu=file_menu),)),
    tray=TrayOptions(tooltip="Menus Demo", menu=tray_menu),  # 或 tray=True
    close_to_tray=True,
)
```

- 内置 `MenuItem.action` 字符串为 `"show"`、`"hide"`、`"quit"`，也可传无参 Python 可调用对象。`MenuItem.accelerator` 只是显示文本，不绑定快捷键。
- 运行时菜单函数（在 `pywing.menu_api` 或 `pywing.menu` 中）：`set_checked(id, bool)`、`set_enabled(id, bool)`、`popup_menu(items, x=None, y=None) -> str | None`。`popup_menu` 的 `items` 可以是 `Menu` 或 `{"id", "label", "enabled", "checked", "submenu"}` 字典与 `None` 分隔线组成的列表；返回选中项 `id`，不会执行 `MenuItem.action`。
- 启动屏：`splash=True`（默认）或 `SplashOptions(text=..., subtitle="Loading…", image="logo.png", animation="spinner.gif", animation_fps=12.0)`；`splash=False` 关闭。

通过 `get_window()` 控制窗口：

```python
from pywing import NativeView, Text, get_window

win = get_window()
win.set_title("New title")
win.set_bounds(x=100, y=100, width=900, height=600)
win.center()
wid = win.open(
    label="about",
    title="About",
    width=420,
    height=300,
    resizable=False,
    content=NativeView(lambda: Text("pywing native window")),
)
win.focus(window=wid)       # 或 window="about"
png_path = win.screenshot("window.png")
```

`WindowController` 提供 `show`、`hide`、`close(force=False)`、`focus`、`quit`、`open`、`list_windows`、`get_info`、`get_label`、`set_title`/`get_title`、`set_bounds`/`get_bounds`、`set_position`/`get_position`、`set_size`/`get_size`、`center`、`set_min_size`/`get_min_size`、`set_max_size`/`get_max_size`、`minimize`/`maximize`/`restore`、`is_minimized`/`is_maximized`、`set_fullscreen`/`is_fullscreen`、`set_decorations`/`has_decorations`、`set_resizable`/`is_resizable`、`set_always_on_top`/`is_always_on_top`、`set_theme`/`get_theme`、`set_icon`、`is_focused`、`is_visible`、`current_monitor`/`primary_monitor`/`available_monitors`、`screenshot(path)` 和 `set_close_interception`/`resolve_close`。带 `window=` 参数的方法接受 `None`（主窗口）、窗口 `int` id 或标签 `str`。

`get_window().open(...)` **没有 `url=` 参数**，`WindowController` **没有 `execute_js` 方法**。

### 8. 全局快捷键与单实例事件

内置插件通过 Python 事件总线发布系统事件：

```python
import pywing
from pywing.plugins.global_shortcut import GlobalShortcutPlugin
from pywing.plugins.single_instance import SingleInstancePlugin

shortcuts = GlobalShortcutPlugin(shortcuts=["Ctrl+Shift+Space"])
instance = SingleInstancePlugin(
    app_id="com.example.myapp",
    on_second_instance=lambda info: print("another launch", info),
)

pywing.on("global-shortcut", lambda payload: print("shortcut event:", payload))
pywing.on("second-instance", lambda payload: print("second instance:", payload))

# 在 App 启动后的回调中：
shortcuts.register("Alt+F9")
shortcuts.unregister("Alt+F9")
shortcuts.is_registered("Ctrl+Shift+Space")
```

把这些插件实例传给 `App(plugins=[shortcuts, instance])`，或在 `pywing.toml` 里启用 `global_shortcut = true` / `single_instance = true`（或写成选项表）。

### 9. 更新器

更新器在 Windows 和 macOS 上都提供**原生更新窗口**（`UpdaterPlugin.open_window(auto_check=True)`），由原生 `NativeView` 组件构成——没有网页更新页，也没有 `pywing://` 协议。

1. 生成 Ed25519 签名密钥对：`pyw update-keygen`（在 `~/.pywing/keys/` 下写出 `pywing-update.key` 和 `.pub`；公钥填入配置，私钥妥善保管）。
2. 在 `pywing.toml` 的 `[plugins.updater]` 中配置 `public_key`、`url`（HTTPS 或 GitHub Release 的 feed JSON 地址）、`channel`（默认 `"stable"`），可选 `version`、`auto_check`、`check_interval_hours`、`timeout`、`language`。需要 `cryptography` 包（`pip install cryptography`）；启用内置 `updater` 插件时，`pyw build` 会自动加入 `cryptography>=43` 依赖。
3. 在 Python 中直接调用插件方法（`updater.info()`、`updater.check()`、`updater.download()`、`updater.install()` 或 `updater.open_window(auto_check=True)`），或用 `pywing.on("updater-event", cb)` 订阅状态快照驱动你自己的原生更新 UI。
4. 构建发布包（Windows 用 `pyw build --bundle installer`，需 Inno Setup 6；macOS 用 `pyw build --bundle app` / `dmg` / `zip` 并配置签名），再用 `pyw update-publish --repo OWNER/REPO` 原子发布签名清单（先加 `--dry-run` 本地校验）。

### 10. 打开外部链接

`pywing` 不内嵌浏览器打开外部网站。用系统默认浏览器打开 `http`、`https` 或 `mailto` 链接：

```python
from pywing.shell import open_external_url

open_external_url("https://github.com/r1cardohj/pywing")
```

仅这三种协议被允许（`http`/`https` 需有主机名，`mailto` 需有地址），返回 `bool` 表示是否成功启动。

## `pywing.toml` 配置参考

以下仅列出当前支持的键——`[app]` 或 `[build]` 中的未知键会产生警告，`ui` 不等于 `"native"` 会直接报错。已删除的旧键（`url`、`frontend_dir`、`frontend_dist`、`dev_url`、`before_dev_command`、`before_build_command`、`[security]`）请全部删除。

### `[app]`

- `name`（默认目录名）、`title`（默认 `name`）、`width`（`960`）、`height`（`640`）
- `entry`（默认 `"src-pywing/main.py"`）
- `ui`（默认且必须为 `"native"`）
- `material`（`"glass"` / `"glass-clear"` / `"vibrancy"`，可选默认窗口材质）
- `bundle_id`（可选 macOS Bundle 标识）

`icon` 不是 `[app]` 的字段（应用图标请用 `[build].icon`）。

### `[build]`

- `output`（`"dist"`）、`bundle`（`"dir"`、`"app"`、`"dmg"`、`"zip"`、`"installer"`）、`artifact_name`、`icon`、`publisher`
- `files`（额外复制的文件模式）和 `extra_resources`（额外资源项；运行时根目录用 `pywing.resources_path()` 获取——在打包环境中读取 `PYWING_RESOURCES_DIR`，开发环境返回项目根目录）
- `include_packages`、`exclude_packages`、`extras`、`hookspath`、`runtime_hooks`
- `precompile`（`true`）、`bytecode_only`（`true`）、`prune_stdlib`（`true`）、`include_stdlib`、`exclude_stdlib`、`prune_pywin32`（`true`）
- `after_pack`、`after_sign`（钩子命令）
- macOS 签名与公证：`sign`（`true`）、`signing_identity`（未指定时为 ad-hoc 签名）、`hardened_runtime`（指定签名身份时默认 `true`，否则 `false`）、`entitlements`、`notarize`（`false`）、`notarize_keychain_profile`

## 使用 `pyw build` 打包

```bash
pyw build                          # 默认输出绿色文件夹（"dir"）
pyw build --bundle zip             # Windows 或 macOS zip 压缩包
pyw build --bundle installer       # Windows 安装包（需 Inno Setup 6 ISCC.exe）
pyw build --bundle app --no-sign   # macOS .app（不签名、不公证）
pyw build --bundle dmg             # macOS DMG
pyw build --console                # 附带控制台（Windows 和 macOS .app）
```

`pyw build` 使用 fastbuild 生成精简独立 Python 运行时，包含入口脚本、C++ 原生宿主与 UI 引擎。不需要本地 C++ 编译器，也不会执行前端构建；`--skip-frontend` 只是兼容性空操作参数。

`--bundle` / `[build].bundle` 平台支持：

| 格式 | Windows | macOS | 说明 |
| --- | --- | --- | --- |
| `dir`（默认） | ✓ | ✓ | 便携目录（含启动器、运行时与资源） |
| `zip` | ✓ | ✓ | 打包为 zip 归档 |
| `app` | — | ✓ | macOS `.app` 应用包 |
| `dmg` | — | ✓ | macOS DMG 磁盘映像 |
| `installer` | ✓ | — | Inno Setup 安装包（需安装 Inno Setup 6 `ISCC.exe`） |

在 Linux 上运行 `pyw build` 会报不支持 Linux 的错误。

## 通过 TOML 与 CLI 管理插件

`pywing.toml` 示例：

```toml
[plugins]
clipboard = true
notifications = true

[plugins.fs]
roots = ["/Users/me/Documents"]
write = false
delete = false

[plugins.my_tool]
factory = "plugins.my_tool:create"
```

- 内置插件名（见 `pywing.plugins.config` 的 `BUILTIN_PLUGINS`）：`dialogs`、`clipboard`、`notifications`、`single_instance`、`global_shortcut`、`fs`、`updater`、`sqlite`。
- `pyw plugin list [--json]` 查看内置插件和当前项目插件解析情况。
- `pyw plugin new <name>` 生成 `src-pywing/plugins/<name>.py`（含一个示例 `ping` 方法的 `Plugin` 子类和 `create()` 工厂），并向 `pywing.toml` 添加 `[plugins.<name>] factory = "plugins.<name>:create"`。由于模块位于入口脚本所在目录（`src-pywing/plugins/`），应用运行时可直接以 `plugins.<name>` 导入。
- `pyw plugin new <name> --package` 生成 `pywing-plugin-<name>/` 独立 Python 包（`pyproject.toml` 中注册 `pywing.plugins` 入口点）。用 `pip install -e .`（或 `uv pip install -e .`）安装后，在应用 `[plugins]` 下写 `<name> = true` 即可启用。
- 插件方法直接在 Python 代码中调用，没有任何命令/IPC 路由层。

## 原生测试与自动化

### 命令行：`pyw automation`

自动化由 `AutomationPlugin` 提供，在 `PYWING_DEV=1`（`pyw dev` 自动设置）、`PYWING_AUTOMATION=1` 或 `App(plugins=[AutomationPlugin()])` 时启用；`PYWING_AUTOMATION=0` 可强制关闭。

```bash
pyw automation list
pyw automation open --pid 12345 --session dev
pyw automation windows --session dev
pyw automation snapshot -i --session dev
pyw automation click "@e3" --session dev --settle
pyw automation fill "Your name" "Ada" --session dev
pyw automation key Enter --session dev
pyw automation type "hello" --session dev
pyw automation press "Submit" --session dev
pyw automation text "Count" --session dev
pyw automation screenshot shot.png --pid 12345
pyw automation close --session dev
```

子命令包括 `list`、`open`、`windows`、`snapshot`、`click`、`press`、`fill`、`key`、`type`、`text`、`screenshot`、`close`——**没有 `eval` 子命令**。（`close` 只是断开自动化会话，应用本身继续运行。）

选择器由原生控件树解析（不是浏览器 DOM）：

- `snapshot` 输出的引用：`@e1` 或 `e1`
- `role=<role>` —— 匹配组件的 `role` 属性
- `text=<text>` 或直接写 `<text>` —— 匹配文本、输入值或 placeholder（先精确匹配，再子串匹配）

部分 CLI `--help` 文案仍残留 "DOM"/"webview" 或 CSS selector 字样，但原生驱动只识别上面这几种原生选择器。

### Python：`pywing.testing.launch`

`pywing.testing` 导出 `launch`、`E2ESession` 和 `E2ETimeoutError`（`MockRuntime`、`InvokeError`、`mock_runtime` 已移除）：

```python
from pywing.testing import launch


def test_native_greeting():
    with launch("examples/native-greeting") as app:
        snap = app.snapshot(interactive=True)
        ref = app.find_ref("Enter your name", interactive=True)  # 匹配输入框 placeholder，返回 "@e..."
        app.fill(ref, "Ada")
        app.click("Greet")
        greeting = app.wait_for("Hello", text="Ada", timeout=10.0)
        assert "Ada" in greeting
```

`launch` 的第一个参数 `target` 可以是项目目录、`pywing.toml` 路径或 Python 入口脚本，也可以传 `executable=...` 指定已打包的应用二进制。会话在独立子进程和隔离的自动化发现目录中运行，测试抛异常时会自动收集快照、日志尾部和失败截图。

`E2ESession` 方法：`windows`、`snapshot`、`find_ref`、`click`、`press`、`fill`、`key`、`type_text`、`text`、`hover`、`wheel`、`drag`、`wait_for`、`screenshot`、`logs_tail`、`start`、`close`（属性 `process`、`pid`、`temp_dir`、`log_path`）。`E2ESession` 上没有 `eval` 或 `wait_until`。

真实窗口 E2E 测试需要在 Windows 或 macOS 的图形会话中运行（会实际弹出原生窗口）。

## CLI、环境诊断与 agent skills

- `pyw doctor [--path DIR] [--json]` —— 检查操作系统平台、Python、pip、uv（可选）、C++ 宿主二进制（`pywing_host`/`pywing_host.exe`）、原生引擎库（`pywing_native.dylib`/`pywing_native.dll`）、源码哈希构建戳新鲜度、fastbuild 配置和插件配置。不检查 WebView2 Runtime、Node/npm 或 Linux GTK 库。
- `pyw skills`（或 `pyw skills list`）—— 列出当前安装版本自带的 agent 指南（`development`、`testing`、`automation`）。
- `pyw skills get development` —— 打印完整指南内容。
- `pyw skills install [PATH]` —— 在 `PATH`（默认当前目录 `.`）下的 `.agents` 和 `.claude` 目录中安装/更新 `pywing-skills` stub。`pyw new` 和 `pyw init` 会自动执行这一步。

## 自带示例

在仓库根目录用 `pyw dev examples/<name>` 运行以下纯原生示例：

- `examples/native-counter` —— 最小 `Signal` + `Button` 弹性布局计数器
- `examples/native-greeting` —— 简单问候窗口（含 `TextInput` 和 `Greet`/`Clear` 按钮）
- `examples/native-gallery` —— 原生组件画廊
- `examples/native-polls` —— 多文件投票应用（页面、store、自定义组件）
- `examples/native-primitives` —— 原生基础图元、图片/图标与悬浮层
- `examples/native-showcase` —— `pywing.ui` 组件综合展示
- `examples/liquid-glass` —— macOS 系统设置风格应用，演示 `material` 液态玻璃切换、`Sidebar`、`Card`、`SettingRow`、`SegmentedControl`、`Select`、`Slider`、`Switch`

旧的 WebView 示例（`hello`、`react-demo`、`vue-demo`、`webview-host`、`window-demo`、`monitor-demo`、`plugin-demo`、`plugins-demo`、`global-shortcut-demo`、`package-plugin-demo`）均已删除。

## 从源码构建 pywing 本体

PyPI wheel 是纯 Python wheel，内含预编译的原生二进制及其内嵌源码哈希戳：

- Windows：`pywing/platforms/win/bin/` 下的 `pywing_host.exe` 和 `pywing_native.dll`
- macOS：`pywing/platforms/mac/bin/` 下的 `pywing_host` 和 `pywing_native.dylib`

在源码仓库中参与框架开发：

```bash
# 安装开发依赖
uv sync

# macOS：重建原生 UI dylib 和 C++ 宿主（需要 clang++ / Xcode CLT）
scripts/build_native.sh
scripts/build_host.sh src/pywing/platforms/mac/bin/pywing_host

# Windows：在 MSVC x64 Native Tools 提示符下运行
scripts\build_native.bat
scripts\build_host.bat

# 校验或重建带源码戳的预编译二进制
python scripts/native_prebuilt_check.py verify
python scripts/native_prebuilt_check.py build

# 运行测试（Python 单元/集成测试 + 无界面 C++ 引擎测试）
python -m pytest -q
python scripts/test_native_engine.py
```

说明：

- 构建脚本调用 `scripts/write_build_stamp.py` 生成构建戳头文件并编进二进制；`pywing.host.native_freshness` 对原生源码（`native/include`、`native/ui`、`native/host`、`pywing_ui.cpp`、`pywing_native.cpp`、`src/pywing/ui/protocol.py` 及构建脚本）计算哈希。
- 在源码仓库中，`pyw dev` 会自动重建缺失或源码过期的本地 `pywing_host`；`pyw doctor` 会报告构建戳新鲜度。
- `.github/workflows/native-prebuilt.yml` 在原生源码变更时校验构建戳，也可通过 `workflow_dispatch`（`commit_prebuilt=true`）重建并提交最新预编译二进制。`publish.yml` 发布前校验预编译戳，且**只发布 PyPI wheel**——`@pywing/api` 和 npm 发布已移除。

## 从 0.1.x 升级

如果你从 WebView / `@command` 时代的 pywing 应用迁移，请阅读 [CHANGELOG.md 中的 0.2.0 逐步迁移指南](https://github.com/r1cardohj/pywing/blob/master/CHANGELOG.md#020---unreleased)，其中包含 `App(url=...)`、`@command`/`invoke`、`listen`/`emit`、`MockRuntime`、`pywing://` 链接和更新器改造的前后对照代码。
