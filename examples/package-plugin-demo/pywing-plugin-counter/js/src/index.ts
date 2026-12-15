// Frontend bindings for the "counter" pywing plugin.
import { invoke, listen } from "@pywing/api";

export interface CounterSnapshot {
  count: number;
  start: number;
  step: number;
}

/** Increment the counter; returns the updated snapshot. */
export function increment(step?: number): Promise<CounterSnapshot> {
  return invoke<CounterSnapshot>(
    "plugin:counter|increment",
    step === undefined ? {} : { step }
  );
}

/** Return the current counter snapshot. */
export function getCount(): Promise<CounterSnapshot> {
  return invoke<CounterSnapshot>("plugin:counter|get_count", {});
}

/** Reset the counter to its configured start value. */
export function reset(): Promise<CounterSnapshot> {
  return invoke<CounterSnapshot>("plugin:counter|reset", {});
}

/** Subscribe to counter changes; returns an unlisten function. */
export function onCounterChanged(
  handler: (snapshot: CounterSnapshot) => void
): () => void {
  return listen<CounterSnapshot>("counter-changed", ({ payload }) =>
    handler(payload)
  );
}
