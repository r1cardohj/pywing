import { requireBridge } from "./internal.js";
import { fs } from "./fs.js";
import type { FsApi } from "./fs.js";
export { fs } from "./fs.js";
export type { FsApi } from "./fs.js";
import { updater } from "./updater.js";
import type { UpdaterApi } from "./updater.js";
export { updater, UPDATER_EVENT } from "./updater.js";
export type { UpdaterApi, UpdaterState, UpdaterStateKind, UpdaterCheckOptions, UpdaterWindowOptions } from "./updater.js";
import type {
  DialogOptions,
  DirectoryOptions,
  NotificationOptions,
  Plugin,
  PluginCommands,
  ShortcutHandler,
} from "./types.js";

export interface DialogsApi {
  openFile(options?: DialogOptions): Promise<string | null>;
  openFiles(options?: DialogOptions): Promise<string[]>;
  saveFile(options?: DialogOptions): Promise<string | null>;
  pickDirectory(options?: DirectoryOptions): Promise<string | null>;
}

export interface ClipboardApi {
  readText(): Promise<string>;
  writeText(text: string): Promise<void>;
}

export interface NotificationsApi {
  send(options?: NotificationOptions | string): Promise<void>;
}

export interface GlobalShortcutApi {
  register(
    shortcuts: string | string[],
    handler: ShortcutHandler
  ): Promise<void>;
  unregister(shortcuts: string | string[]): Promise<void>;
  unregisterAll(): Promise<void>;
  isRegistered(shortcut: string): Promise<boolean>;
}

export interface PluginsApi {
  list(): Promise<string[]>;
  isAvailable(name: string): Promise<boolean>;
  dialogs: DialogsApi;
  clipboard: ClipboardApi;
  notifications: NotificationsApi;
  globalShortcut: GlobalShortcutApi;
  fs: FsApi;
  updater: UpdaterApi;
}

export function listPlugins(): Promise<string[]> {
  return requireBridge().plugins.list();
}

export function isPluginAvailable(name: string): Promise<boolean> {
  return requireBridge().plugins.isAvailable(name);
}

export function plugin<T extends object = PluginCommands>(
  name: string
): Plugin<T> {
  if (typeof name !== "string" || !name) {
    throw new TypeError("plugin name must be a non-empty string");
  }
  return requireBridge().plugin<T>(name);
}

export const dialogs: DialogsApi = {
  openFile: (options) => requireBridge().plugins.dialogs.openFile(options),
  openFiles: (options) => requireBridge().plugins.dialogs.openFiles(options),
  saveFile: (options) => requireBridge().plugins.dialogs.saveFile(options),
  pickDirectory: (options) =>
    requireBridge().plugins.dialogs.pickDirectory(options),
};

export const clipboard: ClipboardApi = {
  readText: () => requireBridge().plugins.clipboard.readText(),
  writeText: (text) => requireBridge().plugins.clipboard.writeText(text),
};

export const notifications: NotificationsApi = {
  send: (options) => requireBridge().plugins.notifications.send(options),
};

export const globalShortcut: GlobalShortcutApi = {
  register: (shortcuts, handler) =>
    requireBridge().plugins.globalShortcut.register(shortcuts, handler),
  unregister: (shortcuts) =>
    requireBridge().plugins.globalShortcut.unregister(shortcuts),
  unregisterAll: () => requireBridge().plugins.globalShortcut.unregisterAll(),
  isRegistered: (shortcut) =>
    requireBridge().plugins.globalShortcut.isRegistered(shortcut),
};

export const plugins: PluginsApi = {
  list: listPlugins,
  isAvailable: isPluginAvailable,
  dialogs,
  clipboard,
  notifications,
  globalShortcut,
  fs,
  updater,
};
