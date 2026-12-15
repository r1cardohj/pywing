import "./style.css";
import { invoke, listen, whenBridgeReady } from "@pywing/api";

const app = document.querySelector("#app");
app.innerHTML = `
  <div class="shell">
    <p class="brand">pywing</p>
    <p class="lede">__PYWING_TITLE__ — Vite front, Python back, live bridge.</p>

    <div class="field">
      <label for="name">Name</label>
      <input id="name" value="world" autocomplete="off" />
    </div>

    <div class="actions">
      <button id="greet" class="btn btn-primary" type="button">Greet</button>
      <button id="slow" class="btn btn-ghost" type="button">Async greet</button>
      <button id="stream" class="btn btn-ghost" type="button">Stream events</button>
    </div>

    <div id="out">Connecting…</div>
  </div>
`;

const out = document.querySelector("#out");

async function run(_label, fn) {
  try {
    await whenBridgeReady();
    out.className = "";
    out.textContent = "…";
    out.textContent = String(await fn());
    out.className = "ok";
  } catch (err) {
    out.className = "err";
    out.textContent = String(err?.message ?? err);
  }
}

document.querySelector("#greet").addEventListener("click", () => {
  const name = document.querySelector("#name").value || "world";
  run("greet", () => invoke("greet", { name }));
});

document.querySelector("#slow").addEventListener("click", () => {
  const name = document.querySelector("#name").value || "world";
  run("async", () => invoke("slow_greet", { name }));
});

document.querySelector("#stream").addEventListener("click", () => {
  const name = document.querySelector("#name").value || "world";
  run("stream", () => invoke("stream_greet", { name, steps: 5 }));
});

whenBridgeReady()
  .then(() => {
    out.className = "ok";
    out.textContent = "Bridge ready.";
    listen("greet-progress", ({ payload }) => {
      out.className = "";
      out.textContent = `Streaming ${payload.step}/${payload.total}…`;
    });
  })
  .catch(() => {
    out.className = "err";
    out.textContent = "Bridge not ready.";
  });
