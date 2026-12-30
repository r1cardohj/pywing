---
name: development
description: Build and modify a pywing desktop app - project layout and pywing.toml, Python @command IPC with parameter conversion, typed events, generated TypeScript clients and event types, windows/menus/tray, built-in plugins, and security boundaries. Read before changing Python commands or the app's IPC surface.
---

# pywing app development

Confirm the app's pinned pywing version before assuming an API exists. Locate
the installed package and read its source when a signature or option is in
doubt (`uv run python -c "import pywing; print(pywing.__version__, pywing.__file__)"`,
or `.venv/bin/python` / `.venv/Scripts/python`). pywing's own source is plain
Python (plus a small Windows C++ shim under `native/`); check `src/pywing/app.py`,
`src/pywing/plugins/`, and `packages/api/src/` for ground truth.

## Project layout

A scaffolded app has:

- `pywing.toml`: app config. `[app]` (`name`, `entry = "src-pywing/main.py"`,
  `title`, `width`, `height`, `url`, and optional `ui = "web"|"native"`), `[build]` (`dev_url`,
  `before_dev_command = "npm run dev"`, `before_build_command = "npm run build"`,
  `frontend_dist = "dist-frontend"`, `bundle`, `prune_stdlib`, ...), optional
  `[plugins]` and `[ipc]` (`types_out`, `auto_generate`) and `[security]`
  (`remote_origins`).
- `src-pywing/main.py`: backend entry, started by pywing. Commands, typed
  events, `App(...)` and `app.run()`. Extra backend modules live beside it.
- `src/`: web frontend (`index.html` at project root for Vite; default
  `src/main.ts` strict TypeScript, or `src/main.js` when scaffolded with
  `pyw new ... --js` / `pyw init --js`).
- `src/generated/pywing.ts` (or `[ipc].types_out`): generated TypeScript
  `api` and `events` clients plus shared types. **Never edit this file by
  hand**; regenerate with `pyw types`.

## Python commands (@command) and return serialization

Register commands with `@command` from `pywing` (sync `def` and `async def` are
both supported; sync handlers run off the main UI thread, async handlers run
on the async runtime loop). Never block the UI thread with long sleeps or
heavy I/O in callbacks that run on it; use `async def` with `asyncio` or a
worker thread.

- Type every parameter and the return value. Use `@schema` for dataclass-based
  models. Supported parameter annotations are converted on invoke (`@schema`,
  dataclasses, `TypedDict`, unions/literals, containers, and standard scalar
  types). Scalar values are passed through rather than strictly coerced.
- Return values are serialized to JSON-compatible data and are **not**
  validated against the return annotation. Use `@schema` instances or
  dataclasses when returning structured data, and perform business validation
  explicitly in command bodies when it is required.
- Structural conversion failures become `validation_error` IPC errors; on the
  TS side `api.*` rejects with `InvokeError` (from `@pywing/api`). Unions fail on
  ambiguous structural matches; only `Any` and unannotated parameters skip
  annotation-driven conversion entirely. Local and recursive annotations are
  resolved at `@command` / `typed_event` declaration time.
- Keep command names `snake_case` in Python; the TS client exposes them in
  `camelCase` (`slow_greet` -> `api.slowGreet`, `app_info` -> `api.appInfo`).
  Parameter object keys keep the Python parameter names.

Minimal example:

```python
from pywing import command, schema

@schema
class NoteOut:
    path: str
    mtime: float

@command
async def read_note(path: str) -> NoteOut:
    ...
    return NoteOut(path=path, mtime=0.0)
```

If commands are defined in modules other than the entry file, make sure that
module is imported at startup so `@command` runs, and pass `--module pkg.mod`
(repeatable) to `pyw types` so codegen imports it too.

## Typed IPC codegen and the frontend

Scaffolded TypeScript apps have `[ipc]` auto-generation on (`pyw dev` and
`pyw build` regenerate automatically when the output file exists or
`[ipc].auto_generate = true`). After adding or changing `@command` or
`typed_event` signatures, run `pyw types` (or `pyw types --check` in CI).

In TypeScript, import from `./generated/pywing` (adjust relative path from
`src/main.ts`):

- `api.<camelCommand>(args?, { signal }?)` returns `Promise<...>` typed from the
  Python signature and return annotation (no-arg commands take `(options?)`).
- Async generator commands annotated `-> AsyncIterator[T]` (or `AsyncIterable[T]` /
  `AsyncGenerator[T, S]`) generate `api.<cmd>` returning `AsyncIterable<T>`, for
  `for await (const item of api.<cmd>(args, { signal }))`. Unannotated async
  generators are rejected by `pyw types`. `invokeStream<T>(...)` is the raw API.
- Streams are ordered and credit-based (32 initial credits, at most one backend
  item prefetched). Early `break`, `iterator.return()`, `AbortSignal`, navigation,
  and window close cancel and close the generator; clean up in `try/finally`.
- `current_command_ctx` (`window_id`, `call_id`, `cancellation_token`,
  `cancelled`, `raise_if_cancelled()`) is available during commands without a
  signature parameter. Async tasks are cancelled directly; sync worker functions
  must check the token cooperatively. Middleware uses `@app.middleware`,
  `@middleware`, or `registry.middleware` with `(next_call)` and must call
  `next_call()` at most once. For streams `next_call()` only obtains the iterator.
- `events.<camelEvent>.on(handler)` subscribes to typed events and returns an
  unsubscribe function; also exports payload types.
- Prefer the generated `api` / `events` over raw `invoke("...")` so refactors
  fail at `npm run typecheck` (`tsc --noEmit`).

Events from Python:

- Use `typed_event("my-event", MyPayloadTypedDict)` -> `MyEvent.emit({...})`
  (or `emit("my-event", payload)` from `pywing.events` for untyped cases).
  Typed events are discovered by `pyw types` and typed in `events`.
- Events emitted before a window's DOM is ready are buffered and delivered
  after the page loads (pywing >= 0.1.3); you do not need a manual ready
  handshake for early startup progress events, though buffering is bounded.

## Built-in plugins and window APIs: reuse before writing new code

Before writing a Python command that wraps OS file dialogs, clipboard,
notifications, global shortcuts, sandboxed file access, single-instance, or
auto-update, check whether a built-in plugin already provides it:

- Built-ins: `dialogs`, `clipboard`, `notifications`, `single_instance`,
  `global_shortcut`, `fs`, `updater` (plus third-party `pywing-plugin-*`
  packages). Check the app's config with `pyw plugin list`.
- Enable/configure in `pywing.toml`:
  ```toml
  [plugins]
  dialogs = true
  clipboard = true
  # [plugins.updater] ... (see updater plugin docs / pyw update-keygen --help)
  ```
  Note: `updater` needs `pywing[updater]` (`cryptography`) at build/runtime;
  `pyw doctor --json` and `pyw build` report missing requirements.
- Frontend helpers come from `@pywing/api`: `dialogs`, `clipboard`, `fs`,
  `notifications`, `globalShortcut`, `updater`, `menu`, `getCurrentWindow`,
  `openWindow`, `listWindows`. Prefer these wrappers over raw `plugin:...`
  invoke strings.
- From Python, window control goes through `from pywing import get_window`
  (the active `WindowController`: `get_window().set_title(...)`,
  `get_window().open(...)`, etc.). `App(...)` accepts `plugins=[...]` (custom
  `Plugin` instances, added alongside `[plugins]` from `pywing.toml`), `menu=`
  (`pywing.Menu` / `MenuItem`), `tray=` (`pywing.TrayOptions`), and
  `close_to_tray=True`; check `pywing/app.py` for full constructor args.

## Security and updates

- Remote URLs are blocked from calling commands unless listed under
  `[security].remote_origins`; do not add broad wildcards just to silence an
  error. Prefer loading local/bundled frontend assets (`pywing://localhost/`).
- Auto-update (`pywing.plugins.updater` + `pyw update-keygen` /
  `pyw update-publish`): releases are signed (minisign/ed25519 keypair,
  private key kept secret). Wire the updater plugin rather than downloading
  and replacing executables from a Python command.

## Everyday commands and environment triage

Run with the project's environment (`uv run ...` or `.venv`):

- `pyw dev` - Vite dev server + Python app with auto-reload on Python changes
  and HMR on frontend changes; refreshes typed IPC automatically. Projects with
  `[app] ui = "native"` skip Vite and run/restart only the native Python app.
- `npm run typecheck` - strict TypeScript check (scaffolded TS template).
- `pyw types --check` - verify `pywing.ts` matches Python `@command` / events.
- `pyw build` - builds frontend (unless `ui = "native"`) + packages via fastbuild (`[build].bundle`:
  `dir`, `zip`, `installer` on Windows, `app`/`dmg`/`zip` on macOS).
  `prune_stdlib` / `prune_pywin32` trim unused stdlib: if dynamic imports break
  the packaged app, add them to `[build].include_stdlib` or set
  `include_packages` (check `pywing/project.py` `FastBuildOptions`).
- `pyw doctor --json` - check Python, Node, WebView2 / WebKitGTK / platform
  toolchain, fastbuild cache/compiler, and produce actionable hints when the
  app window fails to start or packaging fails.
- `pyw automation` - inspect and drive a running app's DOM (snapshots, refs,
  click/fill/key, `--settle` diffs, JS eval, Windows screenshots); enabled
  automatically in `pyw dev`. Run `pyw skills get automation` for the guide.
