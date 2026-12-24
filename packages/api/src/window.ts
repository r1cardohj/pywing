import { requireBridge } from "./internal.js";
import type {
  Bounds,
  CloseWindowOptions,
  Monitor,
  OpenWindowOptions,
  Point,
  Size,
  Theme,
  WindowInfo,
} from "./types.js";

export interface WindowHandle {
  show(): Promise<void>;
  hide(): Promise<void>;
  close(options?: CloseWindowOptions): Promise<void>;
  focus(): Promise<void>;
  getInfo(): Promise<WindowInfo>;
  getLabel(): Promise<string>;
  getTitle(): Promise<string>;
  setTitle(title: string): Promise<void>;
  getBounds(): Promise<Bounds>;
  setBounds(bounds: Partial<Bounds>): Promise<void>;
  getPosition(): Promise<Point>;
  setPosition(position: Point): Promise<void>;
  setPosition(x: number, y: number): Promise<void>;
  getSize(): Promise<Size>;
  setSize(size: Size): Promise<void>;
  setSize(width: number, height: number): Promise<void>;
  center(): Promise<void>;
  setMinSize(size: Size): Promise<void>;
  setMinSize(width: number, height: number): Promise<void>;
  setMaxSize(size: Size): Promise<void>;
  setMaxSize(width: number, height: number): Promise<void>;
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

const currentWindow: WindowHandle = {
  show: () => requireBridge().window.show(),
  hide: () => requireBridge().window.hide(),
  close: (options) => requireBridge().window.close(options),
  focus: () => requireBridge().window.focus(),
  getInfo: () => requireBridge().window.getInfo(),
  getLabel: () => requireBridge().window.getLabel(),
  getTitle: () => requireBridge().window.getTitle(),
  setTitle: (title) => requireBridge().window.setTitle(title),
  getBounds: () => requireBridge().window.getBounds(),
  setBounds: (bounds) => requireBridge().window.setBounds(bounds),
  getPosition: () => requireBridge().window.getPosition(),
  setPosition: ((position: Point | number, y?: number) =>
    y === undefined
      ? requireBridge().window.setPosition(position)
      : requireBridge().window.setPosition(position, y)) as WindowHandle["setPosition"],
  getSize: () => requireBridge().window.getSize(),
  setSize: ((size: Size | number, height?: number) =>
    height === undefined
      ? requireBridge().window.setSize(size)
      : requireBridge().window.setSize(size, height)) as WindowHandle["setSize"],
  center: () => requireBridge().window.center(),
  setMinSize: ((size: Size | number, height?: number) =>
    height === undefined
      ? requireBridge().window.setMinSize(size)
      : requireBridge().window.setMinSize(size, height)) as WindowHandle["setMinSize"],
  setMaxSize: ((size: Size | number, height?: number) =>
    height === undefined
      ? requireBridge().window.setMaxSize(size)
      : requireBridge().window.setMaxSize(size, height)) as WindowHandle["setMaxSize"],
  getMinSize: () => requireBridge().window.getMinSize(),
  getMaxSize: () => requireBridge().window.getMaxSize(),
  minimize: () => requireBridge().window.minimize(),
  maximize: () => requireBridge().window.maximize(),
  restore: () => requireBridge().window.restore(),
  isMinimized: () => requireBridge().window.isMinimized(),
  isMaximized: () => requireBridge().window.isMaximized(),
  setFullscreen: (fullscreen) =>
    requireBridge().window.setFullscreen(fullscreen),
  isFullscreen: () => requireBridge().window.isFullscreen(),
  setDecorations: (decorations) =>
    requireBridge().window.setDecorations(decorations),
  hasDecorations: () => requireBridge().window.hasDecorations(),
  setResizable: (resizable) => requireBridge().window.setResizable(resizable),
  isResizable: () => requireBridge().window.isResizable(),
  setAlwaysOnTop: (alwaysOnTop) =>
    requireBridge().window.setAlwaysOnTop(alwaysOnTop),
  isAlwaysOnTop: () => requireBridge().window.isAlwaysOnTop(),
  setTheme: (theme) => requireBridge().window.setTheme(theme),
  getTheme: () => requireBridge().window.getTheme(),
  setIcon: (icon) => requireBridge().window.setIcon(icon),
  isFocused: () => requireBridge().window.isFocused(),
  isVisible: () => requireBridge().window.isVisible(),
  currentMonitor: () => requireBridge().window.currentMonitor(),
  primaryMonitor: () => requireBridge().window.primaryMonitor(),
  availableMonitors: () => requireBridge().window.availableMonitors(),
};

export function getCurrentWindow(): WindowHandle {
  return currentWindow;
}

export function openWindow(options: OpenWindowOptions = {}): Promise<number> {
  return requireBridge().window.open(options);
}

export function listWindows(): Promise<WindowInfo[]> {
  return requireBridge().window.list();
}
