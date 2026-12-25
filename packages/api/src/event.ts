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

export interface TypedEventHandle<T> {
  readonly name: string;
  on(handler: (payload: T) => void): Unlisten;
  once(handler: (payload: T) => void): Unlisten;
}

export function event<T = unknown>(name: string): TypedEventHandle<T> {
  if (typeof name !== "string" || !name) {
    throw new TypeError("event name must be a non-empty string");
  }
  return {
    name,
    on: (handler) => {
      if (typeof handler !== "function") {
        throw new TypeError("event handler must be a function");
      }
      return listen<T>(name, (ev) => handler(ev.payload));
    },
    once: (handler) => {
      if (typeof handler !== "function") {
        throw new TypeError("event handler must be a function");
      }
      let active = true;
      let unlisten: Unlisten = () => undefined;
      unlisten = listen<T>(name, (ev) => {
        if (!active) return;
        active = false;
        unlisten();
        handler(ev.payload);
      });
      return () => {
        if (!active) return;
        active = false;
        unlisten();
      };
    },
  };
}
