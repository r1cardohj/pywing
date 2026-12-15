import "./style.css";
import { whenBridgeReady } from "@pywing/api";
import {
  getCount,
  increment,
  onCounterChanged,
  reset,
  type CounterSnapshot,
} from "pywing-plugin-counter";

const app = document.querySelector("#app");
if (!app) {
  throw new Error("#app not found");
}
app.innerHTML = `
  <div class="shell">
    <p class="lede">pywing package plugin demo — backend from an installed Python package, typed frontend from its npm package.</p>
    <p id="count" class="brand">…</p>
    <div class="actions">
      <button id="increment" class="btn btn-primary" type="button">Increment</button>
      <button id="reset" class="btn btn-ghost" type="button">Reset</button>
    </div>
    <div id="out">Connecting…</div>
  </div>
`;

const countEl = document.querySelector<HTMLParagraphElement>("#count")!;
const out = document.querySelector<HTMLDivElement>("#out")!;

let unlisten: (() => void) | undefined;

function render(snapshot: CounterSnapshot, note = ""): void {
  countEl.textContent = String(snapshot.count);
  out.className = "ok";
  out.textContent =
    note ||
    `start=${snapshot.start}, step=${snapshot.step}, count=${snapshot.count}`;
}

async function run(fn: () => Promise<void>): Promise<void> {
  try {
    await whenBridgeReady();
    await fn();
  } catch (err) {
    out.className = "err";
    out.textContent = String(err instanceof Error ? err.message : err);
  }
}

async function init(): Promise<void> {
  await whenBridgeReady();
  unlisten = onCounterChanged((snapshot) => {
    render(snapshot, `event counter-changed -> count=${snapshot.count}`);
  });
  render(await getCount(), "Plugin loaded from pywing.toml.");
}

document.querySelector("#increment")?.addEventListener("click", () => {
  void run(async () => {
    const next = await increment();
    render(next, `increment() -> count=${next.count}`);
  });
});

document.querySelector("#reset")?.addEventListener("click", () => {
  void run(async () => {
    const next = await reset();
    render(next, `reset() -> count=${next.count}`);
  });
});

window.addEventListener("beforeunload", () => {
  unlisten?.();
});

init().catch((err) => {
  out.className = "err";
  out.textContent = String(err instanceof Error ? err.message : err);
});
