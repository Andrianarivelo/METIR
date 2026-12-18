"use strict";
// Interactive controls for the embedded Java core. Only metadata and measured
// features are persisted. Original files remain available for repeat processing.
const rawFields = [
  ["noise", "MS¹ noise floor", 1000],
  ["height", "Min. apex height", 5000],
  ["scans", "Consecutive scans", 5],
  ["ppm", "Mass tolerance · ppm", 5],
  ["absolute", "Mass floor · Da", 0.001],
  ["rt", "Align RT · min", 0.1],
  ["width", "Minimum search · min", 0.05],
  ["ratio", "Apex / edge ratio", 1.5],
  ["duration", "Max. peak · min", 1.5],
  ["quantile", "Intensity quantile", 0],
  ["ms2ppm", "DDA match · ppm", 15],
  ["prevalence", "Presence · %", 0],
];
let cancelBatch = false;
let rawOffset = 0;
let rawFocus = "",
  rawSample = 0,
  rawMode = "All ions",
  rawBusy = false;
const rawInfo = () => p.raw?.[mode];
function mzminePage() {
  const info = rawInfo();
  let head = pageTop("MZmine", btn("import", "files", "Aligned table"), false);
  if (info) return head + wrap(processedView(info));
  if (Object.values(p.raw || {}).some((r) => r.simulated))
    return (
      head +
      wrap(
        empty(
          "Simulated LC-MS study",
          "Start a new study to process real injections.",
          btn("project", "files", "Study menu"),
        ),
      )
    );
  const rows = all().filter((f) => f.aligned);
  const selected = all().filter((f) => f.target),
    missing = selected.filter((f) => !f.aligned);
  const panel = card(
    "From acquisition to feature table",
    '<div class="pad"><div class="raw-method"><strong>01</strong><div><h3>Mass detection</h3><p>Centroid filtering or Exact Mass on profile scans. Spectra are read in acquisition order.</p></div><strong>02</strong><div><h3>Chromatograms and peaks</h3><p>ADAP mass windows, local minimum resolution and integration in intensity × seconds.</p></div><strong>03</strong><div><h3>Align and inspect</h3><p>Join peaks by m/z and retention time. Review peak shapes, areas and DDA fragments before export.</p></div></div><p class="small">Adapted Java code from mzmine 4.11.15 · MIT. Runs inside METIR. This workflow covers LC-MS and targeted DDA matching. Use your instrument converter for vendor formats.</p></div>',
  );
  const existing = card(
    "Existing study · " + mode,
    '<div class="pad"><p>' +
      rows.length +
      " aligned rows · " +
      selected.length +
      " selected for MS²</p><p>" +
      (missing.length
        ? missing.length + " selected IDs still need a matching MZmine row."
        : "Use the aligned list that generated your ASCA+ results to preserve its row IDs.") +
      "</p>" +
      btn("import", "files", "Import MZmine CSV") +
      " " +
      btn("go-transfer", "target", "SIRIUS") +
      "</div>",
  );
  return (
    head +
    wrap(
      '<div class="columns">' +
        card(
          "Process raw LC-MS scans",
          '<div class="pad"><div class="raw-banner"><span class="over">Embedded engine · ' +
            mode +
            "</span><h2>Start with mzML</h2><p>Select one or more LC-MS injections of the same polarity. Use an uncompressed or gzip-compressed mzML file per injection.</p>" +
            btn("raw-open", "plus", "Set up processing", "accent") +
            (mode === "POS" && p.demo
              ? " " + btn("raw-example", "fit", "Try two simulated runs")
              : "") +
            "</div><p>New runs create new IDs. To avoid a false join, process a fresh polarity in an empty study. Keep the original table for historical projects.</p>" +
            (hosted
              ? '<p class="caution">This preview processes files on your private cloud computer. Use the desktop build for local processing.</p>'
              : "") +
            "</div>",
        ) +
        "<div>" +
        panel +
        existing +
        "</div></div>",
    )
  );
}
function rawDialog() {
  const occupied =
    !p.demo &&
    (all().length ||
      p.figures.some((f) => f.mode === mode) ||
      Object.keys(p.samples[mode]).length ||
      p.files.some((f) => f.mode === mode));
  if (occupied)
    return overlay(
      "Protect the original row IDs",
      "<p>This study already has " +
        mode +
        ' data. A new alignment will assign unrelated row IDs. Save the current project first. You can reopen it from the project menu.</p><div class="row wrap">' +
        btn("save", "save", "Save study") +
        btn("raw-clean", "plus", "Start a new study", "accent") +
        "</div>",
    );
  overlay(
    "LC-MS processing · " + mode,
    '<p>Starting values are illustrative. Set thresholds from blanks and pooled QC. The mass window uses the larger of the Da and ppm limits.</p><label>Injections · .mzML or .mzML.gz<input id="injections" type="file" multiple accept=".mzml,.mzML,.gz"></label><div class="raw-form">' +
      rawFields
        .map(
          ([name, t, v]) =>
            "<label>" +
            t +
            '<input type="number" step="any" min="0" id="raw-' +
            name +
            '" value="' +
            v +
            '"></label>',
        )
        .join("") +
      '</div><p class="small">Select one acquisition channel with increasing MS¹ times. No gap filling, normalisation or imputation. Missing peaks stay empty. Only use narrow-window DDA for fragment assignment.</p><div class="row">' +
      btn("raw-run", "fit", "Process " + mode, "accent") +
      '<span id="raw-status" role="status"></span></div><progress id="raw-progress" hidden></progress>',
    true,
  );
}
async function tryRaw() {
  rawDialog();
  if (!$("#injections")) return;
  const files = new DataTransfer();
  for (const name of ["synthetic-1.mzML", "synthetic-2.mzML"]) {
    const res = await fetch("/" + name);
    if (!res.ok) throw Error("Missing example files.");
    files.items.add(new File([await res.blob()], name));
  }
  $("#injections").files = files.files;
  return runRaw(true);
}
async function runRaw(simulated = false) {
  if (rawBusy) return;
  const files = Array.from($("#injections").files);
  if (!files.length) throw Error("Choose at least one injection.");
  const names = files.map((f) => f.name);
  if (
    files.some((f) => !f.size || !f.name.toLowerCase().match(/\.mzml(\.gz)?$/))
  )
    throw Error("Use nonempty .mzML or .mzML.gz files.");
  const settings = Object.fromEntries(
    rawFields.map(([k]) => [k, $("#raw-" + k).value]),
  );
  const status = $("#raw-status"),
    prog = $("#raw-progress");
  const original = p,
    pol = mode;
  rawBusy = true;
  cancelBatch = false;
  let token;
  const controls = $$("#modal button,#modal input");
  try {
    controls.forEach((e) => (e.disabled = true));
    status.insertAdjacentHTML(
      "beforebegin",
      btn("raw-cancel", "close", "Stop after file"),
    );
    prog.hidden = false;
    prog.max = files.length + 1;
    prog.value = 0;
    status.textContent = "Starting the embedded engine…";
    ({ token } = await api("lcms-start", { mode, names, settings }));
    for (const [i, file] of files.entries()) {
      status.textContent = i + 1 + " / " + files.length + " · " + file.name;
      const reply = await fetch("/api/lcms-file", {
        method: "POST",
        headers: {
          "X-Metir": "studio",
          "X-Job": token,
          "Content-Type": "application/octet-stream",
        },
        body: file,
      });
      const info = await reply.json();
      if (!reply.ok) throw Error(info.error);
      if (cancelBatch)
        throw Error("Batch cancelled. The previous study is unchanged.");
      prog.value = i + 1;
    }
    $('[data-act="raw-cancel"]').disabled = true;
    status.textContent = "Aligning peaks across injections…";
    const result = await api("lcms-finish", { token });
    token = null;
    if (p !== original || mode !== pol)
      throw Error("Study changed during processing.");
    if (!p.demo && p.files.length) {
      Object.assign(p.features, result.features);
      (p.raw ??= {})[mode] = result.raw[mode];
      (p.ions ??= {})[mode] = result.ions[mode];
      p.files.push(...result.files);
    } else p = result;
    if (simulated) {
      p.title = "Synthetic LC-MS example";
      p.raw[pol].simulated = true;
    }
    rawOffset = 0;
    rawSample = 0;
    rawFocus = "";
    rawMode = "All ions";
    clearFilters();
    term = "";
    selected = "";
    page = "mzmine";
    dirty = true;
    close();
    await render();
    notify(Object.keys(result.features).length + " aligned features · " + mode);
  } finally {
    if (token) api("lcms-stop", { token }).catch(() => {});
    controls.forEach((e) => (e.disabled = false));
    $('[data-act="raw-cancel"]')?.remove();
    rawBusy = false;
    status.textContent = "";
    prog.hidden = true;
  }
}
function rawChart(data, caption, sticks = false) {
  if (!data?.length) return empty("No data", "No assigned fragment spectrum.");
  const left = 64,
    right = 492,
    base = 158,
    peak = 14;
  const xmin = data[0][0],
    xmax = data.at(-1)[0],
    ymax = data.reduce((m, p) => Math.max(m, p[1]), 0);
  const x = (v) =>
    left + ((right - left) * (v - xmin)) / Math.max(xmax - xmin, 1e-10);
  const y = (v) => base - ((base - peak) * v) / Math.max(ymax, 1e-10);
  let s = "";
  for (const i of [0, 0.5, 1]) {
    const h = ymax * i,
      v = xmin + i * (xmax - xmin);
    s +=
      line(left, y(h), right, y(h)) +
      label(57, y(h) + 4, short(h), "end") +
      label(x(v), base + 18, fmt(v, 3));
  }
  if (sticks) {
    for (const [m, a] of data)
      s +=
        "<g><title>" +
        esc(fmt(m, 5) + " · " + fmt(a, 0)) +
        "</title>" +
        line(x(m), base, x(m), y(a), colors[1], 'stroke-width="2"') +
        "</g>";
  } else {
    const path = data
      .map(([m, a]) => fmt(x(m), 2) + "," + fmt(y(a), 2))
      .join(" ");
    s +=
      '<polygon points="' +
      left +
      "," +
      base +
      " " +
      path +
      " " +
      right +
      "," +
      base +
      '" fill="#55e2c6" opacity=".10"/><polyline points="' +
      path +
      '" stroke="#55e2c6" stroke-width="2" fill="none"/>';
  }
  return svg(526, 204, s + label(276, 199, caption, "middle", ink), caption);
}
function processedView(info) {
  const rows = all().filter((f) => f.trace),
    ms = rows.filter((f) => f.fragment);
  const maxima = new Map(
    rows.map((f) => [f, Math.max(...Object.values(f.areas))]),
  );
  const list = (rawMode === "With MS²" ? ms : rows).sort(
    (a, b) => maxima.get(b) - maxima.get(a),
  );
  if (rawOffset >= list.length) rawOffset = 0;
  const visible = list.slice(rawOffset, rawOffset + 250);
  const pager =
    list.length > 250
      ? (rawOffset
          ? action("raw-prev", icon("left"), "ghost", "Previous page")
          : "") +
        '<span class="small">' +
        (rawOffset + 1) +
        "–" +
        (rawOffset + visible.length) +
        " / " +
        list.length +
        "</span>" +
        (rawOffset + 250 < list.length
          ? action("raw-next", icon("right"), "ghost", "Next page")
          : "")
      : "";
  let f = visible.find((x) => x.key === rawFocus) || visible[0];
  if (rawSample >= info.runs.length) rawSample = 0;
  const run = info.runs[rawSample];
  const metricBar =
    '<div class="metrics large">' +
    metric("Injections", info.runs.length) +
    metric(
      "MS¹ scans",
      info.runs.reduce((a, x) => a + x.scans, 0),
    ) +
    metric("Aligned ions", rows.length) +
    metric("With MS²", ms.length) +
    metric("Presence filter", val(info.settings.prevalence)) +
    "</div>";
  const charts = f
    ? '<div class="columns">' +
      card(
        "Peak #" + esc(f.id) + " · " + fmt(f.mz, 5) + " m/z",
        rawChart(f.trace, "Retention time · min") +
          '<div class="pad small">Highest apex · ' +
          esc(f.apex) +
          " · area " +
          fmt(f.areas[f.apex], 0) +
          "</div>",
        featureButton(f.id),
      ) +
      card(
        "DDA fragments",
        f.fragment
          ? rawChart(f.fragment.peaks, "Fragment m/z", true) +
              '<div class="pad small">Precursor ' +
              fmt(f.fragment.precursor, 5) +
              " · " +
              esc(f.fragment.sample) +
              " · " +
              fmt(f.fragment.rt, 3) +
              " min</div>"
          : empty(
              "No matched MS²",
              "No unambiguous DDA scan met the mass and retention criteria.",
            ),
      ) +
      "</div>"
    : "";
  const table = rtable(
    ["ID", "m/z", "RT · min", "Detected", "Max area", "MS²", "Review"],
    visible
      .map((a) =>
        rrow(
          [
            esc(a.id),
            fmt(a.mz, 5),
            fmt(a.rt, 3),
            val(a.detection * 100),
            fmt(maxima.get(a), 0),
            a.fragment ? "Yes" : "—",
            featureButton(a.id),
          ],
          'data-peak="' +
            esc(a.key) +
            '" class="' +
            (a.key === f?.key ? "chosen" : "") +
            '"',
        ),
      )
      .join(""),
  );
  const runs = card(
    "MS¹ total ion current",
    rawChart(run.tic, "Retention time · min") +
      '<div class="pad small">' +
      run.peaks +
      " peaks · " +
      run.profile +
      " profile scans · " +
      run.matched +
      " of " +
      run.ms2 +
      " MS² scans matched before filtering · " +
      fmt(run.seconds, 2) +
      " s</div>",
    sel(
      "injection",
      info.runs.map((r) => r.name),
      run.name,
    ),
  );
  return (
    (info.simulated
      ? '<p class="caution">Simulated example · Two injections with a one-second shift, one missing peak and one illustrative fragment spectrum per run.</p>'
      : "") +
    metricBar +
    '<div class="row wrap raw-actions">' +
    sel("rawfilter", ["All ions", "With MS²"], rawMode) +
    btn("raw-csv", "download", "Areas CSV") +
    (ms.length ? btn("raw-mgf", "download", "All MS² · MGF") : "") +
    btn("raw-settings", "settings", "Parameters") +
    btn("go-fit", "fit", "Statistics") +
    btn("go-results", "results", "Evidence") +
    "</div>" +
    charts +
    card("Aligned features · select a row for its trace", table, pager) +
    runs
  );
}
function rawAreas() {
  const names = rawInfo().runs.map((r) => r.name);
  csv("areas", [
    [
      "row ID",
      "row m/z",
      "row retention time",
      ...names.map((n) => n + " Peak area"),
    ],
    ...all()
      .filter((x) => x.trace)
      .map((f) => [f.id, f.mz, f.rt, ...names.map((n) => f.areas[n])]),
  ]);
}
function rawMgf(selectedOnly) {
  const requested = all().filter((f) => f.trace && (!selectedOnly || f.target));
  const blocks = requested
    .filter((f) => f.fragment)
    .map((f) => {
      const s = f.fragment;
      return [
        "BEGIN IONS",
        "FEATURE_ID=" + f.id,
        "TITLE=" + mode + " " + f.id,
        "PEPMASS=" + s.precursor,
        "RTINSECONDS=" + (60 * s.rt).toFixed(5),
        "MSLEVEL=2",
        ...(s.charge
          ? ["CHARGE=" + s.charge + (mode === "POS" ? "+" : "-")]
          : []),
        ...s.peaks.map((x) => x.join(" ")),
        "END IONS",
      ].join("\n");
    });
  if (!blocks.length)
    throw Error("No matching DDA spectra for this selection.");
  save(
    "METIR-" + mode + (selectedOnly ? "-selected" : "-all") + ".mgf",
    blocks.join("\n\n") + "\n",
  );
  notify(
    blocks.length +
      " spectra · " +
      (requested.length - blocks.length) +
      " rows without MS²",
  );
}
document.addEventListener("click", (event) => {
  const line = event.target.closest("[data-peak]");
  if (!line || event.target.closest("[data-key]")) return;
  const y = $(".page").scrollTop,
    scroll = $(".evidence-table").scrollTop;
  rawFocus = line.dataset.peak;
  render()
    .then(() => {
      $(".page").scrollTop = y;
      $(".evidence-table").scrollTop = scroll;
    })
    .catch(fail);
});
document.addEventListener(
  "cancel",
  (e) => {
    if (rawBusy) e.preventDefault();
  },
  true,
);
