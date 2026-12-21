# 安全

[English](/security)

pywing 把 WebView 文档和 Python 命令视为同一条信任边界的两侧。受信任页面可以调用
每一个已注册命令。不受信任的页面不能作为顶层文档加载，也不能发起 IPC。

0.1 不提供按命令划分的权限沙箱。

## 受信任来源

默认信任以下来源：

- `pywing://localhost` — 打包后的本地前端资源
- `about:blank` — 内部空白文档
- 仅在 `pyw dev` 运行期间（`PYWING_DEV=1` / `PYWING_DEV_URL`）信任当前 Vite
  回环来源。回环指 `127.0.0.1`、`localhost` 或 `::1`。

`[build].dev_url` 与 `PYWING_DEV_URL` 必须是回环 `http` 或 `https`。即使写进
`[security]`，远程开发地址也会被拒绝。

其他顶层导航一律取消，包括 `file:`、`data:`、`javascript:` 以及未列出的
`http(s)` 页面。本地 HTML 通过 `pywing://localhost/` 提供，而不是 `file://`。

iframe（子框）加载是允许的。IPC 仍按消息来源 origin 检查，因此不受信任的
框架不能调用 Python。

## 远程内容

除非列出 origin，否则不会加载远程页面：

```toml
[security]
# 允许作为顶层文档加载并使用 IPC 的来源。
remote_origins = ["https://app.example.com"]
```

默认列表为空。`[app].url`、`App(url=)` 和 `window_open(url=)` 若解析到不受
信任的来源，会立即失败并给出明确错误。

列出的 origin 与应用前端同等信任。该来源上的脚本可以调用每一个已注册的
Python 命令，包括 `quit_app`、`window_open`，以及已启用插件的命令（剪贴板、
对话框、通知、快捷键）。只有当你像信任自己的前端一样信任该站点时，才应把它
加入列表。

字体、图片、XHR 等子资源请求不属于导航。如需限制它们，请在页面上设置
Content Security Policy。

## 外部链接与新窗口

`window.open`、`target=_blank` 以及其他新窗口请求都不会再创建一个 pywing
窗口。若 URL 是 `http` 或 `https`，pywing 会用系统浏览器打开。其他 scheme
会被取消。

## IPC 信任边界

```
受信任文档
  → window.pywing / chrome.webview / webkit.messageHandlers.pywing
  → 宿主 origin 检查
  → IpcRouter
  → 已注册命令
```

来源缺失或不受信任时，宿主会丢弃 IPC。桥接脚本只会注入受信任文档。

命令失败时回复 `{id, ok: false, error}`。仅当 `App(debug=True)` 时才会附带
Python `traceback` 字段。不要解析 `error` 文本；见
[命令、事件与错误](/zh/ipc)。

启用插件后，其命令对每一个受信任页面可见。0.1 不提供插件权限。

## 建议的 CSP

0.1 不会在宿主侧强制 Content-Security-Policy。Vite HMR 与注入的桥接脚本
让单一默认策略很容易写错。发布时请在前端自行添加策略。

打包后的 `pywing://localhost` 应用可参考：

```html
<meta
  http-equiv="Content-Security-Policy"
  content="default-src 'self' pywing:; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self' pywing:"
/>
```

开发环境需要 Vite 来源和 websocket：

```html
<meta
  http-equiv="Content-Security-Policy"
  content="default-src 'self' pywing: http://127.0.0.1:5173; script-src 'self' 'unsafe-inline' http://127.0.0.1:5173; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self' pywing: http://127.0.0.1:5173 ws://127.0.0.1:5173"
/>
```

hello 示例把 Google Fonts 当作子资源加载。严格 CSP 需要这些字体来源，或改为
内置字体文件。

## 日志

IPC 失败日志只记录命令名，不记录参数值。宿主和插件日志不会写入剪贴板文本、
对话框路径或文件内容。`pyw doctor` 与公证流程仍会隐去看起来像密钥的文本。
