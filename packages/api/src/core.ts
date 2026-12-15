import { getBridge, requireBridge } from "./internal.js";

export async function invoke<T = unknown>(
  cmd: string,
  args?: Record<string, unknown>
): Promise<T> {
  return requireBridge().invoke<T>(cmd, args);
}

export function isBridgeAvailable(): boolean {
  return getBridge() !== undefined;
}

function hostWindow(): Window | undefined {
  return (globalThis as { window?: Window }).window;
}

export function whenBridgeReady(timeoutMs = 5000): Promise<void> {
  if (getBridge()) {
    return Promise.resolve();
  }
  const host = hostWindow();
  if (!host || typeof host.addEventListener !== "function") {
    return Promise.reject(
      new Error("pywing bridge is not available in this environment")
    );
  }
  return new Promise((resolve, reject) => {
    let settled = false;
    const cleanup = () => {
      host.removeEventListener("pywing-ready", onReady);
      clearTimeout(timer);
    };
    const finish = (error?: Error) => {
      if (settled) {
        return;
      }
      settled = true;
      cleanup();
      if (error) {
        reject(error);
      } else {
        resolve();
      }
    };
    const onReady = () => finish();
    const timer = setTimeout(
      () => finish(new Error("pywing bridge did not become ready in time")),
      timeoutMs
    );
    host.addEventListener("pywing-ready", onReady, { once: true });
    // The bridge may have been installed between the first check and the
    // listener registration.
    if (getBridge()) {
      finish();
    }
  });
}
