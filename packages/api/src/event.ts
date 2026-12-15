import { requireBridge } from "./internal.js";
import type { PywingEvent, Unlisten } from "./types.js";

export function listen<T = unknown>(
  event: string,
  handler: (event: PywingEvent<T>) => void
): Unlisten {
  return requireBridge().listen<T>(event, handler);
}
