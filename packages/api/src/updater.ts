import { invoke } from "./core.js";
import { listen } from "./event.js";
import type { Unlisten } from "./types.js";

/** Event name emitted by the updater plugin for status and download progress. */
export const UPDATER_EVENT = "updater-event";

export type UpdaterStateKind =
  | "idle"
  | "checking"
  | "available"
  | "downloading"
  | "downloaded"
  | "installing"
  | "up-to-date"
  | "cancelled"
  | "error";

/** Status snapshot returned by updater methods and pushed on `UPDATER_EVENT`. */
export interface UpdaterState {
  plugin: string;
  state: UpdaterStateKind | string;
  url: string;
  channel: string;
  /** Currently installed app version (PEP 440). */
  version: string | null;
  /** Verified newer version available to install, when present. */
  availableVersion: string | null;
  notes: string;
  /** Download progress in [0, 1], or null when not downloading. */
  progress: number | null;
  downloadedBytes: number;
  totalBytes: number;
  /** Recent average download speed in bytes/second. */
  speedBytesPerSec: number;
  error: string | null;
  language: string;
  strings: Record<string, string>;
  skippedVersion: string | null;
  lastCheck: string | null;
  automaticChecks: boolean;
  app_id: string | null;
  platform: string;
  arch: string;
  public_key: string;
  canInstall: boolean;
  appName: string;
  iconDataUrl: string | null;
  automaticDownloads: boolean;
  devBuild: boolean;
  operation: string | null;
}

export interface UpdaterCheckOptions {
  /** Manual checks show skipped versions again (default true). */
  userInitiated?: boolean;
}

export interface UpdaterWindowOptions {
  /** Start a fresh user-initiated check when the window opens (default true). */
  autoCheck?: boolean;
}

/**
 * Experimental typed client for the built-in `updater` plugin.
 * Enable `[plugins.updater]` with `public_key` and `url` in `pywing.toml`.
 */
export interface UpdaterApi {
  info(): Promise<UpdaterState>;
  check(options?: UpdaterCheckOptions): Promise<UpdaterState>;
  download(options?: { version?: string }): Promise<UpdaterState>;
  cancelDownload(): Promise<boolean>;
  install(options?: { version?: string }): Promise<UpdaterState>;
  skipVersion(options?: { version?: string }): Promise<UpdaterState>;
  setAutomaticChecks(enabled: boolean): Promise<UpdaterState>;
  setAutomaticDownloads(enabled: boolean): Promise<UpdaterState>;
  /** Open (or focus) pywing's built-in update checker window. */
  openWindow(options?: UpdaterWindowOptions): Promise<number>;
  onEvent(handler: (state: UpdaterState) => void): Unlisten;
}

function compact(
  fields: Record<string, unknown>
): Record<string, unknown> {
  return Object.fromEntries(
    Object.entries(fields).filter(([, value]) => value !== undefined)
  );
}

export const updater: UpdaterApi = {
  info: () => invoke<UpdaterState>("plugin:updater|info", {}),
  check: (options = {}) =>
    invoke<UpdaterState>(
      "plugin:updater|check",
      compact({ user_initiated: options.userInitiated })
    ),
  download: (options = {}) =>
    invoke<UpdaterState>(
      "plugin:updater|download",
      compact({ version: options.version })
    ),
  cancelDownload: () =>
    invoke<boolean>("plugin:updater|cancel_download", {}),
  install: (options = {}) =>
    invoke<UpdaterState>(
      "plugin:updater|install",
      compact({ version: options.version })
    ),
  skipVersion: (options = {}) =>
    invoke<UpdaterState>(
      "plugin:updater|skip_version",
      compact({ version: options.version })
    ),
  setAutomaticChecks: (enabled) =>
    invoke<UpdaterState>("plugin:updater|set_automatic_checks", {
      enabled: Boolean(enabled),
    }),
  setAutomaticDownloads: (enabled) =>
    invoke<UpdaterState>("plugin:updater|set_automatic_downloads", {
      enabled: Boolean(enabled),
    }),
  openWindow: (options = {}) =>
    invoke<number>(
      "plugin:updater|open_window",
      compact({ auto_check: options.autoCheck })
    ),
  onEvent: (handler) =>
    listen<UpdaterState>(UPDATER_EVENT, (event) => handler(event.payload)),
};
