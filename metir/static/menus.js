"use strict";
// File and View menus for the studio header, plus study file handling.
//
// Save model
// ----------
// 1. Every committed edit is already autosaved as a local revision (library.js).
// 2. File > Save also writes a portable .metir file containing the whole study
//    object `p`: features with their pins (f.reference), Auto-match results
//    (p.matching), search settings and reference files (p.matchSettings,
//    p.matchFiles), statistics and every other analysis.
// 3. On the desktop, Open and Save as use native dialogs through the local
//    server. The chosen file is remembered, so the next Save overwrites it
//    silently and Open recent can reopen it. A plain browser downloads a copy
//    and opens files with the browser's file chooser instead.
const studyFiles = (() => {
  // ---- Configuration --------------------------------------------------------
  const RECENT_STUDIES = 8; // local library studies listed in Open recent
  const ZOOM_STEPS = [0.67, 0.75, 0.8, 0.9, 1, 1.1, 1.25, 1.5, 1.75, 2];
  const AUTO_DELAY = 1800; // coalesce bursts of edits to large portable studies
  let timer,
    writing,
    changed = 0,
    saved = 0,
    fileError = "";

  const number = (n) => Number(n).toLocaleString("en-US");

  let native = false, // desktop dialogs available
    linked = null, // {book, path, name}: the file behind the active study
    view = { zoom: 1, compactNav: false, autoSave: false },
    openMenu = "";

  // ---- Start-up -------------------------------------------------------------
  /** Ask the local server whether native dialogs and stored view settings exist. */
  async function init() {
    if (localLibrary) {
      try {
        const info = await api("file/info");
        native = info.native;
        view = { ...view, ...info.view };
      } catch {
        native = false;
      }
    } else {
      try {
        view = { ...view, ...JSON.parse(localStorage.getItem("metir.view")) };
      } catch {}
    }
    applyView();
  }

  // ---- Helpers --------------------------------------------------------------
  /** File linked to the study currently open, if any. */
  const current = () => (linked?.book === activeBook ? linked : null);

  /** Default file name from the study title, safe on every platform. */
  function fileName() {
    const base = [
      ...String(p?.title || "study")
        .normalize("NFC")
        .replace(/[^\p{L}\p{M}\p{N}_ .()-]+/gu, "_")
        .trim(),
    ].slice(0, 80);
    // File systems count bytes. A Chinese character needs three or four.
    const size = () => new TextEncoder().encode(base.join("")).length;
    while (size() > 180) base.pop();
    return (base.join("").trim() || "study") + ".metir";
  }

  /** One-line summary proving what the saved file contains. */
  function summary(project = p) {
    const runs = ["POS", "NEG"]
      .filter((m) => project.matching?.[m])
      .map((m) => `${m} ${number(project.matching[m].rows?.length || 0)} rows`);
    const pins = Object.values(project.features || {}).filter(
      (f) => f.reference,
    ).length;
    return (
      (runs.length
        ? "Auto-match " + runs.join(", ")
        : "No Auto-match results") + ` · ${number(pins)} pinned`
    );
  }

  /** Commit a focused cell or pending note, then wait for queued revisions. */
  async function settle() {
    document.activeElement?.blur?.();
    flushNote();
    try {
      await activeBook?.queue;
    } catch {}
  }

  /** Close the Projects or Export dialog that offered Save, keep any other form. */
  function leaveDialog() {
    if ($("#modal").open && $('#modal [data-act="save"]')) close();
  }

  function busy() {
    if (pendingJob || rawBusy) {
      notify("Wait for the running analysis to finish.");
      return true;
    }
    return false;
  }

  // A local recovery revision is independent of writing the linked study.
  // Never reuse a previous path for another book, even when titles agree.
  function detach() {
    clearTimeout(timer);
    timer = linked = null;
    saved = changed = 0;
    fileError = "";
  }
  function status() {
    if (writing) return "Saving file…";
    if (fileError) return "File save failed";
    if (view.autoSave && current())
      return changed > saved ? "File save queued" : "File saved";
    return "";
  }
  function schedule() {
    if (!native || !current() || !view.autoSave || fileError) return;
    clearTimeout(timer);
    timer = setTimeout(() => {
      timer = null;
      if (pendingJob || rawBusy || writing || activeBook.pending || savingNote)
        return schedule();
      if (changed > saved) save(false, true).catch(fail);
    }, AUTO_DELAY);
  }
  function edited() {
    changed++;
    schedule();
  }
  async function flush() {
    clearTimeout(timer);
    timer = null;
    if (writing) await writing;
    if (!current() || !view.autoSave) return;
    if (fileError) throw Error(fileError);
    if (changed > saved && !busy()) await save(false, true);
  }
  function closing() {
    if (writing) return "saving";
    if (!current() || !view.autoSave) return "";
    if (fileError) return fileError;
    if (changed > saved && !pendingJob && !rawBusy) {
      flush().catch(fail);
      return "saving";
    }
    return "";
  }
  async function toggleAuto() {
    if (!native || busy()) return;
    if (!view.autoSave && !current()) {
      await save(true);
      if (!current()) return;
    }
    await setView({ autoSave: !view.autoSave });
    if (view.autoSave) {
      fileError = "";
      schedule();
    } else {
      clearTimeout(timer);
      timer = null;
    }
    refreshSave();
    notify(
      view.autoSave
        ? "Auto-save on for linked studies"
        : "File auto-save off · Local revisions continue",
    );
  }

  // ---- File actions ---------------------------------------------------------
  /**
   * Save the whole study. `as` forces a new file choice. On the desktop the
   * file is written in place. In a browser a .metir copy is downloaded.
   */
  async function save(as = false, auto = false) {
    if (busy()) return;
    if (writing) {
      await writing;
      if (auto || (!as && changed === saved)) return;
    }
    const book = activeBook;
    writing = writeStudy(as, auto, book);
    try {
      return await writing;
    } catch (e) {
      if (book === activeBook && current()) {
        fileError = "File save failed. " + e.message + " Try Save as.";
        clearTimeout(timer);
      }
      throw e;
    } finally {
      writing = null;
      refreshSave();
    }
  }

  async function writeStudy(as, auto, book) {
    if (auto) await book.queue;
    else await settle();
    if (activeBook !== book || (auto && (!current() || !view.autoSave))) return;
    const link = current();
    const snapshotVersion = changed;
    rememberWorkspace();
    if (native) {
      const r = await api("file/save", {
        project: p,
        path: link?.path || "",
        revision: link?.revision || "",
        saveAs: as || !link,
        name: fileName(),
      });
      if (r.cancelled) return;
      if (activeBook !== book) return;
      linked = {
        book,
        path: r.path,
        name: r.name,
        revision: r.revision,
        metadata: r.metadata,
      };
      saved = snapshotVersion;
      fileError = "";
      if (changed > saved) schedule();
      if (!auto) {
        leaveDialog();
        header();
        notify(`Saved ${r.name} + metadata JSON · ${summary()}`);
      }
      return;
    }
    // Browsers cannot choose the destination or silently overwrite a file.
    // Offer a second, explicit download if multiple files are blocked.
    const text = JSON.stringify(p),
      name = fileName();
    window.save(name, text, "application/json");
    if (localLibrary) {
      const metadata = await api("file/metadata", { text, name });
      window.save(
        name.replace(/\.metir$/i, ".metadata.json"),
        JSON.stringify(metadata, null, 2),
        "application/json",
      );
    }
    if (!localLibrary) dirty = false;
    leaveDialog();
    notify(`Saved a copy · ${summary()}`);
  }

  /** Load a study object returned from a file and link it to that file. */
  async function load(project, name, path = "", revision = "") {
    await resetStudy(project, null, project.workspace?.page ? "" : "pipeline");
    journal("Opened " + name, { preserveDual: true });
    linked = path ? { book: activeBook, path, name, revision } : null;
    saved = changed;
    header();
    notify(`Opened ${name} · ${summary()}`);
  }

  /** Open a .metir file with the native dialog or the browser chooser. */
  async function open(path = "") {
    if (busy()) return;
    await settle();
    await flush();
    if (native || path) {
      const r = await api("file/open", path ? { path } : {});
      if (r.cancelled) return;
      return load(r.project, r.name, r.path, r.revision);
    }
    choose(".metir,.json", async (file) =>
      load(JSON.parse(await file.text()), file.name),
    );
  }

  /** Reopen the latest revision of a study from the local library. */
  async function openBook(row) {
    if (busy()) return;
    await finishWrites();
    const study = await api("library/open", {
      id: row.id,
      revision: row.revision,
    });
    await resetStudy(study, row);
    activeBook.last = snapshot(study);
    notify(`Opened ${row.title} · ${summary()}`);
  }

  /** Small dialog with a title field for New, Rename and Save a copy. */
  function titleDialog(heading, actionName, label, value) {
    overlay(
      heading,
      `<label>Study name<input id="newtitle" maxlength="100" value="${esc(value)}"></label>
       <div class="row">${b("space")}${action(actionName, label, "accent")}</div>`,
    );
    const input = $("#newtitle");
    input.select();
    input.onkeydown = (e) => {
      if (e.key === "Enter") act(actionName).catch(fail);
    };
  }
  const b = (cls) => `<b class="${cls}"></b>`;

  // ---- View actions ---------------------------------------------------------
  /** Apply zoom and navigation width. Desktop zoom is native and exact. */
  function applyView() {
    const z = view.zoom || 1;
    document.documentElement.style.setProperty("--ui-zoom", z);
    // In a browser, CSS zoom scales the page. The body height compensates
    // for zoomed viewport units (see menus.css).
    document.documentElement.style.zoom = native || z === 1 ? "" : z;
    document.documentElement.toggleAttribute("data-zoom", !native && z !== 1);
    document.body.classList.toggle("nav-compact", !!view.compactNav);
  }

  async function setView(changes) {
    view = { ...view, ...changes };
    applyView();
    if (native) await api("file/view", changes).catch(fail);
    else
      try {
        localStorage.setItem("metir.view", JSON.stringify(view));
      } catch {}
  }

  function zoom(step) {
    const z = view.zoom || 1;
    let i = ZOOM_STEPS.findIndex((s) => s >= z - 1e-6);
    if (i < 0) i = ZOOM_STEPS.length - 1;
    const next =
      step === 0
        ? 1
        : ZOOM_STEPS[Math.min(ZOOM_STEPS.length - 1, Math.max(0, i + step))];
    setView({ zoom: next });
    notify(`Zoom ${Math.round(next * 100)}%`);
  }

  function fullScreen() {
    if (document.fullscreenElement) document.exitFullscreen?.();
    else document.documentElement.requestFullscreen?.().catch(fail);
  }

  // ---- Menu definitions -----------------------------------------------------
  // Each entry: [id, label, shortcut, enabled?, checked?] or "-" for a divider.
  function entries(name) {
    const local = localLibrary && !p.demo;
    if (name === "file")
      return [
        ["new", "New study…", "Ctrl+N"],
        ["open", "Open…", "Ctrl+O"],
        ["recent", "Open recent", "▸", localLibrary || native],
        ["library", "Study manager…", ""],
        ["doctor", "Doctor and setup…", "", localLibrary],
        ["history", "Revision history…", "", local && !!activeBook?.id],
        "-",
        ["save", "Save", "Ctrl+S"],
        ["saveas", "Save as…", "Ctrl+Shift+S"],
        ["auto-save", "Auto-save linked studies", "", native, !!view.autoSave],
        ["copy", "Save a copy in library…", "", local],
        ["rename", "Rename…", "", !p.demo],
        "-",
        ["import", "Import data…", ""],
        ["export", "Export…", ""],
        "-",
        ["demo", "Example study", ""],
      ];
    return [
      ["mode-POS", "Positive mode (+ POS)", "", true, mode === "POS"],
      ["mode-NEG", "Negative mode (− NEG)", "", true, mode === "NEG"],
      "-",
      ["help", "Help panel", "F1", true, !$("#help-guide").hidden],
      ["compact-nav", "Compact navigation", "", true, !!view.compactNav],
      "-",
      ["zoom-in", "Zoom in", "Ctrl+=", true],
      ["zoom-out", "Zoom out", "Ctrl+−", true],
      [
        "zoom-reset",
        `Actual size · ${Math.round((view.zoom || 1) * 100)}%`,
        "Ctrl+0",
      ],
      ["fullscreen", "Full screen", "F11", true, !!document.fullscreenElement],
      "-",
      ["tour", "Guided tour", ""],
      ["manual", "User manual", ""],
    ];
  }

  function itemHtml(e) {
    if (e === "-") return '<hr role="separator">';
    const [id, label, keys, enabled = true, checked] = e;
    const role = checked === undefined ? "menuitem" : "menuitemcheckbox";
    // The recent submenu is placed beside its item, never inside the button.
    if (id === "recent")
      return `<div class="mi-host"><button role="menuitem" aria-haspopup="true" data-menu-item="recent" ${enabled ? "" : "disabled"}><span class="mi-check"></span><span class="mi-label">${esc(label)}</span><kbd>${esc(keys)}</kbd></button></div>`;
    return `<button role="${role}" data-menu-item="${id}" ${enabled ? "" : "disabled"} ${checked === undefined ? "" : `aria-checked="${!!checked}"`}><span class="mi-check">${checked ? "✓" : ""}</span><span class="mi-label">${esc(label)}</span><kbd>${esc(keys)}</kbd></button>`;
  }

  /** Header buttons. Called by header() on every render. */
  function bar() {
    return `<div class="menubar" role="menubar">${["file", "view"]
      .map(
        (n) =>
          `<div class="menu"><button class="ghost menu-button" data-menu="${n}" role="menuitem" aria-haspopup="true" aria-expanded="${openMenu === n}">${n === "file" ? "File" : "View"}</button></div>`,
      )
      .join("")}</div>`;
  }

  function closeMenus() {
    openMenu = "";
    $$(".menu-pop").forEach((el) => el.remove());
    $$("[data-menu]").forEach((el) =>
      el.setAttribute("aria-expanded", "false"),
    );
  }

  function show(name) {
    const host = $(`[data-menu="${name}"]`)?.parentElement;
    closeMenus();
    if (!host) return;
    openMenu = name;
    host.firstElementChild.setAttribute("aria-expanded", "true");
    host.insertAdjacentHTML(
      "beforeend",
      `<div class="menu-pop" role="menu">${entries(name).map(itemHtml).join("")}</div>`,
    );
    host.querySelector("[data-menu-item]:not([disabled])")?.focus();
  }

  /** Recent files (desktop) and recent local studies, shown as a submenu. */
  async function showRecent(item) {
    const anchor = item.parentElement;
    if (anchor.querySelector(".menu-sub")) return;
    const sub = document.createElement("div");
    sub.className = "menu-pop menu-sub";
    sub.setAttribute("role", "menu");
    sub.innerHTML = '<p class="mi-note">Loading…</p>';
    anchor.append(sub);
    const [files, books] = await Promise.all([
      native ? api("file/recent").catch(() => []) : [],
      localLibrary ? api("library/list", {}).catch(() => []) : [],
    ]);
    if (!sub.isConnected) return;
    const fileRows = files.map(
      (r, i) =>
        `<button role="menuitem" data-recent-file="${i}" title="${esc(r.path)}"><span class="mi-check"></span><span class="mi-label">${esc(r.name)}<small>${esc(r.path)}</small></span></button>`,
    );
    const bookRows = books
      .slice(0, RECENT_STUDIES)
      .map(
        (r, i) =>
          `<button role="menuitem" data-recent-book="${i}"><span class="mi-check"></span><span class="mi-label">${esc(r.title)}<small>v${r.revision} · ${esc(new Date(r.stamp).toLocaleString())}</small></span></button>`,
      );
    sub.innerHTML =
      (fileRows.length
        ? '<p class="mi-note">Files</p>' + fileRows.join("")
        : "") +
      (bookRows.length
        ? '<p class="mi-note">On this computer</p>' + bookRows.join("")
        : "") +
      (fileRows.length || bookRows.length
        ? ""
        : '<p class="mi-note">No recent studies</p>');
    sub.onclick = (e) => {
      const f = e.target.closest("[data-recent-file]"),
        r = e.target.closest("[data-recent-book]");
      if (!f && !r) return;
      e.stopPropagation();
      closeMenus();
      (f
        ? open(files[+f.dataset.recentFile].path)
        : openBook(books[+r.dataset.recentBook])
      ).catch(fail);
    };
  }

  /** Run one menu command. */
  async function run(id) {
    if (id === "recent") return;
    closeMenus();
    if (id.startsWith("mode-")) return act(id);
    switch (id) {
      case "new":
        if (busy()) return;
        return titleDialog("New study", "new", "Create study", "New study");
      case "open":
        return open();
      case "library":
        return act("project");
      case "history":
        return act("history");
      case "auto-save":
        return toggleAuto();
      case "doctor":
        return setupDoctor.open();
      case "save":
        return save(false);
      case "saveas":
        return save(true);
      case "copy":
        return titleDialog(
          "Save a copy in library",
          "fork",
          "Save copy",
          p.title,
        );
      case "rename":
        return titleDialog("Rename study", "rename", "Rename", p.title);
      case "import":
      case "export":
      case "demo":
      case "tour":
      case "manual":
        return act(id);
      case "help":
        return $("#help-toggle").click();
      case "compact-nav":
        return setView({ compactNav: !view.compactNav });
      case "zoom-in":
        return zoom(1);
      case "zoom-out":
        return zoom(-1);
      case "zoom-reset":
        return zoom(0);
      case "fullscreen":
        return fullScreen();
    }
  }

  // ---- Events ---------------------------------------------------------------
  document.addEventListener("click", (e) => {
    const top = e.target.closest("[data-menu]");
    if (top) {
      const name = top.dataset.menu;
      // A re-render can drop the open popup, so check that it still exists.
      return openMenu === name && $(".menu-pop") ? closeMenus() : show(name);
    }
    const item = e.target.closest("[data-menu-item]");
    if (item && !item.disabled) {
      e.stopPropagation();
      if (item.dataset.menuItem === "recent")
        return showRecent(item).catch(fail);
      return run(item.dataset.menuItem).catch(fail);
    }
    if (!e.target.closest(".menu-pop")) closeMenus();
  });
  // Open the recent submenu on hover as in native menus.
  document.addEventListener("mouseover", (e) => {
    const item = e.target.closest('[data-menu-item="recent"]');
    if (item && !item.disabled) showRecent(item).catch(fail);
  });
  // Shortcuts work everywhere, also while a cell or checkbox has focus.
  document.addEventListener(
    "keydown",
    (e) => {
      const ctrl = e.ctrlKey || e.metaKey,
        k = e.key.toLowerCase();
      if (e.key === "Escape" && openMenu) {
        e.preventDefault();
        e.stopPropagation();
        const name = openMenu;
        closeMenus();
        return $(`[data-menu="${name}"]`)?.focus();
      }
      if (openMenu && ["ArrowDown", "ArrowUp"].includes(e.key)) {
        const items = $$(
          ".menu-pop:not(.menu-sub) [data-menu-item]:not([disabled])",
        );
        const i = items.indexOf(document.activeElement);
        items
          .at((i + (e.key === "ArrowDown" ? 1 : -1)) % items.length)
          ?.focus();
        return e.preventDefault();
      }
      if (e.target.closest("#figure-editor")) return;
      let command = "";
      if (ctrl && !e.altKey) {
        if (k === "s") command = e.shiftKey ? "saveas" : "save";
        else if (k === "o") command = "open";
        else if (k === "n" && !e.shiftKey) command = "new";
        // Physical keys too, so AZERTY and other layouts work without Shift.
        else if (
          ["=", "+"].includes(e.key) ||
          ["Equal", "NumpadAdd"].includes(e.code)
        )
          command = "zoom-in";
        else if (e.key === "-" || ["Minus", "NumpadSubtract"].includes(e.code))
          command = "zoom-out";
        else if (e.key === "0" || ["Digit0", "Numpad0"].includes(e.code))
          command = "zoom-reset";
      } else if (e.key === "F11") command = "fullscreen";
      else if (e.key === "F1") command = "help";
      else if (e.altKey && !ctrl && ["f", "v"].includes(k)) {
        e.preventDefault();
        return show(k === "f" ? "file" : "view");
      }
      if (!command) return;
      e.preventDefault();
      e.stopPropagation();
      // A dialog may be a running job or a form. Only Save is safe there.
      if ($("#modal").open && !["save", "saveas"].includes(command)) return;
      run(command).catch(fail);
    },
    true,
  );

  return {
    init,
    bar,
    save,
    open,
    linked: current,
    edited,
    detach,
    flush,
    closing,
    status,
    toggleAuto,
    native: () => native,
    auto: () => !!view.autoSave,
    error: () => fileError,
    summary,
  };
})();
