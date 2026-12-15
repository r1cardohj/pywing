import "./style.css";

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
    </div>

    <div id="out">Connecting…</div>
  </div>
`;

const out = document.querySelector("#out");

async function waitForBridge(timeoutMs = 5000) {
  if (window.pywing) return;
  await new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error("bridge timeout")), timeoutMs);
    window.addEventListener(
      "pywing-ready",
      () => {
        clearTimeout(timer);
        resolve();
      },
      { once: true }
    );
  });
}

async function run(_label, fn) {
  try {
    await waitForBridge();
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
  run("greet", () => pywing.greet({ name }));
});

document.querySelector("#slow").addEventListener("click", () => {
  const name = document.querySelector("#name").value || "world";
  run("async", () => pywing.slow_greet({ name }));
});

waitForBridge()
  .then(() => {
    out.className = "ok";
    out.textContent = "Bridge ready.";
  })
  .catch(() => {
    out.className = "err";
    out.textContent = "Bridge not ready.";
  });
