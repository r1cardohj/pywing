(() => {
  if (window.pywing) {
    return;
  }

  const pending = new Map();
  const streams = new Map();
  const STREAM_CREDITS = 32;
  const SELF_WINDOW = "__self__";
  // Events delivered before the document DOM is ready (with no listener yet).
  // Flushed in order on DOMContentLoaded (after module scripts run); leftovers
  // with no listeners by then are dropped, matching post-ready emit semantics.
  const earlyEventBacklog = [];
  const MAX_EARLY_EVENT_BACKLOG = 500;
  let pageDomReady = true;
  // event name -> Set of subscriber callbacks
  const listeners = new Map();
  const runtime = Object.freeze({
    pywingVersion: "__PYWING_VERSION__",
    protocolVersion: __PYWING_PROTOCOL_VERSION__,
  });

  function makeInvokeError(message) {
    const error = new Error(message.error || "command failed");
    if (typeof message.code === "string" && message.code) {
      error.name = "InvokeError";
      error.code = message.code;
    }
    if (message.details !== undefined) {
      error.details = message.details;
    }
    return error;
  }

  function abortReason(signal) {
    if (signal && signal.reason !== undefined) {
      return signal.reason;
    }
    const error = new Error("command cancelled");
    error.name = "AbortError";
    error.code = "cancelled";
    return error;
  }

  function postControl(type, id, extra = {}) {
    if (postNative) {
      postNative(JSON.stringify({ type, id, ...extra }));
    }
  }

  function settle(message) {
    const entry = pending.get(message.id);
    if (!entry) {
      return;
    }
    pending.delete(message.id);
    if (entry.signal && entry.onAbort) {
      entry.signal.removeEventListener("abort", entry.onAbort);
    }
    if (message.ok) {
      entry.resolve(message.result);
    } else {
      entry.reject(makeInvokeError(message));
    }
  }

  function settleStreamError(state, message) {
    state.fail(makeInvokeError(message));
  }

  function receiveStream(message) {
    const state = streams.get(message.id);
    if (!state) {
      return;
    }
    if (message.event === "next") {
      state.push(message.value);
    } else if (message.event === "end") {
      state.end();
    } else if (message.event === "error") {
      settleStreamError(state, message);
    }
  }

  function deliverToHandlers(message) {
    const handlers = listeners.get(message.event);
    if (!handlers) {
      return;
    }
    const event = { event: message.event, payload: message.payload };
    for (const handler of Array.from(handlers)) {
      try {
        handler(event);
      } catch (err) {
        // One bad subscriber must not silence the others.
        console.error(`pywing listener for "${message.event}" failed`, err);
      }
    }
  }

  function flushEarlyEvents() {
    pageDomReady = true;
    if (earlyEventBacklog.length === 0) {
      return;
    }
    const pendingEvents = earlyEventBacklog.splice(0, earlyEventBacklog.length);
    for (const message of pendingEvents) {
      deliverToHandlers(message);
    }
  }

  if (typeof document !== "undefined" && typeof document.addEventListener === "function") {
    if (document.readyState === "loading") {
      pageDomReady = false;
      document.addEventListener("DOMContentLoaded", flushEarlyEvents, { once: true });
    }
  }

  function publish(message) {
    const handlers = listeners.get(message.event);
    if (!handlers || handlers.size === 0) {
      if (!pageDomReady && message.event !== "close-requested") {
        earlyEventBacklog.push(message);
        while (earlyEventBacklog.length > MAX_EARLY_EVENT_BACKLOG) {
          earlyEventBacklog.shift();
        }
      }
      return;
    }
    deliverToHandlers(message);
  }

  function setCloseInterception(enabled) {
    invoke("window_set_close_interception", {
      window: SELF_WINDOW,
      enabled: Boolean(enabled),
    }).catch((err) => {
      console.error("pywing close interception setup failed", err);
    });
  }

  function dispatchCloseRequested(payload) {
    let defaultPrevented = false;
    const event = {
      event: "close-requested",
      payload: {
        windowId: payload.windowId,
        label: payload.label ?? "",
      },
      get defaultPrevented() {
        return defaultPrevented;
      },
      preventDefault() {
        defaultPrevented = true;
      },
    };
    const handlers = listeners.get("close-requested") || new Set();
    for (const handler of Array.from(handlers)) {
      try {
        handler(event);
      } catch (err) {
        console.error('pywing listener for "close-requested" failed', err);
      }
    }
    invoke("window_close_decision", {
      window: SELF_WINDOW,
      request_id: payload.requestId,
      allow: !defaultPrevented,
    }).catch((err) => {
      console.error("pywing close decision failed", err);
    });
  }

  const webview2 = window.chrome && window.chrome.webview;
  const wkMessageHandler =
    window.webkit &&
    window.webkit.messageHandlers &&
    window.webkit.messageHandlers.pywing;
  const postNative = webview2
    ? (message) => webview2.postMessage(message)
    : wkMessageHandler
      ? (message) => wkMessageHandler.postMessage(message)
      : null;

  function receive(data) {
    if (typeof data === "string") {
      try {
        data = JSON.parse(data);
      } catch (_) {
        return;
      }
    }
    if (!data) {
      return;
    }
    if (data.type === "pywing.stream") {
      receiveStream(data);
    } else if (data.id !== undefined) {
      settle(data);
    } else if (
      data.event === "close-requested" &&
      data.payload &&
      data.payload.requestId
    ) {
      dispatchCloseRequested(data.payload);
    } else if (typeof data.event === "string") {
      publish(data);
    }
  }

  // Native hosts can deliver replies/events without depending on a browser event.
  window.__pywingReceive = receive;
  if (webview2) {
    webview2.addEventListener("message", (event) => receive(event.data));
  }

  // const unlisten = pywing.listen("progress", ({ payload }) => { ... });
  // Returns an idempotent unsubscribe function (awaiting it also works).
  function listen(event, handler) {
    if (typeof event !== "string" || !event) {
      throw new TypeError("event name must be a non-empty string");
    }
    if (typeof handler !== "function") {
      throw new TypeError("listener must be a function");
    }
    let handlers = listeners.get(event);
    if (!handlers) {
      handlers = new Set();
      listeners.set(event, handlers);
    }
    handlers.add(handler);
    if (event === "close-requested" && handlers.size === 1) {
      setCloseInterception(true);
    }
    let active = true;
    return () => {
      if (!active) {
        return;
      }
      active = false;
      handlers.delete(handler);
      if (handlers.size === 0) {
        listeners.delete(event);
        if (event === "close-requested") {
          setCloseInterception(false);
        }
      }
    };
  }

  function nextId() {
    return (
      (crypto.randomUUID && crypto.randomUUID()) ||
      `id-${Date.now()}-${Math.random().toString(16).slice(2)}`
    );
  }

  function invoke(cmd, args = {}, options = {}) {
    const signal = options && typeof options === "object" ? options.signal : undefined;
    if (signal && signal.aborted) {
      return Promise.reject(abortReason(signal));
    }
    return new Promise((resolve, reject) => {
      if (!postNative) {
        reject(new Error("pywing native bridge is not available"));
        return;
      }
      const id = nextId();
      let onAbort = null;
      if (signal && typeof signal.addEventListener === "function") {
        onAbort = () => {
          if (!pending.has(id)) {
            return;
          }
          pending.delete(id);
          postControl("pywing.cancel", id);
          reject(abortReason(signal));
        };
        signal.addEventListener("abort", onAbort, { once: true });
      }
      pending.set(id, { resolve, reject, signal, onAbort });
      postNative(JSON.stringify({ id, cmd, args: args || {} }));
    });
  }

  function invokeStream(cmd, args = {}, options = {}) {
    const signal = options && typeof options === "object" ? options.signal : undefined;
    const id = nextId();
    const values = [];
    const waiters = [];
    let ended = false;
    let stopped = false;
    let failure = null;
    let onAbort = null;
    let streamSent = false;

    function removeSignalListener() {
      if (signal && onAbort && typeof signal.removeEventListener === "function") {
        signal.removeEventListener("abort", onAbort);
      }
      onAbort = null;
    }

    function cleanupIfDone() {
      if (failure || (ended && values.length === 0) || stopped) {
        streams.delete(id);
        removeSignalListener();
      }
    }

    function flushDone() {
      if (failure) {
        for (const waiter of waiters.splice(0)) {
          waiter.reject(failure);
        }
      } else if (stopped) {
        for (const waiter of waiters.splice(0)) {
          waiter.resolve({ value: undefined, done: true });
        }
      } else if (ended && values.length === 0) {
        for (const waiter of waiters.splice(0)) {
          waiter.resolve({ value: undefined, done: true });
        }
      }
    }

    const state = {
      push(value) {
        if (stopped || failure || ended) return;
        const waiter = waiters.shift();
        if (waiter) {
          waiter.resolve({ value, done: false });
          postControl("pywing.stream.credit", id, { count: 1 });
        } else {
          values.push(value);
        }
      },
      end() {
        if (stopped || failure || ended) return;
        ended = true;
        flushDone();
        cleanupIfDone();
      },
      fail(error) {
        if (stopped || failure) return;
        failure = error || new Error("stream failed");
        values.length = 0;
        ended = true;
        flushDone();
        cleanupIfDone();
      },
    };

    function stop(silent) {
      if (stopped || failure) return;
      stopped = true;
      values.length = 0;
      if (!silent) {
        postControl("pywing.cancel", id);
      }
      flushDone();
      cleanupIfDone();
    }

    const iterator = {
      next() {
        if (values.length > 0) {
          const value = values.shift();
          postControl("pywing.stream.credit", id, { count: 1 });
          cleanupIfDone();
          return Promise.resolve({ value, done: false });
        }
        if (failure) return Promise.reject(failure);
        if (ended || stopped) return Promise.resolve({ value: undefined, done: true });
        return new Promise((resolve, reject) => {
          waiters.push({ resolve, reject });
        });
      },
      return() {
        stop(false);
        return Promise.resolve({ value: undefined, done: true });
      },
      [Symbol.asyncIterator]() {
        return this;
      },
    };

    function start() {
      if (signal && signal.aborted) {
        failure = abortReason(signal);
        return;
      }
      if (!postNative) {
        failure = new Error("pywing native bridge is not available");
        return;
      }
      if (signal && typeof signal.addEventListener === "function") {
        onAbort = () => {
          const reason = abortReason(signal);
          state.fail(reason);
          if (!stopped) postControl("pywing.cancel", id);
          stopped = true;
          cleanupIfDone();
        };
        signal.addEventListener("abort", onAbort, { once: true });
      }
      streams.set(id, state);
      streamSent = true;
      postNative(
        JSON.stringify({
          id,
          cmd,
          args: args || {},
          stream: true,
          stream_credits: STREAM_CREDITS,
        })
      );
    }

    start();
    if (!streamSent) {
      failure = failure || new Error("stream failed to start");
      if (failure.name !== "AbortError" && !(signal && signal.aborted)) {
        streams.delete(id);
      }
    }
    return iterator;
  }

  function cancelAllOnPageExit() {
    const reason = new Error("page is navigating away");
    reason.name = "AbortError";
    reason.code = "cancelled";
    for (const [id, entry] of Array.from(pending.entries())) {
      pending.delete(id);
      if (entry.signal && entry.onAbort) {
        entry.signal.removeEventListener("abort", entry.onAbort);
      }
      entry.reject(reason);
      postControl("pywing.cancel", id);
    }
    for (const [id, state] of Array.from(streams.entries())) {
      postControl("pywing.cancel", id);
      state.fail(reason);
    }
  }

  if (typeof window.addEventListener === "function") {
    window.addEventListener("pagehide", cancelAllOnPageExit);
  }

  // The host swaps this sentinel for the calling window's id, so
  // pywing.window.* always controls the window that sent the call.
  function windowCall(method, args = {}) {
    return invoke(`window_${method}`, { ...(args || {}), window: SELF_WINDOW });
  }

  function compact(values) {
    const result = {};
    for (const [key, value] of Object.entries(values)) {
      if (value !== undefined && value !== null) {
        result[key] = value;
      }
    }
    return result;
  }

  function sizeArgs(width, height) {
    if (width && typeof width === "object") {
      return compact({ width: width.width, height: width.height });
    }
    return compact({ width, height });
  }

  function positionArgs(x, y) {
    if (x && typeof x === "object") {
      return compact({ x: x.x, y: x.y });
    }
    return compact({ x, y });
  }

  function positionResult(result) {
    return { x: result.x, y: result.y };
  }

  function sizeResult(result) {
    return { width: result.width, height: result.height };
  }

  // Monitor objects follow Tauri's JS shape: camelCase workArea/scaleFactor.
  function monitorResult(result) {
    if (!result) {
      return null;
    }
    return {
      name: result.name ?? null,
      position: { x: result.position.x, y: result.position.y },
      size: { width: result.size.width, height: result.size.height },
      workArea: {
        position: {
          x: result.work_area.position.x,
          y: result.work_area.position.y,
        },
        size: {
          width: result.work_area.size.width,
          height: result.work_area.size.height,
        },
      },
      scaleFactor: result.scale_factor,
    };
  }

  const windowApi = {
    show: () => windowCall("show").then(() => undefined),
    hide: () => windowCall("hide").then(() => undefined),
    close: (options = {}) =>
      windowCall("close", {
        force: Boolean(
          options && typeof options === "object" && options.force
        ),
      }).then(() => undefined),
    focus: () => windowCall("focus").then(() => undefined),
    open: (options = {}) =>
      invoke("window_open", options && typeof options === "object" ? options : {}),
    list: () => invoke("window_list", {}),
    getInfo: () => windowCall("get_info"),
    getLabel: () => windowCall("get_label"),
    getTitle: () => windowCall("get_title"),
    setTitle: (title) => windowCall("set_title", { title }).then(() => undefined),
    getBounds: () => windowCall("get_bounds").then(positionSizeResult),
    setBounds: (bounds = {}) =>
      windowCall(
        "set_bounds",
        compact({
          x: bounds.x,
          y: bounds.y,
          width: bounds.width,
          height: bounds.height,
        })
      ).then(() => undefined),
    getPosition: () => windowCall("get_position").then(positionResult),
    setPosition: (x, y) =>
      windowCall("set_position", positionArgs(x, y)).then(() => undefined),
    getSize: () => windowCall("get_size").then(sizeResult),
    setSize: (width, height) =>
      windowCall("set_size", sizeArgs(width, height)).then(() => undefined),
    center: () => windowCall("center").then(() => undefined),
    setMinSize: (width, height) =>
      windowCall("set_min_size", sizeArgs(width, height)).then(() => undefined),
    setMaxSize: (width, height) =>
      windowCall("set_max_size", sizeArgs(width, height)).then(() => undefined),
    getMinSize: () => windowCall("get_min_size").then(sizeResult),
    getMaxSize: () => windowCall("get_max_size").then(sizeResult),
    minimize: () => windowCall("minimize").then(() => undefined),
    maximize: () => windowCall("maximize").then(() => undefined),
    restore: () => windowCall("restore").then(() => undefined),
    isMinimized: () => windowCall("is_minimized"),
    isMaximized: () => windowCall("is_maximized"),
    setFullscreen: (fullscreen) =>
      windowCall("set_fullscreen", { fullscreen: Boolean(fullscreen) }).then(
        () => undefined
      ),
    isFullscreen: () => windowCall("is_fullscreen"),
    setDecorations: (decorations) =>
      windowCall("set_decorations", { decorations: Boolean(decorations) }).then(
        () => undefined
      ),
    hasDecorations: () => windowCall("has_decorations"),
    setResizable: (resizable) =>
      windowCall("set_resizable", { resizable: Boolean(resizable) }).then(
        () => undefined
      ),
    isResizable: () => windowCall("is_resizable"),
    setAlwaysOnTop: (alwaysOnTop) =>
      windowCall("set_always_on_top", {
        always_on_top: Boolean(alwaysOnTop),
      }).then(() => undefined),
    isAlwaysOnTop: () => windowCall("is_always_on_top"),
    setTheme: (theme) =>
      windowCall("set_theme", { theme }).then(() => undefined),
    getTheme: () => windowCall("get_theme"),
    setIcon: (icon) =>
      windowCall("set_icon", compact({ icon })).then(() => undefined),
    isFocused: () => windowCall("is_focused"),
    isVisible: () => windowCall("is_visible"),
    currentMonitor: () =>
      windowCall("current_monitor").then(monitorResult),
    primaryMonitor: () =>
      invoke("window_primary_monitor", {}).then(monitorResult),
    availableMonitors: () =>
      invoke("window_available_monitors", {}).then((monitors) =>
        (monitors || []).map(monitorResult)
      ),
  };

  function pluginCall(name, command, args = {}, { withWindow = false } = {}) {
    const payload = { ...(args || {}) };
    if (withWindow) {
      payload.window = SELF_WINDOW;
    }
    return invoke(`plugin:${name}|${command}`, payload);
  }

  function dialogOptions(options = {}) {
    const opts = options && typeof options === "object" ? options : {};
    return compact({
      title: opts.title,
      default_path: opts.defaultPath ?? opts.default_path,
      filters: opts.filters,
    });
  }

  function directoryOptions(options = {}) {
    const opts = options && typeof options === "object" ? options : {};
    return compact({
      title: opts.title,
      default_path: opts.defaultPath ?? opts.default_path,
    });
  }

  async function listPlugins() {
    const names = await invoke("__pywing_plugins", {});
    return Array.isArray(names) ? names.map(String) : [];
  }

  function shortcutList(value) {
    if (typeof value === "string") {
      const shortcut = value.trim();
      if (!shortcut) {
        throw new TypeError("shortcut must be a non-empty string");
      }
      return [shortcut];
    }
    if (Array.isArray(value)) {
      if (!value.length) {
        throw new TypeError("shortcut list must not be empty");
      }
      return value.map((item) => {
        if (typeof item !== "string" || !item.trim()) {
          throw new TypeError("each shortcut must be a non-empty string");
        }
        return item.trim();
      });
    }
    throw new TypeError("shortcut must be a string or an array of strings");
  }

  function singleShortcut(value) {
    if (typeof value !== "string" || !value.trim()) {
      throw new TypeError("shortcut must be a non-empty string");
    }
    return value.trim();
  }

  const shortcutUnsubscribers = new Map();

  async function registerGlobalShortcuts(shortcuts, handler) {
    if (typeof handler !== "function") {
      throw new TypeError("shortcut handler must be a function");
    }
    for (const shortcut of shortcutList(shortcuts)) {
      const off = listen("global-shortcut", (event) => {
        const payload = event && event.payload;
        if (payload && payload.shortcut === shortcut) {
          handler(payload);
        }
      });
      try {
        await pluginCall("global_shortcut", "register", {
          accelerator: shortcut,
        });
      } catch (err) {
        off();
        throw err;
      }
      const previous = shortcutUnsubscribers.get(shortcut);
      if (previous) {
        previous();
      }
      shortcutUnsubscribers.set(shortcut, off);
    }
  }

  async function unregisterGlobalShortcuts(shortcuts) {
    for (const shortcut of shortcutList(shortcuts)) {
      const off = shortcutUnsubscribers.get(shortcut);
      if (off) {
        off();
        shortcutUnsubscribers.delete(shortcut);
      }
      await pluginCall("global_shortcut", "unregister", {
        accelerator: shortcut,
      });
    }
  }

  async function unregisterAllGlobalShortcuts() {
    for (const off of shortcutUnsubscribers.values()) {
      off();
    }
    shortcutUnsubscribers.clear();
    await pluginCall("global_shortcut", "unregister_all", {});
  }

  async function isGlobalShortcutRegistered(shortcut) {
    return Boolean(
      await pluginCall("global_shortcut", "is_registered", {
        accelerator: singleShortcut(shortcut),
      })
    );
  }

  const pluginsApi = {
    list: () => listPlugins(),
    isAvailable: async (name) => (await listPlugins()).includes(String(name)),
    dialogs: {
      openFile: (options) =>
        pluginCall("dialogs", "open_file", dialogOptions(options), {
          withWindow: true,
        }),
      openFiles: (options) =>
        pluginCall("dialogs", "open_files", dialogOptions(options), {
          withWindow: true,
        }),
      saveFile: (options) =>
        pluginCall("dialogs", "save_file", dialogOptions(options), {
          withWindow: true,
        }),
      pickDirectory: (options) =>
        pluginCall("dialogs", "pick_directory", directoryOptions(options), {
          withWindow: true,
        }),
    },
    clipboard: {
      readText: () => pluginCall("clipboard", "read_text"),
      writeText: (text) =>
        pluginCall("clipboard", "write_text", { text }).then(() => undefined),
    },
    notifications: {
      send: (options = {}) => {
        const opts = typeof options === "string" ? { title: options } : options || {};
        return pluginCall(
          "notifications",
          "send",
          compact({ title: opts.title, body: opts.body })
        ).then(() => undefined);
      },
    },
    globalShortcut: {
      register: (shortcuts, handler) =>
        registerGlobalShortcuts(shortcuts, handler),
      unregister: (shortcuts) => unregisterGlobalShortcuts(shortcuts),
      unregisterAll: () => unregisterAllGlobalShortcuts(),
      isRegistered: (shortcut) => isGlobalShortcutRegistered(shortcut),
    },
  };

  // const myPlugin = pywing.plugin("my_plugin");
  // await myPlugin.ping({ value: "hi" });  // -> plugin:my_plugin|ping
  function pluginProxy(name) {
    if (typeof name !== "string" || !name) {
      throw new TypeError("plugin name must be a non-empty string");
    }
    return new Proxy(
      {
        isAvailable: () =>
          listPlugins().then((names) => names.includes(name)),
      },
      {
        get(target, prop, receiver) {
          if (prop in target) {
            return Reflect.get(target, prop, receiver);
          }
          if (typeof prop === "symbol" || prop === "then") {
            return undefined;
          }
          return (args = {}) =>
            invoke(`plugin:${name}|${String(prop)}`, args ?? {});
        },
      }
    );
  }

  function positionSizeResult(result) {
    return {
      x: result.x,
      y: result.y,
      width: result.width,
      height: result.height,
    };
  }

  // await pywing.greet({ name: "world" })
  // await pywing.invoke("greet", { name: "world" })
  // await pywing.window.setTitle("Settings")
  // await pywing.plugins.dialogs.openFile({ title: "Pick a file" })
  window.pywing = new Proxy(
    { invoke, invokeStream, listen, window: windowApi, plugins: pluginsApi, plugin: pluginProxy, runtime },
    {
      get(target, prop, receiver) {
        if (prop in target) {
          return Reflect.get(target, prop, receiver);
        }
        if (typeof prop === "symbol") {
          return undefined;
        }
        return (args) => invoke(String(prop), args ?? {});
      },
    }
  );

  window.dispatchEvent(new Event("pywing-ready"));
})();
