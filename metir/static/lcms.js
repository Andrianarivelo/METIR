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
  ["prevalence", "Presence · %", 50],
];
let cancelBatch = false;
let rawToken = null;
let rawOffset = 0;
let rawFocus = "",
  rawSample = 0,
  rawMode = "All ions",
  rawBusy = false;
const rawInfo = () => p.raw?.[mode];
function mzminePage() {
  const info = rawInfo();
  let head = pageTop(
    "MZmine",
    btn("spectra", "mzmine", "Browse spectra") +
      btn("import", "files", "Aligned table"),
    false,
  );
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
    '<div class="pad"><div class="raw-method"><strong>01</strong><div><h3>Mass detection</h3><p>Centroid filtering or Exact Mass on profile scans. Spectra are read in acquisition order.</p></div><strong>02</strong><div><h3>Chromatograms and peaks</h3><p>ADAP mass windows, local minimum resolution and integration in intensity × seconds.</p></div><strong>03</strong><div><h3>Align and inspect</h3><p>Join peaks by m/z and retention time. Review peak shapes, areas and DDA fragments before export.</p></div></div><p class="small">Adapted Java code from mzmine 4.11.15 · MIT. Thermo RAW conversion uses an optional local tool. Other vendors require conversion to mzML first.</p></div>',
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
      (!p.demo && rows.length
        ? btn("go-explore", "explore", "Feature map") +
          " " +
          btn("go-metadata", "metadata", "Next · Metadata", "accent")
        : btn("import", "files", "Import MZmine CSV")) +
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
            "</span><h2>Start with Thermo RAW or open scans</h2><p>Select one file per injection. For polarity-switching acquisitions, only scans matching the selected polarity enter the alignment.</p>" +
            (localLibrary ? btn("raw-open", "plus", "Set up processing", "accent") : "") +
            (mode === "POS" && p.demo
              ? " " + btn("raw-example", "fit", "Try two simulated runs")
              : "") +
            "</div><p>New runs create new IDs. To avoid a false join, process a fresh polarity in an empty study. Keep the original table for historical projects.</p>" +
            (!localLibrary
              ? '<p class="caution">Use the desktop build to process your RAW files locally.</p>'
              : '<p class="small">Local processing only. Injections and peak lists stay on this computer. The MZmine run never submits spectra to a web service.</p>') +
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
  if (!localLibrary) throw Error("Open the local desktop app to process raw injections.");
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
        (rawInfo() ? btn("raw-samples", "files", "Manage samples") : "") +
        btn("raw-clean", "plus", "Start a new study", "accent") +
        "</div>",
    );
  // Each setting has a "?" bubble (paramhelp.js). The guide on the right
  // explains the whole processing. Labels stay separate from the "?" buttons,
  // because a button inside a <label> would capture the label's clicks.
  const field = (key, label, control) =>
    `<div class="raw-field" data-param="${key}"><div class="raw-label"><label for="${control.match(/id="([^"]+)"/)[1]}">${label}</label>${tipButton(key)}</div>${control}</div>`;
  const choice = (id, options) =>
    `<select id="${id}">${options.map(([v, t]) => `<option value="${v}">${t}</option>`).join("")}</select>`;
  overlay(
    "LC-MS processing · " + mode,
    '<div class="raw-layout"><div class="raw-main"><p>Set thresholds from blanks and pooled QC. These starting values produce new IDs. To reproduce an existing analysis, import its original aligned area table.</p><label>Injections · RAW, mzML, mzXML, mzData, ANDI-MS NetCDF, MS¹ CSV/TSV (open formats also .gz)<input id="injections" type="file" multiple accept=".raw,.RAW,.mzml,.mzML,.mzXML,.mzxml,.mzData,.mzdata,.cdf,.nc,.csv,.tsv,.gz"></label>' +
      '<div class="small">MS¹ centroid tables need rt_min or rt_sec, polarity, mz and intensity. One file per injection. For a feature matrix use Import instead.</div><div class="small" id="raw-parser"></div>' +
      '<div class="row raw-params-head"><strong>Parameters</strong><span class="small">Select ? for a plain explanation</span><b class="space"></b>' +
      action(
        "raw-defaults",
        icon("undo", 15) + "Reset to defaults",
        "ghost",
        "Restore every parameter to its starting value. The chosen files are kept.",
      ) +
      '</div><div class="raw-form">' +
      rawFields
        .map(([name, t, v]) =>
          field(
            name,
            t,
            `<input type="number" step="any" min="0" id="raw-${name}" value="${v}">`,
          ),
        )
        .join("") +
      field(
        "scansMode",
        "Scans",
        choice("raw-scans-mode", [
          ["all", "MS¹ + DDA MS²"],
          ["ms1", "MS¹ areas only"],
        ]),
      ) +
      field(
        "correction",
        "RT alignment",
        choice("raw-correction", [
          ["off", "Measured times"],
          ["on", "Correct stable drift"],
        ]),
      ) +
      field(
        "workers",
        "Processing",
        choice("raw-workers", [
          ["2", "Two at a time"],
          ["1", "One at a time"],
        ]),
      ) +
      `<div id="cdf-setup" hidden><label>NetCDF · single MS¹ channel<select id="raw-cdf"><option value="">Confirm acquisition…</option><option value="centroid">${mode} · Centroid</option><option value="profile">${mode} · Profile</option></select></label><p class="small">All NetCDF runs must share this polarity and peak type. Maximum 256 MiB each after expansion.</p></div>` +
      field(
        "profile",
        "Thermo peak picking",
        choice("raw-profile", [
          ["native", "Vendor centroids"],
          ["original", "As recorded"],
        ]),
      ) +
      '</div><div class="row wrap raw-run-row">' +
      btn("raw-run", "fit", "Process " + mode, "accent") +
      '<span id="raw-status" role="status"></span></div><progress id="raw-progress" aria-label="LC-MS progress" hidden></progress><div id="raw-detail" class="small" style="overflow-wrap:anywhere"></div></div>' +
      lcmsGuide() +
      "</div>",
    true,
  );
  const chooser = $("#injections");
  chooser.onchange = () => {
    $("#raw-cdf").value = "";
    $("#cdf-setup").hidden = ![...chooser.files].some((f) =>
      /\.(cdf|nc)(\.gz)?$/i.test(f.name),
    );
    showRawParser(chooser).catch(fail);
  };
  $("#raw-scans-mode").onchange = () => {
    $("#raw-ms2ppm").disabled = $("#raw-scans-mode").value === "ms1";
  };
}

// Restore every LC-MS parameter to its starting value. Files stay selected.
function rawDefaults() {
  for (const [name, , initial] of rawFields) $("#raw-" + name).value = initial;
  $("#raw-scans-mode").value = "all";
  $("#raw-correction").value = "off";
  $("#raw-workers").value = "2";
  $("#raw-profile").value = "native";
  $("#raw-ms2ppm").disabled = false;
  $("#err").textContent = "";
  $("#raw-status").textContent = "Parameters reset to their defaults.";
}

// Show the optional converter only for actual vendor inputs. Downloading it
// is separate from processing a batch and requires a deliberate confirmation.
async function showRawParser(chooser) {
  const box = $("#raw-parser");
  box.replaceChildren();
  if (!Array.from(chooser.files).some((f) => /\.raw$/i.test(f.name))) return;
  const info = await api("lcms-capabilities");
  if (
    !box.isConnected ||
    rawBusy ||
    !Array.from(chooser.files).some((f) => /\.raw$/i.test(f.name))
  )
    return;
  const upstream =
    "https://github.com/CompOmics/ThermoRawFileParser/blob/" + info.version;
  const licenses =
    '<a target="_blank" rel="noopener noreferrer" href="' +
    esc(upstream) +
    '/LICENSE">Apache license</a> · <a target="_blank" rel="noopener noreferrer" href="' +
    esc(upstream) +
    '/THERMO_LICENSE">Thermo license</a>';
  if (info.available) {
    box.innerHTML =
      "Local converter · ThermoRawFileParser " +
      esc(info.version) +
      (info.version === "configured" ? "" : " · " + licenses);
    return;
  }
  if (!localLibrary || !info.downloadMB) {
    box.textContent =
      "Install ThermoRawFileParser on the processing computer or convert to mzML first.";
    return;
  }
  box.innerHTML =
    "<p>RAW conversion needs ThermoRawFileParser " +
    esc(info.version) +
    " · public test release from CompOmics. Review the terms before use. " +
    licenses +
    ". The download sends no study data.</p>" +
    '<button id="raw-install" type="button">Install local converter · ' +
    info.downloadMB +
    " MB</button>";
  $("#raw-install").onclick = async () => {
    if (
      rawBusy ||
      !window.confirm(
        "Download ThermoRawFileParser " +
          info.version +
          " from GitHub and install it in your home folder under .metir/tools? Its vendor reader has separate license terms, including restrictions on commercial use.",
      )
    )
      return;
    const controls = $$(
      "#modal button:enabled:not([data-tip]),#modal input:enabled,#modal select:enabled",
    );
    const bar = $("#raw-progress");
    const status = $("#raw-status");
    rawBusy = true;
    controls.forEach((e) => (e.disabled = true));
    bar.removeAttribute("value");
    bar.hidden = false;
    status.textContent = "Downloading and verifying the converter…";
    $("#err").textContent = "";
    try {
      const installed = await api("lcms-install", { confirm: info.version });
      if (!installed.available)
        throw Error("Converter unavailable. Check your installation.");
      box.textContent =
        "Local converter ready · ThermoRawFileParser " + installed.version;
    } catch (error) {
      fail(error);
    } finally {
      rawBusy = false;
      controls.forEach((e) => (e.disabled = false));
      bar.hidden = true;
      status.textContent = "";
    }
  };
}

function rawSettingsSummary(info) {
  const parsers = [
    ...new Set(info.runs.map((r) => r.converter).filter(Boolean)),
  ];
  return (
    "<p>" +
    (info.settings.ms1_only ? "MS¹ areas only" : "MS¹ and DDA MS²") +
    " · " +
    (info.workers === 2
      ? "two injections at a time"
      : "one injection at a time") +
    (parsers.length
      ? " · " +
        esc(parsers.join(", ")) +
        (info.settings.profile ? " · as recorded" : " · vendor centroids")
      : "") +
    "</p>" +
    (info.elapsedSeconds != null
      ? "<p>" +
        fmt(info.elapsedSeconds, 1) +
        " s total including transfer · " +
        fmt(info.alignmentSeconds, 1) +
        " s alignment and ion review</p>"
      : "")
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

// Each progress snapshot reports measured counts from the processing workers.
// The final step covers alignment, filtering and ion relationships.
function watchRaw(token) {
  const bar = $("#raw-progress"),
    status = $("#raw-status"),
    detail = $("#raw-detail");
  let pending = false;
  return setInterval(async () => {
    if (pending || cancelBatch || rawToken !== token) return;
    pending = true;
    try {
      const state = await api("lcms-status", { token });
      if (cancelBatch || rawToken !== token) return;
      if (state.finished) {
        bar.value = 1;
        status.textContent = "Loading aligned features…";
        detail.replaceChildren();
        return;
      }
      bar.value = state.progress;
      status.textContent =
        Math.floor(state.progress * 100) +
        "% · " +
        state.completed +
        " / " +
        state.total +
        " injections · " +
        state.scans.toLocaleString() +
        " MS¹ scans · " +
        state.peaks.toLocaleString() +
        " peaks";
      detail.replaceChildren(
        ...state.steps.map((step) => {
          const row = document.createElement("div");
          row.textContent = step.name + " · " + step.stage;
          const meter = document.createElement("progress");
          meter.value = step.progress;
          meter.setAttribute("aria-label", row.textContent);
          row.append(meter);
          return row;
        }),
      );
    } catch {
      // The upload or alignment request below reports any failure.
    } finally {
      pending = false;
    }
  }, 450);
}
async function cancelRaw() {
  cancelBatch = true;
  $("#raw-status").textContent = "Stopping at the next processing checkpoint…";
  $('[data-act="raw-cancel"]').disabled = true;
  if (rawToken) await api("lcms-stop", { token: rawToken });
}
async function runRaw(simulated = false) {
  if (!localLibrary) throw Error("Raw processing requires a local desktop session.");
  if (rawBusy) return;
  const files = Array.from($("#injections").files);
  if (!files.length) throw Error("Choose at least one injection.");
  const names = files.map((f) => f.name);
  if (
    files.some(
      (f) =>
        !f.size ||
        !/\.(?:raw|(?:mzml|mzxml|mzdata|cdf|nc|csv|tsv)(?:\.gz)?)$/i.test(
          f.name,
        ),
    )
  )
    throw Error(
      "Choose RAW, mzML, mzXML, mzData, ANDI-MS or centroid CSV/TSV.",
    );
  if (files.some((f) => f.size > 8 * 1024 ** 3))
    throw Error("Each injection must be at most 8 GiB.");
  const settings = Object.fromEntries(
    rawFields.map(([k, label, initial]) => {
      const field = $("#raw-" + k);
      if (field.disabled) return [k, initial];
      if (!field.validity.valid || field.value === "") {
        field.focus();
        throw Error("Set a non-negative number for " + label + ".");
      }
      return [k, field.value];
    }),
  );
  settings.ms1_only = $("#raw-scans-mode").value === "ms1";
  settings.correct_rt = $("#raw-correction").value === "on";
  settings.profile = $("#raw-profile").value === "original";
  if (files.some((f) => /\.(cdf|nc)(\.gz)?$/i.test(f.name))) {
    if (!$("#raw-cdf").value)
      throw Error("Confirm NetCDF polarity and scan type.");
    settings.cdf_confirm = true;
    settings.cdf_profile = $("#raw-cdf").value === "profile";
  }
  const workers = Math.min(files.length, +$("#raw-workers").value);
  const status = $("#raw-status"),
    prog = $("#raw-progress");
  const original = p,
    pol = mode;
  rawBusy = true;
  cancelBatch = false;
  let timer;
  const controls = $$(
    "#modal button:enabled:not([data-tip]),#modal input:enabled,#modal select:enabled",
  );
  try {
    $("#err").textContent = "";
    controls.forEach((e) => (e.disabled = true));
    status.insertAdjacentHTML(
      "beforebegin",
      btn("raw-cancel", "close", "Cancel batch"),
    );
    prog.hidden = false;
    prog.max = 1;
    prog.value = 0;
    prog.scrollIntoView({ block: "nearest" });
    status.textContent = "Starting the embedded engine…";
    const { token } = await api("lcms-start", {
      mode,
      names,
      settings,
      workers,
    });
    rawToken = token;
    timer = watchRaw(token);
    // At most two binary requests are in flight. File index, not network
    // arrival order, determines injection identity for every aligned area.
    let next = 0;
    async function worker() {
      while (rawToken === token && !cancelBatch && next < files.length) {
        const i = next++;
        const reply = await fetch("/api/lcms-file", {
          method: "POST",
          headers: {
            "X-Metir": "studio",
            "X-Job": token,
            "X-Injection": String(i),
            "Content-Type": "application/octet-stream",
          },
          body: files[i],
        });
        const info = await reply.json();
        if (!reply.ok) throw Error(info.error);
      }
    }
    await Promise.all(Array.from({ length: workers }, () => worker()));
    if (cancelBatch) throw Error("Cancelled");
    status.textContent = "Aligning peaks across injections…";
    const result = await api("lcms-finish", { token });
    rawToken = null;
    if (cancelBatch) throw Error("Cancelled");
    $('[data-act="raw-cancel"]').disabled = true;
    prog.value = 1;
    status.textContent = "Preparing the sample sheet…";
    if (p !== original || mode !== pol)
      throw Error("Study changed during processing.");
    // Preserve the name, previous revisions and opposite polarity even when
    // the current study was freshly created. Roll back on sheet errors.
    p = original.demo
      ? result
      : {
          ...original,
          features: { ...original.features, ...result.features },
          raw: { ...original.raw, ...result.raw },
          ions: { ...original.ions, ...result.ions },
          files: [...original.files, ...result.files],
          samples: { ...original.samples },
          sheets: { ...original.sheets },
        };
    try {
      await initializeSheet(mode);
    } catch (error) {
      p = original;
      throw error;
    }
    if (simulated) {
      p.title = "Synthetic LC-MS example";
      p.raw[pol].simulated = true;
    }
    figuresLab.reset();
    rawOffset = 0;
    rawSample = 0;
    rawFocus = "";
    rawMode = "All ions";
    clearFilters();
    term = "";
    selected = "";
    page = "mzmine";
    journal("Aligned LC-MS batch");
    close();
    await render();
    notify(Object.keys(result.features).length + " aligned features · " + mode);
  } catch (error) {
    if (cancelBatch)
      throw Error("Batch cancelled. The previous study is unchanged.");
    throw error;
  } finally {
    clearInterval(timer);
    if (rawToken) api("lcms-stop", { token: rawToken }).catch(() => {});
    rawToken = null;
    controls.forEach((e) => (e.disabled = false));
    $('[data-act="raw-cancel"]')?.remove();
    rawBusy = false;
    status.textContent = "";
    $("#raw-detail")?.replaceChildren();
    prog.hidden = true;
  }
}
function rawPlot(body, title, records, kind = "presence") {
  // Match the common SVG, PNG and PDF export controls. Include an unambiguous
  // filename in each download even when several charts share their axes.
  return svg(526, 204, body, title, records).replace(
    "<svg ",
    '<svg class="plot-export" data-raw-plot="' + kind + '" data-title="' + esc(title) + '" ',
  );
}
function rawChart(data, caption, title, sticks = false, feature = null) {
  if (!data?.length) return empty("No data", "No assigned fragment spectrum.");
  const left = 64,
    right = 492,
    base = 158,
    peak = 14;
  const xmin = data[0][0],
    xmax = data.at(-1)[0],
    ymax = data.reduce((m, p) => Math.max(m, p[1]), 0);
  const x = (v) =>
    xmax === xmin
      ? (left + right) / 2
      : left + ((right - left) * (v - xmin)) / (xmax - xmin);
  const y = (v) => base - ((base - peak) * v) / Math.max(ymax, 1e-10);
  let s = "";
  for (const i of [0, 0.5, 1]) {
    const h = ymax * i,
      v = xmin + i * (xmax - xmin);
    s +=
      line(left, y(h), right, y(h)) +
      (ymax === 0 && i !== 0
        ? ""
        : label(
            57,
            y(h) + 4,
            h >= 1e9 ? +(h / 1e9).toFixed(2) + "B" : short(h),
            "end",
          )) +
      (xmax === xmin && i !== 0.5 ? "" : label(x(v), base + 18, fmt(v, 3)));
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
  return rawPlot(
    s + label(276, 199, caption, "middle", ink),
    title,
    data.map(([x, intensity]) => ({
      ...(feature && { feature }),
      [sticks ? "mz" : "rt_min"]: x,
      intensity,
    })),
    sticks ? "fragments" : feature ? "peak" : "tic",
  );
}

function rawPresence(info, retained) {
  // Bin only when there are more injections than horizontal space allows.
  // Stacking counts preserves the exact threshold inside a mixed bin.
  const counts = info.detectionCounts;
  const stride = Math.ceil(counts.length / 60);
  const bars = [];
  for (let i = 0; i < counts.length; i += stride) {
    let kept = 0,
      rejected = 0;
    const end = Math.min(counts.length, i + stride);
    for (let j = i; j < end; j++) {
      if (100 * (j + 1) >= info.settings.prevalence * counts.length)
        kept += counts[j];
      else rejected += counts[j];
    }
    bars.push({ kept, rejected, lo: i + 1, hi: end });
  }
  const max = Math.max(1, ...bars.map((b) => b.kept + b.rejected));
  const step = 430 / bars.length,
    width = Math.min(13, step * 0.72);
  const y = (value) => 158 - (144 * value) / max;
  let chart = "";
  for (const tick of new Set([0, Math.round(max / 2), max])) {
    chart +=
      line(64, y(tick), 494, y(tick)) +
      label(57, y(tick) + 4, short(tick), "end");
  }
  bars.forEach(({ kept, rejected, lo, hi }, i) => {
    const x = 64 + step * (i + 0.5);
    const bin = lo === hi ? lo : lo + " to " + hi;
    chart +=
      "<g><title>" +
      bin +
      " injections · " +
      kept +
      " retained · " +
      rejected +
      " excluded</title>";
    for (const [bottom, top, color] of [
      [0, kept, colors[0]],
      [kept, kept + rejected, colors[3]],
    ]) {
      if (top > bottom)
        chart +=
          '<rect fill="' +
          color +
          '" x="' +
          (x - width / 2) +
          '" y="' +
          y(top) +
          '" width="' +
          width +
          '" height="' +
          (y(bottom) - y(top)) +
          '"/>';
    }
    chart += "</g>";
    if (i === 0 || i === bars.length - 1 || i === Math.floor(bars.length / 2)) {
      chart += label(x, 176, bin);
    }
  });
  return card(
    "Feature presence",
    rawPlot(
      chart + label(276, 199, "Injections with a peak", "middle", ink),
      "Feature presence",
      bars,
    ) +
      '<div class="pad small row wrap">' +
      dot(colors[0], retained.toLocaleString() + " retained") +
      dot(colors[3], (info.before - retained).toLocaleString() + " excluded") +
      "</div>",
  );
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
  const presence =
    info.detectionCounts?.length > 1 ? rawPresence(info, rows.length) : "";
  const showPresence = Boolean(presence && !ms.length);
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
        esc(featureLegend(f, 32)) + " · " + fmt(f.mz, 5) + " m/z",
        rawChart(
          f.trace,
          "Retention time · min",
          "Peak " + featureLegend(f),
          false,
          f.key,
        ) +
          '<div class="pad small">Highest apex · ' +
          esc(f.apex) +
          " · area " +
          fmt(f.areas[f.apex], 0) +
          "</div>",
        featureButton(f.id),
      ) +
      (showPresence
        ? presence
        : card(
            "DDA fragments",
            f.fragment
              ? rawChart(
                  f.fragment.peaks,
                  "Fragment m/z",
                  "MS2 " + featureLegend(f),
                  true,
                  f.key,
                ) +
                  '<div class="pad small">Precursor ' +
                  fmt(f.fragment.precursor, 5) +
                  " · " +
                  esc(f.fragment.sample) +
                  " · " +
                  fmt(f.fragment.rt, 3) +
                  " min</div>"
              : empty(
                  info.settings.ms1_only ? "MS¹ areas only" : "No matched MS²",
                  info.settings.ms1_only
                    ? "The run excluded fragment scans. Choose MS¹ + DDA MS² to analyze them in a new batch."
                    : "No unambiguous DDA scan met the mass and retention criteria.",
                ),
          )) +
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
            a.fragment ? "Yes" : "No",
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
    rawChart(run.tic, "Retention time · min", "TIC-" + run.name) +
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
      " s" +
      (run.alignment
        ? ` · RT ${esc(run.alignment)} · offset ${fmt(run.rtShift, 4)} min subtracted · ${run.anchors} landmarks`
        : "") +
      (run.converter ? " · " + esc(run.converter) : "") +
      "</div>",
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
    action("go-metadata", "Next · Metadata", "accent") +
    btn("raw-samples", "files", "Samples · " + info.runs.length) +
    (ms.length ? sel("rawfilter", ["All ions", "With MS²"], rawMode) : "") +
    btn("raw-csv", "download", "Areas CSV") +
    btn("raw-qc", "download", "QC CSV") +
    (ms.length ? btn("raw-mgf", "download", "All MS² · MGF") : "") +
    btn("raw-settings", "settings", "Parameters") +
    btn("go-fit", "fit", "Statistics") +
    btn("go-results", "results", "Evidence") +
    "</div>" +
    charts +
    card("Aligned features · select a row for its trace", table, pager) +
    (presence && !showPresence
      ? '<div class="columns">' + runs + presence + "</div>"
      : runs)
  );
}

function rawQC() {
  // One row per injection separates run-level counts from batch timings.
  const info = rawInfo(),
    features = all().filter((f) => f.trace);
  csv("injection-QC", [
    [
      "injection",
      "polarity",
      "converter",
      "ms1_scans",
      "profile_ms1_scans",
      "ms2_scans",
      "matched_ms2_scans",
      "resolved_peaks",
      "observed_retained_features",
      "rt_status",
      "rt_subtracted_min",
      "rt_anchors",
      "rt_mad_min",
      "processing_seconds",
      "batch_workers",
      "batch_seconds",
      "batch_alignment_seconds",
      "batch_rows",
      "batch_retained",
      ...Object.keys(info.settings),
    ],
    ...info.runs.map((r) => [
      r.name,
      mode,
      r.converter || r.format || "mzML",
      r.scans,
      r.profile,
      r.ms2,
      r.matched,
      r.peaks,
      features.reduce((n, f) => n + Number(f.areas[r.name] != null), 0),
      r.alignment,
      r.rtShift,
      r.anchors,
      r.rtMAD,
      r.seconds,
      info.workers || 1,
      info.elapsedSeconds,
      info.alignmentSeconds,
      info.before,
      features.length,
      ...Object.values(info.settings),
    ]),
  ]);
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
  const requested = all().filter((f) => (f.trace || f.fragment) && (!selectedOnly || f.target));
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
          ? ["CHARGE=" + Math.abs(s.charge) + (mode === "POS" ? "+" : "-")]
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

// ─── Sample manager ─────────────────────────────────────────────────────────
// Lists the injections of the current alignment. Several rows can be selected
// at once and marked for removal, new files can be added and a file with the
// same name as a listed injection replaces it. "Apply" re-aligns exactly:
// the server keeps the processed peak lists of this app session, so kept
// injections are not read again and only new files are uploaded. After a
// restart, kept injections need their original files (matched by name).
let sampleDrop = new Set(), // names marked for removal
  sampleAdd = [], // File objects to process (new or replacing)
  sampleCached = new Set(), // names still held by the server
  samplePick = new Set(); // names currently ticked in the list

// Open the panel for the current polarity and ask which runs are in memory.
async function samplesDialog() {
  if (!localLibrary) throw Error("Manage injections in the local desktop app.");
  const info = rawInfo();
  if (!info) throw Error("Process injections first.");
  sampleDrop = new Set();
  sampleAdd = [];
  samplePick = new Set();
  sampleCached = new Set(
    info.batch ? (await api("lcms-cached", { batch: info.batch })).names : [],
  );
  overlay(
    "Samples · " + mode,
    '<p>Tick one or more injections, then remove them or add the correct files. A file with the same name replaces the listed injection. <strong>Apply</strong> re-aligns this polarity with the same parameters.</p>' +
      '<div class="row wrap sample-tools">' +
      '<label class="sample-all"><input type="checkbox" id="sample-all"> Select all</label>' +
      action("samples-remove", icon("close", 15) + "Remove selected", "ghost", "Mark the ticked injections for removal") +
      action("samples-keep", icon("undo", 15) + "Keep selected", "ghost", "Cancel the removal of the ticked injections") +
      action("samples-add", icon("plus", 15) + "Add injections", "ghost", "Add files or replace listed injections with files of the same name") +
      '<input id="sample-files" type="file" multiple accept=".raw,.RAW,.mzml,.mzML,.mzXML,.mzxml,.mzData,.mzdata,.cdf,.nc,.csv,.tsv,.gz" hidden>' +
      "</div>" +
      '<div id="sample-list" class="sample-list"></div>' +
      '<p class="small" id="sample-note"></p>' +
      '<div class="row wrap raw-run-row">' +
      action("samples-apply", icon("fit", 15) + "Apply", "accent") +
      action("samples-clear", icon("close", 15) + "Remove all · start over", "ghost", "Clear this polarity and choose new injections") +
      '<span id="raw-status" role="status"></span></div>' +
      '<progress id="raw-progress" aria-label="LC-MS progress" hidden></progress><div id="raw-detail" class="small" style="overflow-wrap:anywhere"></div>',
    true,
  );
  $("#sample-files").onchange = (e) => {
    try {
      sampleQueue(Array.from(e.target.files));
    } catch (error) {
      fail(error);
    } finally {
      e.target.value = "";
    }
  };
  $("#sample-all").onchange = (e) => {
    samplePick = new Set(e.target.checked ? sampleNames() : []);
    drawSamples();
  };
  $("#sample-list").onchange = (e) => {
    const name = e.target.dataset?.sample;
    if (name == null) return;
    if (e.target.checked) samplePick.add(name);
    else samplePick.delete(name);
    drawSamples();
  };
  drawSamples();
}

// Every name shown in the list: current injections, then new files.
function sampleNames() {
  const current = rawInfo().runs.map((r) => r.name);
  return [
    ...current,
    ...sampleAdd.map((f) => f.name).filter((n) => !current.includes(n)),
  ];
}

// Queue chosen files. A later file with the same name supersedes an earlier.
function sampleQueue(files) {
  for (const f of files) {
    if (
      !f.size ||
      !/\.(?:raw|(?:mzml|mzxml|mzdata|cdf|nc|csv|tsv)(?:\.gz)?)$/i.test(f.name)
    )
      throw Error(
        "Choose RAW, mzML, mzXML, mzData, ANDI-MS or centroid CSV/TSV.",
      );
    if (f.size > 8 * 1024 ** 3)
      throw Error("Each injection must be at most 8 GiB.");
    sampleAdd = sampleAdd.filter((x) => x.name !== f.name).concat(f);
    sampleDrop.delete(f.name);
  }
  drawSamples();
}

// The plan the user is building: what is kept, removed, replaced or added.
function samplePlan() {
  const runs = rawInfo().runs.map((r) => r.name);
  const uploads = sampleAdd.filter((f) => !sampleDrop.has(f.name));
  const fresh = new Set(uploads.map((f) => f.name));
  const keep = runs.filter((n) => !sampleDrop.has(n) && !fresh.has(n));
  return {
    runs,
    uploads,
    keep,
    missing: keep.filter((n) => !sampleCached.has(n)),
    removed: runs.filter((n) => sampleDrop.has(n)),
    added: uploads.filter((f) => !runs.includes(f.name)),
    replaced: uploads.filter((f) => runs.includes(f.name)),
  };
}

// Redraw the table and the summary from the current plan.
function drawSamples() {
  const info = rawInfo(),
    plan = samplePlan();
  const byName = new Map(info.runs.map((r) => [r.name, r]));
  const fresh = new Map(sampleAdd.map((f) => [f.name, f]));
  const state = (n) =>
    sampleDrop.has(n)
      ? ["drop", "Removed"]
      : fresh.has(n)
        ? byName.has(n)
          ? ["new", "Replaced · new file"]
          : ["new", "New · " + fmt(fresh.get(n).size / 1024 ** 2, 1) + " MB"]
        : sampleCached.has(n)
          ? ["", "Kept"]
          : ["need", "Kept · needs its file"];
  const names = sampleNames();
  samplePick = new Set([...samplePick].filter((n) => names.includes(n)));
  $("#sample-list").innerHTML = rtable(
    ["", "Injection", "MS¹ scans", "Peaks", "Source", "Status"],
    names
      .map((n) => {
        const r = byName.get(n),
          [cls, label] = state(n);
        return rrow(
          [
            `<input type="checkbox" data-sample="${esc(n)}" aria-label="Select ${esc(n)}"${samplePick.has(n) ? " checked" : ""}>`,
            esc(n),
            r ? r.scans.toLocaleString() : "·",
            r ? r.peaks.toLocaleString() : "·",
            r ? esc(r.converter || "mzML") : "·",
            `<span class="sample-state ${cls}">${label}</span>`,
          ],
          `class="sample-${cls || "kept"}${samplePick.has(n) ? " chosen" : ""}"`,
        );
      })
      .join(""),
  );
  const all = $("#sample-all");
  all.checked = names.length > 0 && samplePick.size === names.length;
  all.indeterminate = samplePick.size > 0 && samplePick.size < names.length;
  const total = plan.keep.length + plan.uploads.length;
  const changed = plan.removed.length || plan.uploads.length;
  $("#sample-note").innerHTML =
    (changed
      ? total +
        (total === 1 ? " injection" : " injections") +
        " after re-alignment · " +
        [
          plan.removed.length && plan.removed.length + " removed",
          plan.replaced.length && plan.replaced.length + " replaced",
          plan.added.length && plan.added.length + " added",
        ]
          .filter(Boolean)
          .join(" · ") +
        ". Feature IDs of " +
        mode +
        " are renumbered and its review, processing, PCA and statistics are cleared. Sample metadata of kept injections is preserved."
      : "No pending change.") +
    (plan.missing.length
      ? '<br><span class="caution">Processed peak lists are not in memory for ' +
        plan.missing.length +
        " kept injection(s), for example after a restart. Add their original files (same names) to keep them.</span>"
      : "");
  const apply = $('[data-act="samples-apply"]');
  apply.disabled = !changed || !total || plan.missing.length > 0 || rawBusy;
  apply.innerHTML =
    icon("fit", 15) + (total ? "Apply · re-align " + total : "Apply");
}

// Mark (or unmark) every ticked injection. Ticked new files are dropped.
function sampleMark(remove) {
  const fresh = new Set(sampleAdd.map((f) => f.name));
  const runs = new Set(rawInfo().runs.map((r) => r.name));
  if (!samplePick.size) throw Error("Tick one or more injections first.");
  for (const n of samplePick) {
    if (remove && fresh.has(n) && !runs.has(n))
      sampleAdd = sampleAdd.filter((f) => f.name !== n);
    else if (remove) sampleDrop.add(n);
    else sampleDrop.delete(n);
  }
  samplePick = new Set();
  drawSamples();
}

// Copy of a study without one polarity's alignment and everything derived
// from it. The other polarity and sample metadata for `keepNames` are kept.
function withoutPolarity(project, pol, keepNames) {
  const q = { ...project };
  q.features = Object.fromEntries(
    Object.entries(project.features).filter(([, f]) => f.mode !== pol),
  );
  q.files = (project.files || []).filter((f) => f.mode !== pol);
  q.figures = (project.figures || []).filter((f) => f.mode !== pol);
  for (const k of [
    "raw",
    "ions",
    "sheets",
    "processing",
    "pca",
    "pcaView",
    "statistics",
    "results",
    "saved",
    "insights",
    "matching",
    "matchSettings",
    "matchFiles",
    "ms2Link",
    "siriusRuns",
    "pathways",
    "profiles",
    "areaColumns",
  ])
    if (q[k] && pol in q[k]) {
      q[k] = { ...q[k] };
      delete q[k][pol];
    }
  q.models = { ...project.models, [pol]: [] };
  const keep = new Set(keepNames);
  q.samples = {
    ...project.samples,
    [pol]: Object.fromEntries(
      Object.entries(project.samples?.[pol] || {}).filter(([k]) => keep.has(k)),
    ),
  };
  return q;
}

// Reset the views that point at rows or injections of the old alignment.
function resetRawViews() {
  rawOffset = 0;
  rawSample = 0;
  rawFocus = "";
  rawMode = "All ions";
  clearFilters();
  term = "";
  selected = "";
  resetGrid();
  resetProcessingView();
}

// Clear the polarity entirely and open the processing setup.
async function samplesClear() {
  if (rawBusy) return;
  if (
    !window.confirm(
      "Remove all " +
        rawInfo().runs.length +
        " injections of " +
        mode +
        "? Its aligned features, metadata, figures and results are cleared. The other polarity is unchanged. Save the study first if you may need the current alignment.",
    )
  )
    return;
  p = withoutPolarity(p, mode, []);
  resetRawViews();
  page = "mzmine";
  journal("Removed all injections · " + mode);
  close();
  await render();
  rawDialog();
}

// Re-align with the planned set: cached kept runs plus uploaded files.
async function samplesApply() {
  if (!localLibrary) throw Error("Re-align injections in the local desktop app.");
  if (rawBusy) return;
  const info = rawInfo(),
    plan = samplePlan();
  const total = plan.keep.length + plan.uploads.length;
  if (!total) return samplesClear();
  if (plan.missing.length)
    throw Error("Add the original files for " + plan.missing.join(", ") + ".");
  if (
    !window.confirm(
      "Re-align " +
        total +
        " injections of " +
        mode +
        "? Feature IDs are renumbered. Review notes, figures, processing, PCA and statistics of this polarity are cleared. Sample metadata of kept injections is preserved. Save the study first if you may need the current alignment.",
    )
  )
    return;
  const original = p,
    pol = mode,
    files = plan.uploads,
    names = files.map((f) => f.name);
  const status = $("#raw-status"),
    prog = $("#raw-progress");
  const controls = $$(
    "#modal button:enabled:not([data-tip]),#modal input:enabled",
  );
  const workers = Math.max(1, Math.min(files.length, info.workers || 1));
  rawBusy = true;
  cancelBatch = false;
  let timer;
  try {
    $("#err").textContent = "";
    controls.forEach((e) => (e.disabled = true));
    status.insertAdjacentHTML(
      "beforebegin",
      btn("raw-cancel", "close", "Cancel"),
    );
    prog.hidden = false;
    prog.max = 1;
    prog.value = 0;
    status.textContent = files.length
      ? "Processing " + files.length + " new file(s)…"
      : "Re-aligning the kept injections…";
    const { token } = await api("lcms-start", {
      mode: pol,
      names,
      settings: info.settings,
      workers,
      reuse: plan.keep.length ? { batch: info.batch, keep: plan.keep } : null,
      order: sampleNames().filter((n) => !sampleDrop.has(n)),
    });
    rawToken = token;
    timer = watchRaw(token);
    let next = 0;
    async function worker() {
      while (rawToken === token && !cancelBatch && next < files.length) {
        const i = next++;
        const reply = await fetch("/api/lcms-file", {
          method: "POST",
          headers: {
            "X-Metir": "studio",
            "X-Job": token,
            "X-Injection": String(i),
            "Content-Type": "application/octet-stream",
          },
          body: files[i],
        });
        const answer = await reply.json();
        if (!reply.ok) throw Error(answer.error);
      }
    }
    await Promise.all(Array.from({ length: workers }, () => worker()));
    if (cancelBatch) throw Error("Cancelled");
    status.textContent = "Aligning peaks across injections…";
    const result = await api("lcms-finish", { token });
    rawToken = null;
    if (cancelBatch) throw Error("Cancelled");
    if (p !== original || mode !== pol)
      throw Error("Study changed during processing.");
    const kept = result.raw[pol].runs.map((r) => r.name);
    const base = withoutPolarity(original, pol, kept);
    p = {
      ...base,
      features: { ...base.features, ...result.features },
      raw: { ...base.raw, ...result.raw },
      ions: { ...base.ions, ...result.ions },
      files: [...base.files, ...result.files],
    };
    if (info.simulated) p.raw[pol].simulated = true;
    // A pure removal uploads nothing; keep the original parallel setting.
    if (!p.raw[pol].workers) p.raw[pol].workers = info.workers;
    try {
      // Same study, fewer or other injections: keep the metadata of kept
      // injections together with the sheet's factors and import history.
      const sheet = await api("sheet", {
        action: "initialize",
        names: Object.keys(Object.values(result.features)[0].areas),
        samples: p.samples[pol],
        sheet: original.sheets?.[pol] || null,
      });
      p.samples[pol] = sheet.samples;
      (p.sheets ??= {})[pol] = sheet.sheet;
    } catch (error) {
      p = original;
      throw error;
    }
    resetRawViews();
    page = "mzmine";
    const summary = [
      plan.removed.length && plan.removed.length + " removed",
      plan.replaced.length && plan.replaced.length + " replaced",
      plan.added.length && plan.added.length + " added",
    ]
      .filter(Boolean)
      .join(", ");
    journal("Samples · " + summary + " · " + kept.length + " injections");
    close();
    await render();
    notify(
      kept.length +
        " injections · " +
        Object.keys(result.features).length +
        " aligned features · " +
        pol,
    );
  } catch (error) {
    if (cancelBatch) throw Error("Cancelled. The previous alignment is unchanged.");
    throw error;
  } finally {
    clearInterval(timer);
    if (rawToken) api("lcms-stop", { token: rawToken }).catch(() => {});
    rawToken = null;
    rawBusy = false;
    if ($("#sample-list")) {
      controls.forEach((e) => (e.disabled = false));
      $('[data-act="raw-cancel"]')?.remove();
      status.textContent = "";
      prog.hidden = true;
      drawSamples();
    }
  }
}
