(function () {
  if (window.__pywingAutomation) {
    return;
  }

  const INTERACTIVE_ROLES = new Set([
    "button",
    "link",
    "checkBox",
    "radio",
    "slider",
    "textField",
    "comboBox",
    "switch",
    "tab",
    "menuItem",
    "menuItemCheckBox",
    "menuItemRadio",
    "option",
    "searchbox",
    "spinButton",
  ]);

  let nextRef = 1;
  const elToRef = new WeakMap();
  const refToEl = new Map();

  function makeWeakRef(el) {
    return typeof WeakRef === "function" ? new WeakRef(el) : { deref: () => el };
  }

  function refFor(el) {
    let ref = elToRef.get(el);
    if (!ref) {
      ref = "@e" + nextRef++;
      elToRef.set(el, ref);
      refToEl.set(ref, makeWeakRef(el));
    }
    return ref;
  }

  function normalizeSelector(sel) {
    return String(sel == null ? "" : sel).trim();
  }

  function isRefSelector(sel) {
    return /^@?e\d+$/i.test(sel);
  }

  function resolveElement(sel) {
    const s = normalizeSelector(sel);
    if (!s) {
      throw new Error("empty selector: pass a ref like @e2 or a CSS selector");
    }
    if (isRefSelector(s)) {
      const key = s[0] === "@" ? s.toLowerCase() : "@" + s.toLowerCase();
      const entry = refToEl.get(key);
      const el = entry && entry.deref();
      if (!el || !el.isConnected) {
        throw new Error(
          "stale ref " +
            key +
            ": its element is gone; run snapshot for fresh refs"
        );
      }
      return el;
    }
    if (s.startsWith("key=")) {
      const key = s.slice(4).replace(/^["']|["']$/g, "");
      const attrSelectors = [
        '[data-testid="' + cssEscape(key) + '"]',
        '[data-key="' + cssEscape(key) + '"]',
      ];
      for (const css of attrSelectors) {
        const match = document.querySelector(css);
        if (match && isVisible(match)) return match;
      }
      const byId = document.getElementById(key) || document.getElementsByName(key)[0];
      if (byId && isVisible(byId)) return byId;
      throw new Error("no visible element found for " + s);
    }
    let match = null;
    try {
      match = document.querySelector(s);
    } catch (err) {
      throw new Error("invalid selector " + JSON.stringify(s) + ": " + (err && err.message || err));
    }
    if (!match) {
      throw new Error("no element matches selector " + JSON.stringify(s));
    }
    return match;
  }

  function cssEscape(value) {
    if (typeof CSS !== "undefined" && typeof CSS.escape === "function") {
      return CSS.escape(value);
    }
    return String(value).replace(/["\\]/g, "\\$&");
  }

  function cleanText(text, maxLen) {
    const collapsed = String(text == null ? "" : text).replace(/\s+/g, " ").trim();
    if (collapsed.length > maxLen) {
      return collapsed.slice(0, maxLen - 1) + "…";
    }
    return collapsed;
  }

  function quote(value, maxLen) {
    return '"' + cleanText(value, maxLen).replace(/\\/g, "\\\\").replace(/"/g, '\\"') + '"';
  }

  function isVisible(el) {
    if (!el || el.nodeType !== 1) return false;
    if (typeof el.getBoundingClientRect !== "function") return true;
    if (el.closest) {
      try {
        if (el.closest("[hidden], [inert], [aria-hidden='true']")) return false;
      } catch (_) {
        // Minimal DOM stubs may not support selector lists in closest.
        if (el.hidden || el.getAttribute("aria-hidden") === "true") return false;
      }
    }
    if (el.getAttribute("aria-hidden") === "true" || el.hidden) return false;
    const rect = el.getBoundingClientRect();
    if (!(rect.width > 0) || !(rect.height > 0)) return false;
    if (typeof window.getComputedStyle === "function") {
      try {
        const style = window.getComputedStyle(el);
        if (
          style &&
          (style.display === "none" ||
            style.visibility === "hidden" ||
            style.opacity === "0")
        ) {
          return false;
        }
      } catch (_) {}
    }
    return true;
  }

  function roleOf(el) {
    const explicit = (el.getAttribute("role") || "").trim().split(/\s+/)[0];
    if (explicit) return explicit;
    const tag = (el.tagName || "").toLowerCase();
    if (tag === "button" || tag === "summary") return "button";
    if (tag === "a") return el.getAttribute("href") != null ? "link" : "generic";
    if (tag === "input") {
      const type = String(el.getAttribute("type") || "text").toLowerCase();
      if (type === "checkbox") return "checkBox";
      if (type === "radio") return "radio";
      if (type === "range") return "slider";
      if (type === "button" || type === "submit" || type === "reset") return "button";
      if (type === "search") return "searchbox";
      if (type === "number") return "spinButton";
      if (type === "hidden") return "generic";
      return "textField";
    }
    if (tag === "textarea") return "textField";
    if (tag === "select") return "comboBox";
    const ce = el.getAttribute("contenteditable");
    if (ce === "true" || ce === "") return "textField";
    if (/^h[1-6]$/.test(tag)) return "heading";
    if (tag === "nav") return "navigation";
    if (tag === "main") return "main";
    if (tag === "header") return "banner";
    if (tag === "footer") return "contentInfo";
    if (tag === "aside") return "complementary";
    if (tag === "form") return "form";
    if (tag === "dialog") return "dialog";
    if (tag === "img") return "image";
    if (tag === "ul" || tag === "ol") return "list";
    if (tag === "li") return "listItem";
    if (tag === "table") return "table";
    if (tag === "tr") return "row";
    if (tag === "td") return "cell";
    if (tag === "th") return "columnHeader";
    if (tag === "label") return "text";
    if (tag === "p") return "text";
    return "generic";
  }

  function isInteractive(el, role) {
    if (INTERACTIVE_ROLES.has(role)) return true;
    if (el.hasAttribute("onclick") || el.hasAttribute("tabindex")) {
      const tabindex = parseInt(el.getAttribute("tabindex") || "0", 10);
      if (!Number.isNaN(tabindex) && tabindex >= 0) return true;
      if (el.hasAttribute("onclick")) return true;
    }
    if (typeof window.getComputedStyle === "function") {
      try {
        const style = window.getComputedStyle(el);
        if (style && style.cursor === "pointer") return true;
      } catch (_) {}
    }
    return false;
  }

  function labelOf(el, role) {
    const aria = el.getAttribute("aria-label");
    if (aria && aria.trim()) return cleanText(aria, 120);
    const labelledBy = el.getAttribute("aria-labelledby");
    if (labelledBy && typeof document.getElementById === "function") {
      const parts = labelledBy
        .split(/\s+/)
        .map((id) => {
          const target = document.getElementById(id);
          return target ? target.textContent || "" : "";
        })
        .filter(Boolean);
      if (parts.length) return cleanText(parts.join(" "), 120);
    }
    if (role === "textField" || role === "comboBox" || role === "checkBox" || role === "radio") {
      if (el.labels && el.labels.length) {
        const text = Array.from(el.labels)
          .map((l) => l.textContent || "")
          .join(" ");
        if (text.trim()) return cleanText(text, 120);
      }
    }
    if (role === "button" || role === "link" || role === "menuItem" || role === "tab" || role === "checkBox" || role === "radio" || role === "heading" || role === "text" || role === "listItem" || role === "option") {
      return cleanText(el.innerText || el.textContent || "", 120);
    }
    return cleanText(el.innerText || el.textContent || "", 60) || "";
  }

  function formatLine(el, role, interactive, full) {
    const ref = refFor(el);
    let line = ref + " [" + role + "]";
    const tag = (el.tagName || "").toLowerCase();
    const isPassword = tag === "input" && String(el.getAttribute("type") || "").toLowerCase() === "password";

    const label = labelOf(el, role);
    const placeholder = el.getAttribute("placeholder");
    if (label || !(role === "textField" && placeholder)) {
      line += " " + quote(label || "", 120);
    }
    if (placeholder) {
      line += " placeholder=" + quote(placeholder, 80);
    }
    if (role === "textField" || role === "comboBox" || role === "spinButton" || role === "searchbox" || role === "slider") {
      if (isPassword) {
        line += " password";
      } else if (el.value !== undefined && el.value !== null) {
        line += " value=" + quote(el.value, full ? 400 : 80);
      }
    } else if (isPassword) {
      line += " password";
    }

    const key = el.getAttribute("data-key") || el.getAttribute("data-testid") || el.getAttribute("name");
    if (key) {
      line += " key=" + (/[\s"']/.test(key) ? quote(key, 80) : key);
    }

    const isDisabled = Boolean(el.disabled) || el.getAttribute("aria-disabled") === "true";
    if (isDisabled) line += " disabled";
    if (role === "checkBox" || role === "radio" || role === "switch") {
      if (el.checked || el.getAttribute("aria-checked") === "true") line += " checked";
      else line += " unchecked";
    }
    if (el.getAttribute("aria-expanded") === "true") line += " expanded";
    else if (el.getAttribute("aria-expanded") === "false") line += " collapsed";
    if (el.readOnly) line += " readOnly";
    const ce = el.getAttribute("contenteditable");
    if (tag === "textarea" || ce === "true" || ce === "") {
      if (role === "textField") line += " multiline";
    }
    if (typeof document !== "undefined" && document.activeElement === el) {
      line += " focused";
    }
    if (full && el.id) {
      line += " id=" + (/[\s"']/.test(el.id) ? quote(el.id, 80) : el.id);
    }
    if (full && typeof el.getBoundingClientRect === "function") {
      const r = el.getBoundingClientRect();
      line += " bounds=" + Math.round(r.left) + "," + Math.round(r.top) + "," + Math.round(r.width) + "x" + Math.round(r.height);
    }
    return { ref: ref, line: line, interactive: interactive };
  }

  function takeSnapshot(options) {
    const opts = options || {};
    const interactiveOnly = Boolean(opts.interactive);
    const full = Boolean(opts.full);
    const entries = [];

    function walk(el, indent) {
      if (!el || el.nodeType !== 1) return;
      const tag = (el.tagName || "").toLowerCase();
      if (tag === "script" || tag === "style" || tag === "noscript" || tag === "template" || tag === "link" || tag === "meta") {
        return;
      }
      if (!isVisible(el)) return;

      const role = roleOf(el);
      const interactive = isInteractive(el, role);
      let childIndent = indent;

      const structuralText =
        role === "heading" ||
        role === "text" ||
        role === "listItem" ||
        role === "cell" ||
        role === "columnHeader" ||
        (role === "generic" && hasDirectText(el));

      if (interactive || (!interactiveOnly && structuralText)) {
        const info = formatLine(el, role, interactive, full);
        entries.push({ ref: info.ref, line: info.line, indent: indent, interactive: interactive });
        childIndent = indent + 1;
      }

      const children = el.children ? Array.from(el.children) : [];
      for (const child of children) {
        walk(child, childIndent);
      }
    }

    if (document.body) walk(document.body, 0);
    return {
      entries: entries,
      title: typeof document.title === "string" ? document.title : "",
      url: typeof location !== "undefined" && location.href ? location.href : "",
    };
  }

  function hasDirectText(el) {
    if (!el.childNodes) return Boolean((el.textContent || "").trim());
    for (const node of Array.from(el.childNodes)) {
      if (node.nodeType === 3 && String(node.textContent || "").trim()) return true;
    }
    return false;
  }

  function nextFrame() {
    return new Promise((resolve) => {
      if (typeof requestAnimationFrame === "function") {
        requestAnimationFrame(() => resolve());
      } else {
        setTimeout(resolve, 16);
      }
    });
  }

  async function settleDom(timeoutMs, quietMs) {
    const budget = Math.max(0, Number(timeoutMs) || 10000);
    const quiet = Math.max(20, Number(quietMs) || 150);
    const started = Date.now();
    await nextFrame();
    await nextFrame();
    if (budget === 0) {
      return { settled: true, timedOut: false, waitedMs: Date.now() - started };
    }

    return new Promise((resolve) => {
      let done = false;
      let observer = null;
      let quietTimer = null;
      const finish = (timedOut) => {
        if (done) return;
        done = true;
        if (observer && typeof observer.disconnect === "function") observer.disconnect();
        if (quietTimer) clearTimeout(quietTimer);
        clearTimeout(hardTimer);
        resolve({ settled: true, timedOut: timedOut, waitedMs: Date.now() - started });
      };
      const armQuiet = () => {
        if (quietTimer) clearTimeout(quietTimer);
        quietTimer = setTimeout(() => finish(false), quiet);
      };
      const hardTimer = setTimeout(() => finish(true), budget);
      try {
        if (typeof MutationObserver === "function" && document.documentElement) {
          observer = new MutationObserver(() => armQuiet());
          observer.observe(document.documentElement, {
            childList: true,
            subtree: true,
            attributes: true,
            characterData: true,
          });
        }
      } catch (_) {}
      armQuiet();
    });
  }

  function focusElement(el) {
    if (typeof el.focus === "function") {
      try {
        el.focus({ preventScroll: true });
      } catch (_) {
        try { el.focus(); } catch (__) {}
      }
    }
  }

  function nativeValueSetter(el) {
    const tag = (el.tagName || "").toLowerCase();
    const proto = tag === "textarea"
      ? (typeof HTMLTextAreaElement !== "undefined" ? HTMLTextAreaElement.prototype : null)
      : tag === "select"
        ? (typeof HTMLSelectElement !== "undefined" ? HTMLSelectElement.prototype : null)
        : (typeof HTMLInputElement !== "undefined" ? HTMLInputElement.prototype : null);
    if (proto) {
      const desc = Object.getOwnPropertyDescriptor(proto, "value");
      if (desc && typeof desc.set === "function") return desc.set.bind(el);
    }
    return (v) => { el.value = v; };
  }

  function fireInputChange(el, value) {
    let inputEvent = null;
    try {
      inputEvent = new InputEvent("input", { bubbles: true, inputType: "insertText", data: String(value) });
    } catch (_) {
      if (typeof Event === "function") inputEvent = new Event("input", { bubbles: true });
    }
    if (inputEvent && typeof el.dispatchEvent === "function") el.dispatchEvent(inputEvent);
    if (typeof Event === "function" && typeof el.dispatchEvent === "function") {
      el.dispatchEvent(new Event("change", { bubbles: true }));
    }
  }

  function activateElement(el) {
    focusElement(el);
    if (typeof el.scrollIntoView === "function") {
      try { el.scrollIntoView({ block: "center", inline: "center" }); } catch (_) {}
    }
    if (typeof el.dispatchEvent === "function" && typeof MouseEvent === "function") {
      for (const type of ["pointerover", "mouseover", "pointerdown", "mousedown", "pointerup", "mouseup"]) {
        try { el.dispatchEvent(new MouseEvent(type, { bubbles: true, cancelable: true, view: window })); } catch (_) {}
      }
    }
    if (typeof el.click === "function") {
      el.click();
    } else if (typeof el.dispatchEvent === "function" && typeof MouseEvent === "function") {
      el.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true, view: window }));
    }
  }

  function fillElement(el, value) {
    const tag = (el.tagName || "").toLowerCase();
    focusElement(el);
    if (tag === "input" || tag === "textarea" || tag === "select") {
      nativeValueSetter(el)(String(value));
    } else if (el.getAttribute("contenteditable") === "true" || el.getAttribute("contenteditable") === "") {
      el.textContent = String(value);
    } else {
      throw new Error("element is not editable (expected input, textarea, select, or contenteditable)");
    }
    fireInputChange(el, value);
  }

  function parseChord(chord) {
    const parts = String(chord).split("+");
    const rawKey = parts.pop() || "";
    const key = rawKey.toLowerCase() === "cmdorctrl" ? "Control" : rawKey;
    const mods = parts.map((m) => m.trim().toLowerCase());
    const has = (names) => mods.some((m) => names.indexOf(m) !== -1);
    const isMac = typeof navigator !== "undefined" && /Mac/.test(navigator.platform || "");
    const cmdOrCtrl = has(["cmdorctrl"]);
    return {
      key: key,
      ctrlKey: has(["ctrl", "control"]) || (cmdOrCtrl && !isMac),
      metaKey: has(["cmd", "meta", "super"]) || (cmdOrCtrl && isMac),
      altKey: has(["alt", "option"]),
      shiftKey: has(["shift"]),
    };
  }

  function pressKey(target, chord) {
    const info = parseChord(chord);
    const init = {
      key: info.key,
      bubbles: true,
      cancelable: true,
      ctrlKey: info.ctrlKey,
      metaKey: info.metaKey,
      altKey: info.altKey,
      shiftKey: info.shiftKey,
    };
    if (typeof KeyboardEvent === "function" && typeof target.dispatchEvent === "function") {
      target.dispatchEvent(new KeyboardEvent("keydown", init));
      target.dispatchEvent(new KeyboardEvent("keyup", init));
    }
  }

  function typeText(text) {
    const el = document.activeElement || document.body;
    if (!el) throw new Error("no focused element to type into");
    const tag = (el.tagName || "").toLowerCase();
    if (tag === "input" || tag === "textarea") {
      const setter = nativeValueSetter(el);
      const value = String(el.value || "");
      const start = typeof el.selectionStart === "number" ? el.selectionStart : value.length;
      const end = typeof el.selectionEnd === "number" ? el.selectionEnd : value.length;
      setter(value.slice(0, start) + text + value.slice(end));
      const caret = start + String(text).length;
      if (typeof el.setSelectionRange === "function") {
        try { el.setSelectionRange(caret, caret); } catch (_) {}
      }
      fireInputChange(el, text);
      return;
    }
    if (el.getAttribute("contenteditable") === "true" || el.getAttribute("contenteditable") === "") {
      el.textContent = String(el.textContent || "") + String(text);
      fireInputChange(el, text);
      return;
    }
    // Fallback: send per-character key events to non-editable focused elements.
    for (const ch of String(text)) pressKey(el, ch);
  }

  function toJsonSafe(value, depth, seen) {
    const level = depth || 0;
    if (value === null || value === undefined) return null;
    const t = typeof value;
    if (t === "string" || t === "boolean") return value;
    if (t === "number") return Number.isFinite(value) ? value : String(value);
    if (t === "bigint") return String(value);
    if (t === "function" || t === "symbol") return String(value);
    if (level > 6) return "[deep]";
    if (value.nodeType === 1 && value.tagName) {
      return "<" + String(value.tagName).toLowerCase() + (value.id ? "#" + value.id : "") + ">";
    }
    const visited = seen || new Set();
    if (visited.has(value)) return "[circular]";
    visited.add(value);
    try {
      if (Array.isArray(value)) {
        return value.map((item) => toJsonSafe(item, level + 1, visited));
      }
      if (t === "object") {
        const out = {};
        for (const k of Object.keys(value)) {
          out[k] = toJsonSafe(value[k], level + 1, visited);
        }
        return out;
      }
      return String(value);
    } finally {
      visited.delete(value);
    }
  }

  async function evalJs(expr) {
    const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;
    let fn;
    try {
      fn = new AsyncFunction("return (" + expr + "\n);");
    } catch (_) {
      fn = new AsyncFunction(String(expr));
    }
    const value = await fn();
    return toJsonSafe(value, 0, new Set());
  }

  async function run(request) {
    const req = request || {};
    const action = req.action;
    const timeoutMs = req.timeoutMs == null ? 10000 : Number(req.timeoutMs);

    if (action === "snapshot") {
      return takeSnapshot({ interactive: req.interactive, full: req.full });
    }

    if (action === "text") {
      const el = resolveElement(String(req.selector || ""));
      const tag = (el.tagName || "").toLowerCase();
      const isInput = tag === "input" || tag === "textarea" || tag === "select";
      const isPwd = tag === "input" && String(el.getAttribute("type") || "").toLowerCase() === "password";
      const value = isInput ? (isPwd ? "" : String(el.value == null ? "" : el.value)) : String(el.textContent == null ? "" : el.textContent);
      return { value: value };
    }

    if (action === "eval") {
      const result = await evalJs(String(req.expr || ""));
      if (req.settle) {
        const settled = await settleDom(timeoutMs, req.quietMs);
        const snap = takeSnapshot({ interactive: req.interactive, full: req.full });
        return { result: result, settled: settled, entries: snap.entries, title: snap.title, url: snap.url };
      }
      return { result: result };
    }

    if (action === "click" || action === "press") {
      const el = resolveElement(req.selector);
      activateElement(el);
    } else if (action === "fill") {
      fillElement(resolveElement(req.selector), String(req.value == null ? "" : req.value));
    } else if (action === "key") {
      const keys = Array.isArray(req.keys) ? req.keys : [req.keys];
      const target = (req.selector ? resolveElement(req.selector) : null) || document.activeElement || document.body;
      if (req.selector) focusElement(target);
      for (const chord of keys) pressKey(target, String(chord));
    } else if (action === "type") {
      typeText(String(req.text == null ? "" : req.text));
    } else {
      throw new Error("unknown automation action: " + String(action));
    }

    if (req.settle) {
      const settled = await settleDom(timeoutMs, req.quietMs);
      const snap = takeSnapshot({ interactive: req.interactive, full: req.full });
      return { ok: true, settled: settled, entries: snap.entries, title: snap.title, url: snap.url };
    }
    return { ok: true };
  }

  window.__pywingAutomation = { run: run };
})();
