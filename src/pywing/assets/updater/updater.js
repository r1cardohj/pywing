(() => {
  "use strict";

  const EVENT = "updater-event";
  const $ = (id) => document.getElementById(id);

  const FALLBACK = {
    title: "Software Update",
    checking: "Checking for updates…",
    cancel: "Cancel",
    ok: "OK",
    up_to_date: "You’re up to date!",
    up_to_date_message: "{app} {version} is currently the newest version available.",
    unavailable: "Updates Unavailable",
    unavailable_message: "{app} cannot update itself where it is installed.",
    development_build: "Development builds do not update themselves.",
    error: "Update Error!",
    check_error: "An error occurred while checking for updates. Please try again later.",
    install_error: "An error occurred while installing the update. Please try again later.",
    available: "A new version of {app} is available!",
    available_message: "{app} {version} is now available—you have {current}. Would you like to install it now?",
    release_notes: "Release Notes:",
    automatic_downloads: "Automatically download and install updates in the future",
    skip: "Skip This Version",
    remind_later: "Remind Me Later",
    install: "Install Update",
    downloading: "Downloading update…",
    progress: "{done} of {total}",
    installing: "Installing update…",
    ready: "Ready to Relaunch",
    ready_message: "{app} {version} is ready to install.",
    later: "Later",
    relaunch: "Relaunch Now",
    menu_item: "Check for Updates…",
  };

  let strings = { ...FALLBACK };
  let currentState = "idle";
  let currentButtons = [];
  let checkboxPrompt = "";
  let checkboxChecked = true;
  let busyFlow = false;

  function t(key, vars = {}) {
    let text = strings[key] || FALLBACK[key] || key;
    for (const [name, value] of Object.entries(vars)) {
      text = text.split(`{${name}}`).join(String(value ?? ""));
    }
    return text;
  }

  function call(method, args = {}) {
    return window.pywing.invoke(`plugin:updater|${method}`, args);
  }

  function closeSelf() {
    window.pywing.window.close().catch(() => {});
  }

  function formatMB(bytes) {
    const mb = (Number(bytes) || 0) / (1024 * 1024);
    return `${mb.toFixed(1)} MB`;
  }

  function appendInline(parent, text) {
    const parts = String(text).split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
    for (const part of parts) {
      if (!part) continue;
      if (part.startsWith("**") && part.endsWith("**")) {
        const el = document.createElement("strong");
        el.textContent = part.slice(2, -2);
        parent.appendChild(el);
      } else if (part.startsWith("`") && part.endsWith("`")) {
        const el = document.createElement("code");
        el.textContent = part.slice(1, -1);
        parent.appendChild(el);
      } else {
        parent.appendChild(document.createTextNode(part));
      }
    }
  }

  function renderNotes(markdownText) {
    const host = $("notes-body");
    while (host.firstChild) host.removeChild(host.firstChild);
    const lines = String(markdownText || "").split(/\r?\n/);
    let prevKind = "none";
    let listEl = null;

    const blockGap = (isHeading) => {
      if (prevKind === "none") return "md-block";
      if (isHeading) return "md-block md-before-heading";
      if (prevKind === "heading") return "md-block md-after-heading";
      return "md-block";
    };

    for (let i = 0; i < lines.length; i++) {
      const raw = lines[i];
      const line = raw.trim();

      if (line.startsWith("```")) {
        const codeLines = [];
        i++;
        while (i < lines.length && !lines[i].trim().startsWith("```")) {
          codeLines.push(lines[i]);
          i++;
        }
        const el = document.createElement("div");
        el.className = blockGap(false) + " md-code";
        el.textContent = codeLines.join("\n");
        host.appendChild(el);
        prevKind = "code";
        listEl = null;
        continue;
      }

      if (!line) { listEl = null; continue; }
      if (/^(-{3,}|\*{3,})$/.test(line)) {
        const hr = document.createElement("hr");
        hr.className = blockGap(false) + " md-rule";
        host.appendChild(hr);
        prevKind = "rule";
        listEl = null;
        continue;
      }

      const heading = line.match(/^(#{1,6})\s+(.+)$/);
      if (heading) {
        const level = Math.min(heading[1].length, 3);
        const el = document.createElement("h3");
        el.className = blockGap(true);
        el.classList.add(`md-h${level}`);
        appendInline(el, heading[2]);
        host.appendChild(el);
        prevKind = "heading";
        listEl = null;
        continue;
      }

      const bullet = raw.match(/^\s*([-*•]|\d+\.)\s+(.+)$/);
      if (bullet) {
        if (!listEl) {
          listEl = document.createElement("div");
          listEl.className = blockGap(false) + " md-list";
          host.appendChild(listEl);
          prevKind = "list";
        }
        const row = document.createElement("div");
        row.className = "md-li";
        const marker = document.createElement("span");
        marker.className = "md-marker";
        marker.textContent = bullet[1].endsWith(".") ? bullet[1] : "•";
        const content = document.createElement("span");
        content.className = "md-li-text";
        appendInline(content, bullet[2]);
        row.appendChild(marker);
        row.appendChild(content);
        listEl.appendChild(row);
        continue;
      }

      if (line.startsWith(">")) {
        const q = document.createElement("div");
        q.className = blockGap(false) + " md-quote";
        const bar = document.createElement("div");
        bar.className = "md-quote-bar";
        const text = document.createElement("div");
        appendInline(text, line.replace(/^>\s*/, ""));
        q.appendChild(bar);
        q.appendChild(text);
        host.appendChild(q);
        prevKind = "quote";
        listEl = null;
        continue;
      }

      const p = document.createElement("p");
      p.className = blockGap(false) + " md-p";
      appendInline(p, line);
      host.appendChild(p);
      prevKind = "p";
      listEl = null;
    }
  }

  function buildView(s) {
    const app = s.appName || "App";
    const current = s.version || "";
    const remote = s.availableVersion || "";
    const hasNotes = Boolean(s.notes && String(s.notes).trim());

    switch (s.state) {
      case "checking":
        return { title: t("checking"), bar: true, progress: -1, buttons: [{ action: "cancel", label: t("cancel"), cancel: true }] };
      case "up-to-date":
        return { title: t("up_to_date"), message: t("up_to_date_message", { app, version: current }), buttons: [{ action: "ok", label: t("ok"), default: true, cancel: true }] };
      case "error":
        return {
          title: t("error"),
          message: s.operation === "install" ? t("install_error") : t("check_error"),
          detail: s.error || "",
          buttons: [{ action: "ok", label: t("ok"), default: true, cancel: true }],
        };
      case "available":
        if (s.canInstall === false) {
          return {
            title: t("unavailable"),
            message: s.devBuild ? t("development_build") : t("unavailable_message", { app }),
            buttons: [{ action: "ok", label: t("ok"), default: true, cancel: true }],
          };
        }
        return {
          release: hasNotes,
          title: t("available", { app }),
          message: t("available_message", { app, version: remote, current }),
          notes: s.notes || "",
          checkbox: true,
          checked: Boolean(s.automaticDownloads),
          buttons: [
            { action: "skip", label: t("skip"), aside: true },
            { action: "later", label: t("remind_later"), cancel: true },
            { action: "install", label: t("install"), default: true },
          ],
        };
      case "downloading": {
        const total = s.totalBytes || 0;
        const pct = s.progress == null || !total ? -1 : s.progress;
        const speedText = s.speedBytesPerSec > 1024 * 512 ? `${formatMB(s.speedBytesPerSec)}/s` : "";
        return {
          title: t("downloading"),
          message: total ? t("progress", { done: formatMB(s.downloadedBytes), total: formatMB(total) }) : "",
          bar: true,
          progress: pct,
          detail: speedText,
          buttons: [{ action: "cancel", label: t("cancel"), cancel: true }],
        };
      }
      case "installing":
        return { title: t("installing"), bar: true, progress: -1, buttons: [{ action: "cancel", label: t("cancel"), disabled: true }] };
      case "downloaded":
        return {
          title: t("ready"),
          message: t("ready_message", { app, version: remote || current }),
          buttons: [
            { action: "later", label: t("later"), cancel: true },
            { action: "relaunch", label: t("relaunch"), default: true },
          ],
        };
      case "cancelled":
        return { title: strings.title || t("title"), message: t("cancel"), buttons: [{ action: "ok", label: t("ok"), default: true, cancel: true }] };
      default:
        return { title: strings.title || t("title"), buttons: [{ action: "check", label: strings.menu_item || t("menu_item"), default: true }] };
    }
  }

  function render(s) {
    if (!s || typeof s !== "object") return;
    currentState = s.state || "idle";
    if (s.strings && typeof s.strings === "object") strings = { ...FALLBACK, ...s.strings };
    document.documentElement.lang = s.language === "zh-CN" ? "zh-CN" : "en";
    document.title = strings.title || t("title");

    $("notes-label").textContent = strings.release_notes || "";
    const view = buildView(s);
    $("top-row").classList.toggle("release", Boolean(view.release));

    if (s.iconDataUrl && $("app-icon").src !== s.iconDataUrl) $("app-icon").src = s.iconDataUrl;
    $("title").textContent = view.title || "";
    $("message").hidden = !view.message;
    if (view.message) $("message").textContent = view.message;
    else $("message").textContent = "";

    $("bar-wrap").hidden = !view.bar;
    if (view.bar) {
      const p = $("progress");
      if (view.progress == null || view.progress < 0) {
        p.removeAttribute("value");
      } else {
        p.value = Math.round(view.progress * 100);
      }
    }

    $("detail").hidden = !view.detail;
    $("detail").textContent = view.detail || "";

    $("notes-wrap").hidden = !view.notes;
    if (view.notes) renderNotes(view.notes);

    const cbRow = $("checkbox-row");
    cbRow.hidden = !view.checkbox;
    if (view.checkbox) {
      const promptKey = `${s.state}:${view.notes || ""}:${view.title}`;
      if (checkboxPrompt !== promptKey) {
        checkboxPrompt = promptKey;
        checkboxChecked = Boolean(view.checked);
      }
      $("auto-downloads").checked = checkboxChecked;
      $("auto-downloads-label").textContent = strings.automatic_downloads || "";
    }

    for (const group of [$("aside-buttons"), $("right-buttons")]) {
      while (group.firstChild) group.removeChild(group.firstChild);
    }
    currentButtons = [];
    for (const b of view.buttons || []) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = b.default ? "btn btn-primary" : "btn";
      btn.textContent = b.label || "";
      btn.disabled = Boolean(b.disabled);
      btn.onclick = () => respond(b.action);
      (b.aside ? $("aside-buttons") : $("right-buttons")).appendChild(btn);
      currentButtons.push({ ...b, el: btn });
    }
  }

  async function respond(action) {
    switch (action) {
      case "ok":
      case "later":
        closeSelf();
        return;
      case "cancel":
        if (currentState === "downloading") {
          call("cancel_download", {}).catch(() => {});
        }
        closeSelf();
        return;
      case "skip":
        try { await call("skip_version", {}); } catch (_) { /* close anyway */ }
        closeSelf();
        return;
      case "install":
        if (busyFlow) return;
        busyFlow = true;
        try {
          const dl = await call("download", {});
          render(dl);
          if (dl && dl.state === "downloaded") {
            render(await call("install", {}));
          }
        } catch (err) {
          render({ state: "error", error: String(err && err.message ? err.message : err), installingFailed: true, strings });
        } finally {
          busyFlow = false;
        }
        return;
      case "relaunch":
        try {
          render(await call("install", {}));
        } catch (err) {
          render({ state: "error", error: String(err), installingFailed: true, strings });
        }
        return;
      case "check":
        render(await call("check", { user_initiated: true }));
        return;
      default:
        return;
    }
  }

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      const b = currentButtons.find((x) => x.cancel);
      if (b && !b.disabled) { e.preventDefault(); e.stopPropagation(); respond(b.action); }
    } else if (e.key === "Enter") {
      const focused = currentButtons.find((x) => x.el === document.activeElement);
      const b = focused || currentButtons.find((x) => x.default);
      if (b && !b.disabled) { e.preventDefault(); e.stopPropagation(); respond(b.action); }
    }
  }, true);

  $("auto-downloads").addEventListener("change", (e) => {
    checkboxChecked = Boolean(e.target.checked);
    call("set_automatic_downloads", { enabled: checkboxChecked }).catch(() => {});
  });

  async function boot() {
    for (let i = 0; i < 100 && !(window.pywing && window.pywing.invoke); i++) {
      await new Promise((r) => setTimeout(r, 25));
    }
    if (!window.pywing) return;

    window.pywing.listen(EVENT, (event) => render(event.payload));
    try {
      const initial = await call("info", {});
      render(initial);
      const params = new URLSearchParams(window.location.search);
      if (params.get("autocheck") !== "0" && initial.state !== "installing" && initial.state !== "downloading") {
        render(await call("check", { user_initiated: true }));
      }
    } catch (err) {
      render({ state: "error", error: String(err && err.message ? err.message : err), strings });
    }
  }

  boot();
})();
