"use strict";

// Keep the local library and explicit file links separate. Restoring a revision
// creates an independent copy. Opening a local book never adopts a disk path.
const studyManager = (() => {
  async function restore(row, revision = false) {
    await finishWrites();
    const study = await api("library/open", {
      id: row.id,
      revision: row.revision,
    });
    if (revision) study.title += " · v" + row.revision;
    await resetStudy(study, revision ? null : row);
    if (revision)
      journal("Restored v" + row.revision + " as a copy", {
        preserveDual: true,
      });
    else activeBook.last = snapshot(study);
  }

  async function open() {
    const [books, recent] = await Promise.all([
      localLibrary ? api("library/list") : [],
      studyFiles.native() ? api("file/recent") : [],
    ]);
    const link = studyFiles.linked(),
      count = Object.keys(p.features).length;
    overlay(
      "Study manager",
      `<section id="study-manager">
      <div class="sm-active">
        <div><div class="over">Current study · ${p.demo ? "Synthetic demo" : saveState()}</div>
        <h3>${esc(p.title)}</h3>
        <div class="small">${count.toLocaleString()} features · ${esc(studyFiles.summary())}</div>
        <div class="sm-path small">${esc(link?.path || (localLibrary ? "Save as to link a portable study and metadata JSON." : "Save a portable copy before switching studies."))}</div>
        </div><div class="row wrap">${btn("save", "save", "Save", "accent")}
        <button id="sm-saveas">Save as…</button>
        ${activeBook.id ? action("history", "Revision history") : ""}</div>
      </div>
      ${studyFiles.native() ? `<label class="sm-toggle"><input type="checkbox" id="sm-autosave" ${studyFiles.auto() ? "checked" : ""}>Auto-save linked studies <span class="small">Update the study and its settings JSON after edits.</span></label>` : ""}
      ${localLibrary ? '<p class="small">METIR also keeps local recovery versions for each committed edit. Open an earlier version as a separate copy from Revision history.</p>' : ""}
      ${studyFiles.error() || activeBook.error ? `<p class="warn">${esc(studyFiles.error() || activeBook.error)}</p>` : ""}
      <div class="sm-actions">
      <label>Study name<input id="newtitle" maxlength="100" value="${p.demo ? "Plasma study" : esc(p.title)}"></label>
      ${btn("new", "plus", "New study") + (p.demo ? "" : action("rename", "Rename") + action("fork", "Save a copy")) + btn("open", "files", "Open .metir")}</div>
      <div class="row wrap sm-filter"><h3>Studies</h3><span class="space"></span>
      <input type="search" id="sm-search" placeholder="Find by name or location" aria-label="Find a study">
      <select aria-label="Study location" id="sm-source"><option value="">All locations</option><option value="book">Local library</option>${studyFiles.native() ? '<option value="file">Recent files</option>' : ""}</select></div>
      <div class="sm-list" id="sm-list"></div>
      <div class="row wrap">${action("demo", "Example study", "ghost")}<span class="space"></span>
      ${localLibrary ? btn("doctor", "settings", "Doctor and setup") : ""}</div>
    </section>`,
      true,
    );
    const list = $("#sm-list");
    const rows = [
      ...books.map((r, i) => ({
        kind: "book",
        i,
        name: r.title,
        info:
          "Library · v" +
          r.revision +
          " · " +
          new Date(r.stamp).toLocaleString(),
        detail: r.label,
        active: r.id === activeBook.id,
      })),
      ...recent.map((r, i) => ({
        kind: "file",
        i,
        name: r.name,
        info: "File · " + r.path,
        detail: r.title,
        active: r.path === link?.path,
      })),
    ];
    function displayRows() {
      const term = $("#sm-search").value.toLowerCase(),
        source = $("#sm-source").value;
      const matches = rows.filter(
        (r) =>
          (!source || source === r.kind) &&
          [r.name, r.info, r.detail].join(" ").toLowerCase().includes(term),
      );
      list.innerHTML =
        matches
          .map(
            (r) => `<button class="sm-row" data-${r.kind}="${r.i}">
        ${icon("files")}<span><strong>${esc(r.name)}</strong>${r.active ? ' <b class="sm-label">Current</b>' : ""}<small>${esc(r.info)}</small></span><span class="small">${esc(r.detail || "")}</span>${icon("right")}</button>`,
          )
          .join("") ||
        `<p class="small">${rows.length ? "No matching studies." : "Start a new study or open a .metir file."}</p>`;
    }
    displayRows();
    $("#sm-source").onchange = $("#sm-search").oninput = displayRows;
    list.onclick = (e) => {
      const row = e.target.closest(".sm-row");
      if (!row) return;
      if (row.dataset.book != null) {
        const book = books[+row.dataset.book];
        if (book.id === activeBook.id) return close();
        restore(book).catch(fail);
      } else studyFiles.open(recent[+row.dataset.file].path).catch(fail);
    };
    $("#sm-saveas").onclick = () => studyFiles.save(true).catch(fail);
    const auto = $("#sm-autosave");
    if (auto)
      auto.onchange = async () => {
        auto.disabled = true;
        try {
          await studyFiles.toggleAuto();
        } catch (e) {
          fail(e);
        } finally {
          auto.checked = studyFiles.auto();
          auto.disabled = false;
        }
      };
  }
  return { open, restore };
})();

// Inventory checks make no network calls. Setup jobs send only allowlisted
// source names to the desktop server, with no study or user-provided URLs.
const setupDoctor = (() => {
  async function open(result) {
    if (!localLibrary || pendingJob || rawBusy) return;
    if (!result) {
      overlay(
        "Doctor and setup",
        '<p role="status">Checking installed packages, databases and tools…</p>',
        true,
      );
      result = await api("doctor");
      if (!$("#modal").open) return;
    }
    const items = result.items,
      missing = items.filter((x) => x.installable);
    const labels = {
      ready: "Ready",
      missing: "Missing",
      manual: "Import",
      unsupported: "Unavailable",
      error: "Check",
    };
    const row = (item) => `<label class="sm-row sm-source">
       <input type="checkbox" data-component="${esc(item.id)}" ${!item.installable ? "disabled" : item.group !== "Tools" ? "checked" : ""}>
       <span><strong>${esc(item.name)}</strong><small>${esc(item.detail)}</small></span>
       <span class="small">${item.downloadMB ? "~" + item.downloadMB + " MB" : ""}</span><b class="sm-label" data-state="${item.state}">${labels[item.state] || esc(item.state)}</b>
       </label>`;
    overlay(
      "Doctor and setup",
      `<section id="setup-doctor">
      <div class="sm-active"><div><div class="over">${result.ready ? "Core ready" : "Core needs attention"}</div><h3>${items.filter((x) => x.state === "ready").length} of ${items.length} components ready</h3>
      <div class="small">Checks run locally. Downloads request public files only. Your study stays on this computer.</div></div><button id="dr-check">Check again</button></div>
      ${result.installed.length ? `<p>Installed · ${esc(result.installed.join(", "))}</p>` : ""}
      ${result.errors.map((e) => `<p class="warn">${esc(e)}</p>`).join("")}
      <div class="sm-filter row wrap"><strong>Choose missing components</strong><span class="space"></span>
      <button id="dr-db">Databases</button><button id="dr-all">Select all</button></div>
      <div class="sm-list">${["Core", "Databases", "Tools"]
        .map(
          (group) =>
            `<h4>${group}</h4>${items
              .filter((i) => i.group === group)
              .map(row)
              .join("")}`,
        )
        .join("")}</div>
      <p class="small">HMDB is for non-commercial use. Import authorized METLIN and experimental HMDB spectra in Search settings. Tools may need additional runtime downloads. Original database downloads can be larger if a mirror fails.</p>
      <div class="row wrap"><span id="dr-size" class="space small" role="status"></span>${action("project", "Study manager", "ghost")}<button class="accent" id="dr-install">Install selected</button></div>
    </section>`,
      true,
    );
    const checks = $$("[data-component]:enabled"),
      install = $("#dr-install");
    function selection() {
      return missing.filter((i) =>
        checks.some((c) => c.dataset.component === i.id && c.checked),
      );
    }
    function refresh() {
      const chosen = selection();
      install.disabled = !chosen.length;
      $("#dr-size").textContent =
        chosen.length +
        " selected · ~" +
        chosen.reduce((n, i) => n + i.downloadMB, 0).toLocaleString() +
        " MB";
    }
    for (const c of checks) c.onchange = refresh;
    for (const id of ["dr-all", "dr-db"]) {
      $("#" + id).disabled = !checks.length;
      $("#" + id).onclick = () => {
        for (const c of checks)
          c.checked =
            id === "dr-all" ||
            missing.find((i) => i.id === c.dataset.component).group !== "Tools";
        refresh();
      };
    }
    $("#dr-check").onclick = () => open().catch(fail);
    install.onclick = async () => {
      const sources = selection().map((i) => i.id);
      if (!sources.length) return;
      try {
        const report = await background(
          "doctor-setup",
          { project: {}, mode, settings: { sources } },
          "Installing selected resources",
        );
        if (report) await open(report);
      } catch (e) {
        fail(e);
      }
    };
    refresh();
  }
  return { open };
})();
