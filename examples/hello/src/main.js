import "./style.css";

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
  run("async", () => pywing.slow_greet({ name, delay_ms: 500 }));
});

document.querySelector("#stream").addEventListener("click", () => {
  const name = document.querySelector("#name").value || "world";
  run("stream", () => pywing.stream_greet({ name, steps: 5 }));
});

document.querySelector("#hide").addEventListener("click", () => {
  run("hide", () => pywing.hide_window());
});

document.querySelector("#open").addEventListener("click", () => {
  run("open", () =>
    pywing.open_window({ title: "pywing about", width: 420, height: 320 })
  );
});

document.querySelector("#quit").addEventListener("click", () => {
  run("quit", () => pywing.quit_app());
});

waitForBridge()
  .then(() => {
    out.className = "ok";
    out.textContent = "Bridge ready.";
    // Python -> JS events, pushed while stream_greet is still running.
    pywing.listen("greet-progress", ({ payload }) => {
      out.className = "";
      out.textContent = `Streaming ${payload.step}/${payload.total}…`;
    });
  })
  .catch(() => {
    out.className = "err";
    out.textContent = "Bridge not ready.";
  });
