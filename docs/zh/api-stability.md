# 0.1 API 稳定性契约

[English](/api-stability)

::: tip 0.1 稳定性契约
本页定义 `0.1.0` 冻结的 API 边界（最初由
[issue #19](https://github.com/r1cardohj/pywing/issues/19) 跟踪）。从正式版
`0.1.0` 起，Stable 接口的兼容承诺正式生效；`0.0.x` 和 `0.1.0rc1` 均为预发布版本。
:::

pywing 有意只冻结一个**小而实用的核心**。高级窗口、多窗口和平台差异较大的
能力保持实验性，直到其行为和测试覆盖足以支撑兼容承诺。

## 稳定性等级

| 等级 | 兼容规则 |
| --- | --- |
| **Stable（稳定）** | 在 `0.1.x` 中不删除、不改名、不改变必填参数、返回结构或默认行为。允许新增可选参数和 additive API。 |
| **Experimental（实验性）** | 可以使用，但可能在 minor 版本中调整并记录于 release notes。`0.1.x` 补丁版本不破坏实验性契约。 |
| **Internal（内部）** | 可以随时修改，不面向应用或插件作者提供支持。 |

错误消息文本和人类可读的 CLI 排版不属于稳定契约；机器可读错误码和文档化
JSON schema 属于稳定契约。安全修复可以在必要时收紧行为，但必须在 release
notes 中明确说明。

## 命名与命名空间

- Python 公开 API 使用 `snake_case`。
- TypeScript 公开输入和输出使用 `camelCase`，由桥接层转换成内部 IPC 的
  `snake_case` 字段。
- 应用命令名是非空字符串。`plugin:`、`window_*` 和 `__pywing_*` 保留给框架。
- `plugin:<plugin-name>|<command-name>` 是稳定的插件命令格式。
- 以 `pywing-` 开头的运行时事件名为保留命名空间。

## Python API

### 应用与资源

稳定的应用接口为：

```python
App(
    base_dir=...,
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

同时稳定：

- `pywing.__version__`
- `pywing.Menu`、`MenuItem`，包括分隔符、子菜单、`show`/`hide`/`quit`
  action 和零参数回调
- `pywing.resources_path()`
- `pywing.project.resolve_app_root()`
- `pywing.WindowNotFoundError`

`App(registry=...)`、`App.run(host_factory=...)`、`App.prepare()`，以及
`app.router`、`app.registry`、`app.options` 等可写属性均为内部接口。

### 命令与事件

稳定导入：

```python
from pywing import command, emit
```

`@command` 和 `@command(name="...")` 均支持同步与异步处理函数。命令参数是
按名称绑定到 Python 参数的对象；未知参数或缺少必填参数会产生错误。返回值和
事件 payload 使用明确的 JSON 数据模型，隐式字符串转换不属于稳定契约。

```python
emit(event, payload=None, *, window=None) -> bool
```

事件采用 best-effort 投递，不持久化、不重放。没有宿主或投递失败时，`emit()`
返回 `False`。`hwnd=` 别名不属于稳定契约，也不保证跨线程的全局事件顺序。

`CommandRegistry.register()`、`get()` 和 `names()` 为测试及高级应用组装提供
稳定接口。`get_global_registry()`、`prepare_command()`、`call_command()` 和
`run_command()` 为内部接口。

### 当前窗口控制

`pywing.get_window()` 保持稳定，稳定的 `WindowController` 方法为：

- `show`、`hide`、`close`、`focus`、`quit`
- `get_title`、`set_title`
- `get_bounds`、`set_bounds`
- `get_position`、`set_position`
- `get_size`、`set_size`
- `minimize`、`maximize`、`restore`
- `is_visible`、`is_focused`、`is_minimized`、`is_maximized`
- `set_fullscreen`、`is_fullscreen`

窗口引用使用 `None` 表示主窗口、整数表示窗口 ID、字符串表示 label。ID 是只在
本次应用运行期间有效的透明标识，不能当作原生句柄或持久化保存。

其他窗口方法，包括多窗口、显示器、运行时 theme/icon 修改、decorations、
resizable、always-on-top、center 和 min/max size，均为实验性接口。

### 插件

稳定接口：

- `Plugin.name`、`commands()`、`on_startup()`、`on_window_ready()`、
  `on_shutdown()`
- `on_startup()` 返回 `False` 时中止启动
- 插件按注册逆序执行 shutdown
- `PluginContext.base_dir` 和 `PluginContext.services`
- `dialogs`、`clipboard`、`notifications`、`single_instance` 服务
- `NotSupportedError`
- 来自 `pywing.plugins.config` 的 `PluginNotFoundError`、
  `PluginCompatibilityError`、`PluginFactoryError`
- `pywing.plugins` entry point 组和 `create(**options) -> Plugin` 工厂约定
- 内置 `clipboard`、`dialogs`、`notifications`、`single_instance` 插件

`Plugin.on_startup()` 会把 `PluginContext.services` 保存到插件上。覆盖该方法
且需要使用 `self.services` 时，必须先调用 `super().on_startup(ctx)`。
`PluginContext.app`、`PluginContext.registry`、`PluginManager`，以及
`config`、`global_shortcut` 内置插件按实际情况属于实验性或内部接口。

### Python 测试

为应用测试冻结：

- `MockRuntime` 上下文管理器
- `invoke()`、`events`、`take_events()`、`clear_events()`、`listen()`
- `InvokeError` 及异常消息

原始 IPC envelope、`replies`、`dispatch()`、`handle_message()`、
`host_factory()` 和 `mock_runtime()` 便捷别名为实验性或内部接口。

## TypeScript API

### 核心接口

`@pywing/api` 的稳定导出：

- `invoke`、`listen`、`isBridgeAvailable`、`whenBridgeReady`
- `InvokeError`
- `getCurrentWindow`
- `plugin`、`listPlugins`、`isPluginAvailable`
- `dialogs`、`clipboard`、`notifications`
- 聚合命名空间 `plugins`，其中 `globalShortcut` 成员仍为实验性
- `Point`、`Size`、`Bounds`、`Theme`、`PywingEvent`、`Unlisten`
- `Plugin`、`PluginCommands`、`PluginHandle`
- `FileFilter`、`DialogOptions`、`DirectoryOptions`、`NotificationOptions`

无打包器应用只冻结对应的全局 `window.pywing.invoke`、`listen` 和 `plugin`
核心接口。完整原始 `PywingBridge`、`WindowBridgeApi` 和 `PluginsBridgeApi`
结构为内部接口。

`listen()` 返回幂等的取消订阅函数。bridge 已存在且版本兼容时
`whenBridgeReady()` 立即完成；超时、版本不兼容或运行环境不支持时 reject。
Python 与 npm 包采用锁步发布：规范化后的包版本必须完全一致，bridge 协议版本也
必须受支持。兼容性检查会在发送第一条 bridge 命令前完成。

### 当前窗口控制

稳定的 `WindowHandle` 方法与 Python 稳定接口对应：

- `show`、`hide`、`close`、`focus`
- `getTitle`、`setTitle`
- `getBounds`、`setBounds`
- `getPosition`、`setPosition`
- `getSize`、`setSize`
- `minimize`、`maximize`、`restore`
- `isVisible`、`isFocused`、`isMinimized`、`isMaximized`
- `setFullscreen`、`isFullscreen`

`openWindow`、`listWindows`、`WindowInfo`、`OpenWindowOptions`、`Monitor`、
`Rect`、高级窗口装饰和显示器方法均为实验性。未来稳定多窗口契约前，需要先
明确完整的 handle 与目标窗口模型。

### 错误

`invoke()` 成功时返回命令结果，失败时使用 `InvokeError` reject。稳定错误结构为：

```ts
class InvokeError extends Error {
  code: string;
  details?: unknown;
}
```

稳定错误码为 `bridge_unavailable`、`command_not_found`、`invalid_arguments`、
`not_supported`、`version_mismatch`、`timeout` 和 `internal_error`。Python
traceback 是诊断信息，不是生产 API 契约，且除非 `App(debug=True)`，否则不会
出现在 IPC 回复中。`version_mismatch` 的 `details` 包含
实际和期望的包/协议版本；`timeout` 表示 bridge 未就绪，而不是版本不兼容。

### 前端 Mock

`@pywing/api/mocks` 的稳定导出：

- `mockInvoke()` 和 `uninstallMockInvoke()`
- 返回对象的 `emit()` 和 `uninstall()`
- `MockInvokeHandler`、`MockInvokeHelpers`、`MockInvokeOptions`、
  `MockInvokeHandle` 和 `shouldMockEvents`

`installMockInvoke` 和 `clearMocks` 是兼容别名，不属于稳定契约。

## CLI 与配置

稳定命令及主要选项：

- `pyw init`
- `pyw new`
- `pyw dev`
- `pyw build`
- `pyw plugin new`
- `pyw plugin list`
- `pyw doctor`

成功退出码为 0，失败为非零。文档化的 `--json` schema 保持稳定，允许新增字段。
人类可读输出不是解析接口。

稳定的 `[app]` 键：`name`、`entry`、`title`、`width`、`height`、`url`、
`bundle_id`。

稳定的 `[build]` 键：`output`、`frontend_dir`、`frontend_dist`、`dev_url`、
`before_dev_command`、`before_build_command`、`bundle`、`publisher`、`files`、
`extra_resources`、`sign`、`signing_identity`、`hardened_runtime`、
`entitlements`、`notarize`、`notarize_keychain_profile`。

稳定 bundle 值为 `dir`、`app`、`dmg`、`zip`、`installer`，实际可用性受平台
矩阵限制。`[plugins]`、`[plugins.<name>]`、`enabled` 和 `factory` 保持稳定，
其他插件配置键由插件自身契约决定。

`[app]` 下的 legacy 前端键，以及高级 fastbuild 裁剪、hooks、后置处理、产物命名
和字节码选项为实验性配置。

## 明确实验性或内部的接口

- `WindowOptions`、`TrayOptions`、`SplashOptions`、`AppWindowConfig`
- `App(close_to_tray=..., tray=..., splash=..., background=...)`
- 多窗口、高级窗口装饰、显示器和 `globalShortcut`
- 原始 `window_*` 和 `__pywing_*` 命令名
- `IpcRouter`、`AsyncRuntime`、`PluginManager`、host factory 和平台后端实现
- 顶层 `pywing` 导出的 `frontend_url` 和 `PYWING_INDEX_URL`；框架仍可使用其
  内部模块实现

## 示例

应用模板和主要 Quickstart 只使用稳定的公开 API。以下示例明确包含实验性 API：

- `examples/hello`：托盘、splash、background 和多窗口 API
- `examples/window-demo`：多窗口、高级窗口装饰、显示器和 splash
- `examples/monitor-demo`：显示器 API 和 splash
- `examples/global-shortcut-demo`：`globalShortcut`
- `examples/plugin-demo`、`examples/plugins-demo`、`examples/react-demo`、
  `examples/vue-demo`：除各自主要演示的 API 外，还使用实验性的
  splash/background 选项

这些示例继续作为对应功能的受支持演示，但其中的实验性部分不作为应用作者的
兼容性示例。

## 契约测试

`tests/test_public_api_contract.py` 和
`packages/api/test/public-api.test.mjs` 用于保护导出清单及其稳定性分类。
行为一致性由版本、配置、插件、IPC、安全和端到端等独立 Issue 完成，而不是由
本文档 Issue 单独完成。
