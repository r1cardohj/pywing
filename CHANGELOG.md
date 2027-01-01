# Changelog

## [0.2.0] - Unreleased

pywing 0.2.0 is a **native-only** release: a pure native Python desktop UI framework for **Windows and macOS**. Apps render self-drawn native UI through a C++ host (`pywing_host`) and native UI engine (`pywing_native`, Metal on macOS and DirectComposition/Win32 on Windows). `App` renders `NativeView` in pure Python.

### Breaking changes

- **`App` is native-only; WebView rendering removed:**
  - `App` now accepts `content: NativeView | None = None` (defaults to an empty `NativeView` wrapping an empty `Column`), plus `material` (`"glass"`, `"glass-clear"`, `"vibrancy"`). It no longer accepts `url=` or `registry=`, and there is no `WebView` class and no `pywing` `WebView`/`Content` export.
  - `App.run()` runs the C++ native host app runner on Windows and macOS. The legacy WebView hosts, Vite dev-server integration, and `PYWING_NATIVE_UI_WINDOW` WebView/native window switching are gone. `ui = "web"` in `pywing.toml` is rejected (`app.ui` must be `"native"`, which is also the default). Native `pyw dev` auto-restarts Python on `.py`/`.toml` changes instead of running Vite HMR.
  - `pywing.toml` removed keys: `url`, `frontend_dir`, `frontend_dist`, `dev_url`, `before_dev_command`, `before_build_command`, and `[security]` (`remote_origins` etc.). `[app].icon` is not a valid key (use `[build].icon`). Unknown keys in `[app]`/`[build]` emit warnings. `App.background_destroy_after` is still accepted on `App` for signature compatibility, but there is no WebView to destroy in the background.
- **`@command` / IPC / typed schema layer removed:**
  - Removed `pywing.command`, `pywing.middleware`, `CommandRegistry`, `IpcRouter`, `command_context` (`current_command_ctx`, `CancellationToken`, `CommandCancelledError`, `CommandContext`), `async_runtime`, `pywing.schema` (`@schema`), `pywing.typed_events` (`typed_event`, `TypedEvent`), and the `pywing` top-level exports `command`, `middleware`, `schema`, `TypedEvent`, `typed_event`. Top-level `pywing.__all__` now contains only `App`, `Binding`, `Button`, `Column`, `Element`, `For`, `Icon`, `Menu`, `MenuItem`, `NativeView`, `PointerEvent`, `Row`, `Scroll`, `Show`, `Signal`, `SplashOptions`, `Text`, `TextInput`, `Theme`, `TrayOptions`, `VirtualList`, `WindowNotFoundError`, `WindowOptions`, `emit`, `get_window`, `on`, `resources_path` (plus `__version__`).
  - Removed `pyw types` and generated TypeScript IPC clients. Removed the `@pywing/api` npm package (`packages/api`), `bridge.js`, generated `src/generated/pywing.ts` clients, `invoke` / `invokeStream`, and npm package publishing (`publish.yml` now publishes only PyPI wheels).
  - Scaffold flags `--ts` / `--js` are removed: `pyw new` and `pyw init` only generate pure Python native projects (`pywing.toml`, `src-pywing/main.py`, `.gitignore`, agent skills).
- **Pure Python event bus replaces IPC events:**
  - `pywing.events` is now an in-process, thread-safe synchronous `EventBus` (`on`, `off`, `emit`, `EventBus`, `clear`). `pywing.on(event, callback)` returns an unsubscribe callable; `pywing.emit(event, payload)` returns the number of handlers notified. This bus is for Python-to-Python notifications (such as `"global-shortcut"`, `"second-instance"`, and `"updater-event"`), not frontend-backend messaging. `pywing.listen` / `MockRuntime.listen` and JS `listen` from `@pywing/api` are gone.
- **Plugins use direct Python method calls:**
  - `pywing.plugins.base.Plugin` defines `name`, `on_startup(ctx) -> bool | None`, `on_window_ready(window_id)`, `on_shutdown()`, and `self.services` (`PluginContext` has `app`, `base_dir`, `services`). `Plugin` has **no `commands()` method** in its base contract and `PluginManager` never dispatches command tables or `ctx.registry`. Keep a plugin instance reference (or look it up in `app.plugins.plugins`) and call its Python methods directly.
  - Built-in plugins remain (`dialogs`, `clipboard`, `notifications`, `single_instance`, `global_shortcut`, `fs`, `updater`, `sqlite`) and are still configured in `pywing.toml` `[plugins]` (`name = true`, `[plugins.name]` options, or `factory = "module:function"`). Local plugins from `pyw plugin new <name>` live under `src-pywing/plugins/<name>.py` and are registered with `[plugins.<name>] factory = "plugins.<name>:create"`; `pyw plugin new <name> --package` creates pip-installable packages using the `pywing.plugins` entry-point group. `pyw plugin` subcommands are `list` and `new`.
- **Updater window is native-only:**
  - `UpdaterPlugin.open_window(auto_check=True)` opens a native `NativeView` updater window on Windows and macOS (using `UpdaterNativeController` and native Signals), with Python methods `info()`, `check()`, `download()`, `cancel_download()`, `install()`, `skip_version()`, `set_automatic_checks()`, `set_automatic_downloads()` and `"updater-event"` bus notifications. The old web updater page and `pywing://` updater URLs are removed. Signed feed publishing uses `pyw update-keygen` and `pyw update-publish`; build installers/packages with `pyw build --bundle installer|dmg|zip|app` (no updater-specific web bundle flag).
- **Custom scheme and security policy modules removed:**
  - Removed `pywing.protocol` (`protocol.py`), `pywing.security` (`security.py`), `SecurityPolicy`, and the `pywing://` custom scheme handler. Use `pywing.shell.open_external_url(url)` to open `http`, `https`, or `mailto` URLs in the OS default browser (returns `bool`, rejects other schemes).
- **Testing and automation are native-only:**
  - Removed `MockRuntime`, `InvokeError`, `mock_runtime` from `pywing.testing`, and removed `E2ESession.eval` / `E2ESession.wait_until` (and `pyw automation eval`). `pyw automation` and `E2ESession` now target native widgets via native selectors (`@e1` refs from `snapshot`, `role=...`, `text=...`, or visible label text) using `AutomationPlugin` and the native UI context.
  - `WindowController` has **no `execute_js`** and `get_window().open(...)` takes `content: NativeView | None` (no `url=`). Added native `screenshot(path)` and material control (`get_window().set_material(...)` on native host controllers).
- **Packaging, native binaries, and C++ host changes:**
  - Wheels are pure Python wheels bundling prebuilt native host and engine binaries with source-hash build stamps (`pywing_host.exe` / `pywing_native.dll` on Windows, `pywing_host` / `pywing_native.dylib` on macOS). `HostUiContext` checks protocol version and build stamps and raises `NativeUiError` on mismatches/stale binaries.
  - Added `scripts/native_prebuilt_check.py` (`verify` / `build`), `scripts/write_build_stamp.py`, `.github/workflows/native-prebuilt.yml` (strict stamp checks and optional `workflow_dispatch` commit of refreshed prebuilts), and a release-time stamp check in `publish.yml`.
  - Removed `WebView2Loader.dll`, WebView2 SDK dependencies, `pn_host_webview_*` C exports, and `--webview-smoke` from the native host. macOS native runtime uses AppKit + Metal via the C++ host and does not require pyobjc.
  - `pyw build` uses fastbuild with bundle formats `dir` (default), `app`/`dmg` (macOS only), `zip` (Windows and macOS), and `installer` (Windows only, Inno Setup 6 `ISCC.exe`). `--skip-frontend` is a compatibility no-op. `--console/--no-console` and `--no-sign` control console attachment and macOS signing/notarization.
  - `pyw doctor` checks the C++ host and native engine binaries, Python/pip/uv, build configuration, and prebuilt stamp freshness — it no longer checks WebView2 Runtime, Node/npm, or Linux GTK/WebKit packages.
- **Components and APIs:**
  - New and composite widgets live **only** in `pywing.ui` (`Card`, `Switch`, `Slider`, `Select`, `Checkbox`, `RadioGroup`, `TextField`, `Modal`, `Toast`, `Router`, `Tabs`, `Sidebar`, `SearchField`, `SegmentedControl`, `SettingRow`, `Divider`, `ProgressBar`, `Image`, `RichText`, `KeyEvent`, `ScrollEvent`, etc.) and are not re-exported at top-level `pywing`. Core primitives (`App`, `NativeView`, `Column`, `Row`, `Text`, `Button`, `TextInput`, `Signal`, `Binding`, `Show`, `For`, `VirtualList`, `Scroll`, `Theme`, `Icon`, `PointerEvent`, etc.) remain importable from `pywing`.
  - Removed WebView-era UI components and APIs such as `pywing` `Content` and HTML/JS bridge helpers. Window materials map `"glass"`/`"glass-clear"` to `NSGlassEffectView` (macOS 26+, with `NSVisualEffectView` fallback) and `"vibrancy"` to `NSVisualEffectMaterialSidebar` on macOS, and to Acrylic / low-tint Acrylic / Mica backdrop on Windows.

### Platform support: Linux unsupported

- **Linux is no longer supported.** Only Windows (`win32`) and macOS (`darwin`) have native hosts/renderers (`pywing.platforms.SUPPORTED_PLATFORMS == ("win32", "darwin")`).
- `src/pywing/platforms/linux/` is an explicit placeholder with `SUPPORTED = False` (`__init__.py`) and `UNSUPPORTED.md`; the legacy GTK/WebKitGTK host and WebView background memory suspension code are removed.
- `pyw dev` and `pyw build` exit with a Click error `pywing native UI currently supports Windows and macOS (Linux is unsupported)` on non-Windows/macOS platforms, and `App.run()` on Linux raises `NotSupportedError`.

### Migration guide from 0.1.x

1. **Upgrade pywing and clean the project scaffold.**
   - Install pywing 0.2.0 (`pip install -U pywing` or `uv add pywing@...`).
   - Delete frontend tooling from your app folder: `package.json`, `package-lock.json`, `node_modules/`, `vite.config.*`, `index.html`, `tsconfig.json`, `src/` TypeScript sources, and `src/generated/pywing.ts`. You no longer run `npm install` or `npm run dev`.
   - In `pywing.toml`, set `[app]` `ui = "native"` (or remove `ui`, since `"native"` is default) and `entry = "src-pywing/main.py"`. Delete `url`, `frontend_dir`, `frontend_dist`, `dev_url`, `before_dev_command`, `before_build_command` and `[security]` to avoid unknown-key warnings. `ui = "web"` raises a `ConfigError`.

2. **Replace `App(url=...)` with `App(content=NativeView(...))`.**

   Before (0.1.x):

   ```python
   from pywing import App

   app = App(title="Hello", url="dist/index.html", width=800, height=600)
   app.run()
   ```

   After (0.2.0):

   ```python
   from pywing import App, Column, NativeView, Text


   def build():
       return Column(Text("Hello, native!"), padding=24)


   app = App(title="Hello", content=NativeView(build), width=800, height=600)
   app.run()
   # Or simply App(title="Hello").run() — content defaults to an empty NativeView.
   ```

3. **Replace `@command` + JS `invoke()` with direct Python callbacks.**
   There is no command registry and no IPC bridge. Write plain Python functions and pass them to `Button(on_click=...)`, `Switch(on_change=...)`, `Slider(on_change=...)`, `TextInput(on_change=...)`, etc., or share them between widget callbacks and menu `action=` callables.

   Before (0.1.x Python + TypeScript):

   ```python
   # Python: src-pywing/main.py (0.1.x)
   import pywing
   from pywing import App

   @pywing.command
   def increment(current: int) -> int:
       return current + 1

   app = App(url="dist/index.html")
   app.run()
   ```

   ```ts
   // Frontend (0.1.x): import { invoke } from "@pywing/api";
   import { invoke } from "@pywing/api";
   let count = 0;
   document.querySelector("#inc")?.addEventListener("click", async () => {
     count = await invoke("increment", { current: count });
   });
   ```

   After (0.2.0 pure Python):

   ```python
   from pywing import App, Button, Column, NativeView, Signal, Text

   count = Signal(0)

   def increment() -> None:
       count.update(lambda n: n + 1)  # plain Python function; call it directly anywhere

   def build():
       return Column(
           Text(count.map(lambda n: f"Count: {n}")),
           Button("Increment", on_click=increment),
           gap=12,
           padding=24,
       )

   App(title="Counter", content=NativeView(build)).run()
   ```

4. **Replace `pyw types`, `@schema`, `TypedEvent`, and typed IPC clients.**
   - Remove `pyw types` from build scripts and CI (that subcommand no longer exists).
   - Delete `@pywing.schema` dataclasses used solely for wire serialization, `typed_event(...)`/`TypedEvent`, and `@pywing.middleware`. Use standard Python type hints, dataclasses, and functions for your own data; pass `Signal`/`Binding` or callbacks directly to widgets.
   - Remove `middleware=` or `registry=` arguments from `App(...)` (`registry` is no longer a parameter of `App`).

5. **Replace `emit` + JS `listen` (or `MockRuntime.listen`) with Python `pywing.on` / `pywing.emit`.**

   Before (0.1.x):

   ```python
   # Python side emitted events to frontend subscribers over IPC
   from pywing.events import emit
   emit("progress", {"percent": 50})
   ```

   ```ts
   // Frontend subscribed via @pywing/api
   import { listen } from "@pywing/api";
   const unlisten = await listen("progress", (event) => console.log(event.payload));
   ```

   After (0.2.0 — for Python components and plugins):

   ```python
   import pywing
   from pywing.events import off

   unsubscribe = pywing.on("progress", lambda payload: print(payload["percent"]))
   pywing.emit("progress", {"percent": 50})
   unsubscribe()  # or off("progress", handler)
   ```

   For UI updates from progress, prefer updating a `Signal` (e.g. `progress.value = 50`) bound to `Text` or `ProgressBar` rather than emitting bus events.

6. **Replace `pywing` top-level widget imports and plugin `commands()` calls.**
   - Move composite widget imports from `pywing` (or nonexistent top-level names like `Card`, `Switch`, `Slider`, `Select`) to `pywing.ui`:
     `from pywing.ui import Switch, Slider, Select, Card, Modal, Toast, Router`.
   - For plugins, replace `app.commands`/`invoke("plugin:name|method", ...)` and `plugin.commands()` lookups with direct Python method calls on plugin instances (`plugin.method(...)`), either references you passed to `App(plugins=[...])` or `next(p for p in app.plugins.plugins if p.name == "...")`. Subclass `Plugin` without overriding `commands()` and remove `ctx.registry` usage in `on_startup`.

7. **Replace `MockRuntime` tests with direct Python tests or native E2E `launch`.**

   Before (0.1.x):

   ```python
   from pywing.commands import CommandRegistry
   from pywing.testing import MockRuntime

   registry = CommandRegistry()
   registry.register("greet", lambda name: f"Hello, {name}!")

   with MockRuntime(registry) as rt:
       assert rt.invoke("greet", {"name": "Ada"}) == "Hello, Ada!"
   ```

   After (0.2.0 — unit-test plain functions directly, or drive real native UI with `launch`):

   ```python
   # Unit test: plain Python functions and plugin classes
   from my_app.greeter import GreeterPlugin

   plugin = GreeterPlugin()
   assert plugin.greet("Ada") == "Hello, Ada!"
   ```

   ```python
   # Real native UI E2E test (Windows/macOS only)
   from pywing.testing import launch

   with launch("src-pywing/main.py") as app:
       ref = app.find_ref("Enter your name", interactive=True)  # matches snapshot text/value/placeholder lines
       app.fill(ref, "Ada")  # or text=..., placeholder/label text, or @e refs
       app.click("Greet")
       app.wait_for("text=Hello, Ada", text="Hello, Ada")
   ```

   Replace `eval(...)` calls in tests with UI-level assertions (`text`, `snapshot`, `wait_for`), and replace `wait_until` with `wait_for(selector, text=...)`.

8. **Replace external links / `pywing://` URLs and updater web URLs.**
   - Replace `pywing://...` navigation or links with `open_external_url("https://...")` (`from pywing.shell import open_external_url`) for external `http`/`https`/`mailto` links. Remove `SecurityPolicy` and `[security].remote_origins` configuration.
   - In `WindowController.open(...)` pass `content=NativeView(...)`, never `url=...`. Replace `execute_js(...)` calls with direct Python method or `Signal` updates.
   - Replace updater web-page opening with `updater_plugin.open_window(auto_check=True)` (native window). Configure `[plugins.updater]` with `public_key` and `url`, run `pyw update-keygen` and `pyw update-publish`, and package installers with `pyw build --bundle installer` (Windows) or `--bundle app|dmg|zip` (macOS). Remove `pyw types` and npm publish steps from release pipelines.

9. **Drop Linux deployment targets and Node prerequisites.**
   - Build and run on Windows 10/11 or macOS 11+. On Linux, `pyw dev` and `pyw build` fail with an unsupported-platform error and `pywing.platforms.linux.SUPPORTED` is `False`.
   - Update CI jobs to `windows-latest` and `macos-latest` runners, drop `apt install ... libwebkit2gtk ...` steps, and run `python scripts/native_prebuilt_check.py verify` (and `python scripts/test_native_engine.py` / `pytest -q`) instead of Node/Vite tests. Build wheels for PyPI with `uv build`.

## Unreleased

- Native host reliability and error surfacing:
  - `pn_host_apply_sync` / `pn_host_frame_sync` on Windows and macOS now record native error status/message (retrievable via `pn_host_take_last_error`), and `HostUiContext.apply()` / `frame()` raise `NativeUiError` on engine rejections (such as unknown `NodeKind` from a mismatched binary) instead of silently leaving a blank window. Device-lost frames on normal window close remain non-fatal.
  - Added native UI protocol version handshake (`pn_ui_get_protocol_version`, `PN_UI_PROTOCOL_VERSION` / `PROTOCOL_VERSION`) plus a source-hash build stamp embedded by the native build scripts into `pywing_host` and `pywing_native` binaries. `HostUiContext` rejects mismatched or stale native binaries with explicit rebuild instructions.
  - Native Python worker failures (including `run_app` entry script top-level errors before `App.run()`) render an in-window native error panel with traceback, write full tracebacks to a log file (`.pywing-dev/worker-error.log` in dev) and stderr/stdout, and keep the window open until closed; bootstrap fallback shows a native dialog where supported.
  - `pyw dev` auto-rebuilds missing or source-stale local `pywing_host` binaries in source checkouts; `pyw doctor` reports local host and packaged prebuilt freshness. Added `scripts/native_prebuilt_check.py` (`build` / `verify`), `write_build_stamp.py`, a `native-prebuilt` CI workflow (strict stamp check, Windows/macOS fresh builds, optional commit of refreshed binaries via `workflow_dispatch`), and a release-time check in `publish.yml` rejecting stale VCS binary fallbacks.
- Fixed native updater window auto-fit on Windows/macOS applying WebView height constants to native windows (leaving large bottom whitespace); native windows now measure button row bounds after applying native state and fit client height to content plus native bottom padding.
- Window composition style is now chosen per window kind at creation time (`PYWING_NATIVE_UI_WINDOW` from `pywing.toml` `ui = "native"` / `native_host_env`, plus C++ child windows): native UI windows use `WS_EX_NOREDIRECTIONBITMAP` with the DirectComposition renderer, while WebView primary windows keep default window style and detach the native renderer's DirectComposition visual when WebView2 is created (avoiding non-client menu-bar black band artifacts on WebView and GDI redirection rectangles on native glass). Also treated `PN_E_DEVICE_LOST` during window close as non-fatal in `HostUiContext.frame()`.

## 0.1.7

- Experimental cancellable IPC, typed async streams, command context, and middleware:
  - `invoke` (raw and generated clients) accepts `{ signal }` via `InvokeOptions`;
    cancellation settles the frontend immediately and cancels Python asyncio
    tasks or cooperative `CancellationToken` work on navigation/`pagehide`,
    window close, and app shutdown across Windows, macOS, and Linux hosts.
  - Async generator `@command` functions annotated `AsyncIterator[T]`,
    `AsyncIterable[T]`, or `AsyncGenerator[T, S]` generate `AsyncIterable<T>`
    clients through `invokeStream`. Item annotations drive TypeScript types;
    emitted items use `to_wire()` without return-schema validation. Delivery is
    ordered and credit-flow-controlled (32 initial credits, at most one
    prefetched item), and early `break`, `return()`, abort, navigation, or window
    close closes the generator and cancels the backend.
  - Flask-style `current_command_ctx` exposes `window_id`, `call_id`,
    `cancellation_token` and cancellation helpers, with context propagation to
    sync worker threads. Middleware is available through `@app.middleware`,
    global `@middleware`, `registry.middleware`, and `registry.use`, with a
    once-only guarded `next_call`.
  - `mockInvoke` supports async iterables and `helpers.signal`, and new scaffolds
    include an interactive stream/cancel demo.
- Breaking: typed IPC now uses dependency-free `@schema` declarations based on
  standard dataclasses and no longer depends on or bundles Pydantic. Replace
  `BaseModel` with `@schema` and Pydantic `Field` with `dataclasses.field` (field
  `description` metadata is emitted as JSDoc). Parameters are converted into
  dataclass/schema instances at runtime; return values are serialized with
  `to_wire()` without schema validation, and `response_validation_error` is no
  longer emitted. Typed events use the same parameter conversion and
  serialization helpers. Pydantic validators and field constraints are no
  longer executed by pywing.
- Harden schema IPC conversion: pre-resolve and cache local and recursive type
  hints at `@command`/`typed_event` declaration time with explicit resolution
  errors; make unions deterministic with exact-match priorities and explicit
  ambiguity errors; support dataclass options through `@schema(...)`; align
  `init=False`, extra-key, dict-key, Enum, Literal, and `Annotated` behavior with
  codegen; support bare `dict`/`list` as `dict[str, Any]`/`list[Any]`; enforce a
  conversion depth limit of 64.
- Windows background memory mode: hiding or minimizing a window now hides its
  WebView2, requests `TrySuspend`, and selects the low memory usage target;
  showing or restoring reverses those steps while preserving page state.
  `App(background_destroy_after=seconds)` optionally destroys a background
  WebView after the delay and releases the shared environment after the last
  view is destroyed; restoring then recreates the WebView and reloads the page.
  The default `None` keeps the suspended WebView alive. Older native shims fall
  back to visibility-only background handling.
- Real-window E2E testing framework built on automation (`pywing.testing.launch`):
  - `launch(target, ...)` (also `E2ESession` / `E2ETimeoutError` exported from
    `pywing.testing`) starts an app entry script or `pywing.toml` project in an
    isolated child process and isolated `PYWING_AUTOMATION_HOME`, waits until a
    window webview executes JS, and yields an `E2ESession` with `fill`, `click`,
    `press`, `key`, `type_text`, `text`, `eval`, `snapshot`, `find_ref`,
    `screenshot`, `wait_for` (poll until element/text matches), and `wait_until`.
  - `launch(..., executable=..., manage_process=False)` can launch a built
    binary instead of a Python entry and detach without terminating the app
    (or deleting its logs/temp dir) so tests can verify self-exit and no
    residual processes; failure notes/screenshots now target the last-acted
    window. `test-results/` is git-ignored by default.
  - Host GUI smoke scripts `smoke_gui.py`, `smoke_windows.py`, and
    `smoke_events.py` are replaced by real-window E2E tests in `e2e/`
    (`pytest e2e/`; under `xvfb-run` on Linux), run by CI `gui-smoke` on
    Windows and Ubuntu. Default `pytest -q` keeps `testpaths = ["tests"]`.
  - Passing runs clean up child processes and temp discovery dirs; failing tests
    automatically attach DOM snapshot and `app.log` tail via `exc.add_note` and
    save a failure screenshot (default `test-results/`, configurable via
    `screenshots_dir`).
- Cross-platform webview `screenshot`: added macOS (WKWebView
  `takeSnapshotWithConfiguration:`) and Linux (WebKitGTK `get_snapshot`)
  implementations alongside Windows (`CapturePreview`).
- Added `text <selector>` action (`pyw automation text` and `E2ESession.text`)
  returning element text or input value without mutating the diff baseline.

## 0.1.6

- Scaffold default frontend is now strict TypeScript with typed IPC (`pyw new` and
  `pyw init` default to `--ts`; `--js` opts back into plain JavaScript):
  - TypeScript scaffolds emit `src/main.ts` calling generated `api` / `events`
    directly (no hand-written `invoke` boilerplate), `tsconfig.json` (`strict`),
    `src/vite-env.d.ts`, and a pre-generated `src/generated/pywing.ts` so the
    project typechecks immediately after `npm install`. `package.json` adds
    `typecheck` (`tsc --noEmit`) and `typescript` dev dependency in TS mode (both
    stripped for `--js`).
  - Shared Python backend template now uses `TypedDict` (`AppInfo`,
    `GreetProgressPayload`) and `typed_event("greet-progress", ...)` so both TS
    and JS frontends receive identical typed command/event payloads and
    `pyw types` works in either mode. `index.html` uses an entry placeholder
    filled per language mode, and new variant template files are added to the
    wheel force-include manifest.
- Live app automation (`pyw automation` + `automation` skill guide + `AutomationPlugin`):
  - Enabled automatically under `pyw dev` or explicitly with `PYWING_AUTOMATION=1`
    (also via `App(plugins=[AutomationPlugin()])`); `PYWING_AUTOMATION=0` forces
    it off. Packaged runs never listen unless explicitly opted in. Local-only
    `127.0.0.1` server with per-launch random token and discovery files under
    `~/.pywing/automation/<pid>.json` (`PYWING_AUTOMATION_HOME` overrides).
  - Commands: `list`, `open` (attach session), `windows`, `snapshot` (`-i`,
    `--full`, `--json`), `click`, `press`, `fill`, `key`, `type`, `eval`,
    `screenshot` (Windows WebView2 `CapturePreview`), `close`. `--session`
    remembers target instance/window; refs carry their window; `--settle`
    waits for DOM quiet and prints a compact diff since the last snapshot.
  - Cross-platform `WindowController.execute_js(script, *, window=None)`
    runs on the UI thread (returns no value; JS results travel back via
    `plugin:automation|__reply`). Page probe runs fire-and-forget JS and works
    without extra native IPC plumbing.

- Agent skills support: `pyw new` and `pyw init` install a tiny `pywing-skills`
  skill stub into `.agents/skills` (with `agents/openai.yaml`) and
  `.claude/skills` (plain copies, no symlinks). Version-matched guides ship
  inside the installed pywing package and are served by `pyw skills` /
  `pyw skills get <name>` (`development`, `testing`, and `automation` included). Existing
  projects can run `pyw skills install [dir]` to add or refresh the stub
  without touching other skills or `.claude/settings.json`.

## 0.1.5

- Fix `pyw types` failing with `unsupported command type annotation ForwardRef(...)`
  when `from __future__ import annotations` is used and a `TypedDict` (or dataclass)
  field references a sibling model in the entry module (`list[OtherModel]` etc.):
  entry module now stays registered in `sys.modules` throughout rendering,
  functions pass explicit `globalns`, and unresolved annotations raise a clear
  `TypedIpcError` instead of raw `ForwardRef` strings.

## 0.1.4

- Validate and serialize command return values from return type annotations
  (FastAPI `response_model` style, via `pywing.typed_ipc.serialize_return`):
  concrete return annotations (e.g. `-> WriteResult`, `-> list[Model]`) validate
  via cached Pydantic `TypeAdapter.validate_python` (model instances or plain
  dicts accepted, defaults filled, extra fields filtered per model config) and
  `dump_python(mode="json")` — command bodies no longer need manual
  `Model.model_validate(...)` calls. Return-type violations fail with
  `code: "response_validation_error"` (generic message without `details` in
  non-debug mode like FastAPI's 500, detailed `details.issues` in debug mode).
  Unannotated or `Any` returns skip schema validation and JSON-encode cleanly
  via `to_wire`.

- Buffer early events until page readiness across Windows, macOS, and Linux:
  - Hosts queue outbound push events (never `invoke` replies carrying an `"id"`)
    in a per-window bounded FIFO (`EarlyEventBuffer`, 200 items per window) until
    page navigation finishes loading and the bridge is re-injected, then flush
    in order; navigation start marks windows not-ready again and window close
    discards pending early events. `bridge.js` also buffers up to 500 unlistened
    push events received before `DOMContentLoaded` (excluding `close-requested`)
    and delivers them at `DOMContentLoaded`, dropping leftovers without
    listeners. After DOM ready, unlistened events still drop immediately so
    `unlisten()` semantics are unchanged. `scripts/smoke_events.py` covers
    early pre-ready sequences and runs in both Windows and Linux GUI smoke CI.
- Fix app-startup splash flashing on secondary windows and updater dialog sizing:
  - Windows and macOS hosts now apply `app.splash` only to the primary startup
    window (`primary=True`), matching Linux — previously opening a secondary
    window (e.g. the updater window) briefly flashed a large `Loading…` GDI/native
    splash with the dialog's title before WebView initialization completed.
  - The built-in updater window now opens at the compact status outer size
    (`496×187`, client ~480×148) instead of `636×480` and lets auto-fit expand to
    the release size only when release notes arrive, avoiding a large window
    flash-and-shrink on open.

## 0.1.3

- Automatic typed IPC generation in `pyw dev` and `pyw build` (Experimental):
  - Enabled by default once the target generated `.ts` file exists or when
    `[ipc].auto_generate = true` is set (`auto_generate = false` or `--no-types`
    opts out). Apps without a generated file are unaffected.
  - `pyw dev` generates at startup and before Python restarts on backend changes
    (via `run_with_reload`'s `on_python_change` hook), writing only when content
    changes to avoid Vite reload loops and logging warnings instead of crashing
    on intermediate type errors. `pyw build` regenerates before frontend build
    and fails clearly on generation/config errors unless `--no-types` is passed.
  - Shared subprocess runner and write-if-changed helpers now back both
    `pyw types` and auto-generation.

- Typed events for `pyw types` and `@pywing/api` (Experimental):
  - New `typed_event(name, payload_type)` / `TypedEvent` exported from top-level
    `pywing`. `Event.emit(payload, window=...)` and `Event.broadcast(payload)`
    validate and JSON-serialize payload through a cached Pydantic `TypeAdapter`
    before sending via `pywing.emit` (invalid payloads raise `ValidationError` in
    Python before broadcast; return `bool` like `pywing.emit`). Names reserve
    `pywing:` and built-in event names; duplicate names with different payload
    types raise `TypedIpcError`, while identical re-declarations (e.g. module
    reloads) are idempotent.
  - `pyw types` now collects project-local `typed_event` declarations and emits
    an `events` object alongside `api` with camelCase keys (e.g.
    `"export-progress"` -> `exportProgress`), `event<Payload>("...")` entries,
    declaration `#` comments as JSDoc, key-collision errors, and shared model
    type aliases with commands.
  - `@pywing/api` adds experimental `event<T>(name)` handle (`name`, `on(cb)`
    passing payload directly and returning `Unlisten`, plus `once(cb)` with
    auto-unsubscribe and cancellable `Unlisten`) built on bridge `listen`, so it
    also works with `mockInvoke`.

- Experimental typed IPC and code generation (`pyw types` and `pywing.typed_ipc`):
  - `pydantic>=2.10,<3` is now a core dependency and part of fastbuild's default
    runtime bundle set on all platforms (`RUNTIME_DEPENDENCIES`): every packaged
    app bundles `pydantic` and its dependency tree (including `pydantic_core`
    native `.pyd`), adding roughly ~8 MB uncompressed (~3–4 MB compressed in
    Inno installers).
  - New `pyw types` CLI (and `src-pywing` `[ipc].types_out` config, `--out`,
    `--check`, `--module`, `--stdout`) collects user `@command` handlers in an
    isolated subprocess and emits deterministic TypeScript model type aliases,
    `PywingCommandMap`, and camelCase client functions in `api` whose argument
    keys keep exact Python parameter names. Supported type subset: primitives,
    `list`/`dict`/`tuple`, `Union`/`Optional`, `Literal`, string/int `Enum`,
    `@dataclass`, `TypedDict`, Pydantic `BaseModel`, `Path`/`datetime`/`date`/`UUID`
    as strings, explicit `Any` as `unknown`; unsupported annotations, custom
    field aliases, `*args/**kwargs` or name collisions fail with clear errors
    instead of emitting `any`.
  - At the IPC boundary, all annotated arguments are validated and converted via
    cached Pydantic `TypeAdapter.validate_json(..., strict=True)` (strict scalar
    typing without string/bool coercion, JSON string forms restored to `Path`,
    datetime and `Enum` objects, one unified Pydantic path).
    Validation failures reject with `code: "validation_error"` and structured
    field `details.issues`, wrapped into `InvokeError` by `@pywing/api` `invoke`
    (and `Error` with `.code`/`.details` on the raw bridge). Return values pass
    through `to_wire` so `BaseModel`, dataclasses, enums, `Path`, datetime/UUID
    serialize as proper JSON instead of `default=str` repr strings.

## 0.1.2

- Add `pyw update-publish` (and `pywing.update_publish` helpers) to publish signed
  update manifests and installers to GitHub Releases atomically: local pre-flight
  checks verify Ed25519 signature, `app_id`/`channel`, filename/platform/arch
  consistency, tag/version match and installer SHA-256/size before any network
  call; uploads go into an unpublished draft release (binaries first, verified
  `update-*.json` feeds last) and only flip to published once every asset upload
  is confirmed, so `releases/latest/download/` never serves partial releases.
  Failed uploads leave a resumable draft (`--overwrite`), published releases are
  never modified, and repo/token defaults integrate with GitHub Actions and `gh`.

- Updater runtime and bundled update window (slice 2, experimental): the
  `updater` plugin now registers `info`, `check`, `download`, `cancel_download`,
  `install`, `skip_version`, `set_automatic_checks`, `set_automatic_downloads`,
  and `open_window` IPC commands, plus a typed Experimental JS `updater`
  namespace (`UPDATER_EVENT` / `updater.onEvent`) in `@pywing/api`. Updates fetch
  signed manifests over HTTPS (loopback HTTP for tests), verify Ed25519 signature
  before fields with app/channel/platform/arch pinning and PEP 440 anti-rollback,
  stream installer downloads to `.part` with SHA-256 and size verification plus
  progress/speed events and cancellation, and support skip-version and
  automatic-check/auto-download preferences. Packaged Windows Inno installs can
  self-update in place: pre-install SHA-256 recheck, an external hidden PowerShell
  helper waits for the old app process to exit, runs Inno silently with
  `CloseApplications=yes` and `/NORESTART`, and relaunches the installed launcher
  on exit code 0/3010. Includes a bundled Sparkle/mygo-style default update
  window (`openWindow` / `MenuItem(action=plugin.open_window)`): 64px icon, bold
  title + natural version message, safe text-only Markdown release notes panel,
  compact 24px buttons (Skip left, Remind Later/Install right with Escape/Enter),
  automatic-download checkbox, auto-fitted 620×440 release vs ~480×148 status
  client sizes, and localized English / Simplified Chinese strings (`language =
  "auto"` default). Signed manifests can include `notes` from `CHANGELOG.md`,
  and Windows CI `gui-smoke` runs a real two-version Inno install/upgrade/relaunch
  E2E. macOS/Linux in-place install and delta updates remain follow-up slices.

- Updater plugin foundation (slice 1, experimental): new opt-in built-in
  `updater` plugin configured under `[plugins.updater]` (`public_key`, `url`,
  `channel`, optional `version`), and `pyw update-keygen` to create Ed25519
  key pairs outside the project by default. `pyw build --bundle installer` on
  Windows now writes build metadata `app/updater-info.json` and, when a signing
  key is provided via `PYWING_UPDATE_PRIVATE_KEY` or
  `PYWING_UPDATE_PRIVATE_KEY_FILE`, a signed `update-windows-x64.json` manifest
  with SHA-256/size and domain-separated canonical JSON Ed25519 signature
  binding app id, channel, platform, and arch. Signing private keys never live
  in the shipped `pywing.toml`, and the build rejects a private key whose public
  half does not match `public_key`. `cryptography` is an optional
  `pywing[updater]` extra bundled by fastbuild only when the `updater` plugin is
  enabled. `pywing.update_manifest` provides `verify_manifest` and PEP 440
  `is_newer_version` helpers, and the plugin exposes `plugin:updater|info`.
  Runtime network check/download/install commands and the typed JS updater
  namespace arrive in the next slice.

## 0.1.1

Patch release published together as `pywing==0.1.1` and `@pywing/api@0.1.1`
(npm `latest`). Additive APIs only; 0.1.x compatibility policy applies.

- Window close interception (#58): `listen("close-requested", handler)` can cancel
  window close requests by calling `event.preventDefault()` synchronously, then
  confirm asynchronously and close via `getCurrentWindow().close({ force: true })`
  (Python: `get_window().close(force=True)`). Wired to `WM_CLOSE` on Windows,
  `windowShouldClose:` on macOS, and `delete-event` on Linux GTK; works for
  borderless programmatic close too. Without listeners, behavior is unchanged;
  `close_to_tray` still hides before interception. App-level `quit()` / Cmd+Q /
  tray Quit bypasses window close interception for now.
- Add experimental, opt-in sandboxed `fs` plugin (default off, requires
  configured `roots`, no roots means no access): `read_dir`, `exists`, `stat`,
  `read_text`, atomic `write_text` with `expected_mtime`, `mkdir`, and `delete`
  (off by default, never deletes roots), with separate `read` / `write` /
  `create_dirs` / `delete` flags. Typed `fs` helpers exported from
  `@pywing/api` under Experimental (#55).
- CI: macOS checks are non-blocking on ordinary pull requests and run when a
  PR has the `macos` label, on master pushes, or via `workflow_dispatch` (job
  skipped without allocating a runner otherwise), matching the macOS Beta tier.

- Native menus: add optional `MenuItem.accelerator` display-only hint on Windows
  and Linux GTK (Refs #57; first slice only — does not register shortcuts, and
  macOS hint rendering is deferred to a separate slice).
- Native menus: add `MenuItem.checked` initial checkmark state on Windows,
  macOS, and Linux leaf items (Refs #57).
- Context popup menus (`menu.popup` in JS / `pywing.menu.popup_menu` in Python)
  return the selected item `id` or `None`/`null` without running `action`, with
  optional CSS `x`/`y` (defaulting to cursor position). Supported on Windows,
  macOS, and Linux (Refs #57).
- Runtime menu updates: `pywing.menu.set_checked` / `set_enabled` and the
  experimental JS `menu` namespace (`menu.setChecked` / `menu.setEnabled` over
  `menu_set_checked` / `menu_set_enabled`) update window menu bar items by id
  on the UI thread (Refs #57).
- Windows WebView2 browser accelerator keys (print, browser find, native page
  reload, etc.) are now disabled by default (`WindowOptions.browser_accelerator_keys=False`)
  while `keydown` events still reach the page (#56). Debug mode keeps them
  enabled so F12 / `Ctrl+Shift+I` can still open DevTools. Set
  `app.options = replace(app.options, browser_accelerator_keys=True)` to opt back
  in. Older WebView2 runtimes without `ICoreWebView2Settings3` or older Python
  native shims without the setting export are handled non-fatally.

## 0.1.0

`0.1.0` is the first stable release of pywing 0.1. Both Python and npm
packages use version `0.1.0` and are published together. Unlike `0.1.0rc1`
(which used npm dist-tag `rc`), `@pywing/api@0.1.0` is published to npm's
**`latest`** dist-tag, so `npm install @pywing/api` now installs `0.1.0`.

From this release, stable APIs follow a compatibility policy: no removal,
renaming, required-parameter, return-shape, or incompatible default changes
within `0.1.x`. Additive APIs and new optional
parameters are allowed.

### Install from an empty directory

```bash
mkdir my-app && cd my-app
python -m pip install "pywing==0.1.0"
pyw init
npm install
pyw dev
```

The scaffold pins `@pywing/api` to `0.1.0`. For an existing frontend, run:

```bash
npm install --save-exact @pywing/api@0.1.0
```

### Changes since `0.1.0rc1`

- **Packaging dependency scan (#59):** fastbuild now limits AST import scanning
  to shipped Python files. When `[build].files` is set, only files selected by
  those patterns are scanned; without a whitelist, `tests/`/`test/` and the
  frontend `frontend_dir` are skipped. Previously `import pytest` in `tests/`
  pulled `pytest` and `pygments` into production `site-packages` (observed as
  ~41 MB vs ~34 MB in a real editor bundle).
- Documentation consolidated into a single Quickstart and a single API
  reference per language (Windows/macOS/Linux platform notes included).
- All `0.1.0rc1` framework capabilities and CI gates are carried forward. Feature additions (`fs` plugin #55, native menu enhancements #57,
  close-request interception #58) and the Windows browser-accelerator default
  change (#56) are intentionally deferred to `0.1.x` releases.

### Platform tiers and verified evidence

- **Windows — production-trial readiness:** unit tests, GUI smoke, and packaged
  IPC/plugin E2E on `windows-latest`; on the maintainer's Windows 11 machine
  (RC1 gate record, `84b8550`), `pyw doctor`, ZIP/Inno Setup builds with the
  prebuilt launcher, ZIP launch with a system-only `PATH`, Inno Setup install,
  in-place upgrade `1.0.0 → 1.1.0`, and uninstall were verified, with user data
  in `%APPDATA%` surviving upgrade and uninstall.
- **Real-world application validation:** the author built, iterated, and
  packaged [mini-VS](https://github.com/r1cardohj/mini-vs) (a Monaco code
  editor with a file tree, native menus, `dialogs`/`clipboard` plugins, Python
  file-sandbox backend, file watching, and subprocess streaming) as a separate
  project consuming only published PyPI `pywing==0.1.0rc1` and npm
  `@pywing/api@0.1.0-rc.1` packages. This exercised complex Vite bundling,
  native menus, plugin IPC, and `pyw build` end to end.
- **macOS — Beta:** relies on CI `test (macos-latest)`, `fastbuild-smoke
  (macos-latest)`, and blocking `packaged-e2e (macos-latest)`.
- **Linux — Preview:** only the combinations in the
  the declared Linux Preview matrix (Ubuntu 24.04 x86_64 on X11 with
  WebKitGTK 4.1, directory bundles; Wayland global shortcuts unsupported)
  are claimed.

### Deferred and waived release gates (explicit maintainer decision for 0.1.0)

These gates were **not** completed before tagging `0.1.0`; they are recorded
here rather than marked complete:

- **Independent external testers ([#35](https://github.com/r1cardohj/pywing/issues/35)) — waived for 0.1.0.**
  The original gate required at least two external testers to complete
  init/dev/build from an empty directory. Zero external testers had completed
  this at tag time. To ship `0.1.0` early, the maintainer replaced it for this
  release with maintainer verification plus the published-package mini-VS
  project validation above, and chose to gather broader user feedback on the
  released `0.1.0`. Post-release bug reports are welcome and tracked normally.
- **Manual macOS desktop GUI smoke — deferred for 0.1.0.** The three
  interactive scripts (`scripts/smoke_gui.py`, `smoke_events.py`,
  `smoke_windows.py`) were not run on a macOS machine with an active desktop
  session before tagging (no suitable Mac available to the maintainer; also
  deferred for RC1). macOS desktop confidence for `0.1.0` relies on CI
  packaged-app E2E, and macOS remains **Beta**.
- **macOS signing, notarization, and clean-machine validation ([#26](https://github.com/r1cardohj/pywing/issues/26)) — moved out of 0.1.0.**
  Requires Apple Developer credentials. Per #26's documented fallback, macOS
  support stays **Beta** with unsigned, unnotarized artifacts; #26 is removed
  from the `0.1.0` P0 gate.
- **Windows clean-VM boundary:** Windows packaging/installer verification was
  performed on the maintainer's Windows 11 machine (with dev tools installed),
  not a clean no-tools VM.

### Known limitations

- **Windows browser accelerator keys ([#56](https://github.com/r1cardohj/pywing/issues/56)):**
  WebView2's browser shortcuts are still enabled by default. Without page-side
  interception, `Ctrl+P` / `Ctrl+F` open browser print/find and `Ctrl+R` / `F5`
  trigger a native reload (which resets in-memory `invoke` pending promises).
  **Workaround for `0.1.0`:** intercept shortcuts on `window`/`document` in the
  capture phase with `preventDefault()` + `stopPropagation()`. Changing the
  native default via `AreBrowserAcceleratorKeysEnabled` is planned for `0.1.x`.
- **Windows signing:** launchers, native DLLs, ZIP contents, and installers are
  `NotSigned`; SmartScreen may warn on first download.
- **macOS:** Beta only — unsigned, unnotarized, and without pre-tag interactive
  desktop smoke for `0.1.0`.
- **Linux:** Preview matrix only; other distributions/architectures and native
  Wayland behavior are unverified; pure Wayland global shortcuts are unsupported.
- **IPC error shape:** as documented in the IPC reference, a failed Python
  command still rejects `invoke()` with a plain `Error` whose message is the
  backend exception text, rather than an `InvokeError` carrying every
  structured code listed in the 0.1 contract (`bridge_unavailable` and
  `timeout` do use `InvokeError`). Do not parse error message text.

## 0.1.0rc1

`0.1.0rc1` is the first release candidate for pywing 0.1. The Python package
uses PEP 440 spelling (`0.1.0rc1`); the matching frontend package uses npm
semver (`0.1.0-rc.1`) and is published with the `rc` dist-tag.

This is a prerelease, not final `0.1.0`. Pin both packages exactly. After RC1,
only release-blocking fixes are planned before the final release; the stable
API compatibility promise begins at `0.1.0`.

### Install and test from an empty directory

```bash
mkdir my-app && cd my-app
python -m pip install "pywing==0.1.0rc1"
pyw init
npm install
pyw dev
```

The scaffold pins `@pywing/api` to `0.1.0-rc.1`. For an existing frontend, run:

```bash
npm install --save-exact @pywing/api@0.1.0-rc.1
```

Do not mix the RC with `0.0.x` frontend or Python packages.

### Highlights

- A documented 0.1 public API inventory and stability contract, with lockstep
  Python/frontend version and bridge-protocol compatibility checks.
- Validated `pywing.toml` configuration, actionable `pyw doctor` diagnostics,
  and consistent plugin compatibility and failure reporting.
- Secure local-content and IPC defaults, explicit remote-content trust
  boundaries, and regression coverage for navigation and exposed commands.
- Fastbuild directory bundles with a standalone CPython runtime, dependency
  closure fixtures, extra resources, pruning controls, and Windows/macOS
  packaging formats.
- Blocking packaged-app IPC, event, plugin, persistence, and shutdown E2E
  coverage, plus declared Windows and Ubuntu GUI smoke jobs.
- Reproducible build, startup, memory, IPC, and artifact-size measurements.
- Bilingual CLI, window, IPC, plugin, packaging, troubleshooting, platform
  support, known-limitation, and framework-comparison documentation.

### Known limitations

- **Windows:** application launchers, native DLLs, ZIP contents, and installers
  are not Authenticode-signed. SmartScreen may warn. Follow the clean-machine
  checklist and record signature inspection results.
- **macOS:** remains **Beta**. Credentialed signing, notarization, Gatekeeper,
  and clean-machine release validation remain open in
  [#26](https://github.com/r1cardohj/pywing/issues/26). Unsigned or CI-built
  artifacts are not notarized releases.
- **Linux:** only the declared Preview matrix is supported. Other distributions,
  architectures, and native Wayland behavior remain unverified; pure Wayland
  global shortcuts are unsupported.
- **IPC error compatibility:** some Python command failures still reject with a
  generic frontend `Error` rather than every structured `InvokeError` code in
  the accepted contract. This is documented in the IPC reference and remains a
  pre-final compatibility fix.
- Migration notes between breaking releases remain planned.

### Release validation

Before tagging, the release merge must have green master CI and recorded
results for the manual macOS GUI smoke commands and the Windows clean-machine
checklist. Publication and at least two independent external Quickstart tests
are tracked in [#35](https://github.com/r1cardohj/pywing/issues/35).
