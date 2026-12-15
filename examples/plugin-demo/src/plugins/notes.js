// Frontend wrapper for the local "notes" pywing plugin.
// Mirrors what `pyw plugin new <name>` generates.

/**
 * Add a note; returns the updated snapshot { notes, count }.
 * @param {string} text
 * @returns {Promise<{notes: string[], count: number}>}
 */
export async function addNote(text) {
  return window.pywing.invoke("plugin:notes|add_note", { text });
}

/**
 * List notes; returns { notes, count }.
 * @returns {Promise<{notes: string[], count: number}>}
 */
export async function listNotes() {
  return window.pywing.invoke("plugin:notes|list_notes", {});
}

/**
 * Clear all notes; returns the updated snapshot { notes, count }.
 * @returns {Promise<{notes: string[], count: number}>}
 */
export async function clearNotes() {
  return window.pywing.invoke("plugin:notes|clear_notes", {});
}
