/* Interactive demo of the built-in pywing plugins. */
(() => {
  const $ = (selector) => document.querySelector(selector);
  const plugins = () => window.pywing.plugins;
  const FILTERS = [
    { name: "Text files", extensions: ["txt", "md", "json"] },
    { name: "All files", extensions: [] },
  ];

  function setStatus(text, state = "ready") {
    const badge = $("#badge");
    badge.classList.remove("ready", "error");
    if (state === "ready") badge.classList.add("ready");
    else if (state === "error") badge.classList.add("error");
    $("#status").textContent = text;
  }

  function log(message, isError = false) {
    const list = $("#log");
    const item = document.createElement("li");
    item.textContent = message;
    if (isError) item.className = "error";
    list.prepend(item);
    while (list.children.length > 30) list.lastElementChild.remove();
  }

  async function action(label, fn) {
    setStatus(`${label}…`);
    try {
      const result = await fn();
      setStatus("ready");
      log(`${label} → ${result === undefined ? "ok" : JSON.stringify(result)}`);
      return result;
    } catch (error) {
      const message = String(error && error.message ? error.message : error);
      setStatus("error", "error");
      log(`${label} failed: ${message}`, true);
      return undefined;
    }
  }

  function bind(id, handler) {
    const el = $(id);
    if (el) el.addEventListener("click", handler);
  }

  async function main() {
    if (!window.pywing) {
      await new Promise((resolve, reject) => {
        const timer = setTimeout(() => reject(new Error("bridge timeout")), 5000);
        window.addEventListener("pywing-ready", () => { clearTimeout(timer); resolve(); }, { once: true });
      });
    }
    setStatus("ready");

    bind("#open-file", async () => {
      const path = await action("openFile", () =>
        plugins().dialogs.openFile({ title: "Pick a file", filters: FILTERS })
      );
      $("#dialog-result").textContent = path ?? "cancelled";
    });
    bind("#open-files", async () => {
      const paths = await action("openFiles", () =>
        plugins().dialogs.openFiles({ title: "Pick files", filters: FILTERS })
      );
      $("#dialog-result").textContent = paths && paths.length ? paths.join("\n") : "cancelled";
    });
    bind("#save-file", async () => {
      const path = await action("saveFile", () =>
        plugins().dialogs.saveFile({ title: "Save as", defaultPath: "untitled.txt", filters: FILTERS })
      );
      $("#dialog-result").textContent = path ?? "cancelled";
    });
    bind("#pick-dir", async () => {
      const path = await action("pickDirectory", () =>
        plugins().dialogs.pickDirectory({ title: "Pick a folder" })
      );
      $("#dialog-result").textContent = path ?? "cancelled";
    });

    bind("#clip-write", async () => {
      await action("clipboard.writeText", () =>
        plugins().clipboard.writeText($("#clip-text").value)
      );
    });
    bind("#clip-read", async () => {
      const text = await action("clipboard.readText", () =>
        plugins().clipboard.readText()
      );
      if (text !== undefined) $("#clip-text").value = text;
    });

    bind("#notify", async () => {
      await action("notifications.send", () =>
        plugins().notifications.send({
          title: $("#note-title").value,
          body: $("#note-body").value,
        })
      );
    });

    if (window.pywing && typeof window.pywing.listen === "function") {
      window.pywing.listen("second-instance", ({ payload }) => {
        $("#instance-result").textContent = JSON.stringify(payload, null, 2);
        log(`second-instance: ${JSON.stringify(payload)}`);
      });
    }

    bind("#clear-log", () => {
      $("#log").innerHTML = "";
    });
  }

  main().catch((error) => {
    setStatus(String(error && error.message ? error.message : error), "error");
  });
})();
