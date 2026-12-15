import "./style.css";
import { plugins, whenBridgeReady, type ShortcutEvent } from "@pywing/api";

const DEFAULTS = [
  "CommandOrControl+Shift+Space",
  "CommandOrControl+Alt+K",
  "CommandOrControl+Alt+L",
];

const app = document.querySelector<HTMLDivElement>("#app");
if (!app) {
  throw new Error("#app not found");
}

app.innerHTML = `
  <main class="shell">
    <header class="hero">
      <p class="eyebrow">pywing · built-in plugin</p>
      <h1>Global Shortcut</h1>
      <p class="lede">
        Switch to any other app and press a shortcut. The OS delivers
        <code>Pressed</code> and <code>Released</code> events to this window.
      </p>
    </header>

    <section class="card">
      <div class="card-head">
        <h2>Registered shortcuts</h2>
        <div class="actions">
          <button id="restore" class="btn btn-primary" type="button">Register defaults</button>
          <button id="clear" class="btn btn-ghost" type="button">Unregister all</button>
        </div>
      </div>
      <ul id="shortcuts" class="shortcut-list"></ul>
    </section>

    <section class="card log-card">
      <div class="card-head">
        <h2>Event log</h2>
        <span id="counter" class="counter">0 events</span>
      </div>
      <ul id="log" class="log"></ul>
    </section>

    <p id="status" class="status">Connecting…</p>
  </main>
`;

const shortcutList = document.querySelector<HTMLUListElement>("#shortcuts")!;
const logList = document.querySelector<HTMLUListElement>("#log")!;
const counter = document.querySelector<HTMLSpanElement>("#counter")!;
const statusEl = document.querySelector<HTMLParagraphElement>("#status")!;
const restoreBtn = document.querySelector<HTMLButtonElement>("#restore")!;
const clearBtn = document.querySelector<HTMLButtonElement>("#clear")!;

let events: ShortcutEvent[] = [];
let registered = new Set<string>();
const pressed = new Set<string>();

function keycaps(shortcut: string): string {
  const parts = shortcut.split("+").map((part) => {
    if (part === "CommandOrControl") {
      return navigator.platform.toLowerCase().includes("mac") ? "Cmd" : "Ctrl";
    }
    return part;
  });
  return parts.map((part) => `<kbd>${escapeHtml(part)}</kbd>`).join('<span class="plus">+</span>');
}

function escapeHtml(value: string): string {
  return value.replace(/[&<>"']/g, (ch) => {
    switch (ch) {
      case "&":
        return "&amp;";
      case "<":
        return "&lt;";
      case ">":
        return "&gt;";
      case '"':
        return "&quot;";
      default:
        return "&#39;";
    }
  });
}

function renderShortcuts(): void {
  const items = [...DEFAULTS, ...registered].filter(
    (value, index, arr) => arr.indexOf(value) === index
  );
  shortcutList.innerHTML = items
    .map((shortcut) => {
      const isRegistered = registered.has(shortcut);
      const isPressed = pressed.has(shortcut);
      return `
        <li class="shortcut ${isRegistered ? "is-on" : "is-off"} ${isPressed ? "is-down" : ""}">
          <span class="keys">${keycaps(shortcut)}</span>
          <span class="state">${isPressed ? "Pressed" : isRegistered ? "Registered" : "Not registered"}</span>
          <button class="btn btn-small" data-shortcut="${escapeHtml(shortcut)}" type="button">
            ${isRegistered ? "Unregister" : "Register"}
          </button>
        </li>
      `;
    })
    .join("");
}

function renderLog(): void {
  counter.textContent = `${events.length} event${events.length === 1 ? "" : "s"}`;
  if (events.length === 0) {
    logList.innerHTML = `<li class="log-empty">Press a registered shortcut to see events here.</li>`;
    return;
  }
  logList.innerHTML = events
    .slice(0, 8)
    .map((event) => {
      const time = new Date().toLocaleTimeString([], {
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
      });
      return `
        <li class="log-row">
          <span class="badge badge-${event.state.toLowerCase()}">${event.state}</span>
          <span class="log-shortcut">${escapeHtml(event.shortcut)}</span>
          <span class="log-id">id ${event.id}</span>
          <span class="log-time">${time}</span>
        </li>
      `;
    })
    .join("");
}

function setStatus(message: string, kind: "ok" | "err" = "ok"): void {
  statusEl.textContent = message;
  statusEl.className = `status status-${kind}`;
}

function handleEvent(event: ShortcutEvent): void {
  if (event.state === "Pressed") {
    pressed.add(event.shortcut);
  } else {
    pressed.delete(event.shortcut);
  }
  events.unshift(event);
  renderShortcuts();
  renderLog();
}

async function registerShortcut(shortcut: string): Promise<void> {
  if (registered.has(shortcut)) {
    return;
  }
  await plugins.globalShortcut.register(shortcut, handleEvent);
  registered.add(shortcut);
  renderShortcuts();
}

async function unregisterShortcut(shortcut: string): Promise<void> {
  await plugins.globalShortcut.unregister(shortcut);
  registered.delete(shortcut);
  pressed.delete(shortcut);
  renderShortcuts();
}

async function syncRegistered(): Promise<void> {
  const next = new Set<string>();
  for (const shortcut of DEFAULTS) {
    if (await plugins.globalShortcut.isRegistered(shortcut)) {
      next.add(shortcut);
    }
  }
  registered = next;
  renderShortcuts();
}

async function registerDefaults(): Promise<void> {
  for (const shortcut of DEFAULTS) {
    await registerShortcut(shortcut);
  }
  setStatus("Shortcuts registered — try them while this window is in the background.");
}

async function run(label: string, fn: () => Promise<void>): Promise<void> {
  try {
    await fn();
  } catch (err) {
    const message = err instanceof Error ? err.message : String(err);
    setStatus(`${label}: ${message}`, "err");
  }
}

shortcutList.addEventListener("click", (event) => {
  const target = (event.target as HTMLElement).closest<HTMLButtonElement>("button[data-shortcut]");
  if (!target) {
    return;
  }
  const shortcut = target.dataset.shortcut!;
  void run("Shortcut update failed", async () => {
    if (registered.has(shortcut)) {
      await unregisterShortcut(shortcut);
      setStatus(`Unregistered ${shortcut}.`);
    } else {
      await registerShortcut(shortcut);
      setStatus(`Registered ${shortcut}.`);
    }
  });
});

restoreBtn.addEventListener("click", () => {
  void run("Register failed", registerDefaults);
});

clearBtn.addEventListener("click", () => {
  void run("Unregister failed", async () => {
    await plugins.globalShortcut.unregisterAll();
    registered.clear();
    pressed.clear();
    renderShortcuts();
    setStatus("All global shortcuts unregistered.");
  });
});

window.addEventListener("beforeunload", () => {
  void plugins.globalShortcut.unregisterAll().catch(() => undefined);
});

async function init(): Promise<void> {
  await whenBridgeReady();
  if (!(await plugins.isAvailable("global_shortcut"))) {
    setStatus("global_shortcut plugin is not available.", "err");
    return;
  }
  renderShortcuts();
  renderLog();
  await syncRegistered();
  await registerDefaults();
}

init().catch((err) => {
  setStatus(String(err instanceof Error ? err.message : err), "err");
});
