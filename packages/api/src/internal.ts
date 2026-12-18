import { InvokeError } from "./errors.js";
import type { PywingBridge } from "./types.js";
import { assertBridgeCompatible } from "./version.js";

export function getBridge(): PywingBridge | undefined {
  const host = (globalThis as { window?: { pywing?: PywingBridge } }).window;
  return host?.pywing;
}

export function requireBridge(): PywingBridge {
  const bridge = getBridge();
  if (!bridge) {
    throw new InvokeError(
      "pywing bridge is not available (is the page running inside pywing?)",
      "bridge_unavailable"
    );
  }
  assertBridgeCompatible(bridge);
  return bridge;
}
