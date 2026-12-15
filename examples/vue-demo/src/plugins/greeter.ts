// Frontend wrapper for the local "greeter" pywing plugin.
import { invoke, listen } from "@pywing/api";

export interface GreetedPayload {
  name: string;
  message: string;
}

export function greet(name: string): Promise<string> {
  return invoke<string>("plugin:greeter|greet", { name });
}

export function onGreeted(
  handler: (payload: GreetedPayload) => void
): () => void {
  return listen<GreetedPayload>("greeted", ({ payload }) => handler(payload));
}
