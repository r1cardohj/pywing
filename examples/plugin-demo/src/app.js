import { addNote, clearNotes, listNotes } from "./plugins/notes.js";

const $ = (selector) => document.querySelector(selector);

function setStatus(text, state = "ready") {
  const badge = $("#badge");
  badge.classList.remove("ready", "error");
  if (state === "ready") badge.classList.add("ready");
  else if (state === "error") badge.classList.add("error");
  $("#status").textContent = text;
}

function render(snapshot) {
  const notes = Array.isArray(snapshot && snapshot.notes) ? snapshot.notes : [];
  const list = $("#notes");
  list.innerHTML = "";
  for (const note of notes) {
    const item = document.createElement("li");
    item.textContent = note;
    list.append(item);
  }
  $("#count").textContent = `${notes.length} note${notes.length === 1 ? "" : "s"}`;
  $("#empty").classList.toggle("hidden", notes.length > 0);
}

async function waitForBridge() {
  if (window.pywing) return;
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

async function main() {
  await waitForBridge();
  const available = await window.pywing.plugins.isAvailable("notes");
  if (!available) {
    setStatus("plugin notes is not configured", "error");
    return;
  }

  window.pywing.listen("notes-changed", ({ payload }) => {
    render(payload);
    setStatus("notes-changed event");
  });

  try {
    render(await listNotes());
    setStatus("ready");
  } catch (error) {
    setStatus(String(error && error.message ? error.message : error), "error");
    return;
  }

  async function submit() {
    const input = $("#note-input");
    const text = input.value.trim();
    if (!text) {
      input.focus();
      return;
    }
    try {
      render(await addNote(text));
      input.value = "";
      input.focus();
      setStatus("ready");
    } catch (error) {
      setStatus(String(error && error.message ? error.message : error), "error");
    }
  }

  $("#add").addEventListener("click", submit);
  $("#note-input").addEventListener("keydown", (event) => {
    if (event.key === "Enter") submit();
  });
  $("#clear").addEventListener("click", async () => {
    try {
      render(await clearNotes());
      setStatus("ready");
    } catch (error) {
      setStatus(String(error && error.message ? error.message : error), "error");
    }
  });
}

main().catch((error) => {
  setStatus(String(error && error.message ? error.message : error), "error");
});
