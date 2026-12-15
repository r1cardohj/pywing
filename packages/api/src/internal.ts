import type { PywingBridge } from "./types.js";

export function getBridge(): PywingBridge | undefined {
  const host = (globalThis as { window?: { pywing?: PywingBridge } }).window;
  return host?.pywing;
}

export function requireBridge(): PywingBridge {
  const bridge = getBridge();
  if (!bridge) {
    throw new Error(
      "pywing bridge is not available (is the page running inside pywing?)"
    );
  }
  return bridge;
}
