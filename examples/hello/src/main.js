import "./style.css";
import { listen, whenBridgeReady } from "@pywing/api";
import {
  greet,
  hideWindow,
  openAboutWindow,
  quitApp,
  slowGreet,
  streamGreet,
} from "./commands.js";

const app = document.querySelector("#app");
app.innerHTML = `
  <div class="shell">
    <p class="brand">pywing</p>
    <p class="lede">Python desktop shell with a Vite front and live bridge.</p>

    <div class="field">
      <label for="name">Name</label>
      <input id="name" value="world" autocomplete="off" />
    </div>

    <div class="actions">
      <button id="greet" class="btn btn-primary" type="button">Greet</button>
      <button id="slow" class="btn btn-ghost" type="button">Async greet</button>
      <button id="stream" class="btn btn-ghost" type="button">Stream events</button>
    </div>

    <div class="tools">
      <button id="hide" type="button">Hide to tray</button>
      <button id="open" type="button">New window</button>
      <button id="quit" type="button">Quit</button>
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
  run("greet", () => greet(name));
});

document.querySelector("#slow").addEventListener("click", () => {
  const name = document.querySelector("#name").value || "world";
  run("async", () => slowGreet(name, 500));
});

document.querySelector("#stream").addEventListener("click", () => {
  const name = document.querySelector("#name").value || "world";
  run("stream", () =>
    streamGreet(name, 5, (payload) => {
      out.className = "";
      out.textContent = `Streaming ${payload.step}/${payload.total}…`;
    })
  );
});

document.querySelector("#hide").addEventListener("click", () => {
  run("hide", () => hideWindow());
});

document.querySelector("#open").addEventListener("click", () => {
  run("open", () => openAboutWindow());
});

document.querySelector("#quit").addEventListener("click", () => {
  run("quit", () => quitApp());
});

whenBridgeReady()
  .then(() => {
    out.className = "ok";
    out.textContent = "Bridge ready.";
    // Python -> JS events, pushed while stream_greet is still running.
    listen("greet-progress", ({ payload }) => {
      out.className = "";
      out.textContent = `Streaming ${payload.step}/${payload.total}…`;
    });
  })
  .catch(() => {
    out.className = "err";
    out.textContent = "Bridge not ready.";
  });

// Only benchmark builds use this URL and expose the opt-in backend commands.
if (new URLSearchParams(window.location.search).has("benchmark")) {
  import("./benchmark.js").then(({ runBenchmark }) => runBenchmark());
}
