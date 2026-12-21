# Security

English | [中文](/zh/security)

pywing treats the WebView document and Python commands as two sides of one
trust boundary. A trusted page can call every registered command. An
untrusted page cannot load as the top-level document and cannot invoke IPC.

There is no per-command permission sandbox in 0.1.

## Trusted origins

These origins are trusted by default:

- `pywing://localhost` — packaged and local frontend assets
- `about:blank` — the internal empty document
- The loopback Vite origin, and only that origin, while `pyw dev` is running
  (`PYWING_DEV=1` / `PYWING_DEV_URL`). Loopback means `127.0.0.1`,
  `localhost`, or `::1`.

`[build].dev_url` and `PYWING_DEV_URL` must be loopback `http` or `https`.
A remote dev URL is rejected even if it is listed under `[security]`.

Top-level navigation to any other URL is cancelled, including `file:`,
`data:`, `javascript:`, and unlisted `http(s)` pages. Local HTML is served
through `pywing://localhost/`, not `file://`.

Iframe (subframe) loads are allowed. IPC is still checked against the
message source origin, so an untrusted frame cannot call Python.

## Remote content

Remote pages stay off unless you list their origin:

```toml
[security]
# Origins allowed to load as top-level documents and to use IPC.
remote_origins = ["https://app.example.com"]
```

The default list is empty. `[app].url`, `App(url=)`, and `window_open(url=)`
that resolve to an untrusted origin fail with a clear error.

A listed origin is trusted like the app frontend. Scripts on that origin can
call every registered Python command, including `quit_app`, `window_open`,
and any enabled plugin command (clipboard, dialogs, notifications,
shortcuts). List an origin only when you trust that site as much as your
own frontend.

Subresource requests (fonts, images, XHR) are not navigations. Use a Content
Security Policy on the page if you need to restrict those.

## External links and new windows

`window.open`, `target=_blank`, and other new-window requests never create
another pywing window. If the URL is `http` or `https`, pywing opens it in
the OS browser. Other schemes are cancelled.

## IPC trust boundary

```
Trusted document
  → window.pywing / chrome.webview / webkit.messageHandlers.pywing
  → host origin check
  → IpcRouter
  → registered commands
```

The host drops IPC when the source origin is missing or untrusted. The
bridge is injected only into trusted documents.

Failed commands reply `{id, ok: false, error}`. A Python `traceback` field
is included only when `App(debug=True)`. Do not parse `error` text; see
[Commands, events, and errors](/ipc).

Enabling a plugin exposes its commands to every trusted page. 0.1 does not
add plugin permissions.

## Recommended CSP

pywing does not set a host Content-Security-Policy in 0.1. Vite HMR and the
injected bridge make one default policy easy to get wrong. Add a policy on
the frontend when you ship.

Production example for a packaged `pywing://localhost` app:

```html
<meta
  http-equiv="Content-Security-Policy"
  content="default-src 'self' pywing:; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self' pywing:"
/>
```

Development needs the Vite origin and websocket:

```html
<meta
  http-equiv="Content-Security-Policy"
  content="default-src 'self' pywing: http://127.0.0.1:5173; script-src 'self' 'unsafe-inline' http://127.0.0.1:5173; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self' pywing: http://127.0.0.1:5173 ws://127.0.0.1:5173"
/>
```

The hello example loads Google Fonts as subresources. A strict CSP needs
those font origins or vendored font files.

## Logging

IPC failure logs include the command name, not argument values. Clipboard
text, dialog paths, and file contents are not written to host or plugin
logs. `pyw doctor` and notarization still redact secret-looking text.
