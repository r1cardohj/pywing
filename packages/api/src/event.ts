import { requireBridge } from "./internal.js";
import type { CloseRequestedEvent, PywingEvent, Unlisten } from "./types.js";

export function listen(
  event: "close-requested",
  handler: (event: CloseRequestedEvent) => void
): Unlisten;
export function listen<T = unknown>(
  event: string,
  handler: (event: PywingEvent<T>) => void
): Unlisten;
export function listen(
  event: string,
  handler: (event: any) => void
): Unlisten {
  return requireBridge().listen(event, handler);
}
