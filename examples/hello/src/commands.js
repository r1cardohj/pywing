/**
 * Thin command wrappers used by the hello UI.
 * Kept separate so frontend tests can call them with `@pywing/api/mocks`
 * without starting the desktop shell or Python backend.
 */
import { invoke, listen } from "@pywing/api";

export function greet(name = "world") {
  return invoke("greet", { name });
}

export function slowGreet(name = "world", delay_ms = 500) {
  return invoke("slow_greet", { name, delay_ms });
}

/**
 * Invoke `stream_greet` and forward `greet-progress` events to `onProgress`.
 * Unsubscribes when the command settles (success or failure).
 */
export async function streamGreet(name = "world", steps = 5, onProgress) {
  const off =
    typeof onProgress === "function"
      ? listen("greet-progress", ({ payload }) => onProgress(payload))
      : () => {};
  try {
    return await invoke("stream_greet", { name, steps });
  } finally {
    off();
  }
}

export function hideWindow() {
  return invoke("hide_window");
}

export function openAboutWindow() {
  return invoke("open_window", {
    title: "pywing about",
    width: 420,
    height: 320,
  });
}

export function quitApp() {
  return invoke("quit_app");
}
