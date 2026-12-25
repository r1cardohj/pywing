// Minimal DOM stub for exercising automation_probe.js under Node's vm.

function makeTextNode(text) {
  return { nodeType: 3, textContent: String(text), parentNode: null };
}

class FakeEvent {
  constructor(type, init = {}) {
    this.type = type;
    Object.assign(this, init);
    this.defaultPrevented = false;
  }
  preventDefault() {
    this.defaultPrevented = true;
  }
}

class FakeInput {}

Object.defineProperty(FakeInput.prototype, "value", {
  get() { return this._value == null ? "" : this._value; },
  set(v) { this._value = v; },
});

function makeElement(tagName, attrs = {}) {
  return new FakeElement(tagName, attrs);
}

class FakeElement {
  constructor(tagName, attrs = {}) {
    this.nodeType = 1;
    this.tagName = String(tagName).toUpperCase();
    this.attributes = {};
    this.childNodes = [];
    this.children = [];
    this.parentNode = null;
    this.style = { display: "block", visibility: "visible", opacity: "1", cursor: "default" };
    this.listeners = {};
    this.dispatched = [];
    this.clickCount = 0;
    this.selectionStart = 0;
    this.selectionEnd = 0;
    this._value = "";
    this.disabled = false;
    this.checked = false;
    this.readOnly = false;
    this.hidden = false;
    this._rect = { left: 10, top: 10, width: 120, height: 32 };
    for (const [k, v] of Object.entries(attrs)) {
      this.setAttribute(k, v);
    }
  }

  get value() { return this._value == null ? "" : this._value; }
  set value(v) { this._value = String(v); }

  get id() { return this.getAttribute("id") || ""; }
  set id(v) { this.setAttribute("id", v); }

  get isConnected() {
    let cur = this;
    while (cur.parentNode) cur = cur.parentNode;
    return Boolean(cur._isRoot || cur._isBody);
  }

  get innerText() { return this._collectText(); }
  get textContent() { return this._collectText(); }
  set textContent(v) {
    this.childNodes = [makeTextNode(String(v))];
    this.childNodes[0].parentNode = this;
    this.children = [];
  }

  _collectText() {
    let out = "";
    for (const c of this.childNodes) {
      out += c.nodeType === 3 ? String(c.textContent || "") : c.innerText;
    }
    return out;
  }

  get labels() {
    if (!this.id) return [];
    const root = this._rootDoc();
    if (!root) return [];
    const all = root.querySelectorAll("label");
    return all.filter((l) => l.getAttribute("for") === this.id);
  }

  _rootDoc() {
    let cur = this;
    while (cur.parentNode) cur = cur.parentNode;
    return cur._ownerDocument || null;
  }

  setAttribute(name, value) {
    const v = String(value);
    this.attributes[name] = v;
    if (name === "type" && v === "password") this._type = v;
  }
  getAttribute(name) {
    return Object.prototype.hasOwnProperty.call(this.attributes, name)
      ? this.attributes[name]
      : null;
  }
  hasAttribute(name) {
    return Object.prototype.hasOwnProperty.call(this.attributes, name);
  }
  removeAttribute(name) {
    delete this.attributes[name];
  }

  appendChild(child) {
    if (child.parentNode) child.parentNode.removeChild(child);
    child.parentNode = this;
    this.childNodes.push(child);
    if (child.nodeType === 1) this.children.push(child);
    return child;
  }

  removeChild(child) {
    this.childNodes = this.childNodes.filter((c) => c !== child);
    this.children = this.children.filter((c) => c !== child);
    child.parentNode = null;
    return child;
  }

  closest(selector) {
    const checks = selector.split(",").map((s) => s.trim());
    let cur = this;
    while (cur && cur.nodeType === 1) {
      for (const sel of checks) {
        if (sel === "[hidden]" && cur.hidden) return cur;
        if (sel === "[inert]" && cur.hasAttribute("inert")) return cur;
        if (sel === "[aria-hidden='true']" && cur.getAttribute("aria-hidden") === "true") return cur;
      }
      cur = cur.parentNode;
    }
    return null;
  }

  getBoundingClientRect() {
    return this._rect;
  }

  focus() {
    const doc = this._rootDoc();
    if (doc) doc.activeElement = this;
  }

  scrollIntoView() {}

  setSelectionRange(start, end) {
    this.selectionStart = start;
    this.selectionEnd = end;
  }

  addEventListener(type, fn) {
    (this.listeners[type] || (this.listeners[type] = [])).push(fn);
  }

  dispatchEvent(ev) {
    ev.target = this;
    this.dispatched.push(ev);
    for (const fn of this.listeners[ev.type] || []) fn(ev);
    return !ev.defaultPrevented;
  }

  click() {
    const type = (this.getAttribute("type") || "").toLowerCase();
    if (!this.disabled) {
      if (this.tagName === "INPUT" && type === "checkbox") this.checked = !this.checked;
      else if (this.tagName === "INPUT" && type === "radio") this.checked = true;
      this.clickCount++;
    }
    this.dispatchEvent(new FakeEvent("click", { bubbles: true }));
  }

  matchesSimple(simple) {
    // Supports tag, #id, .cls, [attr], [attr="val"] combinations in one compound.
    const re = /([.#]?[^.#[\]]+|\[[^\]]+\])/g;
    const tokens = simple.match(re) || [];
    for (const tok of tokens) {
      if (tok.startsWith("#")) {
        if (this.id !== tok.slice(1)) return false;
      } else if (tok.startsWith(".")) {
        const cls = (this.getAttribute("class") || "").split(/\s+/);
        if (!cls.includes(tok.slice(1))) return false;
      } else if (tok.startsWith("[")) {
        const inner = tok.slice(1, -1);
        const eq = inner.indexOf("=");
        if (eq === -1) {
          if (!this.hasAttribute(inner.trim()) && !(inner.trim() === "hidden" && this.hidden)) return false;
        } else {
          const attr = inner.slice(0, eq).trim();
          let val = inner.slice(eq + 1).trim();
          val = val.replace(/^["']|["']$/g, "");
          if (this.getAttribute(attr) !== val) return false;
        }
      } else if (tok !== "*") {
        if (this.tagName.toLowerCase() !== tok.toLowerCase()) return false;
      }
    }
    return true;
  }

  matchesSelector(selector) {
    const groups = selector.split(",").map((s) => s.trim()).filter(Boolean);
    for (const group of groups) {
      // Split on whitespace outside brackets/quotes for descendant combinators.
      const parts = [];
      let depth = 0, quoteCh = null, cur = "";
      for (const ch of group) {
        if (quoteCh) {
          cur += ch;
          if (ch === quoteCh) quoteCh = null;
        } else if (ch === '"' || ch === "'") {
          quoteCh = ch; cur += ch;
        } else if (ch === "[") { depth++; cur += ch; }
        else if (ch === "]") { depth--; cur += ch; }
        else if (/\s/.test(ch) && depth === 0) {
          if (cur) { parts.push(cur); cur = ""; }
        } else cur += ch;
      }
      if (cur) parts.push(cur);
      if (!parts.length) continue;
      if (!this.matchesSimple(parts[parts.length - 1])) continue;
      let ancestor = this.parentNode;
      let ok = true;
      for (let i = parts.length - 2; i >= 0; i--) {
        while (ancestor && ancestor.nodeType === 1 && !ancestor.matchesSimple(parts[i])) {
          ancestor = ancestor.parentNode;
        }
        if (!ancestor || ancestor.nodeType !== 1) { ok = false; break; }
        ancestor = ancestor.parentNode;
      }
      if (ok) return true;
    }
    return false;
  }

  querySelectorAll(selector) {
    const out = [];
    const walk = (el) => {
      if (el.matchesSelector(selector)) out.push(el);
      for (const c of el.children) walk(c);
    };
    for (const c of this.children) walk(c);
    return out;
  }

  querySelector(selector) {
    return this.querySelectorAll(selector)[0] || null;
  }
}

function createDomWindow() {
  const documentElement = new FakeElement("html");
  documentElement._isRoot = true;
  const body = new FakeElement("body");
  body._isBody = true;
  documentElement.appendChild(body);

  const document = {
    title: "Fake Pywing App",
    activeElement: body,
    body,
    documentElement,
    getElementById(id) {
      return documentElement.querySelector("#" + id) || (documentElement.id === id ? documentElement : null);
    },
    getElementsByName(name) {
      return documentElement.querySelectorAll(`[name="${name}"]`);
    },
    querySelector(sel) { return documentElement.querySelector(sel); },
    querySelectorAll(sel) { return documentElement.querySelectorAll(sel); },
  };
  documentElement._ownerDocument = document;
  body._ownerDocument = document;
  const origAppend = FakeElement.prototype.appendChild;
  FakeElement.prototype.appendChild = function (child) {
    const r = origAppend.call(this, child);
    child._ownerDocument = this._ownerDocument || (this._isRoot ? document : null);
    return r;
  };

  const window = {
    getComputedStyle(el) { return el.style || { display: "block", visibility: "visible", opacity: "1", cursor: "default" }; },
    Event: FakeEvent,
    InputEvent: FakeEvent,
    MouseEvent: FakeEvent,
    KeyboardEvent: FakeEvent,
  };

  return { window, document, body, documentElement, FakeElement, FakeEvent, FakeInput };
}

module.exports = { createDomWindow, FakeElement, FakeEvent, FakeInput, makeTextNode };
