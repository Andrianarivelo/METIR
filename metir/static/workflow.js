"use strict";
// Shared navigation, invalidation and job management for the two entry paths.
Object.assign(sym, {
  pipeline: "M4 3h7v7H4z M14 14h7v7h-7z M11 6h6v5m-4 7H7v-5",
  metadata: "M3 4h18v16H3z M3 9h18M3 14h18M9 4v16",
  processing: "M3 4h18l-7 9v6l-4 2v-8z",
  pca: "M3 3v18h18M7 16h.1M9 12h.1M15 7h.1M18 10h.1M12 14h.1",
});
const stages = [
  ["mzmine", "Area table"],
  ["metadata", "Metadata"],
  ["processing", "Processing"],
  ["pca", "Study PCA"],
  ["fit", "Statistics"],
  ["transfer", "MS² review"],
];
const aligned = () => all().filter((f) => f.aligned);
const activeData = () => p.processing?.[mode];
const sampleRows = () => Object.values(p.samples[mode]);
const isBiological = (row) =>
  ![
    "qc",
    "blank",
    "exclude",
    (activeData()?.settings.qcLabel || "QC").toLowerCase(),
  ].includes(String(row.sample_type || "").toLowerCase());
function analysisFields() {
  const samples = sampleRows().filter(isBiological);
  const candidates = Object.keys(samples[0] || {}).filter((k) => {
    if (
      [
        "sample_id",
        "raw_filename",
        "injection_order",
        "rat_id",
        "rat_number",
        "replicate",
      ].includes(k)
    )
      return false;
    const groups = new Set(samples.map((s) => s[k]));
    return (
      groups.size > 1 &&
      groups.size <= 24 &&
      groups.size < samples.length &&
      !groups.has("") &&
      !groups.has(undefined)
    );
  });
  const prioritized = [
    "group",
    "treatment",
    ...(p.sheets?.[mode]?.factors || []),
    ...candidates.filter((k) => k !== "sample_group"),
  ];
  const a = [...new Set([...prioritized, ...candidates])];
  return a.filter((k) => candidates.includes(k));
}
function invalidate(pol, includeProcessing = true) {
  matching.invalidate(p, pol);
  // Clear only local fits for this polarity. Imported evidence, original peak
  // areas, notes and the other polarity are unchanged by metadata edits.
  if (includeProcessing) delete p.processing?.[pol];
  if (pol === mode && filter === "Retained") filter = "";
  delete p.pca?.[pol];
  delete p.pcaView?.[pol];
  delete p.statistics?.[pol];
  delete p.insights?.[pol];
  delete p.pathways?.[pol];
  if (pol === mode) {
    insights.reset();
    references.reset();
  }
  p.models[pol] = [];
  for (const f of Object.values(p.features)) {
    if (f.mode !== pol) continue;
    for (const [k, v] of Object.entries(f.effects))
      if (v.source === "fit") delete f.effects[k];
  }
}
function designWarning() {
  // Show possible confounding at the point where model results are read.
  // Include within-stratum blocks found by Study PCA, even if the global
  // order ranges of the factor overlap.
  const blocks = new Set(
    (p.pca?.[mode]?.models || []).flatMap((m) =>
      (m.blocks || []).map((t) => t.split(" (")[0]),
    ),
  );
  const bio = sampleRows().filter(isBiological);
  if (bio.length && bio.every((s) => +s.injection_order > 0)) {
    for (const field of analysisFields()) {
      if (field === "sample_group") continue;
      const levels = new Map();
      for (const row of bio) {
        if (!levels.has(row[field])) levels.set(row[field], []);
        levels.get(row[field]).push(+row.injection_order);
      }
      const parts = [...levels.values()].sort(
        (a, b) => Math.min(...a) - Math.min(...b),
      );
      if (
        parts.every(
          (v, i) =>
            v.length >= 2 && (!i || Math.max(...parts[i - 1]) < Math.min(...v)),
        )
      )
        blocks.add(field);
    }
  }
  return blocks.size
    ? `<p class="warn">Separate injection blocks for ${esc([...blocks].join(", "))} in the study or its subsets. Biological effects and acquisition drift may be confounded. Treat these tests as exploratory.</p>`
    : "";
}
function pipelineReport() {
  const r = activeData(),
    study = p.pca?.[mode];
  let html = designWarning();
  if (r) {
    const s = r.summary;
    html += `<h2>Preprocessing</h2><p>${s.input} aligned · ${s.normalized} after standard removal · ${s.detected} detectable · ${s.corrected} drift corrected · ${s.retained} retained</p>
    <p>${esc(
      Object.entries(r.settings)
        .map(([k, v]) => k + " = " + (v ?? "off"))
        .join(" · "),
    )}</p>`;
  }
  if (!study && r?.pcaIssue)
    html += `<h2>Study PCA</h2><p>Skipped. ${esc(r.pcaIssue)}</p>`;
  if (study)
    html += `<h2>Study PCA</h2><p>${esc(study.source)} areas · ${esc(study.settings.transform)} · ${esc(study.settings.scaling)} · ${study.tests} order tests</p>
    <p>${study.settings.orderBlock ? "Permutation p and BH q test the correlation of ranks centered within " + esc(study.settings.orderBlock) + "." : "Order permutations are unrestricted within each fit."}</p>
    <table><tr><th>Subset<th>Samples<th>Features<th>PC1 %<th>Order rho<th>Within rho<th>Permutation p<th>BH q</tr>
    ${study.models.map((m) => rrow([esc(m.title), m.ids.length, m.used, fmt(m.variance[0]), fmt(m.tests[0]?.rho, 3), fmt(m.tests[0]?.conditionalRho, 3), fmt(m.tests[0]?.p, 4), fmt(m.tests[0]?.q, 4)])).join("")}</table>`;
  return html;
}
// A subset with insufficient data has a warning record but no fitted model.
function pcaFitCount(fit) {
  const ready = fit.models.filter((m) => m.used).length;
  return ready === fit.models.length
    ? ready + (ready === 1 ? " fit" : " fits")
    : ready + " of " + fit.models.length + " fits";
}
function stepInfo() {
  const features = aligned(),
    samples = sampleRows(),
    r = activeData();
  const status = [
    features.length && features.length.toLocaleString() + " rows",
    samples.length && samples.length + " injections",
    r && r.summary.retained.toLocaleString() + " retained",
    p.pca?.[mode] && pcaFitCount(p.pca[mode]),
    p.statistics?.[mode]
      ? "Contrast fitted"
      : p.models[mode].length && "ASCA+ fitted",
    all().filter((f) => f.target).length &&
      all().filter((f) => f.target).length + " selected",
  ];
  return p.demo ? [] : status;
}
function stageBar() {
  if (!stages.slice(0, 4).some(([id]) => id === page)) return "";
  const status = stepInfo();
  return (
    '<div class="stages">' +
    stages
      .map(([id, name], i) =>
        action(
          "go-" + id,
          `<span>${status[i] ? icon("check", 13) : i + 1}</span>${name}`,
          (id === page ? "current " : "") + (status[i] ? "complete" : ""),
          status[i] || name,
        ),
      )
      .join("") +
    "</div>"
  );
}
function pipelinePage() {
  const status = stepInfo(),
    ready = !!status[0],
    records = (p.history || []).slice(-8).reverse();
  const title = pageTop(
    "Study pipeline",
    btn("project", "files", "Projects") +
      (activeBook.id ? action("history", "Revisions") : ""),
  );
  const entry = `<section class="start-panel">
    <div class="over">${mode} · ${localLibrary ? "LOCAL WORKFLOW" : "HOSTED PREVIEW"}</div>
    <h2>${ready ? esc(p.title) : "Start with your measurements"}</h2>
    ${
      ready
        ? `<p>${esc(p.files.filter((x) => x.mode === mode && x.kind === "mzmine").at(-1)?.name || "Aligned injections")} · Original peak areas remain available throughout the analysis.</p>`
        : `<p>Import an aligned list to keep its feature IDs, or align your own injections.</p>
    ${p.demo ? '<label>New project name<input id="pipeline-title" maxlength="100" value="Plasma study"></label>' : ""}
    <div class="entry-options">
      <button data-act="pipeline-table">${icon("metadata", 25)}<span><strong>Import MZmine table</strong>CSV, TSV, XLSX, ODS or JSON · existing IDs</span>${icon("right")}</button>
      <button data-act="pipeline-raw">${icon("mzmine", 25)}<span><strong>Process injections</strong>Thermo RAW, mzML, mzXML, mzData or centroid tables</span>${icon("right")}</button>
    </div>`
    }
    ${
      ready
        ? `<div class="run-stats">${stages
            .slice(0, 4)
            .map(([id, t], i) => metric(t, esc(status[i] || "Pending")))
            .join("")}</div>`
        : ""
    }
  </section>`;
  const descriptions = [
    "Inspect chromatograms or import aligned areas.",
    "Match IDs, experimental factors, QC dilutions and injection order.",
    "Correct drift, filter features and fit Study PCA automatically.",
    "Review QC stages, biological subsets and injection order.",
    "Fit ASCA+ effects or inspect two-group contrasts.",
    "Select ions, export spectra and review SIRIUS candidates.",
  ];
  const roadmap = card(
    "Analysis steps",
    '<div class="roadmap">' +
      stages
        .map(
          ([id, name], i) =>
            `<button class="${status[i] ? "complete" : ""}" data-act="go-${id}"><b>0${i + 1}</b><span><strong>${name}</strong>${descriptions[i]}</span><em>${esc(status[i] || "Open")}</em>${icon("right")}</button>`,
        )
        .join("") +
      "</div>",
    action("tour-0", icon("compass") + "Explain the steps", "ghost"),
  );
  const recent = card(
    "Activity",
    `<div class="pad">
      ${
        records.length
          ? records
              .map(
                (r) =>
                  `<div class="activity"><span>${esc(r.mode)} · ${esc(new Date(r.time).toLocaleString())}</span>${esc(r.label)}</div>`,
              )
              .join("")
          : `<p>${localLibrary ? "Changes to your project are saved locally. Reopen or copy an earlier revision from Projects." : "Use Save to keep a portable copy of your work."}</p>${btn("open", "files", "Open .metir")}`
      }
      ${p.demo ? "<p>Explore the built-in synthetic example before starting your own project.</p>" + btn("go-explore", "explore", "Explore example") : ""}
    </div>`,
    activeBook.id ? action("history", "View history", "ghost") : "",
  );
  return (
    title +
    wrap(
      entry +
        '<div class="columns">' +
        roadmap +
        "<div>" +
        recent +
        card(
          "Continue in METIR",
          `<div class="pad row wrap">${btn("go-explore", "explore", "Explore")}${btn("go-asca", "asca", "ASCA+")}${btn("go-results", "results", "Evidence")}${btn("go-insights", "insights", "Insights")}${btn("go-search", "search", "Auto-match")}${btn("export", "export", "Export")}</div>`,
        ) +
        "</div></div>",
    )
  );
}
async function initializeSheet(pol, project = p) {
  const f = Object.values(project.features).find(
    (x) => x.mode === pol && x.aligned,
  );
  const names = Object.keys(f?.areas || {});
  if (!names.length) return;
  const data = await api("sheet", {
    action: "initialize",
    names,
    samples: project.samples[pol],
  });
  project.samples[pol] = data.samples;
  (project.sheets ??= {})[pol] = data.sheet;
}
let pendingJob = null;
const sleepMs = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
async function background(task, data, heading) {
  if (pendingJob) throw Error("Another analysis is running.");
  pendingJob = { abort: false };
  const job = pendingJob,
    dialog = $("#modal"),
    form = dialog.open;
  const bar = `<div class="job" data-task="${esc(task)}"><div class="row"><img alt="" src="pulse.svg"><strong id="job-label" role="status">Preparing data…</strong><b class="space"></b><span id="job-percent"></span></div>
    <progress aria-labelledby="job-label" max="100" id="job-progress"></progress><ul id="job-history"></ul><p>${esc(heading)} · ${task === "dual" ? "RPOS + RNEG" : mode}</p>${action("cancel-job", "Cancel")}</div>`;
  if (form) {
    dialog.scrollTop = 0;
    for (const node of [...dialog.children])
      if (!node.classList.contains("dialog-help")) node.inert = true;
    dialog.insertAdjacentHTML("beforeend", bar);
    $("#err").textContent = "";
  } else {
    overlay(heading, bar);
    $('#modal [data-act="close"]').disabled = true;
  }
  dialog.oncancel = (e) => e.preventDefault();
  try {
    await sleepMs(20);
    const { token } = await api("job-start", { task, ...data });
    job.token = token;
    while (!job.abort) {
      const r = await api("job-status", { token });
      if (job.abort) break;
      if (r.error) throw Error(r.error);
      activity.job(r.message, r.percent);
      if (r.done) return r.result;
      await sleepMs(r.percent < 10 ? 65 : 105);
    }
    await api("job-cancel", { token });
    throw Error("Cancelled. The previous results are unchanged.");
  } finally {
    pendingJob = null;
    dialog.oncancel = null;
    if (form) {
      $("#modal .job")?.remove();
      for (const node of [...dialog.children]) node.inert = false;
    } else close();
  }
}
async function importAligned(file, pol, title, mapping = null) {
  const study = p.demo ? await api("new", { title: title || "New study" }) : p;
  if (Object.values(study.features).some((f) => f.mode === pol && f.aligned))
    throw Error(
      "This polarity already has an alignment. Start a new study for a different list.",
    );
  const result = await background(
    "mzmine",
    {
      project: study,
      mode: pol,
      name: file.name,
      bytes: await bytes(file),
      mapping,
    },
    "Importing aligned features",
  );
  const fresh = p.demo;
  await initializeSheet(pol, result);
  mode = pol;
  await resetStudy(result, fresh ? null : activeBook, "metadata");
  invalidate(pol);
  resetGrid();
  if (!p.sheets?.[mode]) page = "explore";
  journal("Imported " + file.name + " · " + result.files.at(-1).rows + " rows");
  await render();
  notify("Imported " + result.files.at(-1).rows + " aligned features");
}
async function runPipeline(task, settings) {
  const errors = sheetErrors();
  if (errors.size)
    throw Error("Resolve the highlighted metadata errors before analysis.");
  // A rerun only needs the original observations and the appropriate stage.
  // Omit heavyweight historical outputs, notebook images and fragment traces.
  const project = {
    features: Object.fromEntries(
      aligned().map(({ mode, key, id, areas }) => [
        key,
        { mode, key, id, areas, aligned: true },
      ]),
    ),
    samples: { [mode]: p.samples[mode] },
    processing: task === "pca" ? { [mode]: activeData() } : {},
  };
  const study = p,
    pol = mode,
    request = { project, mode, settings },
    heading = task === "pca" ? "Study PCA" : "Process + PCA";
  if (task === "processing")
    request.pcaSettings =
      p.pcaSettings?.[mode] ?? p.pca?.[mode]?.settings ?? {};
  const result = await background(task, request, heading);
  if (p !== study || mode !== pol)
    throw Error(
      "The project or polarity changed. Run again in the active study.",
    );

  // Publish both stages together. A failed or cancelled processing job never
  // reaches this point. A skipped PCA keeps its explanation and no old fit.
  let summary;
  if (task === "processing") {
    const fit = result.studyPca;
    delete result.studyPca;
    invalidate(mode, false);
    resetProcessingView();
    if (fit) {
      (p.pca ??= {})[mode] = fit;
      (p.pcaSettings ??= {})[mode] = fit.settings;
    }
    summary = `${result.summary.retained} of ${result.summary.input} retained · Study PCA ${fit ? pcaFitCount(fit) : "skipped"}`;
  } else {
    if (activeData()) delete activeData().pcaIssue;
    summary = pcaFitCount(result);
  }
  (p[task] ??= {})[mode] = result;
  (p[task + "Settings"] ??= {})[mode] = result.settings;
  journal(heading + " · " + summary);
  await render();
  notify(heading + " · " + summary);
}
