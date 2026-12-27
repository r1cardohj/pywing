/**
 * Frontend mock helpers that stand in for the pywing desktop bridge.
 *
 * In a plain Node/browser test (or Vite preview without the shell), there is no
 * `window.pywing`. These helpers install a fake bridge so app code can call
 * {@linkcode invoke} / {@linkcode listen} — and simulate streamed events —
 * without starting the desktop shell or Python backend.
 *
 * Prefer {@linkcode mockInvoke} in tests; call {@linkcode uninstallMockInvoke}
 * (or {@linkcode clearMocks}) in `afterEach` when the runner reuses `window`.
 *
 * @module
 */

import type {
  Bounds,
  DialogOptions,
  DirectoryOptions,
  InvokeOptions,
  Monitor,
  NotificationOptions,
  OpenWindowOptions,
  Plugin,
  PluginCommands,
  Point,
  PywingBridge,
  PywingEvent,
  ShortcutHandler,
  Size,
  Theme,
  Unlisten,
  WindowBridgeApi,
  WindowInfo,
} from "./types.js";
import { BRIDGE_PROTOCOL_VERSION, PYWING_API_VERSION } from "./version.js";

export type MockInvokeHandler = (
  cmd: string,
  args: Record<string, unknown> | undefined,
  helpers: MockInvokeHelpers
) => unknown | Promise<unknown>;

export interface MockInvokeHelpers {
  /** Push an event to current `listen` subscribers (for stream-style commands). */
  emit(event: string, payload?: unknown): void;
  /** Cancellation signal for the current invoke or stream invocation. */
  signal?: AbortSignal;
}

export interface MockInvokeOptions {
  /**
   * When true (default), install a working `listen` + `emit` so streamed
   * backend events can be simulated from the invoke handler or via the
   * returned handle.
   */
  shouldMockEvents?: boolean;
}

export interface MockInvokeHandle {
  /** Emit an event to subscribed listeners. */
  emit(event: string, payload?: unknown): void;
  /** Remove the mock bridge installed by this call. */
  uninstall(): void;
}

const SELF_WINDOW = "__self__";

type HostWindow = {
  pywing?: PywingBridge;
  addEventListener?: (
    type: string,
    listener: EventListenerOrEventListenerObject,
    options?: boolean | AddEventListenerOptions
  ) => void;
  removeEventListener?: (
    type: string,
    listener: EventListenerOrEventListenerObject,
    options?: boolean | EventListenerOptions
  ) => void;
  dispatchEvent?: (event: Event) => boolean;
};

let activeUninstall: (() => void) | undefined;

function hostWindow(): HostWindow {
  const global = globalThis as { window?: HostWindow };
  if (!global.window || typeof global.window !== "object") {
    global.window = {} as HostWindow;
  }
  return global.window;
}

function compact(values: Record<string, unknown>): Record<string, unknown> {
  const result: Record<string, unknown> = {};
  for (const [key, value] of Object.entries(values)) {
    if (value !== undefined && value !== null) {
      result[key] = value;
    }
  }
  return result;
}

function sizeArgs(
  width: Size | number,
  height?: number
): Record<string, unknown> {
  if (typeof width === "object" && width !== null) {
    return compact({ width: width.width, height: width.height });
  }
  return compact({ width, height });
}

function positionArgs(
  x: Point | number,
  y?: number
): Record<string, unknown> {
  if (typeof x === "object" && x !== null) {
    return compact({ x: x.x, y: x.y });
  }
  return compact({ x, y });
}

function dialogArgs(options?: DialogOptions): Record<string, unknown> {
  const opts = options ?? {};
  return compact({
    title: opts.title,
    default_path: opts.defaultPath,
    filters: opts.filters,
  });
}

function directoryArgs(options?: DirectoryOptions): Record<string, unknown> {
  const opts = options ?? {};
  return compact({
    title: opts.title,
    default_path: opts.defaultPath,
  });
}

function createEventBus(): {
  listen<T>(event: string, handler: (event: PywingEvent<T>) => void): Unlisten;
  emit(event: string, payload?: unknown): void;
  clear(): void;
} {
  const listeners = new Map<string, Set<(event: PywingEvent) => void>>();

  return {
    listen<T>(event: string, handler: (event: PywingEvent<T>) => void): Unlisten {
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
      const wrapped = handler as (event: PywingEvent) => void;
      handlers.add(wrapped);
      let active = true;
      return () => {
        if (!active) {
          return;
        }
        active = false;
        handlers!.delete(wrapped);
        if (handlers!.size === 0) {
          listeners.delete(event);
        }
      };
    },
    emit(event: string, payload?: unknown): void {
      if (typeof event !== "string" || !event) {
        throw new TypeError("event name must be a non-empty string");
      }
      const handlers = listeners.get(event);
      if (!handlers) {
        return;
      }
      const message: PywingEvent = { event, payload };
      for (const handler of Array.from(handlers)) {
        try {
          handler(message);
        } catch (err) {
          console.error(`pywing mock listener for "${event}" failed`, err);
        }
      }
    },
    clear(): void {
      listeners.clear();
    },
  };
}

function buildWindowApi(
  invoke: PywingBridge["invoke"]
): WindowBridgeApi {
  const windowCall = (method: string, args: Record<string, unknown> = {}) =>
    invoke(`window_${method}`, { ...args, window: SELF_WINDOW });

  return {
    show: () => windowCall("show").then(() => undefined),
    hide: () => windowCall("hide").then(() => undefined),
    close: (options?: { force?: boolean }) =>
      windowCall("close", { force: Boolean(options?.force) }).then(
        () => undefined
      ),
    focus: () => windowCall("focus").then(() => undefined),
    open: (options?: OpenWindowOptions) =>
      invoke(
        "window_open",
        options && typeof options === "object" ? (options as Record<string, unknown>) : {}
      ),
    list: () => invoke<WindowInfo[]>("window_list", {}),
    getInfo: () => windowCall("get_info") as Promise<WindowInfo>,
    getLabel: () => windowCall("get_label") as Promise<string>,
    getTitle: () => windowCall("get_title") as Promise<string>,
    setTitle: (title: string) =>
      windowCall("set_title", { title }).then(() => undefined),
    getBounds: () => windowCall("get_bounds") as Promise<Bounds>,
    setBounds: (bounds: Partial<Bounds> = {}) =>
      windowCall(
        "set_bounds",
        compact({
          x: bounds.x,
          y: bounds.y,
          width: bounds.width,
          height: bounds.height,
        })
      ).then(() => undefined),
    getPosition: () => windowCall("get_position") as Promise<Point>,
    setPosition: (x: Point | number, y?: number) =>
      windowCall("set_position", positionArgs(x, y)).then(() => undefined),
    getSize: () => windowCall("get_size") as Promise<Size>,
    setSize: (width: Size | number, height?: number) =>
      windowCall("set_size", sizeArgs(width, height)).then(() => undefined),
    center: () => windowCall("center").then(() => undefined),
    setMinSize: (width: Size | number, height?: number) =>
      windowCall("set_min_size", sizeArgs(width, height)).then(() => undefined),
    setMaxSize: (width: Size | number, height?: number) =>
      windowCall("set_max_size", sizeArgs(width, height)).then(() => undefined),
    getMinSize: () => windowCall("get_min_size") as Promise<Size>,
    getMaxSize: () => windowCall("get_max_size") as Promise<Size>,
    minimize: () => windowCall("minimize").then(() => undefined),
    maximize: () => windowCall("maximize").then(() => undefined),
    restore: () => windowCall("restore").then(() => undefined),
    isMinimized: () => windowCall("is_minimized") as Promise<boolean>,
    isMaximized: () => windowCall("is_maximized") as Promise<boolean>,
    setFullscreen: (fullscreen: boolean) =>
      windowCall("set_fullscreen", { fullscreen: Boolean(fullscreen) }).then(
        () => undefined
      ),
    isFullscreen: () => windowCall("is_fullscreen") as Promise<boolean>,
    setDecorations: (decorations: boolean) =>
      windowCall("set_decorations", {
        decorations: Boolean(decorations),
      }).then(() => undefined),
    hasDecorations: () => windowCall("has_decorations") as Promise<boolean>,
    setResizable: (resizable: boolean) =>
      windowCall("set_resizable", { resizable: Boolean(resizable) }).then(
        () => undefined
      ),
    isResizable: () => windowCall("is_resizable") as Promise<boolean>,
    setAlwaysOnTop: (alwaysOnTop: boolean) =>
      windowCall("set_always_on_top", {
        always_on_top: Boolean(alwaysOnTop),
      }).then(() => undefined),
    isAlwaysOnTop: () => windowCall("is_always_on_top") as Promise<boolean>,
    setTheme: (theme: Theme) =>
      windowCall("set_theme", { theme }).then(() => undefined),
    getTheme: () => windowCall("get_theme") as Promise<string>,
    setIcon: (icon: string | null) =>
      windowCall("set_icon", compact({ icon })).then(() => undefined),
    isFocused: () => windowCall("is_focused") as Promise<boolean>,
    isVisible: () => windowCall("is_visible") as Promise<boolean>,
    currentMonitor: () =>
      windowCall("current_monitor") as Promise<Monitor | null>,
    primaryMonitor: () =>
      invoke<Monitor | null>("window_primary_monitor", {}),
    availableMonitors: () =>
      invoke<Monitor[]>("window_available_monitors", {}),
  };
}

function buildPluginsApi(
  invoke: PywingBridge["invoke"],
  listen: PywingBridge["listen"]
): PywingBridge["plugins"] {
  const pluginCall = (
    name: string,
    command: string,
    args: Record<string, unknown> = {},
    withWindow = false
  ) => {
    const payload = { ...args };
    if (withWindow) {
      payload.window = SELF_WINDOW;
    }
    return invoke(`plugin:${name}|${command}`, payload);
  };

  const listPlugins = async (): Promise<string[]> => {
    const names = await invoke<unknown>("__pywing_plugins", {});
    return Array.isArray(names) ? names.map(String) : [];
  };

  const shortcutList = (value: string | string[]): string[] => {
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
  };

  const singleShortcut = (value: string): string => {
    if (typeof value !== "string" || !value.trim()) {
      throw new TypeError("shortcut must be a non-empty string");
    }
    return value.trim();
  };

  const shortcutUnsubscribers = new Map<string, Unlisten>();

  const register = async (
    shortcuts: string | string[],
    handler: ShortcutHandler
  ): Promise<void> => {
    if (typeof handler !== "function") {
      throw new TypeError("shortcut handler must be a function");
    }
    for (const shortcut of shortcutList(shortcuts)) {
      const off = listen("global-shortcut", (event) => {
        const payload = event.payload as
          | { shortcut?: string }
          | null
          | undefined;
        if (payload && payload.shortcut === shortcut) {
          handler(payload as Parameters<ShortcutHandler>[0]);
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
  };

  const unregister = async (shortcuts: string | string[]): Promise<void> => {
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
  };

  const unregisterAll = async (): Promise<void> => {
    for (const off of shortcutUnsubscribers.values()) {
      off();
    }
    shortcutUnsubscribers.clear();
    await pluginCall("global_shortcut", "unregister_all", {});
  };

  return {
    list: () => listPlugins(),
    isAvailable: async (name) => (await listPlugins()).includes(String(name)),
    dialogs: {
      openFile: (options?: DialogOptions) =>
        pluginCall("dialogs", "open_file", dialogArgs(options), true) as Promise<
          string | null
        >,
      openFiles: (options?: DialogOptions) =>
        pluginCall(
          "dialogs",
          "open_files",
          dialogArgs(options),
          true
        ) as Promise<string[]>,
      saveFile: (options?: DialogOptions) =>
        pluginCall("dialogs", "save_file", dialogArgs(options), true) as Promise<
          string | null
        >,
      pickDirectory: (options?: DirectoryOptions) =>
        pluginCall(
          "dialogs",
          "pick_directory",
          directoryArgs(options),
          true
        ) as Promise<string | null>,
    },
    clipboard: {
      readText: () => pluginCall("clipboard", "read_text") as Promise<string>,
      writeText: (text: string) =>
        pluginCall("clipboard", "write_text", { text }).then(() => undefined),
    },
    notifications: {
      send: (options?: NotificationOptions | string) => {
        const opts =
          typeof options === "string" ? { title: options } : options ?? {};
        return pluginCall(
          "notifications",
          "send",
          compact({ title: opts.title, body: opts.body })
        ).then(() => undefined);
      },
    },
    globalShortcut: {
      register,
      unregister,
      unregisterAll,
      isRegistered: async (shortcut: string) =>
        Boolean(
          await pluginCall("global_shortcut", "is_registered", {
            accelerator: singleShortcut(shortcut),
          })
        ),
    },
  };
}

function buildPluginProxy(
  invoke: PywingBridge["invoke"]
): PywingBridge["plugin"] {
  return <T extends object = PluginCommands>(name: string): Plugin<T> => {
    if (typeof name !== "string" || !name) {
      throw new TypeError("plugin name must be a non-empty string");
    }
    const base = {
      isAvailable: async () => {
        const names = await invoke<unknown>("__pywing_plugins", {});
        return Array.isArray(names) && names.map(String).includes(name);
      },
    };
    return new Proxy(base, {
      get(target, prop, receiver) {
        if (prop in target) {
          return Reflect.get(target, prop, receiver);
        }
        if (typeof prop === "symbol" || prop === "then") {
          return undefined;
        }
        return (args: Record<string, unknown> = {}) =>
          invoke(`plugin:${name}|${String(prop)}`, args ?? {});
      },
    }) as Plugin<T>;
  };
}

/**
 * Install a mock `window.pywing` bridge that routes `invoke` through `handler`.
 *
 * Use this (or {@linkcode installMockInvoke}) in frontend unit tests so calls
 * to `@pywing/api` work without the desktop shell or Python backend.
 *
 * Window / plugin helpers on the mock bridge call the same `window_*` and
 * `plugin:*|*` command names as the real bridge, so one handler covers them.
 *
 * @example
 * ```ts
 * import { afterEach, test, expect } from "vitest";
 * import { mockInvoke, uninstallMockInvoke } from "@pywing/api/mocks";
 * import { invoke, listen } from "@pywing/api";
 *
 * afterEach(() => uninstallMockInvoke());
 *
 * test("greet", async () => {
 *   mockInvoke((cmd, args) => {
 *     if (cmd === "greet") return `Hello, ${(args as { name: string }).name}!`;
 *   });
 *   await expect(invoke("greet", { name: "Ada" })).resolves.toBe("Hello, Ada!");
 * });
 *
 * test("stream", async () => {
 *   const steps: number[] = [];
 *   mockInvoke(async (cmd, _args, { emit }) => {
 *     if (cmd === "stream_greet") {
 *       emit("greet-progress", { step: 1 });
 *       emit("greet-progress", { step: 2 });
 *       return "done";
 *     }
 *   });
 *   const off = listen("greet-progress", ({ payload }) => {
 *     steps.push((payload as { step: number }).step);
 *   });
 *   await expect(invoke("stream_greet")).resolves.toBe("done");
 *   off();
 *   expect(steps).toEqual([1, 2]);
 * });
 * ```
 */
export function mockInvoke(
  handler: MockInvokeHandler,
  options: MockInvokeOptions = {}
): MockInvokeHandle {
  return installMockInvoke(handler, options);
}

/**
 * Alias for {@linkcode mockInvoke}. Prefer this name when pairing with
 * {@linkcode uninstallMockInvoke}.
 */
export function installMockInvoke(
  handler: MockInvokeHandler,
  options: MockInvokeOptions = {}
): MockInvokeHandle {
  if (typeof handler !== "function") {
    throw new TypeError("mock invoke handler must be a function");
  }

  uninstallMockInvoke();

  const shouldMockEvents = options.shouldMockEvents !== false;
  const bus = createEventBus();
  const makeHelpers = (signal?: AbortSignal): MockInvokeHelpers => ({
    emit(event, payload) {
      if (!shouldMockEvents) {
        throw new Error(
          "mock events are disabled; pass { shouldMockEvents: true } to mockInvoke"
        );
      }
      bus.emit(event, payload);
    },
    signal,
  });

  function abortReason(signal?: AbortSignal): unknown {
    if (signal?.reason !== undefined) return signal.reason;
    return new Error("command cancelled");
  }

  async function withAbort<T>(
    work: Promise<T>,
    signal?: AbortSignal
  ): Promise<T> {
    if (!signal) return work;
    if (signal.aborted) throw abortReason(signal);
    let onAbort: (() => void) | undefined;
    const aborted = new Promise<never>((_resolve, reject) => {
      onAbort = () => reject(abortReason(signal));
      signal.addEventListener("abort", onAbort, { once: true });
    });
    try {
      return await Promise.race([work, aborted]);
    } finally {
      if (onAbort) signal.removeEventListener("abort", onAbort);
    }
  }

  const invoke: PywingBridge["invoke"] = async (cmd, args, options) => {
    return (await withAbort(
      Promise.resolve().then(() => handler(cmd, args, makeHelpers(options?.signal))),
      options?.signal
    )) as never;
  };

  const invokeStream = <T = unknown>(
    cmd: string,
    args?: Record<string, unknown>,
    options?: InvokeOptions
  ): AsyncIterable<T> => {
    const signal = options?.signal;
    const iterable: AsyncIterable<unknown> = {
      async *[Symbol.asyncIterator]() {
        if (signal?.aborted) throw abortReason(signal);
        const value = await withAbort(
          Promise.resolve().then(() => handler(cmd, args, makeHelpers(signal))),
          signal
        );
        const factory = (value as AsyncIterable<unknown> | null)?.[
          Symbol.asyncIterator
        ];
        if (typeof factory !== "function") {
          throw new TypeError(
            `mock command ${JSON.stringify(cmd)} did not return an async iterable`
          );
        }
        const iterator = factory.call(value) as AsyncIterator<unknown>;
        try {
          while (true) {
            const step = await withAbort(
              Promise.resolve(iterator.next()),
              signal
            );
            if (step.done) return;
            yield step.value;
          }
        } finally {
          if (typeof iterator.return === "function") {
            await iterator.return();
          }
        }
      },
    };
    return iterable as AsyncIterable<T>;
  };

  const listen: PywingBridge["listen"] = shouldMockEvents
    ? (event, handlerFn) => bus.listen(event, handlerFn)
    : () => {
        throw new Error(
          "mock events are disabled; pass { shouldMockEvents: true } to mockInvoke"
        );
      };

  const bridge: PywingBridge = {
    invoke,
    invokeStream,
    listen,
    window: buildWindowApi(invoke),
    plugins: buildPluginsApi(invoke, listen),
    plugin: buildPluginProxy(invoke),
    runtime: {
      pywingVersion: PYWING_API_VERSION,
      protocolVersion: BRIDGE_PROTOCOL_VERSION,
    },
  };

  const host = hostWindow();
  const previous = host.pywing;
  host.pywing = bridge;

  const uninstall = () => {
    if (host.pywing === bridge) {
      if (previous) {
        host.pywing = previous;
      } else {
        delete host.pywing;
      }
    }
    bus.clear();
    if (activeUninstall === uninstall) {
      activeUninstall = undefined;
    }
  };

  activeUninstall = uninstall;

  return {
    emit: makeHelpers().emit,
    uninstall,
  };
}

/**
 * Remove the mock bridge installed by {@linkcode mockInvoke} /
 * {@linkcode installMockInvoke}.
 *
 * Safe to call when nothing is installed. Prefer this in `afterEach`.
 */
export function uninstallMockInvoke(): void {
  if (activeUninstall) {
    activeUninstall();
    return;
  }
  const host = (globalThis as { window?: HostWindow }).window;
  if (host && "pywing" in host) {
    delete host.pywing;
  }
}

/**
 * Tauri-style alias for {@linkcode uninstallMockInvoke}.
 */
export function clearMocks(): void {
  uninstallMockInvoke();
}
