"use strict";

// Global names are resolved when the page is opened. Results and settings are
// scoped by polarity and belong to the project, never to the browser session.
const matching = (() => {
  const forms = {
    POS: ["[M+H]+", "[M+Na]+", "[M+NH4]+", "[M+K]+", "[2M+H]+"],
    NEG: ["[M-H]-", "[M+Cl]-", "[M+HCOO]-", "[M+CH3COO]-", "[2M-H]-"],
  };
  const names = {
    mass: "Accurate mass",
    formula: "Formula",
    isotope: "Isotope pattern",
    adduct: "Ion partners",
    quality: "Blanks & pooled QCs",
    sirius: "SIRIUS",
    ms2: "MS² library",
    retention: "Retention time",
    biology: "Study matrix record",
    human: "HMDB · human occurrence",
    rodent: "Rodent reference",
  };
  const defaults = {
    scope: "All measured ions",
    ppm: 5,
    alpha: 0.05,
    minScore: 75,
    margin: 10,
    hmdbWeight: 4,
    rodentWeight: 6,
    species: "Unspecified",
    rodents: true,
    autoDownload: true,
    rtWindow: 0.08,
    minCorrelation: 0.8,
    rtTolerance: 0.2,
    fragmentDa: 0.02,
    minCosine: 0.8,
    minFragments: 3,
    minBlankRatio: 3,
    maxQcRsd: 30,
    method: "",
    matrix: "",
    requireQC: false,
    autoPin: true,
    preview: true,
    chebi: true,
    gnps: true,
    hmdb: true,
    isotope: true,
    adduct: true,
    sirius: true,
    ms2: true,
    biology: true,
    retention: true,
  };
  const labels = {
    standards: "Standards & occurrence · CSV/TSV",
    mgf: "Measured spectra · MGF",
    msp: "Reference library · MSP",
  };
  const humanFilter = "HMDB candidates";
  const filters = [
    "All ions",
    "Strong",
    "Needs review",
    "Pinned",
    "Unmatched",
    humanFilter,
  ];
  const chunk = 40;
  let current = "",
    alternative = 0,
    offset = 0,
    query = "",
    filter = "All ions",
    prior = null,
    groups = [],
    index = new Map();
  const result = () => p.matching?.[mode];
  // Release references to the previous study, including large library results.
  function reset() {
    prior = driverRun = null;
    groups = [];
    index.clear();
    focus();
  }
  // Large isomer lists share identical evidence by index within this run.
  const sections = (r, row) =>
    row?.evidence || r.rows[row?.evidenceOf]?.evidence;
  const options = () => ({
    ...defaults,
    adducts: forms[mode],
    ...p.matchSettings?.[mode],
  });
  // Read only the visible choice from the existing result index. The guide
  // follows the saved decision even after Settings changes for the next run.
  function reviewContext() {
    const r = result(),
      rows = r === prior && r ? index.get(current) : null;
    const row = rows?.[alternative] || rows?.[0];
    return {
      r,
      row,
      names,
      options: options(),
      feature: rows && p.features[current],
      evidence: row && sections(r, row),
    };
  }
  const pins = (f) => f.reference && f.reference.method !== "auto";
  const protectedIon = (f) =>
    pins(f) ||
    f.choice != null ||
    f.matchLocked ||
    ["Exclude", "Hold"].includes(f.status);
  const number = (n) => Number(n).toLocaleString("en-US");
  const buttonSettings = () => btn("match-settings", "settings", "Settings");
  const buttons = () =>
    buttonSettings() + btn("match-run", "search", "Auto-match", "accent");

  function clearAuto(f) {
    if (f.reference?.method === "auto") delete f.reference;
    delete f.matchPreview;
  }
  function unpin(f) {
    delete f.reference;
    delete f.matchPreview;
    f.matchLocked = true;
  }
  // An upstream edit can invalidate support for every ion in this polarity.
  // A refit only retires the previous statistical selection and its labels.
  function invalidate(project, pol, refit = false) {
    delete project.matching?.[pol];
    for (const f of Object.values(project.features)) {
      if (f.mode !== pol) continue;
      if (!refit || f.reference?.effect) {
        if (f.reference?.method === "auto") delete f.reference;
      }
      if (!refit || f.matchPreview?.effect) delete f.matchPreview;
    }
  }
  function focus(f) {
    current = f?.key || "";
    alternative = offset = 0;
    if (current) prior = null;
    query = "";
    filter = filters[0];
  }
  function assignment(r, row, method) {
    const ref = r.refs[row.ref];
    return {
      id: ref.id,
      source: ref.source,
      method,
      name: ref.name,
      smiles: ref.smiles,
      formula: ref.formula,
      inchikey: ref.key,
      adduct: row.adduct,
      ppm: row.ppm,
      release: ref.source === "ChEBI" ? r.release : undefined,
      sources: row.sources,
      score: row.score,
      version: r.version,
      effect: r.screen?.term,
      accession: sections(r, row).ms2.accession,
      at: r.at,
    };
  }

  // Send only the active study measurements and inputs, avoiding serialized
  // notebook images, graphics, older reports, saved matches and other modes.
  function payload(effect, scope) {
    const features = {},
      proc = activeData(),
      targets = [];
    const retained = new Set(
      proc?.metrics.filter((x) => x.retained).map((x) => String(x.id)),
    );
    for (const f of all()) {
      const {
        id,
        key,
        mode,
        aligned,
        mz,
        rt,
        areas,
        status,
        apex,
        trace,
        candidates,
        ranking,
        canopus,
        spectra,
        fragment,
        effects,
      } = f;
      features[key] = {
        id,
        key,
        mode,
        aligned,
        mz,
        rt,
        areas,
        status,
        apex,
        trace,
        candidates,
        ranking,
        canopus,
        spectra,
        fragment,
        effects: effect ? effects : {},
      };
      if (
        mz > 0 &&
        (scope === "Current ion"
          ? key === selected
          : scope === "Selected for MS²"
            ? f.target
            : scope === "Retained"
              ? retained.has(String(id))
              : true)
      )
        targets.push(key);
    }
    return {
      features,
      targets,
      samples: { [mode]: p.samples[mode] },
      models: { [mode]: effect ? p.models[mode] : [] },
      processing: proc
        ? {
            [mode]: {
              metrics: proc.metrics,
              settings: proc.settings,
              samples: proc.samples,
              matrix: effect ? proc.matrix : undefined,
            },
          }
        : {},
    };
  }
  // Do not touch the live study until a complete, uncancelled job returns.
  async function run(effect = "") {
    const before = p,
      pol = mode,
      o = options(),
      project = payload(effect, o.scope);
    if (!effect && !project.targets.length)
      throw Error(
        "No measured ions in this scope. Choose another scope in Settings.",
      );
    const files = p.matchFiles?.[mode] || {};
    const settings = { ...o, term: effect };
    settings.autoDownload = Boolean(!p.demo && !hosted && o.autoDownload);
    for (const [k, v] of Object.entries(files)) settings[k] = v.text;
    const r = await background(
      "match",
      { project, mode, settings },
      effect
        ? "ASCA+ · " + effect + " · feature tests and matching"
        : "Auto-match · " + o.scope,
    );
    if (p !== before || mode !== pol) return;
    r.at = new Date().toISOString();
    r.files = Object.fromEntries(
      Object.entries(files).map(([k, v]) => [k, v.name]),
    );
    let count = 0,
      shown = 0,
      protectedCount = 0;
    const hits = r.rows.filter((x) => x.rank === 1);
    // Refresh only the requested scope. Manual pins and explicit unpins
    // survive reruns and saved versions. Review-only never replaces pins.
    for (const key of [...r.unmatched, ...hits.map((x) => x.key)]) {
      const f = p.features[key];
      if (protectedIon(f)) {
        protectedCount++;
        continue;
      }
      if (o.autoPin) clearAuto(f);
      else delete f.matchPreview;
    }
    for (const row of hits) {
      const f = p.features[row.key];
      if (protectedIon(f)) continue;
      if (o.autoPin && row.eligible) {
        f.reference = assignment(r, row, "auto");
        count++;
      } else if (o.preview && row.preview && !f.reference && !compound(f)) {
        f.matchPreview = assignment(r, row, "preview");
        shown++;
      }
    }
    (p.matching ??= {})[mode] = r;
    focus();
    const message = `${number(r.matched)} of ${number(r.scanned)} ions matched · ${count} auto-pinned · ${shown} provisional${protectedCount ? " · " + protectedCount + " protected" : ""}${r.warnings?.length ? " · Check missing libraries" : ""}`;
    journal(
      "Auto-match " +
        mode +
        " · " +
        (effect ? effect + " · feature q ≤ " + o.alpha : o.scope) +
        " · " +
        message,
    );
    await render();
    notify(message);
  }

  function asca(m, data) {
    const r = result(),
      s = r?.screen?.term === term ? r.screen : null,
      o = options();
    const ready = m
      ? m.testable !== false && m.q != null && m.design
      : data.some((f) => f.effects[term]?.q != null);
    const human =
      r?.sources?.hmdb && r.hmdbMatched != null
        ? ` · ${number(r.hmdbMatched)} with HMDB candidates`
        : "";
    const summary = s
      ? `${number(s.keys.length)} of ${number(Object.keys(s.tests).length)} features at q ≤ ${s.alpha} · ${number(r.matched)} matched${human} · ${s.keys.filter((k) => p.features[k]?.reference).length} pinned · ${s.keys.filter((k) => p.features[k]?.matchPreview).length} provisional (?)`
      : ready
        ? `Test individual features for ${term} and search only those with BH q ≤ ${o.alpha}.`
        : "Fit a testable model or import feature_q to enable this search.";
    return `<div class="am-asca row wrap"><div class="space"><strong>Significant features</strong><div class="small">${esc(summary)}</div>${s && !s.keys.length && s.permutations && !s.exact ? '<div class="small">No discoveries. More permutations can improve p-value resolution.</div>' : ""}${s && r.warnings?.length ? '<div class="warn">' + esc(r.warnings.join(" ")) + "</div>" : ""}</div>
      ${s ? btn("go-search", "search", "Review matches") : ""}${buttonSettings()}
      <button class="accent" data-act="match-asca" ${ready ? "" : "disabled"}>${icon("search")}Match significant</button></div>`;
  }
  // Filter the contributor list without recalculating the model or the
  // denominator of any percentage. The full ranked list stays one click away.
  let driverRun = null,
    driverTerm = "",
    driverFilter = "All";
  function contributors(data) {
    const r = result(),
      s = r?.screen?.term === term ? r.screen : null;
    if (!r) return { rows: data, tools: "" };
    if (driverRun !== r || driverTerm !== term) {
      driverRun = r;
      driverTerm = term;
      driverFilter = "All";
    }
    const sig = s ? new Set(s.keys) : null;
    const named = data.filter(
      (f) => display(f) !== "Unassigned" && (!sig || sig.has(f.key)),
    );
    const lists = { All: data };
    if (sig) lists.Significant = data.filter((f) => sig.has(f.key));
    lists.Named = named;
    if (!lists[driverFilter]?.length) driverFilter = "All";
    const tools = `<div class="row wrap am-driver-filters">${Object.entries(
      lists,
    )
      .map(
        ([k, rows]) =>
          `<button data-act="match-list-${k}" aria-pressed="${driverFilter === k}" ${rows.length ? "" : "disabled"}>${k} · ${rows.length}</button>`,
      )
      .join("")}</div>`;
    return { rows: lists[driverFilter], tools };
  }
  function setDriverFilter(value) {
    driverFilter = value;
    return render();
  }
  function qLabel(f) {
    const s = result()?.screen,
      q = s?.tests[f.key]?.q;
    return s?.term === term && q != null
      ? `<small class="am-q ${q <= s.alpha ? "mint" : ""}">feature q ${esc(numberQ(q))}</small>`
      : "";
  }
  function layout() {
    const r = result(),
      o = options(),
      fileNames = Object.values(p.matchFiles?.[mode] || {}).map((f) => f.name);
    const where =
      o.scope === "Current ion"
        ? "Current ion · #" + (p.features[selected]?.id || "none")
        : o.scope;
    const status = `<div class="am-status row wrap"><strong>${r ? "Next run · " : ""}${esc(where)}</strong><span>±${esc(o.ppm)} ppm</span><span>${o.adducts.length} ion forms</span><span>${o.autoPin ? "Auto-pin ≥ " + esc(o.minScore) : "Review only"}</span><b class="space"></b><span id="am-sources"></span></div>`;
    const attached = fileNames.length
      ? `<div class="small am-attached">Attached · ${esc(fileNames.join(" · "))}</div>`
      : "";
    if (!r)
      return (
        status +
        attached +
        `<section class="am-start"><div class="over">LOCAL IDENTIFICATION</div><h2>From measured ions to ranked molecules</h2>
      <p>Run Auto-match to compare the active polarity with your libraries. Strong, distinct candidates can be pinned automatically. A question mark flags an unconfirmed lead. Ambiguous ions keep their IDs.</p>
      <div class="am-steps"><div><strong>01 &nbsp; Find structures</strong><p>Search ChEBI, GNPS and human HMDB records by mass. Rat and mouse studies include human candidates by default.</p></div>
      <div><strong>02 &nbsp; Weigh the evidence</strong><p>Compare fragments, isotope patterns, ion partners and retention times. Check blanks and QC variation.</p></div>
      <div><strong>03 &nbsp; Review decisions</strong><p>Inspect every score and structure. Manual pins take priority across figures and tables.</p></div></div>
      <div class="row wrap">${btn("import", "plus", "Import evidence")}<span class="small">SIRIUS, CANOPUS or spectral hits · Add standards and libraries in Settings</span></div></section>`
      );
    const s = r.screen;
    const scope = s
      ? `${s.term} · ${s.keys.length} of ${Object.keys(s.tests).length} at feature q ≤ ${s.alpha}`
      : r.settings.scope;
    return (
      status +
      attached +
      (r.warnings?.length
        ? `<p class="warn">${esc(r.warnings.join(" "))}</p>`
        : "") +
      `<section class="am-results">
      <div class="bar row wrap"><h3>${esc(scope)}</h3><span class="small">${number(r.matched)} / ${number(r.scanned)} matched</span><b class="space"></b>
      ${r.sources?.hmdb ? '<button id="am-human" aria-pressed="false" title="Show features with at least one candidate from the HMDB index"></button>' : ""}
      <button id="am-info">Run details</button><button id="am-csv">${icon("download")}Evidence CSV</button></div>
      <div class="am-filter row wrap"><input id="am-find" class="space" type="search" aria-label="Filter matches" placeholder="Feature, name, formula, database ID or InChIKey">${sel("am-filter", filters, filter)}<span id="am-page" class="small"></span>
      <button id="am-prev" aria-label="Previous results">${icon("left")}</button><button id="am-next" aria-label="Next results">${icon("right")}</button></div>
      <div class="am-split"><div id="am-list"></div><div id="am-detail"></div></div>
      <div class="small am-foot">? means a provisional lead. Scores measure support under your settings. No score confirms an identity.</div></section>`
    );
  }
  // Index once per result. Render a small page and draw only one RDKit
  // structure, even when thousands of features and alternatives are stored.
  function prepare(r) {
    if (prior === r) return;
    prior = r;
    index = new Map();
    groups = [];
    for (const row of r.rows) {
      if (!index.has(row.key)) index.set(row.key, []);
      index.get(row.key).push(row);
    }
    for (const key of r.unmatched) index.set(key, []);
    for (const [key, rows] of index) {
      const f = p.features[key];
      if (!f) continue;
      const text = [
        f.id,
        key,
        ...rows.map((row) => {
          const ref = r.refs[row.ref];
          return [
            ref.name,
            ref.formula,
            ref.key,
            ...Object.values(row.sources),
            ...(ref.hmdb || []),
          ].join(" ");
        }),
      ]
        .join(" ")
        .toLowerCase();
      // Only direct hits from the mass index count here. A ChEBI link alone
      // earns separate partial credit and remains visible in the evidence.
      const human = rows.findIndex((row) => row.sources.HMDB);
      groups.push({ key, f, rows, text, human });
    }
    query = "";
    filter = filters[0];
    offset =
      Math.floor(
        Math.max(
          0,
          groups.findIndex((g) => g.key === current),
        ) / chunk,
      ) * chunk;
  }
  function refresh() {
    if (!$("#am-list")) return;
    const r = result();
    prepare(r);
    const visible = groups.filter(
      ({ f, rows, text, human }) =>
        (query.startsWith("#")
          ? String(f.id).toLowerCase() === query.slice(1)
          : text.includes(query)) &&
        (filter === filters[0] ||
          (filter === humanFilter && human >= 0) ||
          (filter === "Pinned" && f.reference) ||
          (filter === "Unmatched" && !rows.length) ||
          (filter === "Strong" && rows[0]?.eligible) ||
          (filter === "Needs review" && rows.length && !f.reference)),
    );
    if (offset >= visible.length) offset = 0;
    const slice = visible.slice(offset, offset + chunk);
    const human = $("#am-human");
    if (human)
      human.setAttribute("aria-pressed", String(filter === humanFilter));
    if (!slice.some((x) => x.key === current)) {
      current = slice[0]?.key;
      alternative = filter === humanFilter && slice.length ? slice[0].human : 0;
    }
    $("#am-page").textContent = visible.length
      ? `${offset + 1}–${offset + slice.length} of ${number(visible.length)}`
      : "0 ions";
    $("#am-prev").disabled = offset === 0;
    $("#am-next").disabled = offset + chunk >= visible.length;
    $("#am-list").innerHTML =
      slice
        .map(({ key, f, rows, human }) => {
          // Show the actual HMDB preview and its original rank. Filtering
          // cannot change the winner, its score, or an earlier manual pin.
          const preview = filter === humanFilter;
          const top = rows[preview ? human : 0];
          const pin = preview ? null : f.reference;
          const name =
            pin?.name || (top ? r.refs[top.ref].name : "No mass match");
          const state = preview
            ? `HMDB rank ${top.rank} of ${rows.length}`
            : pin
              ? pin.method === "auto"
                ? "Auto-pin"
                : "Manual"
              : f.matchLocked
                ? "Unpinned"
                : top?.band || "Unmatched";
          return `<button data-am-key="${esc(key)}" aria-pressed="${current === key}" title="${esc(name)}">
        <span><strong>${esc(name)}</strong><small>#${esc(f.id)} · ${esc(state)}${!preview && rows.length > 1 ? " · " + rows.length + " candidates" : ""}</small></span>
        <b class="${top?.eligible && !f.reference ? "mint" : ""}">${pin ? fmt(pin.score, 1) : top ? fmt(top.score, 1) : " "}</b></button>`;
        })
        .join("") ||
      `<div class="pad">${r.scanned ? "No ions in this filter." : "No features passed this threshold. No assignments were changed."}</div>`;
    for (const node of $$("[data-am-key]"))
      node.onclick = () => {
        current = node.dataset.amKey;
        alternative =
          filter === humanFilter
            ? slice.find((g) => g.key === current).human
            : 0;
        for (const item of $$("[data-am-key]"))
          item.setAttribute("aria-pressed", String(item === node));
        detail();
      };
    detail();
  }
  function links(row, ref) {
    const link = (name, url, id) =>
      id
        ? `<a target="_blank" rel="noopener noreferrer" href="${url}${encodeURIComponent(id)}">${esc(name)} ↗</a>`
        : "";
    const ids = [
      ...new Set([row.sources.HMDB, ...(ref.hmdb || [])].filter(Boolean)),
    ];
    const gnps =
      (sections(result(), row).ms2.database === "GNPS" &&
        sections(result(), row).ms2.accession) ||
      row.sources.GNPS;
    return [
      link("ChEBI", "https://www.ebi.ac.uk/chebi/CHEBI:", row.sources.ChEBI),
      ...ids.map((id) => link(id, "https://hmdb.ca/metabolites/", id)),
      ...(ref.rodent || [])
        .slice(0, 3)
        .filter((hit) => /^https:\/\//i.test(hit.url))
        .map(
          (hit) =>
            `<a target="_blank" rel="noopener noreferrer" href="${esc(hit.url)}">${esc(hit.accession)} ↗</a>`,
        ),
      link(
        "GNPS",
        "https://gnps.ucsd.edu/ProteoSAFe/gnpslibraryspectrum.jsp?SpectrumID=",
        gnps,
      ),
      link("KEGG", "https://www.kegg.jp/entry/", ref.kegg),
      link("PubChem", "https://pubchem.ncbi.nlm.nih.gov/#query=", ref.key),
    ].join(" ");
  }
  function detail() {
    const panel = $("#am-detail"),
      r = result(),
      f = p.features[current],
      rows = index.get(current);
    panel.scrollTop = 0;
    if (!f || !rows) {
      panel.innerHTML = "";
      return;
    }
    const row = rows[alternative] || rows[0],
      ref = row && r.refs[row.ref],
      q = r.screen?.tests[current]?.q;
    const pinned =
      row &&
      f.reference?.inchikey === row.ref &&
      f.reference.adduct === row.adduct;
    const controls = `<div class="row wrap am-actions">
      ${row ? `<button class="soft" id="am-pin">${pinned ? "Remove pin" : f.reference ? "Replace pin" : "Pin manually"}</button>` : ""}
      ${f.matchLocked ? '<button id="am-release">Allow auto-pin</button>' : ""}
      <button data-key="${esc(f.key)}">Explore #${esc(f.id)}</button>
      ${f.mz > 0 ? '<button id="am-formula">Predict formula</button>' : ""}</div>`;
    panel.innerHTML =
      `<div class="over">#${esc(f.id)} · m/z ${fmt(f.mz, 5)} · ${fmt(f.rt, 2)} min${q != null ? " · feature q " + esc(numberQ(q)) : ""}</div>` +
      (row
        ? `<label class="am-choice">Ranked candidates<select id="am-alt">${rows.map((x, i) => `<option value="${i}" ${x === row ? "selected" : ""}>${i + 1}. ${fmt(x.score, 1)} · ${esc(r.refs[x.ref].name)} · ${esc(x.adduct)}</option>`).join("")}</select></label>
       <div class="am-molecule"><div><h2>${esc(ref.name)}</h2><strong>${esc(ref.formula)} · ${esc(row.adduct)}</strong>
       <div class="small">${esc(Object.keys(row.sources).join(" · "))}</div>
       <div class="row wrap links">${links(row, ref)}</div></div>
       ${ref.smiles ? '<img id="am-draw" alt="Molecular structure" style="visibility:hidden">' : '<span class="small">No drawing available</span>'}</div>
       <div class="small mono">${esc(row.ref)}</div>${controls}
       <div class="am-verdict"><strong>${fmt(row.score, 1)} / 100 · ${esc(row.band)}${row.gap != null && row.rank === 1 ? " · lead " + fmt(row.gap, 1) : ""}</strong>
       <div>${esc(row.reason)}</div>${protectedIon(f) ? "<div>Manual selection, hold or exclusion protected.</div>" : ""}</div>
       ${Object.entries(sections(r, row))
         .map(
           ([k, e]) =>
             `<div class="am-check" data-check="${esc(k)}" data-state="${esc(e.status)}"><div class="row"><strong>${esc(names[k])}</strong><button type="button" class="help-criterion" data-explain="${esc(k)}" aria-label="Explain ${esc(names[k])}" title="Explain this evidence">?</button><span class="space">${esc(e.status)}</span><b>${e.points > 0 ? "+" : ""}${fmt(e.points, 1)}</b></div>${esc(e.detail)}</div>`,
         )
         .join("")}`
        : `<h3>${f.mz > 0 ? "No candidate inside the mass window" : "Missing precursor m/z"}</h3><p>Check ion form, polarity and available libraries. A formula search cannot assign a structure.</p>${controls}`);
    const img = $("#am-draw");
    if (img)
      img.onload = () => {
        img.style.visibility = "visible";
      };
    if (img)
      api("draw", { smiles: ref.smiles })
        .then((out) => {
          if (img.isConnected && out.svg)
            img.src =
              "data:image/svg+xml;charset=utf-8," + encodeURIComponent(out.svg);
        })
        .catch(fail);
    if ($("#am-alt"))
      $("#am-alt").onchange = (e) => {
        alternative = Number(e.target.value);
        detail();
      };
    if ($("#am-formula"))
      $("#am-formula").onclick = () => formulas(f).catch(fail);
    if ($("#am-pin"))
      $("#am-pin").onclick = () => {
        if (pinned) unpin(f);
        else {
          delete f.matchLocked;
          delete f.matchPreview;
          f.reference = assignment(r, row, "manual");
        }
        journal(
          (pinned ? "Removed" : "Pinned") +
            " hypothesis · " +
            f.key +
            " · " +
            ref.name,
        );
        refresh();
      };
    if ($("#am-release"))
      $("#am-release").onclick = () => {
        delete f.matchLocked;
        journal("Review · allow auto-pin · " + f.key);
        refresh();
      };
  }
  async function formulas(f) {
    const settings = { ...options(), key: f.key };
    const out = await background(
      "formulas",
      { mode, settings, project: payload("", "Current ion") },
      "Predict formulas",
    );
    overlay(
      "Possible formulas · #" + f.id,
      `<p>Neutral CHNOPS only. C 1–60, N 0–10, O 0–20, P and S 0–3. Showing ${out.rows.length} of ${out.count} by isotope support and absolute mass error. Formulas do not establish structures.</p>
     <table><thead><tr><th>Formula</th><th>Ion</th><th>ppm</th><th>DBE</th><th>Isotopes</th></tr></thead><tbody>${out.rows.map((x) => `<tr><td>${esc(x.formula)}</td><td>${esc(x.adduct)}</td><td>${fmt(x.ppm, 3)}</td><td>${x.dbe}</td><td title="${esc(x.detail)}">${esc(x.isotope)}</td></tr>`).join("")}</tbody></table>`,
      true,
    );
  }
  function audit(r) {
    const s = r.screen;
    const header = [
      "feature_key",
      "feature_id",
      "effect",
      "feature_p",
      "feature_bh_q",
      "rank",
      "score",
      "band",
      "gap",
      "eligible",
      "decision_basis",
      "name",
      "formula",
      "full_inchikey",
      "databases",
      "hmdb_crossrefs",
      "rodent_studies",
      "adduct",
      "mz",
      "expected_mz",
      "ppm",
      "cosine",
      "matched_fragments",
      "spectrum_accession",
      ...Object.keys(featureAssignment()),
      ...Object.keys(names).flatMap((k) => [
        k + "_status",
        k + "_points",
        k + "_detail",
      ]),
    ];
    const rows = [header];
    function append(key, row) {
      const ref = row && r.refs[row.ref],
        test = s?.tests[key],
        ms = sections(r, row)?.ms2;
      rows.push([
        key,
        p.features[key]?.id,
        s?.term,
        test?.p,
        test?.q,
        row?.rank,
        row?.score,
        row?.band,
        row?.gap,
        row?.eligible,
        row?.reason ||
          (s && !s.keys.includes(key) ? "Outside screen" : "Unmatched"),
        ref?.name,
        ref?.formula,
        row?.ref,
        row && JSON.stringify(row.sources),
        ref?.hmdb?.join("|"),
        ref?.rodent?.map((x) => x.accession).join("|"),
        row?.adduct,
        p.features[key]?.mz,
        row?.theory,
        row?.ppm,
        ms?.cosine,
        ms?.matchedPeaks,
        ms?.accession,
        ...Object.values(featureAssignment(p.features[key])),
        ...Object.keys(names).flatMap((k) => {
          const e = sections(r, row)?.[k];
          return [e?.status, e?.points, e?.detail];
        }),
      ]);
    }
    for (const row of r.rows) append(row.key, row);
    for (const key of r.unmatched) append(key);
    if (s) {
      const keys = new Set(s.keys);
      for (const key of Object.keys(s.tests)) if (!keys.has(key)) append(key);
    }
    csv("matching", rows);
  }
  function info(r) {
    const { rows, refs, unmatched, screen, ...rest } = r;
    overlay(
      "Run details",
      `<p>${rows.length} hypotheses · ${r.matched} matched · ${unmatched.length} unmatched. CSV includes all feature tests, including nonselected ions. Scores are heuristic and capped at 100.</p><pre class="am-info">${esc(JSON.stringify({ ...rest, screen: screen ? { ...screen, keys: undefined, tests: undefined } : null }, null, 2))}</pre>`,
      true,
    );
  }
  function bind() {
    const o = options(),
      node = $("#am-sources");
    api("match-sources")
      .then((src) => {
        const enabled = [
          o.chebi ? "ChEBI" : "",
          o.gnps && src.gnps ? "GNPS" : "",
          o.hmdb && src.hmdb
            ? `HMDB (${number(src.hmdb.count)})`
            : o.hmdb
              ? "HMDB index missing"
              : "",
          o.rodents ? "Rodents" : "",
        ].filter(Boolean);
        if (node?.isConnected)
          node.textContent =
            (enabled.join(" · ") || "Study evidence only") +
            (!p.demo &&
            !hosted &&
            o.autoDownload &&
            ((o.gnps && !src.gnps) || (o.hmdb && !src.hmdb))
              ? " · First run downloads missing libraries"
              : "");
      })
      .catch(fail);
    if (!result()) return;
    prepare(result());
    const human = $("#am-human");
    if (human) {
      const count =
        result().hmdbMatched ?? groups.filter((g) => g.human >= 0).length;
      human.textContent = `HMDB · ${number(count)} ${count === 1 ? "feature" : "features"}`;
      human.onclick = () => {
        const control = $("#am-filter");
        control.value = filter === humanFilter ? filters[0] : humanFilter;
        control.dispatchEvent(new Event("change"));
      };
    }
    $("#am-filter").value = filter;
    $("#am-find").value = query;
    $("#am-find").oninput = (e) => {
      query = e.target.value.trim().toLowerCase();
      offset = 0;
      refresh();
    };
    $("#am-filter").onchange = (e) => {
      filter = e.target.value;
      alternative =
        filter === humanFilter
          ? Math.max(
              0,
              index.get(current)?.findIndex((row) => row.sources.HMDB) ?? 0,
            )
          : 0;
      offset = 0;
      refresh();
    };
    $("#am-prev").onclick = () => {
      offset -= chunk;
      refresh();
      $("#am-list").scrollTop = 0;
    };
    $("#am-next").onclick = () => {
      offset += chunk;
      refresh();
      $("#am-list").scrollTop = 0;
    };
    $("#am-csv").onclick = () => audit(result());
    $("#am-info").onclick = () => info(result());
    refresh();
  }

  // Large provider libraries live once per desktop. Study-specific evidence
  // stays in the project for reproducible reruns and portable snapshots.
  function sourceLabel(kind, source) {
    if (!source)
      return kind === "gnps"
        ? "No reference library installed"
        : "ChEBI links available · add HMDB records to search by mass";
    return `${source.filename} · ${number(source.count)} ${kind === "gnps" ? "spectra" : "records"} · ${number(source.skipped)} skipped`;
  }
  async function install(kind, file) {
    const text = $("#am-" + kind + "-source"),
      fields = $("#am-config fieldset");
    const settings = { source: kind };
    const before = text.textContent;
    try {
      fields.disabled = true;
      if (file) {
        if (!file.size || file.size > 8 * 1024 ** 3)
          throw Error("Choose a nonempty file up to 8 GiB.");
        text.textContent = "Staging " + file.name + " locally…";
        const response = await fetch("/api/match-upload", {
          method: "POST",
          headers: {
            "X-Metir": "studio",
            "Content-Type": "application/octet-stream",
          },
          body: file,
        });
        const data = await response.json();
        if (!response.ok) throw Error(data.error);
        settings.token = data.token;
        settings.filename = file.name;
      } else {
        settings.download = true;
        settings.preferIndex = true;
      }
      const source = await background(
        "index-library",
        { project: {}, mode, settings },
        "Indexing " + kind.toUpperCase(),
      );
      text.textContent = sourceLabel(kind, source);
      $("#am-opt-" + kind).checked = true;
    } catch (error) {
      text.textContent = before;
      throw error;
    } finally {
      fields.disabled = false;
    }
  }
  async function settings() {
    const before = p,
      pol = mode,
      sources = await api("match-sources");
    if (before !== p || pol !== mode) return;
    const o = options(),
      files = { ...p.matchFiles?.[mode] };
    const scopes = [
      "All measured ions",
      "Selected for MS²",
      ...(activeData() ? ["Retained"] : []),
      "Current ion",
    ];
    const input = (key, title, min, max, step = "any") =>
      `<label>${title}<input data-opt="${key}" id="am-opt-${key}" type="number" step="${step}" min="${min}" max="${max}" required value="${esc(o[key])}"></label>`;
    const slider = (key, title, min, max) =>
      `<div>${input(key, title, min, max, 1)}<input type="range" min="${min}" max="${max}" data-slider="${key}" aria-label="${title} slider" value="${esc(o[key])}"></div>`;
    const check = (key, title) =>
      `<label class="am-tick"><input type="checkbox" data-opt="${key}" id="am-opt-${key}" ${o[key] ? "checked" : ""}>${esc(title)}</label>`;
    const source = (kind, title, accept) => `<div class="am-source row wrap">
      <div class="space">${check(kind, title)}<div class="small" id="am-${kind}-source">${esc(sourceLabel(kind, sources[kind]))}</div></div>
      ${
        hosted
          ? ""
          : `${kind === "gnps" ? '<button type="button" id="am-download">Download GNPS-LIBRARY</button>' : '<button type="button" id="am-hmdb-download">Download HMDB</button>'}
      <button type="button" data-load="${kind}">${sources[kind] ? "Replace" : "Index"} ${kind === "gnps" ? "MGF" : "XML / ZIP / table"}</button><input id="am-file-${kind}" type="file" accept="${accept}" hidden>`
      }</div>`;
    overlay(
      "Auto-match settings · " + mode,
      `<form id="am-config"><fieldset>
      <div class="am-fields">
      <label>Search scope${sel("am-scope", scopes, o.scope)}</label>
      ${input("alpha", "ASCA+ feature BH q", 1e-10, 1)}
      ${input("ppm", "Mass tolerance (ppm)", 0.1, 50)}
      <label>Study species${sel("am-species", ["Unspecified", "Rat", "Mouse", "Human", "Other"], o.species)}</label>
      <label>Specimen<input data-opt="matrix" value="${esc(o.matrix)}" placeholder="e.g. plasma" maxlength="160"></label></div>
      <div class="row wrap am-options"><b>Thresholds</b><button type="button" data-preset="strict">Strict</button><button type="button" data-preset="balanced">Balanced</button><button type="button" data-preset="explore">Exploratory</button></div>
      <div class="am-fields">
      ${slider("minScore", "Pin score / 100", 50, 100)}
      ${slider("margin", "Minimum lead", 1, 50)}
      ${slider("hmdbWeight", "HMDB bonus (max)", 0, 10)}
      ${slider("rodentWeight", "Rodent bonus (max)", 0, 10)}</div>
      <div class="small" id="am-weight-summary" aria-live="polite"></div>
      <div class="row wrap am-options">${check("autoPin", "Auto-pin strong matches")}${check("preview", "Show ? provisional names")}${check("requireQC", "Require both blank and QC data")}</div>
      <p class="small">Match significant always uses the selected ASCA+ effect. A pin also requires verified MS² or a matching authentic standard with corroboration. Ties, conflicts and manual decisions are protected.</p>
      <h3>Ion forms · ${mode}</h3>
      <div class="row wrap am-options">${forms[mode].map((form) => `<label class="am-tick"><input type="checkbox" name="am-form" value="${form}" ${o.adducts.includes(form) ? "checked" : ""}>${form}</label>`).join("")}</div>
      <h3>Reference libraries</h3>
      ${hosted ? "" : check("autoDownload", "Download missing GNPS and HMDB libraries on first use in a real project")}
      <div class="am-source">${check("chebi", "ChEBI 258 · 33,352 neutral entries")}</div>
      <div class="am-source">${check("rodents", "Rodent occurrence · published study annotations")}</div>
      ${source("gnps", "GNPS · spectral library", ".mgf,.txt")}
      ${source("hmdb", "HMDB · human candidates for all species", ".xml,.zip,.csv,.tsv,.txt")}
      <p class="small">HMDB searches human records by mass even for rat and mouse studies. Set its bonus to zero to keep candidates without adding points. No rodent record is required.</p>
      <p class="small">${hosted ? "Install large libraries using the desktop app." : "Both indexes total 39 MB. If unavailable, the original files total about 1.3 GB and take longer to index. METIR keeps a local copy. No study data is sent."} <a target="_blank" rel="noopener noreferrer" href="https://hmdb.ca/about">HMDB 5.0 · Wishart et al.</a> · <a target="_blank" rel="noopener noreferrer" href="https://creativecommons.org/licenses/by-nc/4.0/">CC BY-NC 4.0</a>. Commercial use needs permission. <a target="_blank" rel="noopener noreferrer" href="https://hmdb.ca/downloads">Official files ↗</a></p>
      <details class="am-group"><summary>Evidence steps and tolerances</summary>
       <div class="row wrap am-options">${["isotope", "adduct", "sirius", "ms2", "retention", "biology"].map((k) => check(k, names[k])).join("")}</div>
       <div class="am-fields">
       ${input("rtWindow", "Coelution (min)", 0, 10)}${input("minCorrelation", "Ion correlation", 0, 1)}
       ${input("rtTolerance", "Standard RT ± min", 0.001, 10)}${input("fragmentDa", "Fragment ± Da", 0.0001, 1)}
       ${input("minCosine", "Minimum cosine", 0.1, 1)}${input("minFragments", "Matched fragments", 2, 100, 1)}
       ${input("minBlankRatio", "Min sample / blank", 0, 1e6)}${input("maxQcRsd", "Max QC RSD (%)", 0, 1e6)}
       <label>LC method<input data-opt="method" value="${esc(o.method)}" placeholder="Same method" maxlength="160"></label>
       </div>
       <p class="small">Mass, formula and quality checks always run. Missing measurements earn zero points. LC standards and matrix-specific occurrence must match the study.</p>
      </details>
      <details class="am-group" id="am-evidence"><summary>Study evidence · standards, measured MGF and MSP</summary>
      ${Object.entries(labels)
        .map(
          ([
            k,
            label,
          ]) => `<div class="row wrap am-source"><label class="space">${label}<input type="file" id="am-study-${k}" accept="${k === "standards" ? ".csv,.tsv,.txt" : "." + k}"></label>
      <span class="small" id="am-name-${k}">${esc(files[k]?.name || "")}</span><button type="button" data-remove-file="${k}">Clear</button></div>`,
        )
        .join("")}
      <p class="small">Use full InChIKey, chebi_id or neutral SMILES with rt_min and authentic (yes/no). For occurrence use database, matrix and evidence. MGF requires FEATURE_ID linked to your row ID. Study attachments are saved in the project. Standards up to 4 MiB, spectra up to 16 MiB per file.</p>
      <button id="am-template" type="button">Standards CSV template</button></details>
      <div class="row wrap am-save"><button type="button" id="am-defaults">Restore defaults</button><b class="space"></b><button type="submit" class="accent">Save settings</button></div>
    </fieldset></form>`,
      true,
    );
    if ($("#am-download"))
      $("#am-download").onclick = () => install("gnps").catch(fail);
    if ($("#am-hmdb-download"))
      $("#am-hmdb-download").onclick = () => install("hmdb").catch(fail);
    function syncSliders() {
      for (const field of $$("[data-slider]"))
        field.value = $("#am-opt-" + field.dataset.slider).value;
      const human = Number($("#am-opt-hmdbWeight").value),
        animal = Number($("#am-opt-rodentWeight").value);
      $("#am-weight-summary").textContent =
        `HMDB adds ${human * 0.5} for a ChEBI link, ${human * 0.75} for a full key or ${human} with specimen data. Rodent evidence adds ${animal * 0.5} across species, ${animal * 0.75} for the same species or ${animal} for the same species and specimen. Indirect rodent links earn half credit.`;
    }
    for (const field of $$("[data-slider]")) {
      const target = $("#am-opt-" + field.dataset.slider);
      target.oninput = syncSliders;
      field.oninput = () => {
        target.value = field.value;
        syncSliders();
      };
    }
    syncSliders();
    const presets = {
      strict: [90, 15, 0.01, 3, 0.9, 6],
      balanced: [75, 10, 0.05, 5, 0.8, 3],
      explore: [65, 5, 0.1, 10, 0.7, 3],
    };
    for (const field of $$("[data-preset]"))
      field.onclick = () => {
        const values = presets[field.dataset.preset];
        [
          "minScore",
          "margin",
          "alpha",
          "ppm",
          "minCosine",
          "minFragments",
        ].forEach((key, i) => {
          $("#am-opt-" + key).value = values[i];
        });
        syncSliders();
        $("#am-weight-summary").textContent +=
          ` Preset also sets cosine to ${values[4]} and minimum fragments to ${values[5]}.`;
      };
    for (const node of $$("[data-load]")) {
      const k = node.dataset.load,
        picker = $("#am-file-" + k);
      node.onclick = () => picker.click();
      picker.onchange = () => {
        if (picker.files[0]) install(k, picker.files[0]).catch(fail);
        picker.value = "";
      };
    }
    for (const node of $$("[data-remove-file]"))
      node.onclick = () => {
        const k = node.dataset.removeFile;
        delete files[k];
        $("#am-name-" + k).textContent = "";
        $("#am-study-" + k).value = "";
      };
    $("#am-defaults").onclick = () => {
      for (const field of $$("[data-opt]")) {
        const value = defaults[field.dataset.opt];
        if (field.type === "checkbox") field.checked = value;
        else field.value = value;
      }
      for (const f of $$('[name="am-form"]')) f.checked = true;
      $("#am-scope").value = defaults.scope;
      $("#am-species").value = defaults.species;
      syncSliders();
    };
    $("#am-template").onclick = () =>
      csv("standards", [
        [
          "inchikey",
          "chebi_id",
          "smiles",
          "name",
          "rt_min",
          "authentic",
          "method",
          "matrix",
          "database",
          "evidence",
        ],
      ]);
    $("#am-config").onsubmit = (e) => {
      e.preventDefault();
      saveSettings(files, before, pol).catch(fail);
    };
  }
  async function saveSettings(files, before, pol) {
    const o = {
      scope: $("#am-scope").value,
      species: $("#am-species").value,
      adducts: $$('[name="am-form"]:checked').map((el) => el.value),
    };
    if (!o.adducts.length) throw Error("Select at least one ion form.");
    for (const el of $$("[data-opt]")) {
      o[el.dataset.opt] =
        el.type === "checkbox"
          ? el.checked
          : el.type === "number"
            ? el.valueAsNumber
            : el.value.trim();
    }
    for (const k of Object.keys(labels)) {
      const file = $("#am-study-" + k).files[0];
      if (!file) continue;
      const limit = k === "standards" ? 4 : 16;
      if (!file.size || file.size > limit * 1024 ** 2)
        throw Error(
          labels[k] + " requires a nonempty file up to " + limit + " MiB.",
        );
      files[k] = { name: file.name, text: await file.text() };
    }
    if (before !== p || pol !== mode || !$("#modal").open) return;
    (p.matchSettings ??= {})[mode] = o;
    (p.matchFiles ??= {})[mode] = files;
    journal("Updated auto-match settings · " + mode);
    close();
    await render();
    notify("Settings saved. Run matching to apply them.");
  }
  return {
    reviewContext,
    reset,
    contributors,
    setDriverFilter,
    layout,
    bind,
    buttons,
    run,
    asca,
    qLabel,
    focus,
    refresh,
    unpin,
    clearAuto,
    invalidate,
    settings,
  };
})();
