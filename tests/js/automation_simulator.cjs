// Persistent multi-window JS probe simulator used by tests/test_automation.py.
// Protocol (JSON lines on stdin):
//   {"script": "..."}            -> run script in primary window (id 101)
//   {"script": "...", "win": N}  -> run script in window N's isolated context
// Emits {"type":"invoke","win":N,"cmd":...,"args":...} on stdout whenever page JS
// calls window.pywing.invoke(...).

const readline = require("node:readline");
const vm = require("node:vm");
const { createDomWindow, FakeEvent, FakeInput } = require("./fake_dom.cjs");

const contexts = new Map();

function getWindowContext(winId) {
  const key = String(winId);
  if (contexts.has(key)) return contexts.get(key);

  const dom = createDomWindow();
  const { document, body, window: baseWindow } = dom;

  const HTMLInputElement = FakeInput;
  const HTMLTextAreaElement = FakeInput;
  const HTMLSelectElement = FakeInput;

  const marker = `W${winId}`;

  const h1 = new dom.FakeElement("h1");
  h1.textContent = `Demo ${marker}`;
  body.appendChild(h1);

  const label = new dom.FakeElement("label", { for: `name-${winId}` });
  label.textContent = "Name";
  body.appendChild(label);

  const input = new dom.FakeElement("input", {
    type: "text",
    id: `name-${winId}`,
    "data-testid": "name-input",
  });
  input.value = "world";
  body.appendChild(input);

  const countBtn = new dom.FakeElement("button", { id: `count-${winId}` });
  countBtn.textContent = `Count ${marker}: 0`;
  let count = 0;
  countBtn.addEventListener("click", () => {
    setTimeout(() => {
      count += 1;
      countBtn.textContent = `Count ${marker}: ${count}`;
    }, 40);
  });
  body.appendChild(countBtn);

  const keyTarget = new dom.FakeElement("button", { id: `keys-${winId}` });
  keyTarget.textContent = "Key target";
  let lastKeys = "";
  keyTarget.addEventListener("keydown", (ev) => {
    lastKeys += (lastKeys ? "," : "") + ev.key + (ev.ctrlKey ? "+ctrl" : "");
    keyTarget.textContent = `Keys ${marker}: ${lastKeys}`;
  });
  body.appendChild(keyTarget);

  const sandbox = {
    document,
    location: { href: "pywing://localhost/" },
    navigator: { platform: "Win32" },
    HTMLInputElement,
    HTMLTextAreaElement,
    HTMLSelectElement,
    Event: FakeEvent,
    InputEvent: FakeEvent,
    MouseEvent: FakeEvent,
    KeyboardEvent: FakeEvent,
    requestAnimationFrame: (fn) => setTimeout(fn, 10),
    setTimeout,
    clearTimeout,
    setInterval,
    clearInterval,
    console,
    Promise,
    WeakMap,
    Map,
    WeakRef: undefined,
    Set,
    Object,
    Array,
    JSON,
    String,
    Number,
    Boolean,
    Math,
    Date,
    RegExp,
    Error,
  };
  sandbox.window = sandbox;
  sandbox.getComputedStyle = baseWindow.getComputedStyle;
  sandbox.pywing = {
    invoke: (cmd, args) => {
      process.stdout.write(JSON.stringify({ type: "invoke", win: winId, cmd, args }) + "\n");
      return Promise.resolve({ ok: true });
    },
  };
  const ctx = vm.createContext(sandbox);
  contexts.set(key, ctx);
  return ctx;
}

const rl = readline.createInterface({ input: process.stdin });
rl.on("line", (line) => {
  if (!line.trim()) return;
  try {
    const msg = JSON.parse(line);
    const ctx = getWindowContext(msg.win || 101);
    vm.runInContext(String(msg.script || ""), ctx);
  } catch (err) {
    process.stderr.write(String(err && err.stack || err) + "\n");
  }
});
