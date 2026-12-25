import { InvokeError } from "./errors.js";
import { getBridge, requireBridge } from "./internal.js";

export async function invoke<T = unknown>(
  cmd: string,
  args?: Record<string, unknown>
): Promise<T> {
  try {
    return await requireBridge().invoke<T>(cmd, args);
  } catch (err) {
    if (
      err instanceof Error &&
      "code" in err &&
      typeof (err as { code?: unknown }).code === "string"
    ) {
      throw new InvokeError(
        err.message,
        (err as Error & { code: string }).code,
        (err as Error & { details?: unknown }).details
      );
    }
    throw err;
  }
}

export function isBridgeAvailable(): boolean {
  return getBridge() !== undefined;
}

function hostWindow(): Window | undefined {
  return (globalThis as { window?: Window }).window;
}

export function whenBridgeReady(timeoutMs = 5000): Promise<void> {
  if (getBridge()) {
    return Promise.resolve().then(() => {
      requireBridge();
    });
  }
  const host = hostWindow();
  if (!host || typeof host.addEventListener !== "function") {
    return Promise.reject(
      new InvokeError(
        "pywing bridge is not available in this environment",
        "bridge_unavailable"
      )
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
    const onReady = () => {
      try {
        requireBridge();
        finish();
      } catch (error) {
        finish(error as Error);
      }
    };
    const timer = setTimeout(
      () =>
        finish(
          new InvokeError(
            "pywing bridge did not become ready in time",
            "timeout"
          )
        ),
      timeoutMs
    );
    host.addEventListener("pywing-ready", onReady, { once: true });
    // The bridge may have been installed between the first check and the
    // listener registration.
    if (getBridge()) {
      onReady();
    }
  });
}
