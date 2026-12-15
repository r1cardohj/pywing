// Frontend wrapper for the local "greeter" pywing plugin.

export interface GreetedPayload {
  name: string;
  message: string;
}

export function greet(name: string): Promise<string> {
  return window.pywing.invoke<string>("plugin:greeter|greet", { name });
}

export function onGreeted(
  handler: (payload: GreetedPayload) => void
): () => void {
  return window.pywing.listen<GreetedPayload>("greeted", ({ payload }) =>
    handler(payload)
  );
}
