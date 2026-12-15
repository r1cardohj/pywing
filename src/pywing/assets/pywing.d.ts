// Type definitions for the window.pywing bridge injected by pywing.
// Include this file in a TypeScript project (e.g. via tsconfig "include" or
// a triple-slash reference) to type-check window.pywing calls.

export {};

declare global {
  interface PywingPoint {
    x: number;
    y: number;
  }

  interface PywingSize {
    width: number;
    height: number;
  }

  interface PywingBounds extends PywingPoint, PywingSize {}

  interface PywingRect {
    position: PywingPoint;
    size: PywingSize;
  }

  interface PywingMonitor {
    name: string | null;
    position: PywingPoint;
    size: PywingSize;
    workArea: PywingRect;
    scaleFactor: number;
  }

  interface PywingWindowInfo {
    id: number;
    label: string;
    title: string;
    bounds: PywingBounds;
    visible: boolean;
    focused: boolean;
    minimized: boolean;
    maximized: boolean;
    fullscreen: boolean;
    decorations: boolean;
    resizable: boolean;
    always_on_top: boolean;
    theme: string;
    min_size: PywingSize;
    max_size: PywingSize;
    icon: string | null;
  }

  interface PywingOpenWindowOptions {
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
    theme?: "system" | "light" | "dark";
    icon?: string | null;
  }

  interface PywingWindowApi {
    show(): Promise<void>;
    hide(): Promise<void>;
    close(): Promise<void>;
    focus(): Promise<void>;
    open(options?: PywingOpenWindowOptions): Promise<number>;
    list(): Promise<PywingWindowInfo[]>;
    getInfo(): Promise<PywingWindowInfo>;
    getLabel(): Promise<string>;
    getTitle(): Promise<string>;
    setTitle(title: string): Promise<void>;
    getBounds(): Promise<PywingBounds>;
    setBounds(bounds: Partial<PywingBounds>): Promise<void>;
    getPosition(): Promise<PywingPoint>;
    setPosition(x: number | PywingPoint, y?: number): Promise<void>;
    getSize(): Promise<PywingSize>;
    setSize(width: number | PywingSize, height?: number): Promise<void>;
    center(): Promise<void>;
    setMinSize(width: number | PywingSize, height?: number): Promise<void>;
    setMaxSize(width: number | PywingSize, height?: number): Promise<void>;
    getMinSize(): Promise<PywingSize>;
    getMaxSize(): Promise<PywingSize>;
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
    setTheme(theme: "system" | "light" | "dark"): Promise<void>;
    getTheme(): Promise<string>;
    setIcon(icon: string | null): Promise<void>;
    isFocused(): Promise<boolean>;
    isVisible(): Promise<boolean>;
    currentMonitor(): Promise<PywingMonitor | null>;
    primaryMonitor(): Promise<PywingMonitor | null>;
    availableMonitors(): Promise<PywingMonitor[]>;
  }

  interface PywingFileFilter {
    name: string;
    extensions: string[];
  }

  interface PywingDialogOptions {
    title?: string;
    defaultPath?: string;
    filters?: PywingFileFilter[];
  }

  interface PywingDirectoryOptions {
    title?: string;
    defaultPath?: string;
  }

  interface PywingNotificationOptions {
    title?: string;
    body?: string;
  }

  type PywingUnlisten = () => void;

  type PywingShortcutState = "Pressed" | "Released";

  interface PywingShortcutEvent {
    shortcut: string;
    id: number;
    state: PywingShortcutState;
  }

  type PywingShortcutHandler = (event: PywingShortcutEvent) => void;

  interface PywingGlobalShortcutApi {
    register(
      shortcuts: string | string[],
      handler: PywingShortcutHandler
    ): Promise<void>;
    unregister(shortcuts: string | string[]): Promise<void>;
    unregisterAll(): Promise<void>;
    isRegistered(shortcut: string): Promise<boolean>;
  }

  interface PywingPluginsApi {
    list(): Promise<string[]>;
    isAvailable(name: string): Promise<boolean>;
    dialogs: {
      openFile(options?: PywingDialogOptions): Promise<string | null>;
      openFiles(options?: PywingDialogOptions): Promise<string[]>;
      saveFile(options?: PywingDialogOptions): Promise<string | null>;
      pickDirectory(options?: PywingDirectoryOptions): Promise<string | null>;
    };
    clipboard: {
      readText(): Promise<string>;
      writeText(text: string): Promise<void>;
    };
    notifications: {
      send(options: PywingNotificationOptions | string): Promise<void>;
    };
    globalShortcut: PywingGlobalShortcutApi;
  }

  interface PywingEvent<T = unknown> {
    event: string;
    payload: T;
  }

  type PywingPluginCommands = Record<string, (args?: any) => Promise<any>>;

  interface PywingPluginHandle {
    isAvailable(): Promise<boolean>;
  }

  type PywingPlugin<T extends object = PywingPluginCommands> = T &
    PywingPluginHandle;

  interface PywingBridge {
    invoke<T = unknown>(cmd: string, args?: Record<string, unknown>): Promise<T>;
    listen<T = unknown>(
      event: string,
      handler: (event: PywingEvent<T>) => void
    ): PywingUnlisten;
    window: PywingWindowApi;
    plugins: PywingPluginsApi;
    plugin<T extends object = PywingPluginCommands>(
      name: string
    ): PywingPlugin<T>;
  }

  interface Window {
    pywing: PywingBridge;
  }
}
