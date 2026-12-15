import "./style.css";
import { whenBridgeReady } from "@pywing/api";
import { ping } from "pywing-plugin-counter";

const app = document.querySelector("#app");
if (!app) {
  throw new Error("#app not found");
}
app.innerHTML = `
  <div class="shell">
    <p class="brand">counter</p>
    <p class="lede">pywing package plugin demo — the backend comes from an installed Python package and the frontend from its npm package.</p>

    <div class="field">
      <label for="value">Message</label>
      <input id="value" value="hello" autocomplete="off" />
    </div>

    <div class="actions">
      <button id="ping" class="btn btn-primary" type="button">Call plugin</button>
    </div>

    <div id="out">Connecting…</div>
  </div>
`;

const out = document.querySelector<HTMLDivElement>("#out")!;

async function run(): Promise<void> {
  try {
    await whenBridgeReady();
    const value = document.querySelector<HTMLInputElement>("#value")?.value ?? "";
    out.className = "";
    out.textContent = "…";
    out.textContent = await ping(value);
    out.className = "ok";
  } catch (err) {
    out.className = "err";
    out.textContent = String(err instanceof Error ? err.message : err);
  }
}

document.querySelector("#ping")?.addEventListener("click", () => {
  void run();
});

whenBridgeReady()
  .then(() => {
    out.className = "ok";
    out.textContent = "Bridge ready.";
  })
  .catch((err) => {
    out.className = "err";
    out.textContent = String(err instanceof Error ? err.message : err);
  });
