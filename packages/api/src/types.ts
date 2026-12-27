export interface Point {
  x: number;
  y: number;
}

export interface Size {
  width: number;
  height: number;
}

export interface Bounds extends Point, Size {}

export interface Rect {
  position: Point;
  size: Size;
}

export interface Monitor {
  name: string | null;
  position: Point;
  size: Size;
  workArea: Rect;
  scaleFactor: number;
}

export type Theme = "system" | "light" | "dark";

export interface WindowInfo {
  id: number;
  label: string;
  title: string;
  bounds: Bounds;
  visible: boolean;
  focused: boolean;
  minimized: boolean;
  maximized: boolean;
  fullscreen: boolean;
  decorations: boolean;
  resizable: boolean;
  always_on_top: boolean;
  theme: string;
  min_size: Size;
  max_size: Size;
  icon: string | null;
}

export interface OpenWindowOptions {
  label?: string;
  title?: string;
  width?: number;
  height?: number;
  url?: string;
  debug?: boolean;
  x?: number;
  y?: number;
  min_width?: number;
  min_height?: number;
  max_width?: number;
  max_height?: number;
  resizable?: boolean;
  decorations?: boolean;
  always_on_top?: boolean;
  fullscreen?: boolean;
  theme?: Theme;
  icon?: string | null;
}

export interface FileFilter {
  name: string;
  extensions: string[];
}

export interface DialogOptions {
  title?: string;
  defaultPath?: string;
  filters?: FileFilter[];
}

export interface DirectoryOptions {
  title?: string;
  defaultPath?: string;
}

export interface NotificationOptions {
  title?: string;
  body?: string;
}

export type ShortcutState = "Pressed" | "Released";

export interface ShortcutEvent {
  shortcut: string;
  id: number;
  state: ShortcutState;
}

export type ShortcutHandler = (event: ShortcutEvent) => void;

export type Unlisten = () => void;

export interface InvokeOptions {
  /** Cancels an in-flight command or stream and aborts backend work. */
  signal?: AbortSignal;
}

export interface PywingEvent<T = unknown> {
  event: string;
  payload: T;
}

export interface CloseWindowOptions {
  force?: boolean;
}

export interface CloseRequestedPayload {
  windowId: number;
  label: string;
}

export interface CloseRequestedEvent {
  event: "close-requested";
  payload: CloseRequestedPayload;
  readonly defaultPrevented: boolean;
  preventDefault(): void;
}

export type PluginCommands = Record<string, (args?: any) => Promise<any>>;

export interface PluginHandle {
  isAvailable(): Promise<boolean>;
}

export type Plugin<T extends object = PluginCommands> = T & PluginHandle;

export interface WindowBridgeApi {
  show(): Promise<void>;
  hide(): Promise<void>;
  close(options?: CloseWindowOptions): Promise<void>;
  focus(): Promise<void>;
  open(options?: OpenWindowOptions): Promise<number>;
  list(): Promise<WindowInfo[]>;
  getInfo(): Promise<WindowInfo>;
  getLabel(): Promise<string>;
  getTitle(): Promise<string>;
  setTitle(title: string): Promise<void>;
  getBounds(): Promise<Bounds>;
  setBounds(bounds: Partial<Bounds>): Promise<void>;
  getPosition(): Promise<Point>;
  setPosition(
    position: Point | number,
    y?: number
  ): Promise<void>;
  getSize(): Promise<Size>;
  setSize(size: Size | number, height?: number): Promise<void>;
  center(): Promise<void>;
  setMinSize(size: Size | number, height?: number): Promise<void>;
  setMaxSize(size: Size | number, height?: number): Promise<void>;
  getMinSize(): Promise<Size>;
  getMaxSize(): Promise<Size>;
  minimize(): Promise<void>;
  maximize(): Promise<void>;
  restore(): Promise<void>;
  isMinimized(): Promise<boolean>;
  isMaximized(): Promise<boolean>;
  setFullscreen(fullscreen: boolean): Promise<void>;
  isFullscreen(): Promise<boolean>;
  setDecorations(decorations: boolean): Promise<void>;
  hasDecorations(): Promise<boolean>;
  setResizable(resizable: boolean): Promise<void>;
  isResizable(): Promise<boolean>;
  setAlwaysOnTop(alwaysOnTop: boolean): Promise<void>;
  isAlwaysOnTop(): Promise<boolean>;
  setTheme(theme: Theme): Promise<void>;
  getTheme(): Promise<string>;
  setIcon(icon: string | null): Promise<void>;
  isFocused(): Promise<boolean>;
  isVisible(): Promise<boolean>;
  currentMonitor(): Promise<Monitor | null>;
  primaryMonitor(): Promise<Monitor | null>;
  availableMonitors(): Promise<Monitor[]>;
}

export interface PluginsBridgeApi {
  list(): Promise<string[]>;
  isAvailable(name: string): Promise<boolean>;
  dialogs: {
    openFile(options?: DialogOptions): Promise<string | null>;
    openFiles(options?: DialogOptions): Promise<string[]>;
    saveFile(options?: DialogOptions): Promise<string | null>;
    pickDirectory(options?: DirectoryOptions): Promise<string | null>;
  };
  clipboard: {
    readText(): Promise<string>;
    writeText(text: string): Promise<void>;
  };
  notifications: {
    send(options?: NotificationOptions | string): Promise<void>;
  };
  globalShortcut: {
    register(
      shortcuts: string | string[],
      handler: ShortcutHandler
    ): Promise<void>;
    unregister(shortcuts: string | string[]): Promise<void>;
    unregisterAll(): Promise<void>;
    isRegistered(shortcut: string): Promise<boolean>;
  };
}

export interface PywingRuntimeInfo {
  pywingVersion: string;
  protocolVersion: number;
}

export interface PywingBridge {
  invoke<T = unknown>(
    cmd: string,
    args?: Record<string, unknown>,
    options?: InvokeOptions
  ): Promise<T>;
  invokeStream<T = unknown>(
    cmd: string,
    args?: Record<string, unknown>,
    options?: InvokeOptions
  ): AsyncIterable<T>;
  listen<T = unknown>(
    event: string,
    handler: (event: PywingEvent<T>) => void
  ): Unlisten;
  window: WindowBridgeApi;
  plugins: PluginsBridgeApi;
  plugin<T extends object = PluginCommands>(name: string): Plugin<T>;
  runtime: PywingRuntimeInfo;
}

/** Result entry for the experimental opt-in fs plugin. */
export interface FsEntry {
  name: string;
  path: string;
  is_dir: boolean;
  size: number;
  mtime: number;
}

export interface FsStat {
  path: string;
  is_file: boolean;
  is_dir: boolean;
  size: number;
  mtime: number;
}

export interface FsTextFile {
  path: string;
  name: string;
  content: string;
  size: number;
  mtime: number;
}

export interface FsWriteResult {
  path: string;
  size: number;
  mtime: number;
}

export interface FsDeleteResult {
  path: string;
  deleted: boolean;
}

export interface FsReadDirOptions {
  recursive?: boolean;
  maxEntries?: number;
}

export interface FsWriteOptions {
  expectedMtime?: number;
  createParents?: boolean;
}

export interface FsMkdirOptions {
  parents?: boolean;
}

export interface FsDeleteOptions {
  recursive?: boolean;
}
