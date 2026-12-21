"use strict";
// Keep a durable, named local revision for each committed manipulation. The
// native browser uses a temporary profile, so storage belongs to Python.
let localLibrary = false,
  activeBook,
  savingNote;
const newBook = () => ({
  id: null,
  revision: 0,
  last: new Map(),
  queue: Promise.resolve(),
  pending: 0,
  error: "",
  cache: new Map(),
});
function saveState() {
  if (studyFiles.status()) return studyFiles.status();
  if (!localLibrary) return dirty ? "Save a copy" : "Portable study";
  if (activeBook?.error) return "Save failed";
  if (activeBook?.pending || savingNote) return "Saving…";
  return activeBook?.id
    ? "Saved locally · v" + activeBook.revision
    : "New study";
}
function refreshSave() {
  const button = $("#save-state");
  if (button) {
    button.textContent = saveState();
    button.classList.toggle(
      "warn",
      !!(activeBook?.error || studyFiles.error()),
    );
    button.title =
      studyFiles.error() ||
      activeBook?.error ||
      studyFiles.linked()?.path ||
      "Study revisions";
  }
}
function selectBook(id = null, revision = 0) {
  studyFiles.detach();
  activeBook = Object.assign(newBook(), { id, revision });
  resetGrid();
  resetProcessingView();
}
// Bound the cost of a single review edit. Only changed chunks are sent and
// stored. Preprocessing, PCA and raw results remain independent JSON blocks.
function snapshot(project) {
  const blocks = new Map(),
    rows = Object.entries(project.features);
  for (const [k, v] of Object.entries(project)) {
    if (k === "features") continue;
    // Completed analyses are replaced as a unit. A metadata keystroke or
    // review decision should never encode a large corrected matrix again.
    if (
      [
        "processing",
        "pca",
        "raw",
        "ions",
        "statistics",
        "insights",
        "pathways",
        "matching",
        "matchFiles",
      ].includes(k)
    ) {
      const old = activeBook.cache.get(k);
      if (!old || old.POS !== v.POS || old.NEG !== v.NEG)
        activeBook.cache.set(k, {
          POS: v.POS,
          NEG: v.NEG,
          serialized: JSON.stringify(v),
        });
      blocks.set(k, activeBook.cache.get(k).serialized);
    } else blocks.set(k, JSON.stringify(v));
  }
  for (let i = 0; i < rows.length; i += 64) {
    blocks.set(
      "features/" + i,
      JSON.stringify(Object.fromEntries(rows.slice(i, i + 64))),
    );
  }
  return blocks;
}
// Store navigation separately from the measurements, even in a portable study.
function rememberWorkspace() {
  p.workspace = {
    page,
    mode,
    term,
    selected,
    statsTab,
    reviewTab,
    fig,
    autoSave: studyFiles.auto(),
  };
}
function journal(label, { historyOnly = false, preserveDual = false } = {}) {
  if (
    !preserveDual &&
    !/^(Renamed study|Copied study|Restored v|Review notes)/.test(label)
  )
    dual.invalidate();
  rememberWorkspace();
  studyFiles.edited();
  // Mark the frozen comparison if assignments or evidence change. Reopening
  // a previously saved snapshot alone must never change its provenance.
  if (
    /^(Updated molecular blocks|Review |Changed candidate|Removed |Auto-match |Pinned|Classified structure|Updated structure|Imported |Linked MS² |Attached |SIRIUS )/.test(
      label,
    ) &&
    p.pathways?.[mode]
  ) {
    p.pathways[mode] = { ...p.pathways[mode], stale: true };
  }
  if (p.demo) {
    dirty = true;
    return;
  }
  const book = activeBook;
  // An unchanged workbook check adds just one history entry. Reuse an
  // acknowledged snapshot only when there are no edits or queued writes
  // that would be lost by basing the new revision on that snapshot.
  const reuse =
    historyOnly &&
    book?.id &&
    book.last.size &&
    !dirty &&
    !book.pending &&
    !book.error &&
    !savingNote;
  const event = { label, mode, time: new Date().toISOString() };
  (p.history ??= []).push(event);
  dirty = true;
  if (!localLibrary) {
    refreshSave();
    return;
  }
  const blocks = reuse
      ? new Map(book.last)
          .set("history", JSON.stringify(p.history))
          .set("workspace", JSON.stringify(p.workspace))
      : snapshot(p),
    title = p.title;
  book.pending++;
  refreshSave();
  // Serialize writes so fast edits always use the last acknowledged revision.
  book.queue = book.queue
    .then(async () => {
      const changes = Object.create(null);
      for (const [key, data] of blocks) {
        if (book.last.get(key) !== data) changes[key] = data;
      }
      for (const key of book.last.keys())
        if (!blocks.has(key)) changes[key] = null;
      const saved = await api("library/save", {
        id: book.id,
        revision: book.revision,
        label,
        title,
        changes,
      });
      Object.assign(book, saved, { last: blocks, error: "" });
    })
    .catch((err) => {
      book.error = err.message;
      notify("Autosave failed. " + err.message + " Export a .metir copy.");
    })
    .finally(() => {
      book.pending--;
      if (book === activeBook) {
        if (!book.error && !book.pending && !savingNote) dirty = false;
        refreshSave();
      }
    });
}
function noteEdited() {
  clearTimeout(savingNote);
  dirty = true;
  savingNote = setTimeout(flushNote, 400);
  refreshSave();
}
function flushNote() {
  if (savingNote) {
    clearTimeout(savingNote);
    savingNote = null;
    journal("Review notes");
  }
}
async function finishWrites() {
  flushNote();
  await studyFiles.flush();
  await activeBook?.queue;
  if (activeBook?.error) throw Error(activeBook.error);
}
function desktopCloseState() {
  document.activeElement?.blur();
  flushNote();
  if (activeBook?.pending) return "saving";
  const state = studyFiles.closing();
  if (state) return state;
  if (activeBook?.error) return "Autosave failed. " + activeBook.error;
  if (pendingJob || rawBusy)
    return "A calculation is still running. Its unfinished results will be lost.";
  if (!p?.demo && dirty) return "Some edits have not been saved.";
  return "";
}
// The Qt window waits for the last edit on close. Browser users also see a
// native navigation warning while there are unacknowledged writes.
window.addEventListener("beforeunload", (e) => {
  if (!p?.demo && (dirty || activeBook?.pending || savingNote)) {
    e.preventDefault();
    e.returnValue = true;
  }
});
function studyRows(rows, revisions = false) {
  if (!rows.length) return "<p>No saved studies yet.</p>";
  return (
    '<div class="books">' +
    rows
      .map(
        (r, i) =>
          `<button data-book="${i}"><strong>${esc(revisions ? r.label : r.title)}</strong><span>v${r.revision} · ${esc(new Date(r.stamp).toLocaleString())}</span>${icon("right")}</button>`,
      )
      .join("") +
    "</div>"
  );
}
async function libraryDialog(revisions = false) {
  flushNote();
  await activeBook.queue;
  if (!revisions || !activeBook.id) return studyManager.open();
  const rows = await api("library/history", { id: activeBook.id });
  overlay(
    "Study revisions",
    `<p>Open any revision as a new study. The original history stays intact.</p>${studyRows(rows, true)}${action("project", "Study manager")}`,
    true,
  );
  $$("#modal [data-book]").forEach((el) => {
    el.onclick = () =>
      studyManager.restore(rows[+el.dataset.book], true).catch(fail);
  });
}
