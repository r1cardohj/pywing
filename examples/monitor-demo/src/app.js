/* Interactive demo of the pywing monitor API. */
(() => {
  const $ = (selector) => document.querySelector(selector);
  const w = () => window.pywing.window;

  let latest = null;
  let moving = false;

  function setStatus(text, state = "ready") {
    const badge = $("#bridge-badge");
    badge.classList.remove("ready", "error");
    if (state === "ready") {
      badge.classList.add("ready");
    } else if (state === "error") {
      badge.classList.add("error");
    }
    $("#status").textContent = text;
  }

  function escapeHtml(value) {
    return String(value)
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;");
  }

  function displayName(monitor) {
    if (!monitor) {
      return "none";
    }
    if (!monitor.name) {
      return "unnamed display";
    }
    return String(monitor.name).replace(/^\\\\\.\\/, "");
  }

  const fmtPos = (p) => `${p.x}, ${p.y}`;
  const fmtSize = (s) => `${s.width}×${s.height}`;

  function sameMonitor(a, b) {
    return Boolean(
      a &&
        b &&
        a.name === b.name &&
        a.position.x === b.position.x &&
        a.position.y === b.position.y &&
        a.size.width === b.size.width &&
        a.size.height === b.size.height
    );
  }

  function renderCards(current, primary, monitors) {
    $("#current-name").textContent = displayName(current);
    $("#current-meta").textContent = current
      ? `${fmtSize(current.size)} @ ${fmtPos(current.position)} · ${current.scaleFactor}×`
      : "window is not on a monitor";
    $("#primary-name").textContent = displayName(primary);
    $("#primary-meta").textContent = primary
      ? `${fmtSize(primary.size)} @ ${fmtPos(primary.position)} · ${primary.scaleFactor}×`
      : "no primary monitor";
    $("#count").textContent = String(monitors.length);
    const scales = [...new Set(monitors.map((m) => `${m.scaleFactor}×`))].join(", ");
    $("#count-meta").textContent = monitors.length
      ? `scale ${scales}`
      : "no displays reported";
  }

  function renderDetails(current, primary) {
    const rows = current
      ? [
          ["name", current.name ?? "null"],
          ["position", fmtPos(current.position)],
          ["size", fmtSize(current.size)],
          ["work area pos", fmtPos(current.workArea.position)],
          ["work area size", fmtSize(current.workArea.size)],
          ["scaleFactor", `${current.scaleFactor}×`],
          ["primary", sameMonitor(current, primary) ? "yes" : "no"],
        ]
      : [["monitor", "null"]];
    $("#details").innerHTML = rows
      .map(([key, value]) => `<dt>${escapeHtml(key)}</dt><dd>${escapeHtml(value)}</dd>`)
      .join("");
  }

  function renderMap(info, current, primary, monitors) {
    const map = $("#map");
    if (!monitors.length) {
      map.innerHTML = '<div class="empty">No monitors reported.</div>';
      return;
    }
    const minX = Math.min(...monitors.map((m) => m.position.x));
    const minY = Math.min(...monitors.map((m) => m.position.y));
    const maxX = Math.max(...monitors.map((m) => m.position.x + m.size.width));
    const maxY = Math.max(...monitors.map((m) => m.position.y + m.size.height));
    const spanX = Math.max(1, maxX - minX);
    const spanY = Math.max(1, maxY - minY);

    const width = map.clientWidth || 700;
    const height = map.clientHeight || 270;
    const pad = 16;
    const scale = Math.min((width - pad * 2) / spanX, (height - pad * 2) / spanY);
    const offsetX = pad + (width - pad * 2 - spanX * scale) / 2;
    const offsetY = pad + (height - pad * 2 - spanY * scale) / 2;
    const sx = (x) => offsetX + (x - minX) * scale;
    const sy = (y) => offsetY + (y - minY) * scale;

    const parts = monitors.map((m) => {
      const isCurrent = sameMonitor(m, current);
      const isPrimary = sameMonitor(m, primary);
      const left = sx(m.position.x);
      const top = sy(m.position.y);
      const w = m.size.width * scale;
      const h = m.size.height * scale;
      const waLeft = (m.workArea.position.x - m.position.x) * scale;
      const waTop = (m.workArea.position.y - m.position.y) * scale;
      const waW = m.workArea.size.width * scale;
      const waH = m.workArea.size.height * scale;
      return `<div class="monitor${isCurrent ? " current" : ""}${isPrimary ? " primary" : ""}"
          style="left:${left}px;top:${top}px;width:${w}px;height:${h}px">
          <div class="monitor-head">
            <span class="monitor-name">${escapeHtml(displayName(m))}</span>
            <span class="monitor-meta">${escapeHtml(fmtSize(m.size))} · ${m.scaleFactor}×</span>
          </div>
          <div class="workarea" style="left:${waLeft}px;top:${waTop}px;width:${waW}px;height:${waH}px"></div>
        </div>`;
    });

    let marker = "";
    if (info && info.bounds) {
      const b = info.bounds;
      marker = `<div class="window-marker" style="left:${sx(b.x)}px;top:${sy(b.y)}px;width:${Math.max(
        10,
        b.width * scale
      )}px;height:${Math.max(8, b.height * scale)}px"><span>window</span></div>`;
    }
    map.innerHTML = parts.join("") + marker;
    $("#map-hint").textContent = "dashed box = work area · blue box = this window";
  }

  function render(data) {
    latest = data;
    renderCards(data.current, data.primary, data.monitors);
    renderDetails(data.current, data.primary);
    renderMap(data.info, data.current, data.primary, data.monitors);
  }

  async function refresh() {
    if (!window.pywing) {
      return;
    }
    const [info, current, primary, monitors] = await Promise.all([
      w().getInfo(),
      w().currentMonitor(),
      w().primaryMonitor(),
      w().availableMonitors(),
    ]);
    render({ info, current, primary, monitors });
  }

  async function moveToNextMonitor() {
    if (moving) {
      return;
    }
    moving = true;
    $("#next-monitor").disabled = true;
    try {
      const [info, current, monitors] = await Promise.all([
        w().getInfo(),
        w().currentMonitor(),
        w().availableMonitors(),
      ]);
      if (!monitors.length) {
        return;
      }
      const index = monitors.findIndex((m) => sameMonitor(m, current));
      const next = monitors[(index + 1) % monitors.length];
      const b = info.bounds;
      const wa = next.workArea;
      await w().setBounds({
        x: Math.round(wa.position.x + (wa.size.width - b.width) / 2),
        y: Math.round(wa.position.y + (wa.size.height - b.height) / 2),
      });
      await refresh();
      setStatus(`moved to ${displayName(next)}`);
    } catch (error) {
      setStatus(`move failed: ${error && error.message ? error.message : error}`, "error");
    } finally {
      moving = false;
      $("#next-monitor").disabled = false;
    }
  }

  async function main() {
    try {
      await refresh();
      setStatus("live");
    } catch (error) {
      setStatus(`error: ${error && error.message ? error.message : error}`, "error");
    }

    $("#next-monitor").addEventListener("click", moveToNextMonitor);
    $("#refresh").addEventListener("click", () => {
      refresh()
        .then(() => setStatus("live"))
        .catch((error) => setStatus(`error: ${error.message || error}`, "error"));
    });
    window.addEventListener("resize", () => {
      if (latest) {
        renderMap(latest.info, latest.current, latest.primary, latest.monitors);
      }
    });
    // Keep the marker and current monitor in sync while moving/resizing.
    setInterval(() => {
      if (!document.hidden) {
        refresh().catch(() => {});
      }
    }, 400);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", main);
  } else {
    main();
  }
})();
