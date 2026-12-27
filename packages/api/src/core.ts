import { InvokeError } from "./errors.js";
import { getBridge, requireBridge } from "./internal.js";
import type { InvokeOptions } from "./types.js";

function normalizeError(err: unknown): unknown {
  if (
    err instanceof Error &&
    "code" in err &&
    typeof (err as { code?: unknown }).code === "string"
  ) {
    return new InvokeError(
      err.message,
      (err as Error & { code: string }).code,
      (err as Error & { details?: unknown }).details
    );
  }
  return err;
}

export async function invoke<T = unknown>(
  cmd: string,
  args?: Record<string, unknown>,
  options?: InvokeOptions
): Promise<T> {
  try {
    const bridge = requireBridge();
    return await (options === undefined
      ? bridge.invoke<T>(cmd, args)
      : bridge.invoke<T>(cmd, args, options));
  } catch (err) {
    throw normalizeError(err);
  }
}

export function invokeStream<T = unknown>(
  cmd: string,
  args?: Record<string, unknown>,
  options?: InvokeOptions
): AsyncIterable<T> {
  let source: AsyncIterable<T>;
  try {
    source = requireBridge().invokeStream<T>(cmd, args, options);
  } catch (err) {
    throw normalizeError(err);
  }
  return {
    async *[Symbol.asyncIterator]() {
      try {
        for await (const item of source) {
          yield item;
        }
      } catch (err) {
        throw normalizeError(err);
      }
    },
  };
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
    if (getBridge()) {
      onReady();
    }
  });
}
