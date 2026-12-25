import "./style.css";
import mascotUrl from "./assets/mascot.png";
import logoUrl from "./assets/logo.svg";
import { whenBridgeReady } from "@pywing/api";
import { api, events } from "./generated/pywing";

document.querySelector<HTMLElement>("#app")!.innerHTML = `
  <div class="page">
    <header class="topbar">
      <div class="brand">
        <span class="brand-mark"><img src="${logoUrl}" alt="" /></span>
        <span class="brand-name">pywing</span>
        <span class="brand-slash">/</span>
        <span class="brand-app">__PYWING_TITLE__</span>
      </div>
      <div class="status" id="status" data-state="connecting">
        <span class="status-dot"></span>
        <span id="status-text">Connecting to Python…</span>
      </div>
    </header>

    <main class="hero">
      <section class="intro">
        <p class="eyebrow"><span class="eyebrow-dot"></span>First flight</p>
        <h1>__PYWING_TITLE__</h1>
        <p class="lede">
          Your Vite frontend just landed in a native desktop window. This page
          is wired straight to <code>src-pywing/main.py</code> with pywing typed
          IPC — send it a command and watch Python answer.
        </p>
      </section>

      <aside class="side">
        <div class="stage" id="stage">
          <div class="stage-sun"></div>
          <div class="stage-ring"></div>
          <span class="tag tag-a">invoke()</span>
          <span class="tag tag-b">@command</span>
          <span class="tag tag-c">typed_event()</span>
          <img
            class="mascot"
            src="${mascotUrl}"
            alt="pywing mascot — a green winged snake"
          />
          <div class="bubble" id="bubble" role="status">
            Hi! I'm the pywing mascot. Let's wake up Python.
          </div>
        </div>

        <ol class="steps">
          <li>
            <span class="step-num">1</span>
            <div>
              <code>src/main.ts</code>
              <span>Change this page — Vite hot-reloads it.</span>
            </div>
          </li>
          <li>
            <span class="step-num">2</span>
            <div>
              <code>src-pywing/main.py</code>
              <span>Change Python — the app restarts and types update.</span>
            </div>
          </li>
          <li>
            <span class="step-num">3</span>
            <div>
              <code>pyw build</code>
              <span>Bundle a standalone desktop app.</span>
            </div>
          </li>
        </ol>
      </aside>

      <section class="playground">
        <div class="playground-head">
          <div>
            <h2>Bridge playground</h2>
            <p>Call typed Python commands and watch typed events stream back.</p>
          </div>
          <span class="meta" id="runtime-info">python · —</span>
        </div>

        <div class="controls">
          <label class="field" for="name">
            <span>Name</span>
            <input id="name" value="world" autocomplete="off" spellcheck="false" />
          </label>
          <div class="actions">
            <button id="greet" class="btn btn-primary" type="button">Say hello</button>
            <button id="slow" class="btn" type="button">Async hello</button>
            <button id="stream" class="btn" type="button">Stream events</button>
            <button id="tokens" class="btn" type="button">Async stream</button>
          </div>
        </div>

        <div class="terminal" aria-live="polite">
          <div class="terminal-bar">
            <span class="dot red"></span>
            <span class="dot amber"></span>
            <span class="dot green"></span>
            <span class="terminal-title">src-pywing/main.py</span>
            <span class="progress" id="progress" hidden><span id="progress-fill"></span></span>
          </div>
          <div class="terminal-body">
            <p class="command-line">
              <span class="prompt">›</span>
              <span id="command-text">ready when you are</span>
            </p>
            <p class="result" id="out">Connecting…</p>
          </div>
        </div>
      </section>
    </main>

    <footer class="footer">
      <span id="version-line">pywing · Python · system WebView</span>
      <span class="footer-tip">Press Enter to say hello</span>
    </footer>
  </div>
`;

function $(selector: string): HTMLElement {
  const el = document.querySelector<HTMLElement>(selector);
  if (!el) throw new Error(`missing element ${selector}`);
  return el;
}

const statusEl = $("#status");
const statusText = $("#status-text");
const out = $("#out");
const bubble = $("#bubble");
const stage = $("#stage");
const commandText = $("#command-text");
const progress = $("#progress");
const progressFill = $("#progress-fill");
const runtimeInfo = $("#runtime-info");
const versionLine = $("#version-line");
const nameInput = $("#name") as HTMLInputElement;
const actionButtons = Array.from(
  document.querySelectorAll<HTMLButtonElement>(".actions .btn")
);

let connected = false;
let busy = false;
let progressHideTimer: number | undefined;

function setStatus(state: string, text: string): void {
  statusEl.dataset.state = state;
  statusText.textContent = text;
}

function setBubble(text: string, tone = ""): void {
  bubble.textContent = text;
  bubble.dataset.tone = tone;
  bubble.classList.remove("pop");
  void bubble.offsetWidth;
  bubble.classList.add("pop");
}

function cheer(): void {
  stage.classList.remove("cheer");
  void stage.offsetWidth;
  stage.classList.add("cheer");
  window.setTimeout(() => stage.classList.remove("cheer"), 700);
}

function setBusy(next: boolean): void {
  busy = next;
  for (const button of actionButtons) {
    button.disabled = next;
  }
}

function currentName(): string {
  return nameInput.value.trim() || "world";
}

function describeCall(cmd: string, args: Record<string, unknown>): string {
  return `api.${cmd}(${JSON.stringify(args)})`;
}

async function run(
  labelCmd: string,
  args: Record<string, unknown>,
  fn: () => Promise<string>,
  { streaming = false }: { streaming?: boolean } = {}
): Promise<void> {
  if (busy) {
    return;
  }
  if (!connected) {
    out.className = "result err";
    out.textContent = "Bridge unavailable — start the app with `pyw dev`.";
    setBubble("I need the desktop window to reach Python!", "err");
    return;
  }

  if (progressHideTimer !== undefined) window.clearTimeout(progressHideTimer);
  progress.hidden = !streaming;
  progressFill.style.width = "0%";
  commandText.textContent = describeCall(labelCmd, args);
  out.className = "result pending";
  out.textContent = streaming ? "Waiting for the first event…" : "Running…";
  setBusy(true);

  try {
    await whenBridgeReady();
    const value = await fn();
    out.textContent = String(value);
    out.className = "result ok";
    setBubble(String(value), "ok");
    cheer();
  } catch (err: unknown) {
    const message = err instanceof Error && err.message ? err.message : String(err);
    out.textContent = message;
    out.className = "result err";
    setBubble("Ouch — that command hit a snag.", "err");
  } finally {
    setBusy(false);
    if (streaming) {
      progressHideTimer = window.setTimeout(() => {
        progress.hidden = true;
      }, 900);
    }
  }
}

$("#greet").addEventListener("click", () => {
  const name = currentName();
  void run("greet", { name }, () => api.greet({ name }));
});

$("#slow").addEventListener("click", () => {
  const name = currentName();
  void run("slowGreet", { name }, () => api.slowGreet({ name }));
});

$("#stream").addEventListener("click", () => {
  const name = currentName();
  void run(
    "streamGreet",
    { name, steps: 5 },
    () => api.streamGreet({ name, steps: 5 }),
    { streaming: true }
  );
});

let streamAbort: AbortController | undefined;

$("#tokens").addEventListener("click", async () => {
  const button = $("#tokens") as HTMLButtonElement;
  if (streamAbort) {
    streamAbort.abort();
    return;
  }
  if (!connected) {
    out.className = "result err";
    out.textContent = "Bridge unavailable — start the app with `pyw dev`.";
    return;
  }
  const ac = new AbortController();
  streamAbort = ac;
  button.textContent = "Cancel stream";
  commandText.textContent = "api.streamTokens(args, { signal })";
  out.className = "result pending";
  let text = "";
  try {
    await whenBridgeReady();
    for await (const token of api.streamTokens(
      { name: currentName(), steps: 8 },
      { signal: ac.signal }
    )) {
      text += token;
      out.textContent = text;
    }
    out.className = "result ok";
    setBubble(text.trim(), "ok");
  } catch (err: unknown) {
    if (err instanceof Error && err.name === "AbortError") {
      out.textContent = `${text} (cancelled)`;
    } else {
      out.className = "result err";
      out.textContent = err instanceof Error ? err.message : String(err);
    }
  } finally {
    streamAbort = undefined;
    button.textContent = "Async stream";
  }
});

nameInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter") {
    event.preventDefault();
    ($("#greet") as HTMLButtonElement).click();
  }
});

whenBridgeReady()
  .then(async () => {
    connected = true;
    setStatus("online", "Bridge online");
    out.className = "result ok";
    out.textContent = "Bridge ready — say hello to Python.";
    setBubble("Bridge online! I can hear Python loud and clear.");

    events.greetProgress.on((payload) => {
      const { step, total } = payload;
      const pct = Math.min(100, Math.round((step / Math.max(1, total)) * 100));
      progress.hidden = false;
      progressFill.style.width = `${pct}%`;
      out.className = "result pending";
      out.textContent = `Streaming ${step}/${total}…`;
      setBubble(`Streaming event ${step} of ${total}…`);
    });

    try {
      const info = await api.appInfo();
      runtimeInfo.textContent = `Python ${info.python} · ${info.os}`;
      versionLine.textContent = `pywing ${info.pywing} · Python ${info.python} · ${info.os}`;
    } catch {
      // app_info is a template convenience; the bridge still works without it.
    }
  })
  .catch(() => {
    connected = false;
    setStatus("offline", "Browser preview");
    out.className = "result";
    out.textContent =
      "Preview mode — run `pyw dev` to connect the Python backend.";
    setBubble("I'm in a plain browser right now. Launch the app to wake Python!");
  });
