export { invoke, isBridgeAvailable, whenBridgeReady } from "./core.js";
export { menu, type MenuApi, type PopupMenuItem, type PopupMenuOptions } from "./menu.js";
export { InvokeError } from "./errors.js";
export { listen } from "./event.js";
export {
  getCurrentWindow,
  listWindows,
  openWindow,
  type WindowHandle,
} from "./window.js";
export {
  clipboard,
  dialogs,
  fs,
  globalShortcut,
  isPluginAvailable,
  listPlugins,
  notifications,
  plugin,
  plugins,
  type ClipboardApi,
  type DialogsApi,
  type FsApi,
  type GlobalShortcutApi,
  type NotificationsApi,
  type PluginsApi,
} from "./plugins.js";
export type * from "./types.js";
