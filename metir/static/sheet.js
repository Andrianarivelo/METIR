"use strict";
// One editable row per original area column. Visual sorting never moves data
// between injections. The immutable key is shown in each row's tooltip.
const coreColumns = [
  "sample_id",
  "injection_order",
  "sample_type",
  "dilution",
  "dilution_factor",
  "replicate",
  "sample_group",
];
const sheetData = () => p.sheets?.[mode];
const gridKeys = () => Object.keys(p.samples[mode]);
let sheetState;
function resetGrid() {
  sheetState = {
    query: "",
    scope: "All rows",
    sort: "injection_order",
    dir: 1,
    undo: [],
    redo: [],
    visible: [],
    cell: null,
  };
}
function sheetErrors() {
  const issues = new Map(),
    samples = p.samples[mode],
    ids = new Map(),
    orders = new Map();
  const flag = (key, field, msg) => {
    if (!issues.has(key)) issues.set(key, {});
    issues.get(key)[field] = msg;
  };
  for (const [k, s] of Object.entries(samples)) {
    if (!s.sample_id && sheetData()) flag(k, "sample_id", "Enter a sample ID.");
    if (!s.sample_type && sheetData())
      flag(k, "sample_type", "Choose a sample type.");
    const ord = s.injection_order;
    if (ord && (!/^\d+$/.test(ord) || !Number.isSafeInteger(+ord) || +ord < 1))
      flag(k, "injection_order", "Order must be a positive whole number.");
    for (const [field, value, index] of [
      ["sample_id", s.sample_id, ids],
      ["injection_order", ord && +ord, orders],
    ]) {
      if (!value) continue;
      if (index.has(value)) {
        for (const target of [index.get(value), k])
          flag(target, field, "Duplicate " + field);
      }
      index.set(value, k);
    }
  }
  return issues;
}
function recomputeGroups() {
  for (const s of sampleRows())
    s.sample_group =
      s.sample_type.toLowerCase() === "qc"
        ? ["QC", s.dilution].filter(Boolean).join("-")
        : sheetData()
            .factors.map((k) => s[k])
            .filter(Boolean)
            .join("-");
}
// Metadata undo must leave unrelated imports, e.g. a later SIRIUS result,
// in the study's file history. Keep original positions for the affected rows.
const sheetFile = (file) =>
  file.mode === mode && ["injection", "samples"].includes(file.kind);
const captureSheet = () =>
  structuredClone({
    samples: p.samples[mode],
    sheet: sheetData(),
    files: p.files
      .map((file, i) => [i, file])
      .filter(([, file]) => sheetFile(file)),
  });
function rememberSheet() {
  sheetState.undo.push(captureSheet());
  if (sheetState.undo.length > 60) sheetState.undo.shift();
  sheetState.redo = [];
}
function afterEdit(message, redraw = true) {
  const stale = !!(
    activeData() ||
    p.pca?.[mode] ||
    p.statistics?.[mode] ||
    p.insights?.[mode] ||
    p.models[mode].length
  );
  recomputeGroups();
  invalidate(mode);
  journal(message);
  if (stale) {
    // Keep the stage indicators accurate without tearing down the editor.
    const steps = $(".stages");
    if (steps && page === "metadata") steps.outerHTML = stageBar();
    notify(
      "Metadata changed. Rerun processing and statistics." +
        (localLibrary && !p.demo ? " Previous fits are in Revisions." : ""),
    );
  }
  if (redraw) drawSheet();
  else updateSheetSummary();
}
function undoSheet(forward = false) {
  const from = sheetState[forward ? "redo" : "undo"],
    to = sheetState[forward ? "undo" : "redo"];
  if (!from.length) return;
  to.push(captureSheet());
  const prev = from.pop();
  p.samples[mode] = prev.samples;
  p.sheets[mode] = prev.sheet;
  p.files = p.files.filter((file) => !sheetFile(file));
  for (const [i, file] of prev.files) p.files.splice(i, 0, file);
  afterEdit(forward ? "Redid sample edit" : "Undid sample edit");
}
function visibleKeys(issues) {
  const { query, scope, sort, dir } = sheetState,
    samples = p.samples[mode];
  const keys = gridKeys().filter((k) => {
    const s = samples[k];
    if (
      query &&
      ![k, ...Object.values(s)]
        .join(" ")
        .toLowerCase()
        .includes(query.toLowerCase())
    )
      return false;
    return (
      scope === "All rows" ||
      (scope === "Biological" && isBiological(s)) ||
      (scope === "QC" && s.sample_type.toLowerCase() === "qc") ||
      (scope === "Missing order" && !s.injection_order) ||
      (scope === "Errors" && issues.has(k))
    );
  });
  return keys.sort((a, b) => {
    const x = samples[a][sort] || "",
      y = samples[b][sort] || "";
    if (!x || !y) return Number(!x) - Number(!y);
    return dir * byName(x, y);
  });
}
function metadataPage() {
  const title = pageTop(
    "Sample metadata",
    btn("go-processing", "arrow", "Processing", "accent"),
  );
  if (!sheetData())
    return (
      title +
      wrap(
        empty(
          "Start with peak areas",
          "Load an aligned CSV or process a batch to build an editable row for each injection.",
          btn("go-pipeline", "pipeline", "Open pipeline", "accent"),
        ),
      )
    );
  const cmd = (key, text, cls = "") =>
    `<button data-grid="${key}" class="${cls}">${text}</button>`;
  return (
    title +
    `<div class="sheet-work">
    <div class="row wrap sheet-tools">
     ${cmd("samples", icon("files") + "Metadata", "soft")}${cmd("injection", icon("plus") + "Injection order")}
     ${cmd("template", "Presets", "soft")}${cmd("paste-table", "Paste table")}${cmd("factors", "Factors")}${cmd("new", "Columns")}${cmd("fill", "Fill visible")}${cmd("pattern", "Pattern")}${cmd("duplicate", "Fill down ↓")}
     <b class="space"></b>${cmd("undo", "↶ Undo", "ghost")}${cmd("redo", "↷ Redo", "ghost")}${cmd("csv", icon("download") + "CSV")}
    </div>
    <div id="sheet-summary"></div>
    <div class="row wrap sheet-search">
     <div class="searchbox">${icon("search")}<input id="sheet-query" placeholder="Find samples or values" value="${esc(sheetState.query)}"></div>
     ${sel("sheet-scope", ["All rows", "Biological", "QC", "Missing order", "Errors"], sheetState.scope)}
     <span id="visible-count" class="small"></span><b class="space"></b>
     <span class="small" id="sheet-hint">Paste a range from Excel · Enter moves down · Click a heading to sort</span>
    </div>
    <div class="sheet-scroll scroll"></div>
    <div hidden id="grid-options"></div>
    <div id="sheet-checks" class="row wrap small"></div>
  </div>`
  );
}
// Include trailing blanks or controls from the most recent acquisition sheet.
// The first and last aligned area columns need not span the entire sequence.
function sequenceEnd(seq) {
  const source = sheetData().imports.findLast((item) =>
    Object.values(item.fields || {}).includes("injection_order"),
  );
  const key = Object.keys(source?.fields || {}).find(
    (k) => source.fields[k] === "injection_order",
  );
  return (source?.extra || []).reduce(
    (end, row) => Math.max(end, +row[key] || 0),
    +seq.at(-1)?.injection_order || 1,
  );
}
function updateSheetSummary(issues = sheetErrors()) {
  if (!$("#sheet-summary")) return;
  const rows = sampleRows(),
    meta = sheetData(),
    n = rows.length,
    count = rows.filter((s) => s.injection_order).length,
    qc = rows.filter((s) => s.sample_type.toLowerCase() === "qc"),
    extras = meta.imports.reduce((sum, item) => sum + item.extra.length, 0);
  const seq = rows
    .filter((s) => s.injection_order > 0)
    .sort((a, b) => a.injection_order - b.injection_order);
  const end = sequenceEnd(seq);
  // Preserve gaps in acquisition order. Each mark has the original sample ID.
  const strip = seq.length
    ? svg(
        900,
        24,
        seq
          .map((s) => {
            const x =
              5 + (890 * (s.injection_order - 1)) / Math.max(1, end - 1);
            const color = isBiological(s)
              ? colors[2]
              : s.sample_type.toLowerCase() === "qc"
                ? s.dilution === "pur"
                  ? colors[0]
                  : colors[1]
                : muted;
            return `<rect x="${x}" y="3" width="${Math.max(0.5, Math.min(8, 740 / end))}" height="18" rx="1" fill="${color}"><title>${esc(s.sample_id + " · " + s.injection_order + " · " + s.sample_group)}</title></rect>`;
          })
          .join(""),
        "Sequence by injection number",
        seq.map((s) => ({
          sample: s.sample_id,
          order: s.injection_order,
          type: s.sample_type,
          dilution: s.dilution,
        })),
      )
    : "";
  $("#sheet-summary").innerHTML = `<div class="row wrap">
    ${dot(colors[2], rows.filter(isBiological).length + " biological")}${dot(colors[0], qc.length + " QC")}
    ${dot(colors[1], qc.filter((s) => s.dilution && s.dilution !== "pur").length + " diluted")}
    <span class="small">${count} / ${n} ordered</span><b class="space"></b>
    <span class="small">Factors · ${esc(meta.factors.join(" × ") || "Choose columns")}</span>
    ${seq.length ? '<button data-grid="order-map" class="soft">Sequence plot</button>' : ""}
    ${meta.imports.length ? `<button data-grid="audit" class="ghost">${meta.imports.length} imports · ${extras} unmatched ${icon("right")}</button>` : ""}
    </div>${strip}`;
  if (strip) attachPlots();
  $("#sheet-checks").innerHTML =
    `<span class="${issues.size ? "warn" : "mint"}">${issues.size ? issues.size + " invalid rows. Filter by Errors." : "Unique sample IDs"}</span>
    <span>${n - count ? n - count + " without order. Required for QC drift correction." : "Injection order complete"}</span>
    <b class="space"></b><span>Changes update the project copy only</span>`;
  for (const op of ["undo", "redo"])
    $('[data-grid="' + op + '"]').disabled = !sheetState[op].length;
  for (const input of $$(".sheet-scroll input")) {
    const k = sheetState.visible[+input.dataset.r],
      field = meta.columns[+input.dataset.c];
    const error = issues.get(k)?.[field] || "";
    input.classList.toggle("bad-cell", !!error);
    if (field === "sample_group") input.value = p.samples[mode][k].sample_group;
    input.title = error || (field === "sample_id" ? k : input.value);
  }
}
function drawSheet() {
  const el = $(".sheet-scroll");
  if (!el) return;
  const issues = sheetErrors(),
    cols = sheetData().columns,
    keys = visibleKeys(issues);
  sheetState.visible = keys;
  gridEdit.reset();
  const head = cols
    .map(
      (col, i) =>
        `<th data-col="${i}">${esc(col)}${col === sheetState.sort ? (sheetState.dir > 0 ? " ↑" : " ↓") : ""}${sheetData().factors.includes(col) ? '<i title="Grouping factor">●</i>' : ""}</th>`,
    )
    .join("");
  el.innerHTML = `<table><thead><tr><th>#</th>${head}</tr></thead><tbody>${keys
    .map((k, r) => {
      const sample = p.samples[mode][k];
      return `<tr class="${isBiological(sample) ? "" : "technical"}"><td title="${esc(k)}">${r + 1}</td>${cols
        .map(
          (field, c) =>
            `<td><input data-r="${r}" data-c="${c}" aria-label="${esc(k + " " + field)}" value="${esc(sample[field])}" ${gridEdit.attrs(field, c)}></td>`,
        )
        .join("")}</tr>`;
    })
    .join("")}</tbody></table>`;
  $("#visible-count").textContent =
    keys.length + " rows · " + cols.length + " columns";
  updateSheetSummary(issues);
}
function gridInput(r, c) {
  return $('.sheet-scroll input[data-r="' + r + '"][data-c="' + c + '"]');
}
function bindGrid() {
  const el = $(".sheet-work");
  if (!el) return;
  drawSheet();
  $("#sheet-query").oninput = (e) => {
    sheetState.query = e.target.value;
    drawSheet();
  };
  $("#sheet-scope").onchange = (e) => {
    sheetState.scope = e.target.value;
    drawSheet();
  };
  el.onclick = (e) => {
    const th = e.target.closest("[data-col]");
    if (th) {
      const field = sheetData().columns[+th.dataset.col];
      sheetState.dir = field === sheetState.sort ? -sheetState.dir : 1;
      sheetState.sort = field;
      drawSheet();
    }
    const command = e.target.closest("[data-grid]")?.dataset.grid;
    if (command) gridCommand(command).catch(fail);
  };
  const scroll = $(".sheet-scroll");
  gridEdit.bind(scroll);
  scroll.onfocusin = (e) => {
    const { r, c } = e.target.dataset;
    if (r === undefined) return;
    gridEdit.select(+r, +c);
    sheetState.cell = [sheetState.visible[+r], sheetData().columns[+c]];
    $("#sheet-hint").textContent = sheetState.cell.join(" · ");
  };
  scroll.onchange = (e) => {
    const { r, c } = e.target.dataset,
      key = sheetState.visible[+r],
      field = sheetData().columns[+c];
    if (field === "sample_group" || !key) return;
    const value = e.target.value.trim();
    if (value === p.samples[mode][key][field]) return;
    rememberSheet();
    p.samples[mode][key][field] = value;
    e.target.value = value;
    afterEdit("Edited " + key + " · " + field, false);
  };
  scroll.onkeydown = (e) => {
    const { r, c } = e.target.dataset;
    if (r === undefined) return;
    if (gridEdit.key(e)) return;
    const dir = e.shiftKey ? -1 : 1;
    if ((e.ctrlKey || e.metaKey) && ["z", "y"].includes(e.key.toLowerCase())) {
      e.preventDefault();
      e.target.blur();
      undoSheet(e.shiftKey || e.key.toLowerCase() === "y");
      return;
    }
    const arrow = {
      Enter: [dir, 0],
      ArrowDown: [1, 0],
      ArrowUp: [-1, 0],
      ArrowLeft: [0, -1],
      ArrowRight: [0, 1],
    }[e.key];
    if (!arrow) return;
    if (arrow[1] && e.target.selectionStart !== e.target.selectionEnd) return;
    if (
      arrow[1] &&
      e.target.selectionStart !== (arrow[1] > 0 ? e.target.value.length : 0)
    )
      return;
    e.preventDefault();
    const next = gridInput(+r + arrow[0], +c + arrow[1]);
    if (next) {
      next.focus();
      next.select();
    } else e.target.blur();
  };
  scroll.onpaste = (e) => {
    const text = e.clipboardData
      .getData("text/plain")
      .replace(/\r/g, "")
      .replace(/\n$/, "");
    if (gridEdit.singlePaste(e, text)) return;
    if (!/[\n\t]/.test(text)) return;
    e.preventDefault();
    const { r, c } = e.target.dataset,
      cols = sheetData().columns;
    const edits = [];
    for (const [i, row] of text.split("\n").entries())
      for (const [j, value] of row.split("\t").entries()) {
        const key = sheetState.visible[+r + i],
          field = cols[+c + j];
        if (!key || !field || field === "sample_group")
          return notify(
            "Range extends outside editable cells. No changes applied.",
          );
        edits.push([key, field, value.trim()]);
      }
    rememberSheet();
    for (const [key, field, value] of edits)
      p.samples[mode][key][field] = value;
    afterEdit("Pasted " + edits.length + " cells");
  };
}
async function gridCommand(cmd) {
  const sheet = sheetData(),
    samples = p.samples[mode];
  if (cmd === "template") return gridEdit.template();
  if (cmd === "pattern") return gridEdit.pattern();
  if (cmd === "duplicate") return gridEdit.duplicate();
  if (cmd === "paste-table") return gridEdit.pasteTable();
  if (["samples", "injection"].includes(cmd))
    return choose(tableFormats, (f) => importMetadata(f, cmd));
  if (["undo", "redo"].includes(cmd)) return undoSheet(cmd === "redo");
  if (cmd === "order-map") return injectionMap();
  if (cmd === "csv")
    return csv("sample-sheet", [
      ["raw_filename", ...sheet.columns],
      ...gridKeys().map((k) => [
        k,
        ...sheet.columns.map((col) => samples[k][col]),
      ]),
    ]);
  if (cmd === "audit") {
    return overlay(
      "Sample joins",
      sheet.imports
        .map(
          (imp, i) =>
            `<h3>${esc(imp.name)} · ${esc(imp.tab || "Text table")}</h3>
      <p>${imp.matched} of ${imp.total} linked by ${esc(imp.key)} · ${imp.extra.length} source rows without areas · ${imp.missing.length} expected rows absent</p>
      ${imp.missing.length ? `<p>Missing · ${esc(imp.missing.join(", "))}</p>` : ""}
      ${imp.extra.length ? `<div class="scroll compact">${rtable(Object.keys(imp.extra[0]).map(esc), imp.extra.map((row) => rrow(Object.values(row).map(esc))).join(""))}</div>` : ""}`,
        )
        .join(""),
      true,
    );
  }
  if (cmd === "new") {
    const custom = sheet.columns.filter((k) => !coreColumns.includes(k));
    overlay(
      "Metadata columns",
      `<label>Column name<input id="column-name" placeholder="Treatment"></label><label>Initial value (optional)<input id="initial-value"></label><button class="accent" id="add-field">Add column</button>
      ${
        custom.length
          ? `<div class="rule"></div><label>Existing field${sel("old-column", custom, sheetState.cell?.[1])}</label>
      <label>New name<input id="rename-column"></label><div class="row"><button id="rename-field">Rename column</button><button id="remove-field" class="ghost">Remove field from project</button></div>
      <p>Source sheets stay untouched. Use Undo to restore an edit.</p>`
          : ""
      }`,
    );
    const valid = (k) =>
      k &&
      ![
        "__proto__",
        "constructor",
        "prototype",
        "raw_filename",
        ...sheet.columns,
      ].some((col) => col.toLowerCase() === k.toLowerCase());
    function replaceField(k) {
      const old = $("#old-column").value;
      if (k !== null && !valid(k))
        return fail(Error("Use a unique column name."));
      rememberSheet();
      const replace = (names) =>
        names.map((name) => (name === old ? k : name)).filter(Boolean);
      sheet.columns = replace(sheet.columns);
      sheet.factors = replace(sheet.factors);
      for (const row of sampleRows()) {
        if (k) row[k] = row[old];
        delete row[old];
      }
      if (sheetState.sort === old) sheetState.sort = k || "sample_id";
      close();
      afterEdit(k ? "Renamed " + old + " to " + k : "Removed column · " + old);
    }
    if (custom.length) {
      $("#rename-field").onclick = () =>
        replaceField($("#rename-column").value.trim());
      $("#remove-field").onclick = () => replaceField(null);
    }
    $("#add-field").onclick = () => {
      const k = $("#column-name").value.trim();
      if (!valid(k)) return fail(Error("Use a unique column name."));
      rememberSheet();
      sheet.columns.splice(-1, 0, k);
      for (const row of sampleRows()) row[k] = $("#initial-value").value.trim();
      close();
      afterEdit("Added column · " + k);
      $(".sheet-scroll").scrollLeft = $(".sheet-scroll").scrollWidth;
    };
  }
  if (cmd === "fill") {
    const [key, field] = sheetState.cell || [null, null];
    const available = sheet.columns.filter(
      (k) => !["sample_id", "sample_group", "injection_order"].includes(k),
    );
    overlay(
      "Fill visible rows",
      `<p>Apply a value to the ${sheetState.visible.length} visible samples only. Filter the table first to work on a subset.</p>
    <label>Column${sel("fill-column", available, field)}</label><label>Value<input id="fill-value" list="suggest-fill" value="${esc(available.includes(field) ? samples[key]?.[field] : "")}"></label>
    <datalist id="suggest-fill"></datalist><button class="accent" id="fill-confirm">Fill ${sheetState.visible.length} rows</button>`,
    );
    const suggestions = () => {
      $("#suggest-fill").innerHTML = gridEdit
        .values($("#fill-column").value)
        .map((v) => `<option value="${esc(v)}"></option>`)
        .join("");
    };
    suggestions();
    $("#fill-column").onchange = () => {
      $("#fill-value").value = "";
      suggestions();
    };
    $("#fill-confirm").onclick = () => {
      const col = $("#fill-column").value;
      rememberSheet();
      for (const k of sheetState.visible)
        samples[k][col] = $("#fill-value").value.trim();
      close();
      afterEdit("Filled " + col + " · " + sheetState.visible.length + " rows");
    };
  }
  if (cmd === "factors") {
    const available = sheet.columns.filter((k) => !coreColumns.includes(k));
    overlay(
      "Grouping factors",
      `<p>Combine the selected columns into sample_group. Individual columns remain available in analysis settings.</p>
    <div class="field-checks">${available.map((k, i) => `<label><input type="checkbox" value="${i}" ${sheet.factors.includes(k) ? "checked" : ""}>${esc(k)}</label>`).join("") || "Import metadata or add columns first."}</div>
    <button id="apply-factors" class="accent">Update groups</button>`,
    );
    $("#apply-factors").onclick = () => {
      rememberSheet();
      sheet.factors = $$(".field-checks input:checked").map(
        (input) => available[+input.value],
      );
      close();
      afterEdit("Updated grouping factors");
    };
  }
}

// Compare acquisition order across factors on a shared numeric axis. This
// is a study-level diagnostic, independent of filters or display row order.
function injectionMap() {
  const allRows = sampleRows();
  if ([...sheetErrors().values()].some((issue) => issue.injection_order))
    throw Error("Resolve duplicate or invalid injection numbers first.");
  const seq = allRows
    .filter((s) => s.injection_order)
    .sort((a, b) => +a.injection_order - +b.injection_order);
  if (!seq.length) throw Error("Add the acquisition sequence first.");
  const end = sequenceEnd(seq);
  const left = 156,
    span = 816,
    step = span / end;
  const x = (n) => left + (n - 0.5) * step;
  const palette = [...colors, "#e69974", "#be8fa7", "#94d4ad", "#b5bfd4"];
  const skipped = [];
  let y = 99;
  let body = label(
    24,
    30,
    crop(p.title, 56) + "   /   " + mode,
    "start",
    white,
    18,
    'font-weight="600"',
  );
  body += label(
    24,
    54,
    "Acquisition sequence   ·   " +
      seq.length +
      " of " +
      allRows.length +
      " injections positioned   ·   Empty positions have no aligned injection",
    "start",
    muted,
    13,
  );
  body += label(24, 82, "Injection order", "start", ink, 13);
  const positions = Array.from(
    { length: Math.min(11, end) },
    (_, i) =>
      1 + Math.round((i * (end - 1)) / Math.max(1, Math.min(10, end - 1))),
  );
  for (const n of positions)
    body += label(x(n), 82, short(n), "middle", muted, 12);

  function track(field, values, start) {
    const levels = [...new Set(values.filter(Boolean))];
    if (!levels.length || levels.length > palette.length) {
      skipped.push(field);
      return;
    }
    const swatches = new Map(
      levels.map((v, i) => [v, palette[(start + i) % palette.length]]),
    );
    const counts = new Map(levels.map((v) => [v, 0]));
    body += label(
      24,
      y + 17,
      crop(field, 15),
      "start",
      white,
      14,
      'font-weight="600"',
    );
    body +=
      '<rect x="' +
      left +
      '" y="' +
      y +
      '" width="' +
      span +
      '" height="23" rx="3" fill="#1e2b3d"/>';
    const width = Math.min(20, step * 0.88);
    seq.forEach((s, i) => {
      const v = values[i];
      if (!v) return;
      counts.set(v, counts.get(v) + 1);
      const hint = [s.injection_order, s.sample_id, field, v].join(" · ");
      body +=
        '<rect x="' +
        (x(+s.injection_order) - width / 2) +
        '" y="' +
        y +
        '" width="' +
        width +
        '" height="23" rx="' +
        Math.min(width / 5, 2) +
        '" fill="' +
        swatches.get(v) +
        '"><title>' +
        esc(hint) +
        "</title></rect>";
    });
    levels.forEach((v, i) => {
      const u = left + 7 + 204 * (i % 4),
        h = y + 42 + 21 * Math.floor(i / 4);
      body +=
        circle(u, h - 4, 4, swatches.get(v)) +
        label(
          u + 11,
          h,
          crop(v, 16) + "  (" + counts.get(v) + ")",
          "start",
          ink,
          13,
        );
    });
    y += 51 + 21 * Math.ceil(levels.length / 4);
  }
  track(
    "Sample type",
    seq.map((s) =>
      [s.sample_type, s.sample_type.toLowerCase() === "qc" ? s.dilution : ""]
        .filter(Boolean)
        .join(" "),
    ),
    0,
  );
  sheetData().factors.forEach((key, i) =>
    track(
      key,
      seq.map((s) => (isBiological(s) ? s[key] : "")),
      2 + 3 * i,
    ),
  );
  body += label(
    24,
    y,
    "Factor rows show biological injections with a recorded label. Each mark represents one injection.",
    "start",
    muted,
    13,
  );
  const chart = svg(
    1000,
    y + 23,
    body,
    "Injection order by factor",
    seq.map((s) => ({
      sample: s.sample_id,
      order: s.injection_order,
      type: s.sample_type,
      dilution: s.dilution,
      ...Object.fromEntries(
        sheetData()
          .factors.filter((k) => !skipped.includes(k))
          .map((k) => [k, isBiological(s) ? s[k] : ""]),
      ),
    })),
  ).replace("<svg ", '<svg class="plot-export" ');
  const info = skipped.length
    ? "<p>Omitted factors with no labels or over 12 levels · " +
      esc(skipped.join(", ")) +
      "</p>"
    : "";
  overlay(
    "Injection order by factor",
    '<div id="injection-map">' +
      chart +
      "</div>" +
      info +
      designWarning() +
      "<p>Hover over a mark for the sample ID. Change which rows appear with Factors in the sample sheet.</p>",
    true,
  );
  attachPlots();
}

// Resolve the selected worksheet and mapping on private copies. Preserve
// unmatched sequence entries for audit without adding any fictitious areas.
let sheetRead = 0;
async function importMetadata(file, kind, quick = false, tab = "") {
  if (!sheetData())
    throw Error("Load an aligned matrix with sample areas first.");
  if (p.demo)
    throw Error(
      "Use Pipeline to start a real project before linking personal metadata. You can edit demo cells manually.",
    );
  if (rawInfo()?.simulated)
    throw Error("Start a real study before adding metadata.");
  const chooser = tab ? $("#worksheet") : null;
  const request = ++sheetRead, study = p, polarity = mode, owner = page;
  const modal = $("#modal"), previous = modal.firstElementChild, opened = modal.open;
  // A new file selection, another study, or a dismissed/replaced dialog owns
  // the screen now. A slow read or preview may never take it back.
  const currentRead = () => request === sheetRead && study === p &&
    polarity === mode && owner === page && modal.open === opened &&
    previous === modal.firstElementChild &&
    (!chooser || (chooser.isConnected && modal.open && chooser.value === tab));
  const table = await api("sheet", {
    action: "read",
    name: file.name,
    bytes: await bytes(file),
    tab,
  });
  // A slow worksheet read must not reopen a dismissed dialog or paint over
  // a more recent selection.
  if (!currentRead()) return;
  const injection = kind === "injection";
  // After a first file, a later one completes the injections still without
  // metadata. Injections linked earlier stay untouched unless unticked.
  const earlier = (sheetData().imports || []).some((item) => item.matched);
  // An acquisition sequence complements a sample sheet. A biological
  // metadata match alone must not block filling in its missing order.
  let keepLinked = earlier && (!injection || Object.values(p.samples[mode]).some(
    (row) => String(row.injection_order ?? "").trim() !== "",
  ));
  const submit = async (key, order, mapping = {}) => {
    if (injection && !order) throw Error("Select the injection order column.");
    return api("sheet", {
      action: "merge",
      samples: p.samples[mode],
      sheet: sheetData(),
      table,
      name: file.name,
      key,
      order,
      mapping,
      keep: keepLinked,
    });
  };
  const apply = async (data) => {
    // Keep the sheet container, scroll offsets and toolbar when the import
    // came from this grid. The global import dialog can also change polarity.
    const inSheet = !quick && page === "metadata" && $(".sheet-scroll");
    // Applying the very same mapping twice is a common way of checking a join.
    // Record the check without replacing the rows or invalidating existing fits.
    if (
      JSON.stringify(data.samples) === JSON.stringify(p.samples[mode]) &&
      JSON.stringify(data.sheet.columns) ===
        JSON.stringify(sheetData().columns) &&
      JSON.stringify(data.sheet.factors) ===
        JSON.stringify(sheetData().factors) &&
      sheetData().imports.some(
        (item) => JSON.stringify(item) === JSON.stringify(data.info),
      )
    ) {
      close();
      journal("Checked " + file.name + " · metadata unchanged", {
        historyOnly: true,
      });
      if (!inSheet) {
        page = "metadata";
        await render();
      }
      notify("Metadata already matches. No changes applied.");
      return;
    }
    rememberSheet();
    p.samples[mode] = data.samples;
    p.sheets[mode] = data.sheet;
    p.files.push({
      name: file.name,
      kind,
      mode,
      rows: data.info.total,
      new: 0,
    });
    close();
    const message =
      "Joined " + file.name + " · " + data.info.matched + " injections";
    if (inSheet) {
      afterEdit(message);
    } else {
      page = "metadata";
      afterEdit(message, false);
      await render();
    }
    notify(
      data.info.matched +
        " matched · " +
        data.info.extra.length +
        " unmatched source rows",
    );
  };
  // Prepare the initial preview before painting. Showing an empty dialog
  // first would shift the controls as the match counts arrive. Keep bad
  // mappings editable even when an automatically chosen key fails.
  const original = JSON.stringify(p.samples[mode]);
  const shortTable = table.rows.slice(0, 4);
  // Ask the server which injections each column names, with the same rule
  // the join uses. Do the same for the other polarity, to point at a wrong
  // POS/NEG switch. Both calls are read-only.
  const other = mode === "POS" ? "NEG" : "POS";
  const [hint, otherHint] = await Promise.all([
    api("sheet", { action: "suggest", samples: p.samples[mode], table }),
    Object.keys(p.samples[other] || {}).length
      ? api("sheet", { action: "suggest", samples: p.samples[other], table })
      : null,
  ]);
  if (!currentRead()) return;
  const matches = Object.fromEntries(
    hint.columns.map((c) => [c.column, c.matched]),
  );
  // Start from the column that names the most injections when the usual
  // header guess (Sample_ID, filename...) names none.
  const autoKey =
    !injection && !matches[table.key] && hint.best && hint.best !== table.order
      ? hint.best
      : "";
  const key0 = autoKey || table.key;
  const first = await submit(key0, table.order).catch((error) => ({ error }));
  if (!currentRead()) return;
  if (original !== JSON.stringify(p.samples[mode]))
    throw Error("The sample sheet changed during import. Select the file again.");
  // Only the original header can qualify for legacy one-click CSV import.
  // A suggested replacement always gets a visible preview first.
  if (
    quick &&
    !autoKey &&
    !table.tabs.length &&
    !injection &&
    table.columns.includes("sample") &&
    !first.error &&
    !first.conflicts.length &&
    !first.info.extra.length &&
    !first.info.missing.length
  )
    return apply(first);
  const studyRows = Object.values(p.samples[mode]);
  const names = studyRows.map((s) => s.sample_id);
  const chips = (list, n = 8) =>
    list
      .slice(0, n)
      .map((x) => `<code>${esc(x)}</code>`)
      .join("") + (list.length > n ? `<span>+${list.length - n} more</span>` : "");
  const keyOptions = table.columns
    .map(
      (k) =>
        `<option value="${esc(k)}" ${k === key0 ? "selected" : ""}>${esc(k)} · ${matches[k] || 0} of ${names.length} matched</option>`,
    )
    .join("");
  // Labels sit beside the "?" buttons, never around them (see paramhelp.js).
  const field = (key, id, label, control) =>
    `<div class="raw-field join-field"><div class="raw-label"><label for="${id}">${label}</label>${tipButton(key)}</div>${control}</div>`;
  overlay(
    injection ? "Link injection order" : "Link sample metadata",
    `<p>${esc(file.name)} · ${table.rows.length} rows.</p>
    <div class="join-help">
      <p><b>What METIR expects.</b> Each row of your table should describe one injection of this study. METIR looks for the values of <b>Sample ID or filename</b> among the injection names below. File extensions and a trailing polarity label such as <i>_RPPOS</i> are ignored. Rows without an injection, and injections without a row (QCs, blanks), are allowed and listed after the check.</p>
      <div class="join-names"><span>This study · ${esc(mode)} · ${names.length} injection${names.length === 1 ? "" : "s"}</span>${chips(names)}</div>
    </div>
    <div class="row wrap join-fields">
      ${table.tabs.length ? field("joinTab", "worksheet", "Worksheet", sel("worksheet", table.tabs, table.tab)) : ""}
      ${field("joinKey", "join-key", "Sample ID or filename", `<select id="join-key">${keyOptions}</select>`)}
      ${field("joinOrder", "join-order", "Injection order (optional)", sel("join-order", ["", ...table.columns], table.order))}
    </div>
    ${autoKey ? `<p class="small mint" id="auto-key">Selected ${esc(autoKey)} because it names ${matches[autoKey]} of the ${names.length} injections. ${esc(table.key)} names none.</p>` : ""}
    <div class="scroll compact">${rtable(table.columns.map(esc), shortTable.map((r) => rrow(table.columns.map((k) => esc(r[k])))).join(""))}</div>
    <details class="mapping"><summary>Map technical fields or skip columns</summary><div class="field-checks">
    ${table.columns.map((k, i) => `<label>${esc(k)}${sel("map-" + i, ["Automatic", "Skip", "sample_type", "dilution", "dilution_factor", "replicate", "sex", "group", "phase", "rat_id"], "Automatic")}</label>`).join("")}</div></details>
    ${earlier ? `<label class="inline keep-linked"><input id="keep-linked" type="checkbox" ${keepLinked ? "checked" : ""}>Keep linked injections · only complete injections without metadata. Rows for injections linked by an earlier file are ignored.</label>` : ""}
    <div id="match-count"></div><button id="join-sheet" class="accent" disabled>Apply metadata</button>`,
    true,
  );
  let preview,
    revision = 0;
  async function check(initial = null) {
    const current = ++revision,
      button = $("#join-sheet"),
      note = $("#match-count");
    const key = $("#join-key").value,
      order = $("#join-order").value;
    const mapping = Object.create(null);
    table.columns.forEach((k, i) => {
      const input = $("#map-" + i);
      input.disabled = k === key || k === order;
      if (!input.disabled && input.value !== "Automatic")
        mapping[k] = input.value === "Skip" ? "" : input.value;
    });
    // The automatic choice note only applies while that column is selected.
    $("#auto-key")?.toggleAttribute("hidden", key !== autoKey);
    button.disabled = true;
    if (!initial) note.innerHTML = "<p>Checking sample IDs…</p>";
    $("#err").textContent = "";
    try {
      if (initial?.error) throw initial.error;
      const result = initial || await submit(key, order, mapping);
      if (current !== revision || !button.isConnected || !modal.open) return;
      preview = result;
      const { info, conflicts } = result;
      note.innerHTML = `<p><b class="mint">${info.matched} matched</b>${info.kept?.length ? ` · ${info.kept.length} already linked, kept unchanged` : ""} · ${info.extra.length} source rows without areas · ${info.missing.length} expected rows absent</p>
        ${
          info.extra.length
            ? `<p>Kept separately · ${esc(
                info.extra
                  .slice(0, 12)
                  .map((row) => row[info.key])
                  .join(", "),
              )}${info.extra.length > 12 ? "…" : ""}</p>`
            : ""
        }
        ${info.missing.length ? `<p class="warn">Missing · ${esc(info.missing.slice(0, 12).join(", "))}</p>` : ""}
        ${
          conflicts.length
            ? `<p class="warn">${conflicts.length} existing cells differ.</p><div class="scroll compact">${rtable(["ID", "Column", "Existing", "Imported"], conflicts.map((c) => rrow(c.map(esc))).join(""))}</div>
        <label class="inline"><input id="replace-cells" type="checkbox">Replace these values in the project</label>`
            : ""
        }`;
      button.disabled = !!conflicts.length;
      if (conflicts.length)
        $("#replace-cells").onchange = (e) =>
          (button.disabled = !e.target.checked);
    } catch (e) {
      if (current !== revision || !button.isConnected || !modal.open) return;
      if (!e.message.startsWith("No matching sample IDs")) {
        note.innerHTML = "";
        return fail(e);
      }
      note.innerHTML = noMatch(key);
    }
  }
  // Side-by-side comparison and one concrete next step for a zero match.
  function noMatch(key) {
    const column = hint.columns.find((c) => c.column === key);
    const better = hint.columns
      .filter((c) => c.matched && c.column !== key)
      .sort((a, b) => b.matched - a.matched)[0];
    const elsewhere = otherHint?.columns.find((c) => c.column === key)?.matched;
    const onlyControls =
      studyRows.length &&
      studyRows.every((s) =>
        ["qc", "blank", "exclude"].includes(
          String(s.sample_type || "").toLowerCase(),
        ),
      );
    const advice = better
      ? `Column <b>${esc(better.column)}</b> names ${better.matched} of the ${names.length} injections. Select it under Sample ID or filename.`
      : elsewhere
        ? `These values name ${elsewhere} injections in <b>${other}</b>. Close this dialog, switch to ${other} at the top right and import again.`
        : onlyControls
          ? `This study only contains QC or blank injections, so there is no sample to describe yet. Open the study that holds these samples (Projects), or process their files first.`
          : `No column of this sheet names an injection of this study. Check that the file belongs to this study, or rename the IDs so they match the injection names.`;
    return `<div class="join-miss">
      <p class="warn"><b>No row matches an injection of this study.</b></p>
      <div class="join-names"><span>Column ${esc(key)} contains</span>${chips(column?.examples || [], 4)}</div>
      <div class="join-names"><span>This study (${esc(mode)}) contains</span>${chips(names, 4)}</div>
      <p>${advice}</p>
    </div>`;
  }
  if ($("#worksheet"))
    $("#worksheet").onchange = (e) => {
      revision++;
      $("#join-sheet").disabled = true;
      importMetadata(file, kind, quick, e.target.value).catch(fail);
    };
  for (const field of $$("#join-key,#join-order,.mapping select"))
    field.onchange = () => check();
  if ($("#keep-linked"))
    $("#keep-linked").onchange = (e) => {
      keepLinked = e.target.checked;
      check();
    };
  $("#join-sheet").onclick = () => apply(preview).catch(fail);
  await check(first);
}
