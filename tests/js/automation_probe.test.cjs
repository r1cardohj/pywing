const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { createDomWindow, FakeEvent, FakeInput } = require("./fake_dom.cjs");

const source = fs.readFileSync(
  path.join(__dirname, "..", "..", "src", "pywing", "plugins", "automation_probe.js"),
  "utf8"
);

function buildContext() {
  const dom = createDomWindow();
  const { window, document, body, FakeElement } = dom;

  class TextArea extends FakeElement {
    constructor() { super("textarea"); this._value = ""; }
  }
  class Select extends FakeElement {}
  Object.defineProperty(TextArea.prototype, "value", {
    get() { return this._value == null ? "" : this._value; },
    set(v) { this._value = v; },
  });
  Object.defineProperty(Select.prototype, "value", {
    get() { return this._value == null ? "" : this._value; },
    set(v) { this._value = v; },
  });

  const sandbox = {
    document,
    location: { href: "pywing://localhost/" },
    navigator: { platform: "Win32" },
    HTMLInputElement: FakeInput,
    HTMLTextAreaElement: TextArea,
    HTMLSelectElement: Select,
    Event: FakeEvent,
    InputEvent: FakeEvent,
    MouseEvent: FakeEvent,
    KeyboardEvent: FakeEvent,
    MutationObserver: undefined,
    requestAnimationFrame: (fn) => setTimeout(fn, 5),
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
  window.getComputedStyle = sandbox.getComputedStyle = window.getComputedStyle;
  sandbox.window = sandbox;
  const ctx = vm.createContext(sandbox);
  vm.runInContext(source, ctx);
  return { ctx, dom, el: (tag, attrs) => new FakeElement(tag, attrs) };
}

function add(parent, tag, attrs = {}, text = null) {
  const node = new parent.constructor(tag, attrs);
  if (text !== null) node.appendChild({ nodeType: 3, textContent: text, parentNode: node });
  // Use parent's appendChild so parent pointers and ownerDocument stay right.
  parent.appendChild(node);
  return node;
}

async function main() {
  const { ctx, dom } = buildContext();
  const { body, document } = dom;
  const run = (req) => ctx.window.__pywingAutomation.run(req);

  // Build a small app UI:
  const h1 = new body.constructor("h1"); h1.textContent = "Counter Demo"; body.appendChild(h1);
  const label = new body.constructor("label", { for: "name-input" }); label.textContent = "Your name"; body.appendChild(label);
  const input = new body.constructor("input", { type: "text", id: "name-input", name: "name", "data-testid": "name-field", placeholder: "Type name" });
  input.value = "world";
  body.appendChild(input);

  const pwd = new body.constructor("input", { type: "password", id: "pwd" });
  pwd.value = "s3cr3t";
  body.appendChild(pwd);

  const cb = new body.constructor("input", { type: "checkbox", id: "cb" });
  cb.checked = true;
  body.appendChild(cb);

  const btn = new body.constructor("button", { id: "add-btn", "data-testid": "add" }); btn.textContent = "Add"; body.appendChild(btn);
  const disabledBtn = new body.constructor("button", { id: "dis-btn", disabled: "1" }); disabledBtn.disabled = true; disabledBtn.textContent = "Nope"; body.appendChild(disabledBtn);

  const hiddenBtn = new body.constructor("button", { id: "hidden-btn" });
  hiddenBtn._rect = { left: 0, top: 0, width: 0, height: 0 };
  body.appendChild(hiddenBtn);

  const ariaHiddenDiv = new body.constructor("div", { "aria-hidden": "true" });
  const hiddenChildBtn = new body.constructor("button", { id: "aria-hidden-child" });
  ariaHiddenDiv.appendChild(hiddenChildBtn);
  body.appendChild(ariaHiddenDiv);

  // 1. Snapshot & refs
  const snap1 = await run({ action: "snapshot" });
  assert(snap1.entries.length > 0);
  const text1 = snap1.entries.map((e) => "  ".repeat(e.indent) + e.line).join("\n");
  assert(text1.includes('[heading] "Counter Demo"'), text1);
  assert(text1.includes('[textField] "Your name" placeholder="Type name" value="world"'), text1);
  assert(text1.includes("key=name-field"), text1);
  assert(text1.includes("password"), text1);
  assert(!text1.includes("s3cr3t"), "password value leaked: " + text1);
  assert(text1.includes('[checkBox]') && text1.includes("checked"), text1);
  assert(text1.includes('[button] "Add" key=add'), text1);
  assert(text1.includes("disabled"), text1);
  assert(!text1.includes("hidden-btn"), text1);
  assert(!text1.includes("aria-hidden-child"), text1);

  const interactiveSnap = await run({ action: "snapshot", interactive: true });
  const iText = interactiveSnap.entries.map((e) => e.line).join("\n");
  assert(!iText.includes("[heading]"), iText);
  assert(iText.includes('[button] "Add"'), iText);

  const inputEntry = snap1.entries.find((e) => e.line.includes("key=name-field"));
  const addBtnEntry = snap1.entries.find((e) => e.line.includes('[button] "Add"'));
  assert(inputEntry && addBtnEntry);
  const inputRef = inputEntry.ref;
  const addBtnRef = addBtnEntry.ref;

  // Refs stay stable across snapshots.
  const snap1b = await run({ action: "snapshot" });
  assert.equal(snap1b.entries.find((e) => e.line.includes('[button] "Add"')).ref, addBtnRef);

  // Idempotent re-injection keeps state and refs.
  vm.runInContext(source, ctx);
  const afterReinject = await run({ action: "snapshot" });
  assert.equal(afterReinject.entries.find((e) => e.line.includes('[button] "Add"')).ref, addBtnRef);

  // 2. fill via key= selector and CSS selector
  await run({ action: "fill", selector: "key=name-field", value: "Ada" });
  assert.equal(input.value, "Ada");
  const inputEvents = input.dispatched.map((e) => e.type);
  assert(inputEvents.includes("input") && inputEvents.includes("change"), inputEvents.join(","));

  await run({ action: "fill", selector: "#name-input", value: "Bob" });
  assert.equal(input.value, "Bob");

  await assert.rejects(run({ action: "fill", selector: "#add-btn", value: "x" }), /not editable/);

  // 3. click / press toggles and clicks
  await run({ action: "press", selector: "@e" + addBtnRef.slice(2), settle: false });
  assert.equal(btn.clickCount, 1);

  const beforeChecked = cb.checked;
  await run({ action: "click", selector: "#cb" });
  assert.equal(cb.checked, !beforeChecked);

  // 4. Stale ref handling
  const tempBtn = new body.constructor("button", { id: "temp-btn" }); tempBtn.textContent = "Temp";
  body.appendChild(tempBtn);
  const snapWithTemp = await run({ action: "snapshot" });
  const tempRef = snapWithTemp.entries.find((e) => e.line.includes('"Temp"')).ref;
  body.removeChild(tempBtn);
  await assert.rejects(run({ action: "click", selector: tempRef }), /stale ref/);

  // 5. key chords and type at caret
  let lastKey = null;
  input.addEventListener("keydown", (ev) => { lastKey = ev; });
  input.focus();
  await run({ action: "key", keys: ["Enter", "CmdOrCtrl+A"] });
  assert.equal(lastKey.key, "A");
  assert.equal(lastKey.ctrlKey, true);
  assert.equal(lastKey.metaKey, false);

  input.value = "hello";
  input.selectionStart = 1;
  input.selectionEnd = 4;
  await run({ action: "type", text: "X" });
  assert.equal(input.value, "hXo");

  // 6. text action returns input value or textContent
  const tIn = await run({ action: "text", selector: "#name-input" });
  assert.equal(tIn.value, "hXo");
  const tBtn = await run({ action: "text", selector: addBtnRef });
  assert.equal(tBtn.value, "Add");
  const tPwd = await run({ action: "text", selector: "#pwd" });
  assert.equal(tPwd.value, "");

  // 7. eval expressions, promises, statements, JSON-safe values
  const ev1 = await run({ action: "eval", expr: "1 + 2" });
  assert.equal(ev1.result, 3);
  const ev2 = await run({ action: "eval", expr: "await Promise.resolve(21 * 2)" });
  assert.equal(ev2.result, 42);
  const ev3 = await run({ action: "eval", expr: "const x = {a: 1}; x.b = document.querySelector('#add-btn'); x.self = x; return x;" });
  assert.equal(ev3.result.a, 1);
  assert.equal(ev3.result.b, "<button#add-btn>");
  assert.equal(ev3.result.self, "[circular]");

  // 8. settle waits for a delayed DOM change and returns updated entries
  setTimeout(() => { btn.textContent = "Added!"; }, 40);
  const settled = await run({ action: "click", selector: addBtnRef, settle: true, timeoutMs: 2000, quietMs: 60 });
  assert(settled.entries.some((e) => e.line.includes('"Added!"')), JSON.stringify(settled.entries));

  void document;
  console.log("automation_probe.test.cjs: all assertions passed");
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
