/* Interactive demo of the pywing.window frontend API. */
(() => {
  const $ = (selector) => document.querySelector(selector);
  const w = () => window.pywing.window;

  const state = {
    info: null,
    defaultTitle: "pywing window demo",
    busy: false,
    titleDirty: false,
    geometryDirty: false,
  };

  function log(message, isError = false) {
    const list = $("#log");
    const item = document.createElement("li");
    item.textContent = message;
    if (isError) {
      item.className = "error";
    }
    list.prepend(item);
    while (list.children.length > 30) {
      list.lastElementChild.remove();
    }
  }

  function setStatus(text) {
    $("#status").textContent = text;
  }

  async function waitForBridge() {
    if (window.pywing) {
      return;
    }
    await new Promise((resolve, reject) => {
      const timer = setTimeout(() => reject(new Error("bridge timeout")), 5000);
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

  function stat(key, value) {
    return `<div class="stat"><span class="key">${key}</span><span class="value" title="${String(
      value
    )}">${String(value)}</span></div>`;
  }

  function renderState(info, syncInputs = false, monitor = null, monitors = []) {
    if (!info) {
      return;
    }
    state.info = info;
    const b = info.bounds;
    $("#window-label").textContent = `${info.label} · #${info.id}`;
    $("#window-badge").classList.add("ready");
    $("#window-badge").classList.remove("error");
    const effectiveTheme = info.theme;
    const monitorText = monitor
      ? `${monitor.name || "display"} · ${monitor.size.width}×${monitor.size.height} @ ${monitor.position.x},${monitor.position.y}`
      : "none";
    const workAreaText = monitor
      ? `${monitor.workArea.position.x},${monitor.workArea.position.y} · ${monitor.workArea.size.width}×${monitor.workArea.size.height} · ${monitor.scaleFactor}×`
      : "–";
    $("#state-grid").innerHTML = [
      stat("title", info.title),
      stat("bounds", `${b.x}, ${b.y} · ${b.width}×${b.height}`),
      stat("visible", info.visible ? "yes" : "no"),
      stat("focused", info.focused ? "yes" : "no"),
      stat("minimized", info.minimized ? "yes" : "no"),
      stat("maximized", info.maximized ? "yes" : "no"),
      stat("fullscreen", info.fullscreen ? "yes" : "no"),
      stat("theme", effectiveTheme),
      stat(
        "min / max",
        `${info.min_size.width || "–"}×${info.min_size.height || "–"} / ${
          info.max_size.width || "∞"
        }×${info.max_size.height || "∞"}`
      ),
      stat("icon", info.icon ? info.icon.split(/[\\/]/).pop() : "none"),
      stat("monitor", monitorText),
      stat("work area", workAreaText),
      stat("displays", `${monitors.length} connected`),
    ].join("");

    // Never clobber a field the user is still editing with background polls.
    if (syncInputs || !state.titleDirty) {
      $("#title-input").value = info.title;
    }
    if (syncInputs || !state.geometryDirty) {
      $("#x").value = b.x;
      $("#y").value = b.y;
      $("#width").value = b.width;
      $("#height").value = b.height;
    }
    $("#theme-select").value = info.theme;

    const toggles = {
      alwaysOnTop: info.always_on_top,
      decorations: info.decorations,
      resizable: info.resizable,
    };
    for (const [key, value] of Object.entries(toggles)) {
      const chip = document.querySelector(`[data-toggle="${key}"]`);
      if (chip) {
        chip.setAttribute("aria-pressed", String(Boolean(value)));
      }
    }
  }

  async function refreshState(syncInputs = false) {
    const [info, monitor, monitors] = await Promise.all([
      w().getInfo(),
      w().currentMonitor().catch(() => null),
      w().availableMonitors().catch(() => []),
    ]);
    renderState(info, syncInputs, monitor, monitors);
  }

  async function refreshWindows() {
    const windows = await w().list();
    const current = state.info;
    const list = $("#window-list");
    list.innerHTML = windows
      .map((item) => {
        const isCurrent = current && item.id === current.id;
        const meta = `${item.bounds.width}×${item.bounds.height} · ${item.theme}${
          item.always_on_top ? " · on top" : ""
        }`;
        const focusBtn = isCurrent
          ? ""
          : `<button class="mini-btn" data-focus="${item.label}">Focus</button>`;
        const closeBtn = isCurrent
          ? ""
          : `<button class="mini-btn" data-close="${item.label}">Close</button>`;
        return `<li class="${isCurrent ? "current" : ""}">
          <span><strong>${item.label}</strong><span class="meta">${meta}</span></span>
          <span class="actions">${focusBtn}${closeBtn}</span>
        </li>`;
      })
      .join("");
  }

  async function run(label, fn, onSuccess) {
    if (state.busy) {
      return;
    }
    state.busy = true;
    setStatus(`${label}…`);
    try {
      await waitForBridge();
      const result = await fn();
      if (onSuccess) {
        onSuccess(result);
      }
      await refreshState();
      await refreshWindows();
      setStatus("ready");
      const suffix = result === undefined || result === "ok" ? "" : ` → ${JSON.stringify(result)}`;
      log(`${label}${suffix}`);
    } catch (error) {
      setStatus("error");
      const message = String(error && error.message ? error.message : error);
      log(`${label} failed: ${message}`, true);
      $("#window-badge").classList.add("error");
      await refreshState().catch(() => {});
    } finally {
      state.busy = false;
    }
  }

  async function main() {
    await waitForBridge();
    await refreshState(true);
    await refreshWindows();
    state.defaultTitle = state.info.title;
    setStatus("ready");
    log(`connected to window "${state.info.label}"`);

    $("#title-input").addEventListener("input", () => {
      state.titleDirty = true;
    });
    for (const id of ["x", "y", "width", "height"]) {
      $(`#${id}`).addEventListener("input", () => {
        state.geometryDirty = true;
      });
    }

    document.querySelector('[data-title="apply"]').addEventListener("click", () => {
      const title = $("#title-input").value.trim() || state.defaultTitle;
      run(
        "setTitle",
        () => w().setTitle(title),
        () => {
          state.titleDirty = false;
        }
      );
    });
    document.querySelector('[data-title="reset"]').addEventListener("click", () => {
      run(
        "setTitle (reset)",
        () => w().setTitle(state.defaultTitle),
        () => {
          state.titleDirty = false;
        }
      );
    });

    for (const button of document.querySelectorAll("[data-geometry]")) {
      button.addEventListener("click", () => {
        const action = button.dataset.geometry;
        const clearDirty = () => {
          state.geometryDirty = false;
        };
        if (action === "apply") {
          const x = Number($("#x").value);
          const y = Number($("#y").value);
          const width = Number($("#width").value);
          const height = Number($("#height").value);
          run("setBounds", () => w().setBounds({ x, y, width, height }), clearDirty);
        } else if (action === "center") {
          run("center", () => w().center(), clearDirty);
        } else if (action === "compact") {
          run("setSize 420×340", () => w().setSize({ width: 420, height: 340 }), clearDirty);
        } else if (action === "wide") {
          run("setSize 920×560", () => w().setSize({ width: 920, height: 560 }), clearDirty);
        }
      });
    }

    document.querySelector('[data-limits="set"]').addEventListener("click", () => {
      run("size limits", async () => {
        await w().setMinSize(420, 340);
        await w().setMaxSize(1200, 900);
      });
    });
    document.querySelector('[data-limits="clear"]').addEventListener("click", () => {
      run("clear size limits", async () => {
        await w().setMinSize(0, 0);
        await w().setMaxSize(0, 0);
      });
    });

    for (const button of document.querySelectorAll("[data-state]")) {
      button.addEventListener("click", () => {
        const action = button.dataset.state;
        if (action === "maximize") {
          run("maximize", () => w().maximize());
        } else if (action === "restore") {
          run("restore", () => w().restore());
        } else if (action === "minimize") {
          run("minimize", () => w().minimize());
        } else if (action === "fullscreen") {
          run("toggle fullscreen", async () => {
            const current = await w().isFullscreen();
            await w().setFullscreen(!current);
            return !current ? "entered" : "exited";
          });
        } else if (action === "pulse-hide") {
          // Python command: hide, sleep on the worker thread, show.
          run("hide → show", () => window.pywing.pulse_hide({ delay_ms: 700 }));
        }
      });
    }

    for (const chip of document.querySelectorAll("[data-toggle]")) {
      chip.addEventListener("click", () => {
        const key = chip.dataset.toggle;
        const info = state.info;
        if (!info) {
          return;
        }
        if (key === "alwaysOnTop") {
          run("setAlwaysOnTop", () => w().setAlwaysOnTop(!info.always_on_top));
        } else if (key === "decorations") {
          run("setDecorations", () => w().setDecorations(!info.decorations));
        } else if (key === "resizable") {
          run("setResizable", () => w().setResizable(!info.resizable));
        }
      });
    }

    $("#theme-select").addEventListener("change", (event) => {
      const theme = event.target.value;
      run(`setTheme(${theme})`, () => w().setTheme(theme));
    });

    const iconPath = /Win/i.test(navigator.platform || navigator.userAgent)
      ? "ui/icon.ico"
      : "ui/icon.png";
    document.querySelector('[data-chrome="icon"]').addEventListener("click", () => {
      run("setIcon", () => w().setIcon(iconPath));
    });
    document.querySelector('[data-chrome="clear-icon"]').addEventListener("click", () => {
      run("setIcon(null)", () => w().setIcon(null));
    });

    document.querySelector('[data-windows="open"]').addEventListener("click", () => {
      run("open window", () =>
        w().open({
          label: `panel-${Date.now() % 100000}`,
          title: "Panel",
          width: 460,
          height: 380,
          theme: state.info && state.info.theme !== "system" ? state.info.theme : "dark",
        })
      );
    });
    document.querySelector('[data-windows="refresh"]').addEventListener("click", () => {
      run("refresh windows", async () => (await w().list()).length);
    });

    $("#window-list").addEventListener("click", (event) => {
      const focusBtn = event.target.closest("[data-focus]");
      if (focusBtn) {
        const label = focusBtn.dataset.focus;
        run(`focus ${label}`, () => window.pywing.invoke("window_focus", { window: label }));
        return;
      }
      const closeBtn = event.target.closest("[data-close]");
      if (closeBtn) {
        const label = closeBtn.dataset.close;
        run(`close ${label}`, () => window.pywing.invoke("window_close", { window: label }));
      }
    });

    window.addEventListener("focus", () => {
      refreshState()
        .then(refreshWindows)
        .catch(() => {});
    });
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden) {
        refreshState()
          .then(refreshWindows)
          .catch(() => {});
      }
    });
    setInterval(() => {
      if (!document.hidden && !state.busy) {
        refreshState().catch(() => {});
      }
    }, 1500);
  }

  main().catch((error) => {
    $("#window-badge").classList.add("error");
    $("#window-label").textContent = "bridge error";
    setStatus("error");
    log(String(error && error.message ? error.message : error), true);
  });
})();
