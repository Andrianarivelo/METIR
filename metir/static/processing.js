"use strict";
// Display parameters and notebook reference profile. Row IDs are specific to
// one aligned export and must never carry over to a newly aligned raw batch.
const procDefaults = {
  standard: "",
  useQC: true,
  qcLabel: "QC",
  referenceLabel: "pur",
  minQC: 10,
  correct: true,
  fraction: 0.75,
  iterations: 3,
  rsdStarMax: 30,
  rsdMax: null,
  pearsonMin: 0,
  removeUndefined: false,
  factorMin: 0.2,
  factorMax: 5,
};
const procTabs = ["Overview", "Standard", "Drift", "Feature audit", "Export"];
let procView;
function resetProcessingView() {
  procView = { tab: 0, id: "", filter: "All", query: "", offset: 0 };
}
// Match the backend's trimmed, case-insensitive labels, including numeric
// dilution cells. Blanks and excluded injections never enter a LOWESS fit.
const procLabel = (v) =>
  String(v ?? "")
    .trim()
    .toLowerCase();
const includedRows = () =>
  sampleRows().filter(
    (s) => !["blank", "exclude"].includes(procLabel(s.sample_type)),
  );
const hasOrder = (s) =>
  Number.isSafeInteger(+s.injection_order) && +s.injection_order > 0;
function initialProcessing() {
  const rows = includedRows();
  const qc = rows.filter((s) => procLabel(s.sample_type) === "qc");
  const referenceLabel = qc.some((s) => procLabel(s.dilution) === "pur")
    ? "pur"
    : String(qc[0]?.dilution ?? "").trim();
  const refs = qc.filter(
    (s) => procLabel(s.dilution) === procLabel(referenceLabel),
  ).length;
  return {
    ...procDefaults,
    useQC: !!qc.length,
    referenceLabel,
    minQC: Math.min(procDefaults.minQC, refs || procDefaults.minQC),
    correct: refs * procDefaults.fraction >= 4 && rows.every(hasOrder),
  };
}
function procForm() {
  const cfg =
    p.processingSettings?.[mode] ||
    activeData()?.settings ||
    initialProcessing();
  const field = (k, t, optional = false) => {
    const text = typeof procDefaults[k] === "string";
    return `<label>${esc(t)}<input name="${k}" type="${text ? "text" : "number"}" step="any"
      value="${esc(cfg[k])}" placeholder="${optional ? "Off" : ""}" ${text || optional ? "" : "required"}></label>`;
  };
  const toggle = (k, t) =>
    `<label class="inline"><input name="${k}" type="checkbox" ${cfg[k] ? "checked" : ""}>${t}</label>`;
  const standard = p.features["POS/2907"];
  const theo =
    !rawInfo() &&
    mode === "POS" &&
    standard?.aligned &&
    Math.abs(standard.mz - 267.20791) < 0.002 &&
    Math.abs(standard.rt - 5.65) < 0.05;
  return `<section><form id="proc-form">
    <div class="proc-head row wrap">
      <div class="space"><h3>Preprocessing settings</h3><span class="small">Original areas · one analytical batch</span></div>
      ${theo ? '<button type="button" class="soft" id="theo">Theo · RPPOS</button>' : ""}
      <button type="button" class="ghost" id="proc-reset">Reset</button>
      <button type="submit" class="accent" id="proc-run" title="Process original areas, then fit Study PCA using its current settings">${icon("fit")}Process + PCA</button>
    </div>
    <div class="proc-fields">
      ${field("standard", "Standard row ID", true)}${toggle("useQC", "QC screening")}
      ${field("qcLabel", "QC sample type")}${field("referenceLabel", "Reference dilution")}
      ${field("minQC", "Min. QC detections")}${toggle("correct", "QC-RLSC")}
    </div>
    <details><summary>Drift, precision and dilution thresholds</summary>
      <div class="proc-fields">
       ${field("fraction", "LOWESS fraction")}${field("iterations", "Robust iterations")}
       ${field("rsdStarMax", "Max. RSD* (%)", true)}${field("rsdMax", "Max. RSD (%)", true)}
       ${field("pearsonMin", "Pearson r above", true)}${toggle("removeUndefined", "Drop undefined r")}
       ${field("factorMin", "Min. correction", true)}${field("factorMax", "Max. correction", true)}
      </div>
      <p>Clear optional thresholds to switch them off. QC-RLSC fits log intensities to injection order. RSD* uses the median and median absolute deviation. Dilution response uses the original areas in complete replicate series.</p>
    </details>
    <p id="proc-status"></p>
  </form></section>`;
}
function procOptions() {
  const form = $("#proc-form"),
    values = {};
  for (const [key, def] of Object.entries(procDefaults)) {
    const input = form.elements.namedItem(key);
    values[key] =
      typeof def === "boolean"
        ? input.checked
        : typeof def === "string"
          ? input.value.trim()
          : input.value === ""
            ? null
            : +input.value;
  }
  return values;
}
function procStatus() {
  const cfg = procOptions(),
    status = $("#proc-status");
  const rows = includedRows();
  const qc = rows.filter(
    (s) => procLabel(s.sample_type) === procLabel(cfg.qcLabel),
  );
  const n = qc.filter(
    (s) => procLabel(s.dilution) === procLabel(cfg.referenceLabel),
  ).length;
  const standard = p.features[mode + "/" + cfg.standard];
  let msg = [
    cfg.standard
      ? standard?.aligned
        ? "Standard " +
          featureLegend(standard, 36) +
          " · m/z " +
          fmt(standard.mz, 5) +
          " · " +
          fmt(standard.rt) +
          " min"
        : "Standard ID absent"
      : "No standard normalization",
  ];
  if (cfg.useQC) {
    msg.push(n + " reference QCs");
    if (cfg.correct && !rows.every(hasOrder))
      msg.push("Add missing injection orders in Metadata");
    if (cfg.correct && n * cfg.fraction + 1e-10 < 4)
      msg.push("LOWESS needs at least four reference QCs in each span");
    if (!cfg.correct) msg.push("Drift correction off");
    if (n < cfg.minQC) msg.push("Detection threshold exceeds available QCs");
  } else msg.push("QC correction and filters off");
  const stale =
    activeData() &&
    Object.entries(cfg).some(([k, v]) => v !== activeData().settings[k]);
  status.className = stale || (cfg.standard && !standard) ? "warn" : "small";
  status.textContent =
    (stale ? "Draft settings. Results below use the previous run. " : "") +
    msg.join(" · ");
  for (const k of Object.keys(procDefaults)) {
    const input = $("#proc-form").elements.namedItem(k);
    input.disabled =
      (!cfg.useQC && !["standard", "useQC"].includes(k)) ||
      (!cfg.correct &&
        ["fraction", "iterations", "factorMin", "factorMax"].includes(k));
  }
}
function processingPage() {
  const title = pageTop(
    "Processing",
    btn("go-pca", "arrow", "Study PCA", "accent"),
  );
  if (!aligned().some((f) => Object.keys(f.areas).length))
    return (
      title +
      wrap(
        empty(
          "Load peak areas",
          "Start with an aligned feature table or a batch of injections.",
          btn("go-pipeline", "pipeline", "Open pipeline"),
        ),
      )
    );
  return (
    title +
    `<div class="page" id="processing">${procForm()}<div id="proc-results"></div></div>`
  );
}
function bindProcessing() {
  const form = $("#proc-form");
  if (!form) return;
  procStatus();
  const store = (config, what) => {
    (p.processingSettings ??= {})[mode] = config;
    journal(what);
  };
  form.onchange = () => {
    store(procOptions(), "Preprocessing settings");
    procStatus();
  };
  $("#proc-reset").onclick = () => {
    store(initialProcessing(), "Reset processing options");
    render();
  };
  if ($("#theo"))
    $("#theo").onclick = () => {
      store(
        { ...procDefaults, standard: "2907" },
        "RPPOS preset · standard 2907",
      );
      render();
      notify(
        "Propranolol-d7 · confirm row 2907 in this aligned list before running.",
      );
    };
  form.onsubmit = async (e) => {
    e.preventDefault();
    try {
      await runPipeline("processing", procOptions());
    } catch (error) {
      fail(error);
    }
  };
  drawProcessing();
}
function drawProcessing() {
  const r = activeData(),
    root = $("#proc-results");
  if (!r) {
    root.innerHTML = card(
      "Run preview",
      `<div class="pad">
      <div class="run-stats">${metric("Features", aligned().length)}${metric("Injections", sampleRows().length)}${metric("Ordered", sampleRows().filter((s) => s.injection_order).length)}${metric("Metadata issues", sheetErrors().size)}</div>
      <p>For Theo’s aligned RPPOS table, choose the RPPOS preset and verify that row 2907 is the internal standard. New alignments assign different IDs. Inspect your sample types, dilution labels and order before processing.</p>
      ${btn("go-metadata", "metadata", "Check metadata")}</div>`,
    );
    return;
  }
  const s = r.summary,
    fit = p.pca?.[mode];
  const pcaStatus = fit
    ? `${pcaFitCount(fit)} · ${fit.models[0].ids.length} biological samples · PC1 ${fmt(fit.models[0].variance[0], 2)}%`
    : r.pcaIssue
      ? "Skipped. " + r.pcaIssue
      : "Open Study PCA to fit the retained areas.";
  root.innerHTML = `<div class="metrics large">
    ${metric("Original", s.input)}${metric("Normalized", s.normalized)}${metric("Detectable", s.detected)}
    ${metric("Drift corrected", s.corrected)}${metric("Retained of detectable", s.retained + (s.detected ? " · " + val((100 * s.retained) / s.detected, 2) : ""))}
    </div>
    <p id="proc-pca-status" role="status" class="${r.pcaIssue ? "warn" : "small"}">Study PCA · ${esc(pcaStatus)}</p>
    ${r.warnings.map((x) => `<p class="warn">${esc(x)}</p>`).join("")}
    <div class="tabs proc-tabs">${procTabs.map((t, i) => `<button data-proctab="${i}" class="${procView.tab === i ? "active" : ""}">${t}</button>`).join("")}</div><div id="proc-panel"></div>`;
  const paint = () => {
    const panel = $("#proc-panel");
    panel.innerHTML = [
      procOverview,
      procStandard,
      procDrift,
      procAudit,
      procDownloads,
    ][procView.tab](r);
    if (procView.tab === 3) setupAudit(r);
    if (procView.tab === 2) {
      $("#drift-id").onchange = (e) => {
        if (!r.metrics.some((m) => m.id === e.target.value))
          return notify("Choose a normalized feature ID.");
        procView.id = e.target.value;
        paint();
      };
    }
    attachPlots();
  };
  root.onclick = (e) => {
    const d = e.target.closest(
      "[data-proctab],[data-drift],[data-matrix]",
    )?.dataset;
    if (!d) return;
    if (d.matrix) return procExport(r, d.matrix);
    if (d.drift) procView.id = d.drift;
    procView.tab = d.drift ? 2 : +d.proctab;
    $$("[data-proctab]").forEach((el, i) =>
      el.classList.toggle("active", i === procView.tab),
    );
    paint();
  };
  paint();
}
// Charts use shared coordinates, transparent point labels and axis units so
// the exported plot is interpretable independently of the surrounding panel.
function procPlot(width, h, body, caption, records) {
  return svg(width, h, body, caption, records).replace(
    "<svg ",
    `<svg class="plot-export" data-title="${esc(caption)}" `,
  );
}
function histogram(data, title, cut = null, range = null) {
  const values = data.filter(Number.isFinite);
  if (!values.length)
    return empty(
      "No estimates",
      "This calculation was skipped or is undefined.",
    );
  const min = range?.[0] ?? 0,
    max = range?.[1] ?? Math.max(1, ...values);
  const bins = Math.min(32, range?.[2] || 24),
    counts = Array(bins).fill(0);
  for (const v of values)
    counts[
      Math.min(
        bins - 1,
        Math.max(0, Math.floor((bins * (v - min)) / (max - min))),
      )
    ]++;
  const high = Math.max(...counts),
    unit = 460 / bins;
  let body =
    label(54, 22, crop(title, 58), "start", ink, 14) +
    label(514, 22, "n = " + values.length, "end");
  for (let i = 0; i <= 4; i++) {
    const y = 212 - (157 * i) / 4,
      v = min + ((max - min) * i) / 4;
    body +=
      line(54, y, 514, y) +
      label(46, y + 4, Math.round((high * i) / 4), "end") +
      label(54 + 115 * i, 231, short(v));
  }
  body += counts
    .map((n, i) => {
      const h = (157 * n) / high;
      return `<rect x="${54 + i * unit + unit * 0.14}" y="${212 - h}" width="${unit * 0.72}" height="${h}" rx="1" fill="${colors[2]}"><title>${n} features</title></rect>`;
    })
    .join("");
  if (cut != null && cut >= min && cut <= max) {
    const x = 54 + (460 * (cut - min)) / (max - min);
    body +=
      line(x, 47, x, 213, colors[3], 'stroke-dasharray="4 3"') +
      label(x, 42, "Cut " + short(cut), "middle", colors[3]);
  }
  return procPlot(
    540,
    249,
    body,
    title,
    counts.map((count, i) => ({
      lower: min + (i * (max - min)) / bins,
      upper: min + ((i + 1) * (max - min)) / bins,
      count,
      cut,
    })),
  );
}
function procOverview(r) {
  const s = r.summary,
    opts = r.settings;
  const reasons = [
    ["No reference signal", s.normalized - s.detected],
    ["QC detection", s.failDetection],
    ["RSD*", opts.rsdStarMax == null ? null : s.failRsdStar],
    ["RSD", opts.rsdMax == null ? null : s.failRsd],
    ["Dilution", s.failDilution],
    ["Extreme correction", s.extreme],
  ];
  const vals = (k) => r.metrics.filter((m) => m.mean > 0).map((m) => m[k]);
  const bars = reasons
    .map(
      ([t, n]) =>
        `<div class="proc-count"><span>${t}</span><div class="track"><div style="width:${(100 * n) / s.normalized}%"></div></div><b>${n ?? "Off"}</b></div>`,
    )
    .join("");
  if (!opts.useQC)
    return card(
      "QC screening off",
      '<div class="pad">All non-standard features retained. Review the active settings and export the normalized matrix.</div>',
    );
  const hist = (t, body) => card(t, '<div class="plot-pad">' + body + "</div>");
  return `<div class="proc-plots">
    ${card("Filter decisions", `<div class="pad">${bars}<p>${s.normalized - s.retained} unique exclusions. Features can fail several rules. Retained features with weak QC coverage at the edges · ${s.retainedPoorEdge}.</p></div>`)}
    ${hist(
      "Detectability",
      histogram(
        r.metrics.map((m) => m.detected),
        "Positive reference QCs per feature",
        opts.minQC,
        [0, s.referenceQCs + 1, s.referenceQCs + 1],
      ),
    )}
    ${hist("Robust dispersion", histogram(vals("rsdStar"), "RSD* (%) · last bin includes ≥100%", opts.rsdStarMax, [0, 100]))}
    ${hist("Classical dispersion", histogram(vals("rsd"), "RSD (%) · last bin includes ≥100%", opts.rsdMax, [0, 100]))}
    ${hist("Dilution response", histogram(vals("pearson"), "Pearson r · raw area vs concentration", opts.pearsonMin, [-1, 1]))}
    ${card("QC PCA", `<div class="pad"><p>${s.referenceQCs} reference QCs · ${s.dilutionQCs} injections in complete dilution series.</p><p>Compare raw, normalized, corrected and filtered QC scores side by side.</p>${btn("go-pca", "pca", "Inspect QC PCA")}</div>`)}
  </div>`;
}
function tracePlot(r, values, title, feature, curve = [], domain = null) {
  const v = values.filter(Number.isFinite);
  if (!v.length)
    return empty("No observations", "This feature has no measured area.");
  const ordered = r.order.every(Number.isFinite);
  const xvals = ordered ? r.order : r.samples.map((_, i) => i + 1);
  const top = (domain || Math.max(...v, ...curve.map((a) => a[1])) || 1) * 1.06,
    xend = Math.max(...xvals);
  const x = (t) => 80 + (432 * t) / xend,
    y = (t) => 222 - (161 * t) / top;
  let body = label(20, 21, title, "start", ink, 13);
  for (let i = 0; i < 5; i++) {
    const h = (top * i) / 4,
      pos = Math.round((xend * i) / 4);
    body +=
      line(80, y(h), 512, y(h)) +
      label(
        74,
        y(h) + 4,
        Number(h.toPrecision(3)).toString(),
        "end",
        muted,
        11,
      ) +
      label(x(pos), 240, pos);
  }
  body += label(280, 260, ordered ? "Injection order" : "Sample index");
  for (const [i, t] of ["Biological", "Reference QC", "Other QC"].entries()) {
    const k = 85 + i * 122;
    body +=
      circle(k, 41, 3, [colors[2], colors[0], colors[1]][i]) +
      label(k + 8, 45, t, "start", muted, 11);
  }
  if (curve.length)
    body += `<polyline fill="none" stroke="${colors[3]}" stroke-width="2" points="${curve.map(([a, b]) => x(a) + "," + y(b)).join(" ")}"/>`;
  values.forEach((value, i) => {
    if (!Number.isFinite(value)) return;
    const c = r.reference[i] ? colors[0] : r.qc[i] ? colors[1] : colors[2];
    body += `<circle cx="${x(xvals[i])}" cy="${y(value)}" fill="${c}" r="${r.qc[i] ? 3.8 : 2.7}" opacity=".87"><title>${esc(r.samples[i] + " · " + xvals[i] + " · " + value)}</title></circle>`;
  });
  return procPlot(540, 272, body, title, [
    ...values.flatMap((value, i) =>
      Number.isFinite(value)
        ? [
            {
              feature,
              sample: r.samples[i],
              series: r.reference[i]
                ? "Reference QC"
                : r.qc[i]
                  ? "Other QC"
                  : "Biological",
              x: xvals[i],
              value,
            },
          ]
        : [],
    ),
    ...curve.map(([x, value]) => ({ feature, series: "Curve", x, value })),
  ]);
}
function procStandard(r) {
  if (!r.standard.length)
    return empty(
      "No internal standard selected",
      "Enter a verified row ID to evaluate its stability and divide each injection by its own standard area.",
    );
  const standard = featureAt(r.settings.standard);
  return `<div class="proc-plots">
    ${card("Standard signal", `<div class="plot-pad">${tracePlot(r, r.scale, "Peak area · standard " + featureLegend(standard, 35), standard.key)}</div>`)}
    ${card("By sample group", rtable(["Group", "N", "Mean", "Median", "RSD (%)"], r.standard.map((m) => rrow([esc(m.group), m.n, fmt(m.mean), fmt(m.median), fmt(m.rsd)])).join("")))}
    </div>`;
}
function normalizedAreas(r, id) {
  return r.samples.map((k, i) => {
    const v = p.features[mode + "/" + id].areas[k];
    return v == null ? null : v / r.scale[i];
  });
}
function dilutionPlot(r, m) {
  // The dilution check uses original areas. Normalizing by the internal
  // standard could remove the concentration trend that is being assessed.
  const areas = p.features[mode + "/" + m.id].areas;
  const points = r.samples
    .map((name, i) => [r.concentration?.[i], areas[name], name])
    .filter(([x, y]) => Number.isFinite(x) && Number.isFinite(y));
  if (!points.length) return "";
  const hi = Math.max(...points.map((a) => a[1]), 1);
  const end = Math.max(...points.map((a) => a[0]));
  const x = (v) => 80 + (425 * v) / end,
    y = (v) => 216 - (160 * v) / hi;
  let plot =
    label(
      20,
      25,
      featureLabel(featureAt(m.id), 13) + " · raw area vs concentration",
      "start",
      ink,
      14,
    ) +
    label(
      515,
      25,
      "r = " + fmt(m.pearson, 3) + " · n = " + points.length,
      "end",
      colors[0],
    );
  for (let i = 0; i < 5; i++) {
    const level = (hi * i) / 4;
    plot +=
      line(80, y(level), 511, y(level)) +
      label(71, y(level) + 4, short(level), "end", muted, 11) +
      label(x((end * i) / 4), 237, short((end * i) / 4));
  }
  for (const [a, b, name] of points)
    plot += `<circle cx="${x(a)}" cy="${y(b)}" r="4.3" fill="${colors[1]}" opacity=".85"><title>${esc(name + " · " + a + " · " + b)}</title></circle>`;
  plot += label(289, 262, "Relative QC concentration");
  return card(
    "Dilution response",
    '<div class="plot-pad">' +
      procPlot(
        540,
        277,
        plot,
        "Dilution " + featureLegend(featureAt(m.id)),
        points.map(([concentration, area, sample]) => ({
          feature: featureAt(m.id).key,
          sample,
          concentration,
          area,
        })),
      ) +
      "</div>",
  );
}
function procDrift(r) {
  const m =
    r.metrics.find((m) => m.id === procView.id) ||
    r.metrics.find((m) => m.retained && m.correction === "Corrected") ||
    r.metrics[0];
  const before = normalizedAreas(r, m.id),
    after = r.matrix[m.id],
    knots = r.curves[m.id] || [];
  const top = Math.max(...before, ...after, ...knots.map((v) => v[1]));
  const target = featureAt(m.id);
  return `<div class="row wrap proc-outline"><span>Feature ID</span><input id="drift-id" list="drift-list" value="${esc(m.id)}">
    <datalist id="drift-list">${r.metrics.map((row) => `<option value="${esc(row.id)}">${esc(featureLabel(featureAt(row.id), 40))}</option>`).join("")}</datalist>
    <span class="tag ${m.retained ? "" : "warn"}">${esc(m.retained ? "Retained" : m.reasons.join(", "))}</span>
    <span>${esc(m.correction)} · RSD ${val(m.rsdBefore)} → ${val(m.rsd)} · r ${fmt(m.pearson, 3)}</span>
    <b class="space"></b>${featureButton(m.id)}</div>
    <div class="proc-plots">
    ${card("Before correction", `<div class="plot-pad">${tracePlot(r, before, featureLabel(target, 18) + " · " + (r.settings.standard ? "area / standard" : "area") + " · LOWESS knots in gold", target.key, knots, top)}</div>`)}
    ${card("After correction", `<div class="plot-pad">${tracePlot(r, after, featureLegend(target, 35) + " · corrected signal", target.key, [], top)}</div>`)}
    ${dilutionPlot(r, m)}
    </div>
    <p>Correction factors ${fmt(m.minFactor, 3)} to ${fmt(m.maxFactor, 3)} · positive reference QCs ${m.detected} · RSD* ${val(m.rsdStar)}. ${m.poorEdge ? "Review weak coverage at the edges." : ""}</p>`;
}
function procAudit() {
  return `<div class="row wrap proc-outline"><input id="audit-search" placeholder="ID, name or reason" value="${esc(procView.query)}">${sel("audit-scope", ["All", "Retained", "Excluded", "Weak edges"], procView.filter)}
    <span class="small" id="audit-count"></span><b class="space"></b>
    <button id="audit-prev">Previous</button><button id="audit-next">Next</button><button data-matrix="audit">Audit CSV</button></div><div id="audit-table"></div>`;
}
function setupAudit(r) {
  function show() {
    const data = r.metrics.filter(
      (m) =>
        (procView.filter === "All" ||
          (procView.filter === "Retained"
            ? m.retained
            : procView.filter === "Excluded"
              ? !m.retained
              : m.poorEdge)) &&
        [m.id, featureLabel(featureAt(m.id)), m.correction, ...m.reasons]
          .join(" ")
          .toLowerCase()
          .includes(procView.query.toLowerCase()),
    );
    const start = procView.offset,
      rows = data.slice(start, start + 100);
    $("#audit-count").textContent = rows.length
      ? `${start + 1} to ${start + rows.length} of ${data.length}`
      : "No matching rows";
    $("#audit-prev").disabled = !start;
    $("#audit-next").disabled = start + 100 >= data.length;
    $("#audit-table").innerHTML = rtable(
      [
        "Trace",
        "QC+",
        "Correction",
        "RSD %",
        "RSD* %",
        "Pearson r",
        "Decision",
        "Inspect",
      ],
      rows
        .map((m) =>
          rrow([
            `<button data-drift="${esc(m.id)}">${esc(m.id)}</button>`,
            m.detected,
            esc(m.correction),
            fmt(m.rsd),
            fmt(m.rsdStar),
            fmt(m.pearson, 3),
            m.retained
              ? '<span class="mint">Retained</span>'
              : esc(m.reasons.join(", ")),
            featureButton(m.id),
          ]),
        )
        .join(""),
    );
  }
  $("#audit-search").oninput = (e) => {
    procView.query = e.target.value;
    procView.offset = 0;
    show();
  };
  $("#audit-scope").onchange = (e) => {
    procView.filter = e.target.value;
    procView.offset = 0;
    show();
  };
  $("#audit-prev").onclick = () => {
    procView.offset -= 100;
    show();
  };
  $("#audit-next").onclick = () => {
    procView.offset += 100;
    show();
  };
  show();
}
function procDownloads() {
  const button = (key, title) =>
    `<button data-matrix="${key}">${icon("download")}${title}</button>`;
  return card(
    "Processing exports",
    `<div class="pad">
   <p>Peak area matrices use the original MZmine IDs, m/z values and retention times. The analysis table has one row per injection with sample metadata and retained features in injection order.</p>
   <div class="row wrap">${button("raw", "Original")}${button("normalized", "Normalized")}${button("detected", "Detectable")}${button("corrected", "Corrected")}${button("filtered", "Filtered")}${button("analysis", "Analysis table")}</div>
   <p>Trace every filter decision and recover the settings of this run.</p><div class="row wrap">${button("audit", "Feature audit")}${button("standard", "Standard summary")}${button("settings", "Settings and counts")}${button("curves", "LOWESS knots")}</div>
  </div>`,
  );
}
function procExport(r, key) {
  const records = (name, rows) => {
    if (!rows.length) return notify("No results for this option.");
    const header = Object.keys(rows[0]);
    return csv(name, [
      header,
      ...rows.map((row) =>
        header.map((k) =>
          Array.isArray(row[k]) ? row[k].join(" | ") : row[k],
        ),
      ),
    ]);
  };
  if (key === "audit")
    return records(
      "feature-audit",
      r.metrics.map((m) => ({
        ...m,
        ...featureAssignment(featureAt(m.id)),
      })),
    );
  if (key === "standard") return records("standard", r.standard);
  if (key === "curves")
    return csv("LOWESS", [
      ["ID", "injection_order", "predicted", "feature_name"],
      ...Object.entries(r.curves).flatMap(([id, knots]) =>
        knots.map((a) => [id, ...a, featureLabel(featureAt(id))]),
      ),
    ]);
  if (key === "settings")
    return csv("processing-settings", [
      ["parameter", "value"],
      ...Object.entries(r.settings),
      ...Object.entries(r.summary),
    ]);
  const retained = r.metrics.filter((m) => m.retained).map((m) => m.id);
  if (key === "analysis") {
    const columns = sheetData()?.columns || Object.keys(sampleRows()[0] || {});
    return csv("analysis", [
      ["raw_filename", "raw_column", ...columns, ...retained],
      ...r.samples.map((k, i) => [
        k,
        p.areaColumns?.[mode]?.[k] || k + " Peak area",
        ...columns.map((c) => p.samples[mode][k]?.[c]),
        ...retained.map((id) => r.matrix[id][i]),
      ]),
    ]);
  }
  const names = key === "raw" ? Object.keys(aligned()[0].areas) : r.samples;
  const ids =
    key === "raw"
      ? aligned().map((f) => f.id)
      : key === "filtered"
        ? retained
        : r.metrics
            .filter(
              (m) => key === "normalized" || !r.settings.useQC || m.mean > 0,
            )
            .map((m) => m.id);
  csv(key + "-areas", [
    [
      "row ID",
      "row m/z",
      "row retention time",
      "row identity (main ID)",
      "correlation group ID",
      ...names.map((n) => n + " Peak area"),
    ],
    ...ids.map((id) => {
      const f = p.features[mode + "/" + id];
      const areas =
        key === "raw"
          ? names.map((k) => f.areas[k])
          : ["normalized", "detected"].includes(key)
            ? normalizedAreas(r, id)
            : r.matrix[id];
      return [id, f.mz, f.rt, f.annotation, f.correlationGroup, ...areas];
    }),
  ]);
}
