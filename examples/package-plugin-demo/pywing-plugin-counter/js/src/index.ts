// Frontend bindings for the "counter" pywing plugin.
import { invoke } from "@pywing/api";

/**
 * Example command exposed by the counter plugin.
 * Equivalent to window.pywing.plugin("counter").ping({ value }).
 */
export function ping(value: string = ""): Promise<string> {
  return invoke<string>("plugin:counter|ping", { value });
}
