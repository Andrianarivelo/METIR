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
    sirius: "SIRIUS results",
    ms2: "MS² library",
    ms2query: "MS2Query",
    mist: "MIST fingerprints",
    retention: "Retention time",
    biology: "Study matrix record",
    human: "HMDB · human occurrence",
    rodent: "Rodent reference",
  };
  const defaults = {
    workflow: "combined",
    minExplained: 0.5,
    minSpectralGap: 0.05,
    tierBlankRatio: 5,
    minQcDetection: 75,
    minLipidScore: 0.7,
    minLipidCoverage: 0.3,
    lipidmaps: true,
    msdial: true,
    metlin: true,
    hmdb_ms: true,
    scope: "All measured ions",
    ppm: 5,
    alpha: 0.05,
    nearPercent: 20,
    minScore: 75,
    minConfidence: 0.85,
    margin: 10,
    hmdbWeight: 4,
    rodentWeight: 6,
    ms2queryWeight: 24,
    minQueryScore: 0.7,
    ms2queryTopK: 3,
    mistWeight: 24,
    minMistScore: 0.8,
    mistMargin: 0.05,
    mistInstrument: "Unknown",
    mistMinPeaks: 3,
    mistFragmentPpm: 20,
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
    pinPolicy: "strong",
    preview: true,
    chebi: true,
    gnps: true,
    extended: true,
    hmdb: true,
    isotope: true,
    adduct: true,
    sirius: true,
    ms2: true,
    ms2query: true,
    biology: true,
    retention: true,
  };
  const labels = {
    standards: "Standards & occurrence · CSV/TSV",
    mgf: "Measured spectra · MGF",
    msp: "Reference library · MSP",
  };
  const humanFilter = "HMDB candidates";
  const pinPolicies = {
    strong: ["Strong only", "Pin only Good leaders that pass every check."],
    shared: [
      "MS² supported",
      "Also pin a shared name, such as phenylalanine, when only stereochemistry is unresolved.",
    ],
    review: [
      "Ambiguous review",
      "Include shared names and show competing leads as ? A / B for review. No exact pin for a tie.",
    ],
  };
  const policyName = (o) =>
    (pinPolicies[o?.pinPolicy] || pinPolicies.strong)[0];
  const modelFilters = {
    "MS2Query support": "ms2query",
    "MIST support": "mist",
    "Verified MS²": "ms2",
  };
  const { filters, checks: sections } = matchReview;
  let overviewOpen = false,
    tests = [],
    activeTest = null;
  const chunk = 40;
  // Only selection keys persist between pages. Rebuild the eligible set from
  // the full filtered list so a hidden feature can never be pinned by mistake.
  const selectedLeads = new Set(),
    selectable = new Map();
  const leaderFilters = ["Strong leaders", "Average leaders"];
  const levels = [
    "Standard supported",
    "Putative structure",
    "Putative class",
    "Unresolved",
    "Unknown",
  ];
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
    prior = driverRun = activeTest = null;
    tests = [];
    groups = [];
    index.clear();
    focus();
  }
  // Upgrade defaults for future runs. Saved reviews keep their own rules.
  function options() {
    const saved = p.matchSettings?.[mode] || {};
    const next = { ...defaults, adducts: forms[mode], ...saved, mist: true };
    if (saved.mistMargin == null && [0, 8].includes(saved.mistWeight))
      next.mistWeight = defaults.mistWeight;
    return next;
  }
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
      overviewOpen,
      advice: rows && matchReview.advice(r, rows, row, p.features[current]),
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
    selectedLeads.clear();
    selectable.clear();
    overviewOpen = false;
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
      score: isOdds(r) && !judged(row) ? null : row.score,
      version: r.version,
      workflow: r.settings.workflow || "combined",
      priority: row.priority,
      annotationBasis: row.annotationBasis,
      confidence: matchReview.confidence(r, row),
      effect: r.screen?.term,
      accession: sections(r, row).ms2.accession,
      at: r.at,
    };
  }

  // Never copy the top candidate's full key, accession or stereospecific
  // structure into a less specific label. Manual pins still use assignment().
  function groupLabel(r, row) {
    const text = row.pinLabel;
    return {
      ...text,
      method: text.kind === "shared" ? "auto" : "preview",
      source:
        text.kind !== "shared"
          ? "MS² alternatives"
          : isOdds(r)
            ? "Open-world odds shared name"
            : "MS² shared name",
      annotationBasis: row.annotationBasis,
      adduct: row.adduct,
      ppm: row.ppm,
      score: row.score,
      confidence: row.confidence,
      workflow: r.settings.workflow,
      version: r.version,
      effect: r.screen?.term,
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
        siriusFormula,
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
        siriusFormula,
        ranking,
        canopus,
        spectra,
        fragment,
        effects: effect ? effects : {},
        // A pinned lower rank remains inspectable in a compact review. The
        // scorer uses this pair only after every decision has been made.
        reference: f.reference && {
          inchikey: f.reference.inchikey,
          adduct: f.reference.adduct,
        },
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
  async function run(effect = "", reviewAll = false, linked = null) {
    const before = p,
      pol = mode,
      o = linked
        ? { ...options(), ...linked.options, scope: linked.scope }
        : options(),
      project = payload(effect, o.scope);
    if (linked && !effect) project.targets = linked.keys;
    if (!effect && !reviewAll && !project.targets.length)
      throw Error(
        "No measured ions in this scope. Choose another scope in Settings.",
      );
    const files = p.matchFiles?.[mode] || {};
    const settings = { ...o, term: effect, reviewAll };
    // Keep the user's Combined toggles in the project when Classic overrides them.
    delete settings.combinedToggles;
    delete settings.combinedPolicy;
    delete settings.oddsPolicy;
    if (reviewAll)
      Object.assign(settings, {
        scope: "All features · review only",
        autoPin: false,
        preview: false,
      });
    settings.autoDownload = Boolean(!p.demo && !hosted && o.autoDownload);
    settings.runModels = Boolean(
      !hosted && localLibrary && (!p.demo || linked),
    );
    for (const [k, v] of Object.entries(files)) settings[k] = v.text;
    const r = await background(
      "match",
      { project, mode, settings },
      reviewAll
        ? "Review all features · " + (effect || mode)
        : effect
          ? "ASCA+ · " + effect + " · feature tests and matching"
          : "Auto-match · " + o.scope,
    );
    if (p !== before || mode !== pol) return;
    if (linked) page = "search";
    r.at = new Date().toISOString();
    r.files = Object.fromEntries(
      Object.entries(files).map(([k, v]) => [k, v.name]),
    );
    let count = 0,
      shared = 0,
      ambiguous = 0,
      shown = 0,
      protectedCount = 0;
    const hits = r.rows.filter((x) => x.rank === 1);
    // Refresh only the requested scope. Manual pins and explicit unpins
    // survive reruns and saved versions. Review-only never replaces pins.
    if (!reviewAll) {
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
        } else if (o.autoPin && row.pinLabel?.kind === "shared") {
          f.reference = groupLabel(r, row);
          shared++;
        } else if (
          o.autoPin &&
          row.pinLabel?.kind === "review" &&
          !compound(f)
        ) {
          f.matchPreview = groupLabel(r, row);
          ambiguous++;
        } else if (o.preview && row.preview && !f.reference && !compound(f)) {
          f.matchPreview = assignment(r, row, "preview");
          shown++;
        }
      }
    }
    (p.matching ??= {})[mode] = r;
    focus();
    const message = `${number(r.matched)} of ${number(r.scanned)} ions matched · ${count} strong pins${shared ? " · " + shared + " shared pins" : ""}${ambiguous ? " · " + ambiguous + " ambiguous" : ""} · ${shown} provisional${protectedCount ? " · " + protectedCount + " protected" : ""}${r.warnings?.length ? " · Review search notes" : ""}`;
    journal(
      "Auto-match " +
        mode +
        " · " +
        workflowName(r.settings) +
        (r.settings.autoPin ? " · " + policyName(r.settings) : "") +
        " · " +
        (reviewAll
          ? "Review all " + effect
          : effect
            ? effect + " · feature q ≤ " + o.alpha
            : o.scope) +
        " · " +
        message,
    );
    if (reviewAll) page = "search";
    await render();
    notify(
      reviewAll
        ? number(r.matched) +
            " of " +
            number(r.scanned) +
            " matched · Current assignments preserved"
        : message,
    );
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
      ? `${number(s.keys.length)} of ${number(Object.keys(s.tests).length)} features at q ≤ ${s.alpha} · ${number(s.nearKeys?.length || 0)} near · ${number(r.matched)} matched in run${human} · ${s.keys.filter((k) => p.features[k]?.reference).length} pinned · ${s.keys.filter((k) => p.features[k]?.matchPreview).length} provisional (?)`
      : ready
        ? `Test individual features for ${term} and search only those with BH q ≤ ${o.alpha}.`
        : "Fit a testable model or import feature_q to enable this search.";
    return `<div class="am-asca row wrap"><div class="space"><strong>Significant features</strong><div class="small">${esc(summary)}</div>${s && !s.keys.length && s.permutations && !s.exact ? '<div class="small">No discoveries. More permutations can improve p-value resolution.</div>' : ""}${s && r.warnings?.length ? '<div class="warn">' + esc(r.warnings.join(" ")) + "</div>" : ""}</div>
      ${s ? btn("go-search", "search", "Review matches") : ""}${buttonSettings()}
      <button data-act="match-review-all" ${ready ? "" : "disabled"} title="Search every feature for this effect and preserve all current assignments">Review all</button>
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
      ? `<small class="am-q ${q <= s.alpha ? "mint" : q <= s.nearLimit ? "am-near" : ""}">feature q ${esc(numberQ(q))}${q > s.alpha && q <= s.nearLimit ? " · Near significance" : ""}</small>`
      : "";
  }
  // Open-world odds stores a chance. Every other workflow stores points.
  const isOdds = (r) => r?.settings?.workflow === "odds";
  // Without a usable spectrum no candidate is judged and `leader` is missing.
  const judged = (row) => row.odds?.leader != null;
  const scoreText = (r, row) =>
    !isOdds(r)
      ? fmt(row.score, 1)
      : judged(row)
        ? row.score < 0.1
          ? "<0.1%"
          : fmt(row.score, 1) + "%"
        : "Not judged";
  // Print a limit exactly. Rounding 0.855 to 86% would state another rule.
  const limitText = (value) => Number((value * 100).toPrecision(4)) + "%";
  const counted = (n, one, many = one + "s") => `${number(n)} ${n === 1 ? one : many}`;
  const workflowName = (o) =>
    o?.workflow === "odds"
      ? "Open-world odds"
      : o?.workflow === "tiers"
        ? "Evidence tiers"
        : o?.workflow === "classic"
          ? "Classic database workflow"
          : !o?.workflow || o.workflow === "combined"
            ? "Combined evidence"
            : "Workflow from a newer version";
  const atlasKey = () => "msdial_" + mode.toLowerCase();
  function layout() {
    const r = result(),
      o = options(),
      fileNames = Object.values(p.matchFiles?.[mode] || {}).map((f) => f.name);
    const where =
      o.scope === "Current ion"
        ? "Current ion · #" + (p.features[selected]?.id || "none")
        : o.scope;
    const status = `<div class="am-status row wrap"><strong>${r ? "Next run · " : ""}${workflowName(o)}</strong><span>${esc(where)}</span><span>±${esc(o.ppm)} ppm</span><span>${o.adducts.length} ion forms</span><span>${o.autoPin ? policyName(o) + " · Auto-pin ≥ " + esc(o.workflow === "odds" ? limitText(o.minConfidence) : o.minScore) : "Review only"}</span><b class="space"></b><span id="am-sources"></span></div>`;
    const attached =
      (fileNames.length
        ? `<div class="small am-attached">Attached · ${esc(fileNames.join(" · "))}</div>`
        : "") +
      (!p.demo
        ? `<div class="row wrap small am-attached" id="am-sirius-coverage"><span class="space">${esc(siriusCoverage())}</span>${btn("go-transfer", "right", "SIRIUS & MS²")}</div>`
        : "");
    if (!r)
      return (
        status +
        attached +
        `<section class="am-start"><div class="over">LOCAL IDENTIFICATION</div><h2>From measured ions to ranked molecules</h2>
      <p>Run Auto-match to compare the active polarity with your libraries. Strong, distinct candidates can be pinned automatically. A question mark flags an unconfirmed lead. Ambiguous ions keep their IDs.</p>
      <div class="am-steps"><div><strong>01 &nbsp; Find structures</strong><p>Search LIPID MAPS, ChEBI, GNPS, human HMDB and any licensed METLIN export by mass. Set the workflow in Settings.</p></div>
      <div><strong>02 &nbsp; Weigh the evidence</strong><p>Compare fragments, isotope patterns, ion partners and retention times. Check blanks and QC variation.</p></div>
      <div><strong>03 &nbsp; Review decisions</strong><p>Inspect every score and structure. Manual pins take priority across figures and tables.</p></div></div>
      <div class="row wrap"><button id="am-all" title="Search all features without changing pins or provisional labels">Review all</button>${btn("import", "plus", "Import evidence")}<span class="small">SIRIUS, CANOPUS or spectral hits · Add standards and libraries in Settings</span></div></section>`
      );
    const s = r.screen;
    const scope = s
      ? `${s.term} · ${r.settings.reviewAll ? "Review all · " : ""}${s.keys.length} of ${Object.keys(s.tests).length} at feature q ≤ ${s.alpha}`
      : r.settings.scope;
    return (
      status +
      attached +
      (r.warnings?.length
        ? `<details class="small"><summary class="warn">Search notes · ${number(r.warnings.length)}</summary>${r.warnings.map((x) => `<p>${esc(x)}</p>`).join("")}</details>`
        : "") +
      `<section class="am-results">
      <div class="bar row wrap"><h3>${esc(scope)}</h3><span class="small">${workflowName(r.settings)} · ${number(r.matched)} / ${number(r.scanned)} matched</span><b class="space"></b>
      ${Object.values(r.lipids || {}).some((x) => x.hits.length) ? '<button id="am-lipid-csv">Lipid CSV</button>' : ""}
      ${r.sources?.hmdb ? '<button id="am-human" aria-pressed="false" title="Show features with at least one candidate from the HMDB index"></button>' : ""}
      ${r.models?.ms2query?.stats?.matched ? '<button id="am-neighbor-csv">Neighbors CSV</button>' : ""}
      ${r.claims ? '<button id="am-features" title="One row per searched ion, linked to Evidence CSV by feature_key">Features CSV</button>' : ""}
      <button id="am-info">${r.methods ? "Methods & validation" : "Run details"}</button><button id="am-csv">${icon("download")}Evidence CSV</button></div>
      ${
        r.levels
          ? `<div class="am-levels row wrap" role="group" aria-label="Filter by evidence level">
      ${levels.map((level) => `<button data-am-level="${level}" aria-pressed="false" ${r.levels[level] ? "" : "disabled"}>${level} <b>${number(r.levels[level] || 0)}</b></button>`).join("")}</div>`
          : ""
      }
      <div class="am-switch row wrap">
      <button id="am-ions" aria-pressed="true" aria-controls="am-review">Molecules</button>
      <button id="am-stats" aria-pressed="false" aria-controls="am-overview">Overview</button>
      <button id="am-average" aria-pressed="false" title="Show every feature whose rank 1 candidate has Average confidence">All Average</button>
      ${
        r.ranking
          ? `<button id="am-strong" aria-pressed="false" title="Only rank-one candidates meeting every Good criterion, including those left unpinned">Strong only · ${number(r.ranking.strong)}</button>
      <button id="am-strong-csv" ${r.ranking.strong ? "" : "disabled"} title="Export only the Good leaders from this run">${icon("download")}Strong CSV</button>`
          : ""
      }
      <b class="space"></b>
      ${r.settings.reviewAll ? "<span class='small'>Review only · pins preserved</span>" : `<button id="am-all" title="Search every feature and preserve all current assignments">Review all${s?.nearKeys?.length ? " · " + number(s.nearKeys.length) + " near" : ""}</button>`}
      </div>
      ${r.ranking && r.ranking.evaluated > r.rows.length ? `<div class="small am-compact">${number(r.ranking.evaluated)} candidates scored · ${number(r.rows.length)} saved for review. Every ion keeps its leading ranks and key evidence. Margins use all competitors.</div>` : ""}
      <div id="am-test" class="row wrap"></div>
      <div id="am-overview" hidden></div>
      <div id="am-review"><div class="am-filter row wrap"><input id="am-find" class="space" type="search" aria-label="Filter matches" placeholder="Feature, name, family, formula or ID">${sel("am-filter", r.levels ? [...filters, ...levels] : filters, filter, `aria-label="Filter by confidence, review status or feature q"`)}<span id="am-page" class="small"></span>
      <button id="am-prev" aria-label="Previous results">${icon("left")}</button><button id="am-next" aria-label="Next results">${icon("right")}</button></div>
      <div class="am-bulk row wrap" role="group" aria-label="Select and pin leading candidates">
      <button id="am-select-all" title="Select all available leads across every filtered page">Select all</button>
      <button id="am-clear-selection" disabled>Clear</button>
      <span class="space small" id="am-selected" role="status"></span>
      <button id="am-pin-selected" class="accent" disabled title="Manually pin rank 1 for every selected feature. Confidence stays unchanged.">Pin selected leads</button></div>
      <div class="am-split"><div id="am-list"></div><div id="am-detail" tabindex="-1" role="region" aria-label="Molecule review"></div></div></div>
      <div class="small am-foot">? means a provisional lead. Scores measure support under your settings. No score confirms an identity.</div></section>`
    );
  }
  // Index once per result. Render a small page and draw only one RDKit
  // structure, even when thousands of features and alternatives are stored.
  function prepare(r) {
    if (prior === r) return;
    selectedLeads.clear();
    selectable.clear();
    prior = r;
    overviewOpen = false;
    index = new Map();
    groups = [];
    for (const row of r.rows) {
      if (!index.has(row.key)) index.set(row.key, []);
      index.get(row.key).push(row);
    }
    for (const key of r.unmatched) index.set(key, []);
    activeTest = null;
    for (const [key, rows] of index) {
      const f = p.features[key];
      if (!f) continue;
      const text = [
        f.id,
        key,
        rows[0]?.pinLabel?.name,
        r.claims?.[key]?.predictedClass,
        r.claims?.[key]?.supportedFormula,
        ...(r.lipids?.[key]?.hits || []).map((h) =>
          [h.name, h.family, h.formula, h.diagnostic, ...h.chains].join(" "),
        ),
        ...(r.models?.ms2query?.neighbors?.[key] || []).map((h) =>
          [h.name, h.key, h.accession].join(" "),
        ),
        ...rows.map((row) => {
          const ref = r.refs[row.ref];
          return [
            ref.name,
            ref.formula,
            ref.key,
            ref.kegg,
            ...(ref.families || []),
            ...(ref.aliases || []),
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
      const ranks = Object.fromEntries(
        Object.entries(modelFilters).map(([label, channel]) => [
          label,
          rows.findIndex((row) => sections(r, row)?.[channel]?.points > 0),
        ]),
      );
      for (const name of ["LIPID MAPS", "METLIN"])
        ranks[name] = rows.findIndex((row) => row.sources[name]);
      groups.push({
        key,
        f,
        rows,
        leaderGrade: matchReview.confidence(r, rows[0]),
        level: r.claims?.[key]?.level,
        text,
        human,
        ranks,
        hasLipids: Boolean(r.lipids?.[key]?.passed),
        lipidLeads: Boolean(r.lipids?.[key]?.hits.length),
        hasNeighbors: Boolean(r.models?.ms2query?.neighbors?.[key]?.length),
      });
    }
    if (current && index.has(current)) {
      const rows = index.get(current);
      alternative = Math.max(
        0,
        rows.findIndex((x) => matchReview.isPin(p.features[current], x)),
      );
    }
    query = "";
    filter =
      !current &&
      !r.claims &&
      !r.settings.reviewAll &&
      r.ranking?.strong &&
      !r.ranking.shared &&
      !r.ranking.ambiguous
        ? "Strong leaders"
        : filters[0];
    offset =
      Math.floor(
        Math.max(
          0,
          groups.findIndex((g) => g.key === current),
        ) / chunk,
      ) * chunk;
  }
  function exploreButton(f) {
    const r = result();
    if (!r) return "";
    prepare(r);
    const rows = index.get(f.key);
    if (!rows) return "";
    const pin = rows.find((x) => matchReview.isPin(f, x));
    const grade = matchReview.confidence(r, pin || rows[0]);
    return `<button class="am-explore" data-act="review-feature" data-feature="${esc(f.key)}" aria-label="Review #${esc(f.id)} · ${grade} confidence">${matchReview.badge(grade)} Review</button>`;
  }
  function reveal() {
    const panel = $("#am-detail");
    if (!panel) return;
    $("#am-list [aria-pressed=true]")?.scrollIntoView({ block: "nearest" });
    panel.focus({ preventScroll: true });
    panel.scrollIntoView({
      block:
        panel.clientHeight > window.innerHeight * 0.7 ? "start" : "nearest",
    });
  }
  function testPicker() {
    const node = $("#am-test");
    const selector =
      tests.length > 1
        ? `<select id="am-comparison" aria-label="Feature q comparison">${tests.map((t, i) => `<option value="${i}" ${t.tests === activeTest?.tests ? "selected" : ""}>${esc(t.label)}</option>`).join("")}</select>`
        : `<strong>${esc(activeTest?.label || "Feature q")}</strong>`;
    node.innerHTML =
      selector +
      `<span class="small">${esc(matchReview.threshold(activeTest))}</span>`;
    if ($("#am-comparison"))
      $("#am-comparison").onchange = (e) => {
        activeTest = matchReview.windowFor(
          tests[+e.target.value],
          result().settings,
        );
        offset = 0;
        testPicker();
        refresh();
      };
  }
  function showOverview(show, selectedFilter) {
    overviewOpen = show;
    if (selectedFilter) {
      query = $("#am-find").value = "";
      filter = $("#am-filter").value = selectedFilter;
      current = "";
      offset = 0;
      $("#am-list").scrollTop = 0;
    }
    refresh();
  }
  // An individual review can replace a decision. A bulk action can only add
  // new pins and always takes rank 1, even when inspecting another structure.
  function unavailable(g) {
    if (!g.rows.length) return "No lead candidate";
    if (g.f.reference || g.f.choice != null) return "Already assigned";
    if (g.f.matchLocked) return "Pin removed and locked";
    if (protectedIon(g.f)) return "Held or excluded";
    return "";
  }
  function syncSelection() {
    for (const box of $$("[data-am-select]"))
      box.checked = selectedLeads.has(box.dataset.amSelect);
    $("#am-select-all").disabled = selectedLeads.size === selectable.size;
    $("#am-clear-selection").disabled = $("#am-pin-selected").disabled =
      !selectedLeads.size;
    $("#am-selected").textContent =
      `${number(selectedLeads.size)} of ${number(selectable.size)} available leads selected · Rank 1 across all pages`;
  }
  function pinSelected() {
    const r = result();
    if (!r || r !== prior || !selectedLeads.size) return;
    const updates = [];
    for (const key of selectedLeads) {
      const g = selectable.get(key);
      if (!g || p.features[key] !== g.f || unavailable(g)) continue;
      updates.push([g.f, assignment(r, g.rows[0], "manual")]);
    }
    // Prepare everything before changing the project and save one revision.
    for (const [f, reference] of updates) {
      delete f.matchPreview;
      f.reference = reference;
    }
    selectedLeads.clear();
    const count = updates.length;
    const message = `Pinned ${number(count)} lead candidate${count === 1 ? "" : "s"} manually`;
    if (count) journal(`${message} · ${mode} · ${filter}`);
    refresh();
    notify(
      count ? message : "No available leads. Existing decisions preserved.",
    );
  }
  function refresh() {
    if (!$("#am-list")) return;
    const r = result();
    prepare(r);
    $("#am-overview").hidden = !overviewOpen;
    $("#am-review").hidden = overviewOpen;
    $("#am-stats").setAttribute("aria-pressed", String(overviewOpen));
    $("#am-human")?.setAttribute(
      "aria-pressed",
      String(!overviewOpen && filter === humanFilter),
    );
    $("#am-ions").setAttribute("aria-pressed", String(!overviewOpen));
    for (const button of $$("[data-am-level]"))
      button.setAttribute(
        "aria-pressed",
        String(!overviewOpen && filter === button.dataset.amLevel),
      );
    $("#am-average").setAttribute(
      "aria-pressed",
      String(!overviewOpen && filter === "Average leaders"),
    );
    $("#am-strong")?.setAttribute(
      "aria-pressed",
      String(!overviewOpen && filter === "Strong leaders"),
    );
    for (const g of groups)
      Object.assign(g, matchReview.summary(r, g, activeTest));
    if (overviewOpen) {
      $("#am-detail").replaceChildren();
      $("#am-overview").innerHTML = matchReview.overview(r, groups, activeTest);
      for (const button of $$("[data-am-filter]"))
        button.onclick = () => showOverview(false, button.dataset.amFilter);
      return;
    }
    // Display the actual HMDB candidate, even when it is below the pin.
    // Overview always recomputes grades from assignments and leaders.
    if (
      filter === humanFilter ||
      filter in modelFilters ||
      ["LIPID MAPS", "METLIN"].includes(filter)
    ) {
      for (const g of groups) {
        const idx = filter === humanFilter ? g.human : g.ranks[filter];
        if (idx < 0) continue;
        g.row = g.rows[idx];
        g.grade = matchReview.confidence(r, g.row);
        g.state = `${filter === humanFilter ? "HMDB" : names[modelFilters[filter]] || filter} rank ${g.row.rank} of ${g.row.count ?? g.rows.length} · ${g.state}`;
      }
    }
    if (leaderFilters.includes(filter) || levels.includes(filter)) {
      for (const g of groups) {
        g.row = g.rows[0];
        g.grade = g.leaderGrade;
        if (
          g.f.reference &&
          !g.f.reference.kind &&
          g.row &&
          !matchReview.isPin(g.f, g.row)
        )
          g.state = "Another candidate pinned";
      }
    }
    const visible = groups.filter(
      (g) =>
        (query.startsWith("#")
          ? String(g.f.id).toLowerCase() === query.slice(1)
          : g.text.includes(query)) && matchReview.accepts(g, filter),
    );
    selectable.clear();
    for (const g of visible) if (!unavailable(g)) selectable.set(g.key, g);
    for (const key of selectedLeads)
      if (!selectable.has(key)) selectedLeads.delete(key);
    if (offset >= visible.length)
      offset = Math.max(0, Math.floor((visible.length - 1) / chunk) * chunk);
    const slice = visible.slice(offset, offset + chunk);
    if (!slice.some((x) => x.key === current)) {
      current = slice[0]?.key;
      alternative = Math.max(0, slice[0]?.rows.indexOf(slice[0]?.row) ?? 0);
    }
    $("#am-page").textContent = visible.length
      ? `${offset + 1}–${offset + slice.length} of ${number(visible.length)}`
      : "0 ions";
    $("#am-prev").disabled = offset === 0;
    $("#am-next").disabled = offset + chunk >= visible.length;
    $("#am-list").innerHTML =
      slice
        .map((g) => {
          const { key, f, rows, row, state, grade, significanceFlag, outside } =
            g;
          const blocked = unavailable(g);
          const lead = rows[0] && r.refs[rows[0].ref].name;
          const selectLabel = blocked || `Select rank 1 · ${lead}`;
          const label =
            f.reference?.kind === "shared"
              ? f.reference.name
              : f.matchPreview?.kind === "review"
                ? "? " + f.matchPreview.name
                : "";
          const name =
            label &&
            row === rows[0] &&
            !(filter in modelFilters) &&
            ![humanFilter, "LIPID MAPS", "METLIN"].includes(filter)
              ? label
              : row
                ? r.refs[row.ref].name
                : f.mz > 0
                  ? "No mass match"
                  : "Missing m/z";
          const near = significanceFlag === "Near significance",
            q = activeTest?.tests[key]?.q;
          const qLabel = near
            ? `<em class="am-near" title="Near significance · q ${esc(q)}">Near q ${esc(numberQ(q))}</em>`
            : significanceFlag === "Significant"
              ? `<em class="mint">q ${esc(numberQ(q))}</em>`
              : "";
          return `<div class="am-item"><label title="${esc(selectLabel)}"><input type="checkbox" data-am-select="${esc(key)}" aria-label="#${esc(f.id)} · ${esc(selectLabel)}" ${blocked ? "disabled" : ""}></label>
          <button data-am-key="${esc(key)}" aria-pressed="${current === key}" title="${esc(name)}">
          <span><strong>${esc(name)}</strong>
          ${!blocked && (row !== rows[0] || f.matchPreview?.kind === "review") ? `<small>Pin target · ${esc(lead)} (${esc(g.leaderGrade)})</small>` : ""}
          <small>#${esc(f.id)} · ${esc(state)}${outside ? " elsewhere" : ""}${filter !== humanFilter && rows.length > 1 ? " · " + number(row.count ?? rows.length) + " candidates" : ""}</small>
          <span class="am-flags">${matchReview.badge(grade)} ${row ? scoreText(r, row) : "Unmatched"} ${qLabel}</span>${g.level ? `<small>Run · ${esc(g.level)}</small>` : ""}</span></button>
          <button data-am-review="${esc(key)}" aria-label="Review #${esc(f.id)} · ${esc(name)}" aria-controls="am-detail">Review</button></div>`;
        })
        .join("") ||
      `<div class="pad">${filter === "Strong leaders" && !r.ranking?.strong ? "No leader met all Good criteria. Choose All ions to review the evidence." : r.scanned ? "No ions in this filter." : "No features passed this threshold. No assignments were changed."}${r.screen && !r.settings.reviewAll ? " Choose Review all to include features outside the cutoff." : ""}</div>`;
    syncSelection();
    for (const node of $$("[data-am-key], [data-am-review]"))
      node.onclick = () => {
        current = node.dataset.amKey || node.dataset.amReview;
        const g = slice.find((x) => x.key === current);
        alternative = Math.max(0, g.rows.indexOf(g.row));
        for (const item of $$("[data-am-key]"))
          item.setAttribute(
            "aria-pressed",
            String(item.dataset.amKey === current),
          );
        detail();
        if (node.dataset.amReview) reveal();
      };
    detail();
  }

  function links(row, ref) {
    const link = (name, url, id) =>
      id
        ? `<a target="_blank" rel="noopener noreferrer" href="${url}${encodeURIComponent(id)}">${esc(name)}</a>`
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
      link(
        row.sources["LIPID MAPS"],
        "https://lipidmaps.org/databases/lmsd/",
        row.sources["LIPID MAPS"],
      ),
      row.sources.METLIN ? "METLIN " + esc(row.sources.METLIN) : "",
      sections(result(), row).ms2.database === "HMDB"
        ? link(
            "HMDB MS²",
            "https://hmdb.ca/spectra/ms_ms/",
            sections(result(), row).ms2.accession,
          )
        : "",
      ...ids.map((id) => link(id, "https://hmdb.ca/metabolites/", id)),
      ...(ref.rodent || [])
        .slice(0, 3)
        .filter((hit) => /^https:\/\//i.test(hit.url))
        .map(
          (hit) =>
            `<a target="_blank" rel="noopener noreferrer" href="${esc(hit.url)}">${esc(hit.accession)}</a>`,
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
  function decisionNote(r, f, rows, row) {
    const grade = matchReview.confidence(r, row);
    const advice = matchReview.advice(r, rows, row, f);
    const ev = sections(r, row);
    const failed =
      ev && Object.keys(ev).filter((k) => ev[k].status === "conflict");
    const reasons = [];
    if (!row)
      reasons.push(
        f.mz > 0
          ? "No candidate inside the mass window"
          : "Missing precursor m/z",
      );
    else if (row.rank === 1) reasons.push(row.reason);
    else {
      const delta = rows[0].score - row.score;
      reasons.push(
        row.priority && row.priority !== rows[0].priority
          ? `${row.priority} ranks below ${rows[0].priority}. Points order candidates within a tier.`
          : isOdds(r)
            ? row.odds?.leader
              ? "Shares the leader's odds. The fragments cannot separate these forms."
              : !judged(row)
                ? "This candidate received no odds."
              : `Estimated chance ${scoreText(r, row)}, against ${scoreText(r, rows[0])} for the leader.`
          : delta > 0
            ? `Rank ${row.rank} trails the leader by ${fmt(delta, 1)} points.`
            : "Tied score. Only a distinct leader can qualify.",
      );
      if (failed.length)
        reasons.push(
          "Conflict in " + failed.map((k) => names[k]).join(", ") + ".",
        );
      if (!isOdds(r) && row.score < r.settings.minScore)
        reasons.push("Below the " + r.settings.minScore + " point threshold.");
      if (
        !isOdds(r) &&
        !ev.ms2.verified &&
        !(ev.retention.authentic && ev.retention.status === "support")
      )
        reasons.push("No verified MS² or matching authentic standard.");
    }
    const label = row
      ? isOdds(r)
        ? `${scoreText(r, row)} ${row.odds?.leader ? "confidence" : judged(row) ? "chance" : ""}`
        : `${fmt(row.score, 1)} / 100${row.gap != null && row.rank === 1 ? " · lead " + fmt(row.gap, 1) : ""}`
      : "Unmatched";
    return `<div class="am-verdict">
      <div class="am-grade">${matchReview.badge(grade)} ${label} ${esc(row?.priority || "")}</div>
      <b>${row?.eligible ? "Why it qualifies" : isOdds(r) && row?.pinLabel?.kind === "shared" ? "Why no exact structure is pinned" : "Why it falls short"}</b>
      <div>${esc(reasons.join(" "))}</div>
      <div class="am-advice"><b>Next check</b> ${esc(advice)}</div></div>`;
  }
  // The run's chemical claim is frozen even when the reviewer pins an alternative.
  function tierNote(r, key, lead) {
    const c = r.claims?.[key];
    if (!c) return "";
    const notes = [
      c.supportedFormula && "Supported formula " + c.supportedFormula,
      c.predictedClass && "CANOPUS prediction · " + c.predictedClass,
      c.lipidClasses?.length && "Lipid markers · " + c.lipidClasses.join(", "),
      lead?.spectralRival &&
        `Spectral rival · ${r.refs[lead.spectralRival]?.name || lead.spectralRival} ${lead.rivalAdduct} · cosine lead ${fmt(lead.spectralGap, 3)}`,
      c.qc === "conflict"
        ? "QC conflict"
        : `Median blank ratio ${c.blankRatio == null ? "unavailable" : fmt(c.blankRatio, 2) + "×"} · QC RSD ${c.qcRsd == null ? "unavailable" : fmt(c.qcRsd, 1) + "%"}`,
      c.level === "Standard supported" &&
        "Check competing isomers and standard traces before claiming confirmation.",
    ].filter(Boolean);
    return `<div class="am-tier-note"><b>Run result · ${esc(c.level)}</b>${notes.map((s) => `<div class="small">${esc(s)}</div>`).join("")}</div>`;
  }
  // Show what the odds rest on. Every number comes from the saved run.
  function oddsNote(r, row) {
    const o = row?.odds;
    if (!isOdds(r) || !o || !judged(row)) return "";
    const ref = o.reference,
      cuts = o.cuts;
    const notes = [
      o.none != null &&
        `Chance that none of the candidates is correct · ${fmt(o.none * 100, 1)}%`,
      ref
        ? `Closest reference spectrum · similarity ${fmt(ref.similarity, 2)} · ${number(ref.matched)} shared fragments · ${counted(ref.references, "spectrum", "spectra")} compared`
        : "No reference spectrum of this structure for this ion form",
      cuts &&
        `Computed fragmentation · explains ${counted(cuts.peaks, "fragment")} with ${fmt(cuts.explained * 100, 0)}% of the signal`,
      o.twins > 0 &&
        `${counted(o.twins, "similar candidate")} could give the same fragments`,
    ].filter(Boolean);
    return `<div class="am-tier-note" id="am-odds-note"><b>What the odds rest on</b>${notes.map((s) => `<div class="small">${esc(s)}</div>`).join("")}</div>`;
  }
  function testNote(key) {
    if (!activeTest) return "";
    const flag = matchReview.significance(activeTest, key);
    const near = flag === "Near significance",
      q = activeTest.tests[key]?.q;
    return `<div class="am-test-result ${near ? "am-near" : ""}">${esc(activeTest.label)} · ${Number.isFinite(q) ? "feature q " + esc(q) + " · " : ""}${esc(flag)}${near ? " · Review sample spread and outliers. This feature did not pass the cutoff." : ""}</div>`;
  }
  function compare(r, rows, row, f) {
    if (rows.length < 2) return "";
    // Keep an arbitrary selected rank in context without drawing thousands of
    // structures. Saved alternatives retain their original numerical ranks.
    const short = rows.slice(0, 4);
    if (!short.includes(row)) short.push(row);
    return `<div class="am-compare"><div class="over">Compare candidates · ${number(rows.length)}${row.count > rows.length ? " saved of " + number(row.count) + " scored" : ""}</div>
      ${short
        .map((x) => {
          const ref = r.refs[x.ref];
          return `<button data-am-rank="${x.rank}" aria-pressed="${x === row}">
        <span>${x.rank}</span><span><b>${esc(ref.name)}${matchReview.isPin(f, x) ? " · Pinned" : ""}</b>
        <small>${esc(ref.families?.join(" · ") || "Family unassigned")} · ${esc(x.adduct)}</small></span>
        ${matchReview.badge(matchReview.confidence(r, x))}<span class="am-share">${esc(scoreText(r, x))}</span></button>`;
        })
        .join("")}
      ${rows.length > short.length ? '<div class="small">Choose any rank above to compare it with these four.</div>' : ""}</div>`;
  }

  // The atlas describes the measured ion, including ions without a named
  // exact structure. Never give these representative entries pin controls.
  function lipidReview(entry, expand) {
    if (!entry?.tested) return "";
    return `<details class="am-neighbors" id="am-lipids" ${expand ? "open" : ""}>
      <summary>MS-DIAL lipids · ${number(entry.passed)} of ${number(entry.tested)} pass</summary>
      <p class="small">Predicted spectra · up to five leads. Names describe library entries. Only the listed chain signals were detected. Positions and stereochemistry remain unresolved.</p>
      ${
        entry.hits
          .map(
            (
              h,
            ) => `<p><b>${esc(h.name)}</b> · ${esc(h.adduct)} · ${fmt(h.ppm, 2)} ppm<br>
      ${h.passes ? "Pass" : "Below screen"} · combined ${fmt(h.score, 3)} · ${h.matched} fragments · ${fmt(h.coverage * 100, 1)}% coverage<br>
      <span class="small">Cosine ${fmt(h.cosine, 3)} · weighted ${fmt(h.weighted, 3)} · reverse ${fmt(h.reverse, 3)}<br>
      Marker · ${esc(h.diagnostic || "none matched")} · Chain signals · ${esc(h.chains.join(", ") || "none assigned")}</span></p>`,
          )
          .join("") || "<p>No shared fragments.</p>"
      }</details>`;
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
      ref = row && r.refs[row.ref];
    const pinned = matchReview.isPin(f, row);
    const status = matchReview.decision(f);
    const neighbors = r.models?.ms2query?.neighbors?.[current] || [];
    const review =
      lipidReview(r.lipids?.[current], !row || filter.startsWith("MS-DIAL")) +
      (neighbors.length
        ? `<details class="am-neighbors" ${row ? "" : "open"}><summary>MS2Query · ${neighbors.length} spectral neighbors</summary>
       ${neighbors.map((hit) => `<p><b>${esc(hit.name || hit.key || "Unnamed reference")}</b> · ${fmt(hit.score, 3)} · m/z ${fmt(hit.referenceMz, 5)} ${esc(hit.adduct || "")}<br><span class="small">${esc(hit.reason)} · ${esc(hit.accession || hit.key || "")}</span></p>`).join("")}</details>`
        : "");
    const controls = `<div class="row wrap am-actions">
      ${row ? `<button class="soft" id="am-pin">${pinned ? "Remove pin" : f.reference ? "Replace pin" : "Pin manually"}</button>` : ""}
      ${pinned && f.reference.method === "auto" ? '<button id="am-keep">Keep manually</button>' : ""}
      ${f.reference && (!row || f.reference.kind === "shared") ? '<button id="am-clear">Remove existing pin</button>' : ""}
      ${f.matchLocked ? '<button id="am-release">Allow auto-pin</button>' : ""}
      <button data-key="${esc(f.key)}">Explore #${esc(f.id)}</button>
      ${f.mz > 0 ? '<button id="am-formula">Predict formula</button>' : ""}</div>`;
    panel.innerHTML =
      `<div class="over">#${esc(f.id)} · m/z ${fmt(f.mz, 5)} · ${fmt(f.rt, 2)} min</div>
      <div class="am-state">${esc(status)}${f.reference ? " · " + esc(f.reference.name) : f.matchPreview?.kind === "review" ? " · ? " + esc(f.matchPreview.name) : ""}${f.reference?.kind === "shared" ? ` · ${esc(f.reference.unresolved || "Stereochemistry")} unresolved` : f.reference && !pinned ? (row ? " · Viewing another hypothesis" : " · Outside this run") : ""}</div>
      ${f.reference?.kind === "shared" || f.matchPreview?.kind === "review" ? '<p class="small">The structure below is one candidate. Pin it manually only when the evidence distinguishes it from the alternatives.</p>' : ""}
      ${tierNote(r, f.key, rows[0])}${testNote(f.key)}` +
      (row
        ? `<label class="am-choice">Ranked candidates<select id="am-alt">${rows.map((x, i) => `<option value="${i}" ${x === row ? "selected" : ""}>${x.rank}. ${scoreText(r, x)} · ${esc(r.refs[x.ref].name)} · ${esc(x.adduct)} · ${esc(r.refs[x.ref].families?.[0] || "Family unassigned")}</option>`).join("")}</select></label>
       <div class="am-molecule"><div><h2>${esc(ref.name)}</h2><strong>${esc(ref.formula)} · ${esc(row.adduct)}</strong>
       ${matchReview.description(ref, row, f)}
       <div class="row wrap links">${links(row, ref)}</div></div>
       ${ref.smiles ? '<button id="am-zoom" type="button" disabled><img id="am-draw" alt="Molecular structure" style="visibility:hidden"><span>Enlarge structure</span></button>' : '<span class="small">No drawing available</span>'}</div>
       <div class="small mono">${esc(row.ref)}</div>
       ${row.annotationBasis ? `<div class="small">${esc(row.confidence)} · ${esc(row.annotationBasis)}</div>` : ""}${controls}${review}
       ${f.reference?.names?.length > 1 ? `<p class="small">Names that share this result · ${esc(f.reference.names.join(" · "))}</p>` : ""}
       ${decisionNote(r, f, rows, row)}${oddsNote(r, row)}
       ${compare(r, rows, row, f)}
       <h3>Evidence by source</h3>
       ${Object.entries(sections(r, row))
         .map(
           ([k, e]) =>
             `<div class="am-check" data-check="${esc(k)}" data-state="${esc(e.status)}"><div class="row"><strong>${esc(names[k])}</strong><button type="button" class="help-criterion" data-explain="${esc(k)}" aria-label="Explain ${esc(names[k])}" title="Explain this evidence">?</button><span class="space">${esc(e.status)}</span><b>${e.points > 0 ? "+" : ""}${fmt(e.points, 1)}</b></div>${esc(e.detail)}</div>`,
         )
         .join("")}`
        : `${decisionNote(r, f, rows, row)}${controls}${review}`);
    for (const node of $$("[data-am-rank]"))
      node.onclick = () => {
        alternative = rows.findIndex(
          (x) => x.rank === Number(node.dataset.amRank),
        );
        detail();
        panel.focus({ preventScroll: true });
        panel.scrollIntoView({ block: "start" });
      };
    if ($("#am-clear"))
      $("#am-clear").onclick = () => {
        unpin(f);
        journal("Removed hypothesis · " + f.key);
        refresh();
      };
    if ($("#am-keep"))
      $("#am-keep").onclick = () => {
        f.reference = assignment(r, row, "manual");
        journal("Kept manually · " + f.key + " · " + ref.name);
        refresh();
      };
    const img = $("#am-draw");
    if (img)
      img.onload = () => {
        if (!img.isConnected) return;
        img.style.visibility = "visible";
        $("#am-zoom").disabled = false;
        $("#am-zoom").onclick = () => {
          overlay(
            ref.name,
            `<img id="am-large" alt="Molecular structure"><p class="mono">${esc(ref.key)}</p><p class="am-smiles">SMILES · ${esc(ref.smiles)}</p>`,
            true,
          );
          $("#am-large").src = img.src;
        };
      };
    if (img)
      api("draw", { smiles: ref.smiles })
        .then((out) => {
          if (!img.isConnected) return;
          if (!out.svg) {
            $("#am-zoom").textContent = "No drawing available";
            return;
          }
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
  // Join this one-row-per-ion ledger to the ranked candidate export on feature_key.
  function featureLedger(r) {
    const rows = [
      [
        "feature_key",
        "neutral_group",
        "feature_id",
        "polarity",
        "mz",
        "rt_min",
        "run_level",
        "supported_formula",
        "canopus_prediction",
        "lipid_markers",
        "quality",
        "median_blank_ratio",
        "qc_rsd_pct",
        "qc_detection_pct",
        "qc_total",
        "comparison",
        "feature_p",
        "feature_bh_q",
        "candidate_count",
        "leader",
        "leader_key",
        "runner_up",
        "runner_up_key",
        "leader_reason",
        "pin_status",
        "pinned_name",
        "pin_policy",
        "label_type",
        "shared_connectivity",
        "review_alternatives",
      ],
    ];
    for (const { key, f, rows: candidates } of groups) {
      const c = r.claims[key],
        [lead, rival] = candidates,
        t = activeTest?.tests[key];
      rows.push([
        key,
        c.neutralGroup,
        f.id,
        r.mode,
        f.mz,
        f.rt,
        c.level,
        c.supportedFormula,
        c.predictedClass,
        c.lipidClasses?.join("|"),
        c.qc,
        c.blankRatio,
        c.qcRsd,
        c.qcDetection,
        c.qcTotal,
        activeTest?.label,
        t?.p,
        t?.q,
        lead?.count ?? 0,
        r.refs[lead?.ref]?.name,
        lead?.ref,
        r.refs[rival?.ref]?.name,
        rival?.ref,
        lead?.reason || "No candidate",
        matchReview.decision(f),
        f.reference?.name,
        policyName(r.settings),
        f.reference?.kind || f.matchPreview?.kind,
        f.reference?.connectivity,
        f.matchPreview?.kind === "review" ? f.matchPreview.name : "",
      ]);
    }
    csv("matching-features-" + r.mode, rows);
  }
  function audit(r, strongOnly = false) {
    const s = r.screen;
    const header = [
      "feature_key",
      "feature_id",
      "effect",
      "feature_p",
      "feature_bh_q",
      "test_method",
      "q_cutoff",
      "q_rule",
      "near_q_limit",
      "significance_flag",
      "candidate_confidence",
      "policy_version",
      "workflow",
      "annotation_basis",
      "experimental_path",
      "review_status",
      "is_pinned_candidate",
      "pin_policy",
      "proposed_label_type",
      "proposed_label",
      "shared_connectivity",
      "families",
      "reference_roles",
      "panel_note",
      "review_advice",
      "rank",
      "candidates_evaluated",
      "candidates_saved",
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
      "spectrum_database",
      "weighted_cosine",
      "reverse_cosine",
      "reference_coverage",
      "combined_similarity",
      ...(r.claims
        ? [
            "neutral_group",
            "run_level",
            "evidence_priority",
            "explained_query_intensity",
            "standard_id",
            "rt_deviation_min",
            "spectral_rival",
            "rival_adduct",
            "spectral_cosine_lead",
          ]
        : []),
      ...(isOdds(r)
        ? [
            "min_confidence",
            "odds_chance",
            "odds_leader",
            "odds_none_of_these",
            "odds_reference_similarity",
            "odds_reference_fragments",
            "odds_reference_spectrum",
            "odds_fragments_explained_by_pieces",
            "odds_untested_similar_candidates",
          ]
        : []),
      "ms2query_model_score",
      "ms2query_reference_mz",
      "mist_fingerprint_cosine",
      "mist_assigned_fragments",
      "mist_rival_cosine",
      "mist_cosine_lead",
      "mist_separated",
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
        test = activeTest?.tests[key],
        f = p.features[key],
        scanned = index.has(key),
        ms = sections(r, row)?.ms2;
      rows.push([
        key,
        p.features[key]?.id,
        activeTest?.term,
        test?.p,
        test?.q,
        activeTest?.method,
        activeTest?.alpha,
        activeTest ? (activeTest.strict ? "<" : "<=") : "",
        activeTest?.upper,
        matchReview.significance(activeTest, key),
        scanned ? matchReview.confidence(r, row) : "",
        r.version,
        workflowName(r.settings),
        row?.annotationBasis,
        row?.evidencePath,
        f && matchReview.decision(f),
        row && matchReview.isPin(f, row),
        policyName(r.settings),
        row?.pinLabel?.kind,
        row?.pinLabel?.name,
        row?.pinLabel?.connectivity,
        ref?.families?.join("|"),
        ref?.roles?.join("|"),
        ref?.context,
        scanned && f ? matchReview.advice(r, index.get(key), row, f) : "",
        row?.rank,
        row?.count,
        index.get(key)?.length,
        row?.score,
        row?.band,
        row?.gap,
        row?.eligible,
        row?.reason || (scanned ? "Unmatched" : "Outside screen"),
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
        ms?.database,
        ms?.weighted,
        ms?.reverse,
        ms?.coverage,
        ms?.integrated,
        ...(r.claims
          ? [
              r.claims[key]?.neutralGroup,
              r.claims[key]?.level,
              row?.priority,
              ms?.explained,
              ms?.standardId,
              sections(r, row)?.retention?.delta,
              row?.spectralRival,
              row?.rivalAdduct,
              row?.spectralGap,
            ]
          : []),
        ...(isOdds(r)
          ? [
              r.settings.minConfidence,
              row && judged(row) ? row.odds.chance : "",
              row?.odds?.leader,
              row?.odds?.none,
              row?.odds?.reference?.similarity,
              row?.odds?.reference?.matched,
              row?.odds?.reference?.id,
              row?.odds?.cuts?.peaks,
              row?.odds?.twins,
            ]
          : []),
        sections(r, row)?.ms2query?.score,
        sections(r, row)?.ms2query?.referenceMz,
        sections(r, row)?.mist?.score,
        sections(r, row)?.mist?.assigned,
        sections(r, row)?.mist?.rival,
        sections(r, row)?.mist?.gap,
        sections(r, row)?.mist?.separated,
        ...Object.values(featureAssignment(p.features[key])),
        ...Object.keys(names).flatMap((k) => {
          const e = sections(r, row)?.[k];
          return [e?.status, e?.points, e?.detail];
        }),
      ]);
    }
    if (strongOnly) {
      for (const row of r.rows)
        if (row.rank === 1 && row.eligible) append(row.key, row);
      return csv("strong-candidates-" + r.mode, rows);
    }
    for (const row of r.rows) append(row.key, row);
    for (const key of r.unmatched) append(key);
    if (s) {
      for (const key of Object.keys(s.tests)) if (!index.has(key)) append(key);
    }
    csv("matching", rows);
  }
  // Only rank-one predictions and unmatched keys enter the independent
  // validation. No manual choices, spectra or reference names are needed.
  async function validatePanel(r, file, target) {
    if (file.size > 4 * 1024 * 1024)
      throw Error("Use a validation CSV or TSV up to 4 MB.");
    const { version, mode, scanned, unmatched } = r;
    const rows = r.rows
      .filter((row) => row.rank === 1)
      .map(({ key, ref, rank, confidence }) => ({
        key,
        ref,
        rank,
        confidence,
      }));
    const truth = await file.text();
    const audit = await api("match-validation", {
      report: { version, mode, scanned, unmatched, rows },
      truth,
    });
    if (!target.isConnected || result() !== r) return;
    const pct = (n) => (n * 100).toFixed(1) + "%";
    function metric(title, m) {
      return `<div><div class="small">${title}</div><strong>${m.trials ? pct(m.estimate) : "Undefined"}</strong>
        <div>${m.successes} / ${m.trials}</div>
        <div class="small">${m.trials ? pct(m.lower) + " to " + pct(m.upper) : "No Good calls"}</div></div>`;
    }
    target.innerHTML = `<div class="am-rates">
      ${metric("Coverage", audit.coverage)}
      ${metric("Full-key precision", audit.precision)}
      ${metric("Connectivity precision", audit.connectivityPrecision)}
      </div>
      <p>${audit.total} standards · ${audit.incorrect} incorrect Good · ${audit.abstained} without a Good call. Intervals are exact 95% binomial intervals.</p>
      ${audit.limitations.map((t) => `<p class="small">${esc(t)}</p>`).join("")}
      <div class="row wrap"><button id="am-validation-csv">Validation CSV</button><button id="am-validation-report">Save report</button></div>`;
    $("#am-validation-csv").onclick = () =>
      csv("validation-" + mode, [
        Object.keys(audit.rows[0]),
        ...audit.rows.map((row) => Object.values(row)),
      ]);
    $("#am-validation-report").onclick = () =>
      save(
        "validation-" + mode + ".json",
        JSON.stringify(
          { ...audit, methods: r.methods, settings: r.settings, run: r.at },
          null,
          2,
        ),
        "application/json",
      );
  }
  function info(r) {
    const {
      rows,
      refs,
      unmatched,
      screen,
      evidencePool,
      evidenceOrder,
      lipids,
      methods,
      ...rest
    } = r;
    if (r.models?.ms2query)
      rest.models = {
        ...r.models,
        ms2query: { ...r.models.ms2query, neighbors: undefined },
      };
    const local = !hosted && localLibrary;
    const summary = methods
      ? `<section class="am-methods">
        <div class="row wrap"><strong class="space">Auto-match ${esc(r.version)} · ${esc(r.mode)}</strong>
        <button id="am-methods">${icon("download")}Methods TXT</button></div>
        <p>${esc(methods.coverage)}</p>
        ${Object.entries(methods.paths)
          .map(
            ([name, n]) => `<div class="small">${esc(n)} · ${esc(name)}</div>`,
          )
          .join("")}
        <details class="am-group" open><summary>Methods for this run</summary><p>${esc(methods.text)}</p></details>
        <details class="am-group"><summary>Evidence requirements and exclusions</summary>${(methods.details || []).map((s) => `<p>${esc(s)}</p>`).join("")}</details>
        ${
          local
            ? `<details class="am-group" id="am-validation"><summary>Validate on blinded standards</summary>
          <p>Use a separate panel chosen before seeing the results. Supply one feature per distinct connectivity, including misses. Exclude self-matches and standards used to tune the rule.</p>
          <p class="small">CSV or TSV · feature_key, inchikey · full keys only. Truth stays local and separate from the study. Only automatic grades are tested. Manual pins have no effect.</p>
          <div class="row wrap"><button id="am-truth-template">Blank CSV</button><button id="am-select-truth" class="accent">Check standards</button>
          <input type="file" id="am-truth" accept=".csv,.tsv,.txt" hidden></div>
          <div id="am-validation-result" aria-live="polite"></div></details>`
            : ""
        }
        </section>`
      : "";
    overlay(
      methods ? "Methods & validation" : "Run details",
      summary +
        `<details class="am-group" ${methods ? "" : "open"}><summary>Run details · ${r.ranking?.evaluated ?? rows.length} scored · ${rows.length} saved · ${r.matched} matched · ${unmatched.length} unmatched</summary><pre class="am-info">${esc(JSON.stringify({ ...rest, screen: screen ? { ...screen, keys: undefined, nearKeys: undefined, tests: undefined } : null }, null, 2))}</pre></details>`,
      true,
    );
    if (!methods) return;
    $("#am-methods").onclick = () =>
      save(
        "METIR-methods-" + r.mode + ".txt",
        [methods.text, ...(methods.details || []), methods.coverage].join(
          "\n\n",
        ) + "\n",
      );
    if (!local) return;
    $("#am-truth-template").onclick = () =>
      csv("blinded-standards", [["feature_key", "inchikey"]]);
    const picker = $("#am-truth"),
      choose = $("#am-select-truth"),
      target = $("#am-validation-result");
    choose.onclick = () => picker.click();
    picker.onchange = async () => {
      if (!picker.files[0]) return;
      choose.disabled = true;
      target.textContent = "Checking standards…";
      try {
        await validatePanel(r, picker.files[0], target);
      } catch (e) {
        target.textContent = e.message;
      } finally {
        picker.value = "";
        choose.disabled = false;
      }
    };
  }
  function bind() {
    const o = options(),
      node = $("#am-sources");
    api("match-sources")
      .then((found) => {
        const damaged = Object.keys(found).filter((k) => found[k].damaged),
          src = Object.fromEntries(
            Object.entries(found).filter(([k]) => !damaged.includes(k)),
          );
        const enabled = [
          o.chebi ? "ChEBI" : "",
          o.gnps && src.gnps ? "GNPS" : "",
          o.workflow === "odds" && o.extended && src.extended
            ? "Extended MS²"
            : "",
          o.lipidmaps && src.lipidmaps ? "LIPID MAPS" : "",
          o.metlin && src.metlin ? "METLIN" : "",
          o.ms2 && o.msdial && src[atlasKey()] ? "MS-DIAL" : "",
          o.ms2 && o.hmdb && o.hmdb_ms && src.hmdb_ms ? "HMDB MS²" : "",
          o.hmdb && src.hmdb
            ? `HMDB (${number(src.hmdb.count)})`
            : o.hmdb
              ? found.hmdb
                ? ""
                : "HMDB index missing"
              : "",
          o.rodents ? "Rodents" : "",
          damaged.length
            ? `Damaged · ${damaged.map((k) => k.toUpperCase()).join(", ")}. Open Settings`
            : "",
        ].filter(Boolean);
        if (node?.isConnected)
          node.textContent =
            (enabled.join(" · ") || "Study evidence only") +
            (!p.demo &&
            !hosted &&
            o.autoDownload &&
            ((o.gnps && !found.gnps) ||
              (o.hmdb && !found.hmdb) ||
              (o.lipidmaps && !found.lipidmaps) ||
              (o.ms2 && o.msdial && !found[atlasKey()]))
              ? " · First run downloads missing libraries"
              : "");
      })
      .catch(fail);
    if (!result()) {
      $("#am-all").onclick = () => run("", true).catch(fail);
      return;
    }
    prepare(result());
    if ($("#am-features"))
      $("#am-features").onclick = () => featureLedger(result());
    for (const button of $$("[data-am-level]")) {
      const level = button.dataset.amLevel;
      button.onclick = () =>
        showOverview(
          false,
          !overviewOpen && filter === level ? filters[0] : level,
        );
    }
    const average = $("#am-average");
    average.textContent = `All Average · ${number(groups.filter((g) => g.leaderGrade === "Average").length)}`;
    average.onclick = () =>
      showOverview(
        false,
        !overviewOpen && filter === "Average leaders"
          ? filters[0]
          : "Average leaders",
      );
    $("#am-list").onchange = ({ target }) => {
      const key = target.dataset.amSelect;
      if (!selectable.has(key)) return;
      if (target.checked) selectedLeads.add(key);
      else selectedLeads.delete(key);
      syncSelection();
    };
    $("#am-select-all").onclick = () => {
      for (const key of selectable.keys()) selectedLeads.add(key);
      syncSelection();
    };
    $("#am-clear-selection").onclick = () => {
      selectedLeads.clear();
      syncSelection();
    };
    $("#am-pin-selected").onclick = pinSelected;
    const human = $("#am-human");
    if (human) {
      const count =
        result().hmdbMatched ?? groups.filter((g) => g.human >= 0).length;
      human.textContent = `HMDB · ${number(count)} ${count === 1 ? "feature" : "features"}`;
      human.onclick = () => {
        if (overviewOpen) return showOverview(false, humanFilter);
        const control = $("#am-filter");
        control.value = filter === humanFilter ? filters[0] : humanFilter;
        control.dispatchEvent(new Event("change"));
      };
    }
    // On return from Statistics a new contrast may have replaced the old one.
    const last = activeTest?.label;
    tests = matchReview.comparisons(result(), all(), p.statistics?.[mode]);
    activeTest = matchReview.windowFor(
      tests.find((x) => x.label === last) || tests[0],
      result().settings,
    );
    testPicker();
    $("#am-ions").onclick = () => showOverview(false);
    $("#am-stats").onclick = () => showOverview(true);
    if ($("#am-strong")) {
      $("#am-strong").onclick = () =>
        showOverview(
          false,
          !overviewOpen && filter === "Strong leaders"
            ? filters[0]
            : "Strong leaders",
        );
      $("#am-strong-csv").onclick = () => audit(result(), true);
    }
    if ($("#am-all"))
      $("#am-all").onclick = () =>
        run(result().screen?.term || "", true).catch(fail);
    $("#am-filter").value = filter;
    $("#am-find").value = query;
    $("#am-find").oninput = (e) => {
      query = e.target.value.trim().toLowerCase();
      offset = 0;
      refresh();
    };
    $("#am-filter").onchange = (e) => {
      filter = e.target.value;
      const rows = index.get(current);
      alternative = Math.max(
        0,
        rows?.findIndex((x) =>
          leaderFilters.includes(filter) || levels.includes(filter)
            ? x.rank === 1
            : filter === humanFilter
              ? x.sources.HMDB
              : ["LIPID MAPS", "METLIN"].includes(filter)
                ? x.sources[filter]
                : filter in modelFilters
                  ? sections(result(), x)?.[modelFilters[filter]]?.points > 0
                  : matchReview.isPin(p.features[current], x),
        ) ?? 0,
      );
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
    if ($("#am-lipid-csv"))
      $("#am-lipid-csv").onclick = () => {
        const fields = [
          "name",
          "family",
          "formula",
          "adduct",
          "ppm",
          "cosine",
          "weighted",
          "reverse",
          "matched",
          "coverage",
          "score",
          "diagnostic",
          "chains",
          "passes",
        ];
        csv("msdial-lipid-leads", [
          [
            "feature_key",
            "workflow",
            "evidence",
            "tested",
            "passed",
            "rank",
            ...fields,
          ],
          ...Object.entries(result().lipids).flatMap(([key, d]) =>
            d.hits.map((hit, i) => [
              key,
              workflowName(result().settings),
              "in silico",
              d.tested,
              d.passed,
              i + 1,
              ...fields.map((k) =>
                k === "chains" ? hit.chains.join("|") : hit[k],
              ),
            ]),
          ),
        ]);
      };
    if ($("#am-neighbor-csv"))
      $("#am-neighbor-csv").onclick = () => {
        const cols = [
          "rank",
          "name",
          "key",
          "referenceMz",
          "adduct",
          "score",
          "reason",
          "accession",
          "chemicalClass",
          "smiles",
        ];
        const rows = [["feature_key", ...cols]];
        for (const [key, hits] of Object.entries(
          result().models.ms2query.neighbors,
        ))
          for (const hit of hits)
            rows.push([key, ...cols.map((col) => hit[col])]);
        csv("MS2Query-neighbors", rows);
      };
    $("#am-info").onclick = () => info(result());
    refresh();
  }

  // Large provider libraries live once per desktop. Study-specific evidence
  // stays in the project for reproducible reruns and portable snapshots.
  function sourceLabel(kind, source) {
    if (!source)
      return (
        {
          hmdb: "ChEBI links available · add HMDB records to search by mass",
          hmdb_ms:
            "No experimental spectra · use the separate HMDB MS² XML archive",
          metlin: "No licensed export installed · local import only",
          extended:
            "Not installed · 22 public collections from GNPS2 · 2.3 GB download, 6 minutes on a fast connection",
          lipidmaps: "LMSD structures · 4 MB index",
          msdial: `In silico spectra · ${mode === "POS" ? 25 : 40} MB index`,
        }[kind] || "No reference library installed"
      );
    if (source.damaged) return "Damaged. Download or index it again";
    return `${source.filename} · ${number(source.count)} ${["gnps", "extended", "hmdb_ms", "msdial"].includes(kind) ? "spectra" : "records"} · ${number(source.skipped)} skipped${source.missing?.length ? ` · ${counted(source.missing.length, "collection")} unavailable (${source.missing.join(", ")}). Download again to complete. All 2.3 GB are fetched and this library stays until then` : ""}`;
  }
  async function install(kind, file, installed) {
    const text = $("#am-" + kind + "-source"),
      fields = $("#am-config fieldset");
    const settings = { source: kind === "msdial" ? atlasKey() : kind };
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
      installed?.(kind, source);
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
    const source = (kind, title, accept, format, download) => {
      const installed = sources[kind === "msdial" ? atlasKey() : kind];
      return `<div class="am-source row wrap">
      <div class="space">${check(kind, title)}<div class="small" id="am-${kind}-source">${esc(sourceLabel(kind, installed))}</div></div>
      ${
        hosted
          ? ""
          : `${download ? `<button type="button" data-am-download="${kind}" id="am-${kind === "gnps" ? "" : kind + "-"}download">Download ${download}</button>` : ""}
      <button type="button" data-load="${kind}">${installed ? "Replace" : "Index"} ${format}</button><input id="am-file-${kind}" type="file" accept="${accept}" hidden>`
      }</div>`;
    };
    overlay(
      "Auto-match settings · " + mode,
      `<form id="am-config"><fieldset>
      <label>Identification workflow<select id="am-opt-workflow" data-opt="workflow">
        <option value="combined">Combined evidence</option>
        <option value="classic" ${o.workflow === "classic" ? "selected" : ""}>Classic database workflow</option>
        <option value="tiers" ${o.workflow === "tiers" ? "selected" : ""}>Evidence tiers</option>
        <option value="odds" ${o.workflow === "odds" ? "selected" : ""}>Open-world odds</option>
      </select></label>
      <p class="small" id="am-workflow-note" aria-live="polite"></p>
      <div id="am-tier-settings" hidden>
      <div class="am-fields">
      ${input("minExplained", "Min explained intensity (0–1)", 0, 1)}
      ${input("minSpectralGap", "Min spectral cosine lead", 0, 1)}
      ${input("tierBlankRatio", "Min median sample / blank", 0, 1e6)}
      ${input("minQcDetection", "Pooled QC detection > (%)", 0, 99.99)}
      </div>
      <p class="small">For a paired standard, enter your LC method below. Link an authentic RT row to an experimental MSP with matching Method, StandardID, full key and ion form. Verify competing isomers before reporting.</p></div>
      <div id="am-odds-settings" hidden>
      <div class="am-fields">
      ${input("minConfidence", "Min confidence (0.5–0.99)", 0.5, 0.99)}
      </div>
      <p class="small">Points, minimum lead and database bonuses are not used. Without a linked MS² spectrum an ion keeps its candidates and receives no odds.</p></div>
      <div class="am-fields">
      <label>Search scope${sel("am-scope", scopes, o.scope)}</label>
      ${input("alpha", "ASCA+ feature BH q", 1e-10, 1)}
      ${input("nearPercent", "Near q · % above cutoff", 0, 100)}
      ${input("ppm", "Mass tolerance (ppm)", 0.1, 50)}
      <label>Study species${sel("am-species", ["Unspecified", "Rat", "Mouse", "Human", "Other"], o.species)}</label>
      <label>Specimen<input data-opt="matrix" value="${esc(o.matrix)}" placeholder="e.g. plasma" maxlength="160"></label></div>
      <div class="row wrap am-options"><b>Thresholds</b><button type="button" data-preset="strict">Strict</button><button type="button" data-preset="balanced">Balanced</button><button type="button" data-preset="explore">Exploratory</button></div>
      <div class="am-fields" id="am-points-settings">
      ${slider("minScore", "Pin score / 100", 50, 100)}
      ${slider("margin", "Minimum lead", 1, 50)}
      ${slider("hmdbWeight", "HMDB bonus (max)", 0, 10)}
      ${slider("rodentWeight", "Rodent bonus (max)", 0, 10)}</div>
      <div class="small" id="am-weight-summary" aria-live="polite"></div>
      <h3>Pinning options</h3>
      <div class="row wrap am-options">${check("autoPin", "Enable automatic pins")}${check("preview", "Show ? provisional single leads")}${check("requireQC", "Require both blank and QC data")}</div>
      <div id="am-opt-pinPolicy" role="radiogroup" aria-label="Automatic pinning policy">
      ${Object.entries(pinPolicies)
        .map(
          ([key, [name, note]]) =>
            `<label class="am-pin-choice"><input type="radio" name="pinPolicy" data-opt="pinPolicy" id="am-policy-${key}" aria-label="${name}" value="${key}" ${o.pinPolicy === key ? "checked" : ""}><span><b>${name}</b><small>${note}</small></span></label>`,
        )
        .join("")}</div>
      <p class="small">Save and rerun matching to apply the policy. <span id="am-policy-note"></span> Manual pins and locked features are protected. Review all leaves assignments unchanged.</p>
      <h3>Ion forms · ${mode}</h3>
      <div class="row wrap am-options">${forms[mode].map((form) => `<label class="am-tick"><input type="checkbox" name="am-form" value="${form}" ${o.adducts.includes(form) ? "checked" : ""}>${form}</label>`).join("")}</div>
      <h3>Reference libraries</h3>
      ${hosted ? "" : check("autoDownload", "Fetch missing libraries and set up MIST on first eligible search (about 480 MB for MIST)")}
      <div class="am-source">${check("chebi", "ChEBI 258 · 33,352 neutral entries")}</div>
      <div class="am-source">${check("rodents", "Rodent occurrence · published study annotations")}</div>
      ${source("gnps", "GNPS · spectral library", ".mgf,.txt", "MGF", "GNPS-LIBRARY")}
      ${source("extended", "Extended MS² · Open-world odds only", ".mgf,.txt", "MGF", "GNPS2 collections")}
      ${source("hmdb", "HMDB · human candidates for all species", ".xml,.zip,.csv,.tsv,.txt", "XML / ZIP / table", "HMDB")}
      ${source("hmdb_ms", "HMDB · experimental MS² paired to HMDB structures", ".xml,.zip", "XML / ZIP")}
      ${source("metlin", "METLIN · authorized structures or spectra", ".csv,.tsv,.msp,.mgf,.txt", "table / MSP / MGF")}
      ${source("lipidmaps", "LIPID MAPS · LMSD structures", ".sdf,.zip", "SDF / ZIP", "LMSD")}
      ${source("msdial", "MS-DIAL · predicted lipid spectra · " + mode, ".msp", "MSP", "VS69 " + mode)}
      <p class="small"><a target="_blank" rel="noopener noreferrer" href="https://lipidmaps.org/databases/lmsd/download">LIPID MAPS</a> adds structures by exact mass. <a target="_blank" rel="noopener noreferrer" href="https://zenodo.org/records/10953284">MS-DIAL VS69</a> screens lipid classes and chain signals from linked fragments. Its predicted entries cannot earn an exact pin.</p>
      <p class="small">METLIN requires an authorized local export. Supply METLIN_ID, Name and SMILES for a structure table. Spectra require a compatible precursor and adduct. Only explicitly experimental references can support a pin.</p>
      <p class="small">HMDB searches human records by mass even for rat and mouse studies. Set its bonus to zero to keep candidates without adding points. No rodent record is required.</p>
      <p class="small">${hosted ? "Install large libraries using the desktop app." : "GNPS and HMDB structure indexes total 40 MB. METIR keeps a local copy. No study data is sent."} <a target="_blank" rel="noopener noreferrer" href="https://hmdb.ca/about">HMDB 5.0 · Wishart et al.</a> · <a target="_blank" rel="noopener noreferrer" href="https://creativecommons.org/licenses/by-nc/4.0/">CC BY-NC 4.0</a>. Commercial use needs permission. <a target="_blank" rel="noopener noreferrer" href="https://hmdb.ca/downloads">Official files ↗</a></p>
      <details class="am-group"><summary>Evidence steps and tolerances</summary>
       <p class="small" id="am-advanced-note" hidden><strong>Open-world odds does not use the MIST, MS2Query, cosine and fragment values below.</strong> They belong to the other workflows.</p>
       <div class="row wrap am-options">${["isotope", "adduct", "sirius", "ms2", "ms2query", "retention", "biology"].map((k) => check(k, names[k])).join("")}</div>
       <p class="small"><strong>MIST runs automatically on compatible positive spectra.</strong> It checks whether the proposed structure beats other structures with the same formula and ion form. MS2Query analogs stay separate. Both models share 44 points proportionally with SIRIUS and MS² library matches.</p>
       <div class="am-fields">
       ${slider("ms2queryWeight", "MS2Query points (max)", 0, 35)}
       ${input("minQueryScore", "Minimum MS2Query score", 0, 1)}
       ${input("ms2queryTopK", "MS2Query neighbors", 1, 10, 1)}
       ${slider("mistWeight", "MIST points (max)", 1, 35)}
       ${input("minMistScore", "Minimum MIST cosine", 0, 1)}
       ${input("mistMargin", "MIST cosine lead", 0.001, 1)}
       ${input("mistFragmentPpm", "MIST fragment ± ppm", 0.1, 100)}
       ${input("mistMinPeaks", "MIST assigned fragments", 1, 10, 1)}
       <label>MIST instrument${sel("am-opt-mistInstrument", ["Unknown", "Orbitrap", "QTOF"], o.mistInstrument, 'data-opt="mistInstrument"')}</label></div>
       <div class="am-fields">
       ${input("rtWindow", "Coelution (min)", 0, 10)}${input("minCorrelation", "Ion correlation", 0, 1)}
       ${input("rtTolerance", "Standard RT ± min", 0.001, 10)}${input("fragmentDa", "Fragment ± Da", 0.0001, 1)}
       ${input("minCosine", "Minimum cosine", 0.1, 1)}${input("minFragments", "Matched fragments", 2, 100, 1)}
       ${input("minLipidScore", "Classic / lipid similarity", 0, 1)}
       ${input("minLipidCoverage", "Min reference coverage", 0, 1)}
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
      <p class="small">Use full InChIKey, chebi_id or neutral SMILES with rt_min and authentic (yes/no). For occurrence use database, matrix and evidence. MGF requires FEATURE_ID linked to your row ID. Classic and Evidence tiers need SpectrumType set to experimental or measured in a study MSP. Study attachments are saved in the project. Standards up to 4 MiB, spectra up to 16 MiB per file.</p>
      <button id="am-template" type="button">Standards CSV template</button></details>
      <div class="row wrap am-save"><button type="button" id="am-defaults">Restore defaults</button><b class="space"></b><button type="submit" class="accent">Save settings</button></div>
    </fieldset></form>`,
      true,
    );
    for (const b of $$("[data-am-download]"))
      b.onclick = () =>
        install(b.dataset.amDownload, null, noted).catch(fail);
    // Restore the user's free choices on leaving a workflow with fixed steps.
    const locked = {
      combined: {},
      classic: { ms2: true, ms2query: true, sirius: false },
      tiers: { ms2: true, retention: true, preview: false },
      odds: { ms2: true, ms2query: false, preview: false },
    };
    const freeChoices = ["ms2", "ms2query", "sirius", "retention", "preview"];
    // The odds have their own pin policy. Switching keeps both choices.
    const policies = $("#am-opt-pinPolicy"),
      policy = () => $('[name="pinPolicy"]:checked')?.value || "strong",
      choose = (key) => ($("#am-policy-" + key).checked = true);
    let previous = o.workflow === "odds" ? "odds" : "combined";
    choose(policy());
    policies.dataset.odds = pinPolicies[o.oddsPolicy] ? o.oddsPolicy : "shared";
    policies.dataset.combined = pinPolicies[o.combinedPolicy]
      ? o.combinedPolicy
      : "strong";
    const noted = (kind, source) => {
      sources[kind === "msdial" ? atlasKey() : kind] = source;
      syncWorkflow();
    };
    function syncWorkflow() {
      const workflow = $("#am-opt-workflow").value;
      const classic = workflow === "classic",
        tiered = workflow === "tiers",
        odds = workflow === "odds";
      // A field that disappears must not keep a value that blocks saving.
      for (const field of $$(
        odds ? "#am-points-settings [data-opt]" : "#am-opt-minConfidence",
      ))
        if (field.value === "" || !field.validity.valid)
          field.value = defaults[field.dataset.opt];
      $("#am-odds-settings").hidden = !odds;
      $("#am-opt-minConfidence").disabled = !odds;
      for (const id of ["#am-points-settings", "#am-weight-summary"])
        $(id).hidden = odds;
      // This workflow claims connectivity only, so a shared name is its
      // natural result. Give the earlier choice back on leaving.
      const side = odds ? "odds" : "combined";
      if (side !== previous) {
        policies.dataset[previous] = policy();
        choose(policies.dataset[side]);
        previous = side;
      }
      // Rivals already carry their own chance, so no A / B label is made.
      const review = $("#am-policy-review");
      if (odds && review.checked) choose("shared");
      review.closest("label").hidden = odds;
      $("#am-policy-note").textContent = odds
        ? "A shared name needs the same confidence and at least one supporting fragment. Stereoisomers or tautomers stay open. Quality checks still apply."
        : "Local MS², the score threshold and quality checks are required for shared names and ambiguous labels.";
      $("#am-policy-shared").closest("label").querySelector("small").textContent =
        odds
          ? "Also pin a shared name, such as phenylalanine, when only stereoisomers or tautomers stay open."
          : pinPolicies.shared[1];
      $("#am-advanced-note").hidden = !odds;
      $("#am-tier-settings").hidden = !tiered;
      for (const field of $$("#am-tier-settings input"))
        field.disabled = !tiered;
      $("#am-opt-minBlankRatio").closest("label").hidden = tiered;
      $("#am-opt-minBlankRatio").disabled = tiered;
      $("#am-workflow-note").textContent = odds
        ? "Compares each spectrum with library references and with computed pieces of every candidate, then states one confidence. “None of these” is always a possible answer. Each ion needs linked MS² fragments. Runs offline without MIST or MS2Query." +
          (hosted || sources.extended ? "" : " Install Extended MS² below for many more matches.")
        : tiered
        ? "Paired standards rank first, then experimental MS² matches, then other hypotheses. Only corroborated experimental matches can auto-pin. Close spectra stay unresolved. Scores order candidates within each tier."
        : classic
          ? "Mass search → local MS² comparison → MS2Query and positive-ion MIST → standard RT when available. Good requires a measured library match. SIRIUS is excluded. Without linked scans the result is a shortlist for review."
          : "Combine mass, ion patterns, spectra, SIRIUS, models and standards. Choose Classic to require a local fragment comparison for every Good result.";
      for (const key of freeChoices) {
        const node = $("#am-opt-" + key);
        const fixed = locked[workflow]?.[key];
        if (fixed != null && !node.disabled)
          node.dataset.prior = String(
            locked[o.workflow]?.[key] != null && node.dataset.prior == null
              ? (o.combinedToggles?.[key] ?? defaults[key])
              : node.checked,
          );
        if (fixed != null) node.checked = fixed;
        else if (node.disabled) node.checked = node.dataset.prior === "true";
        node.disabled = fixed != null;
      }
      const weight = $("#am-opt-ms2queryWeight");
      weight.min = $('[data-slider="ms2queryWeight"]').min = classic ? 1 : 0;
      if (classic && !Number(weight.value))
        weight.value = defaults.ms2queryWeight;
      syncSliders();
    }
    $("#am-opt-workflow").onchange = syncWorkflow;
    function syncPinPolicy() {
      const enabled = $("#am-opt-autoPin").checked;
      for (const choice of $$('[name="pinPolicy"]')) choice.disabled = !enabled;
    }
    $("#am-opt-autoPin").onchange = syncPinPolicy;
    syncPinPolicy();
    syncWorkflow();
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
      strict: [90, 15, 0.01, 3, 0.9, 6, 0.95],
      balanced: [75, 10, 0.05, 5, 0.8, 3, 0.85],
      explore: [65, 5, 0.1, 10, 0.7, 3, 0.75],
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
          "minConfidence",
        ].forEach((key, i) => {
          // Hidden thresholds of the other workflows stay as the user set them.
          const odds = $("#am-opt-workflow").value === "odds";
          if (
            ["alpha", "ppm"].includes(key) ||
            (key === "minConfidence") === odds
          )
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
        if (picker.files[0]) install(k, picker.files[0], noted).catch(fail);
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
      $("#am-opt-workflow").value = defaults.workflow;
      syncWorkflow();
      policies.dataset.odds = "shared";
      for (const field of $$("[data-opt]")) {
        const value = defaults[field.dataset.opt];
        if (field.type === "radio") field.checked = field.value === value;
        else if (field.type === "checkbox") field.checked = value;
        else field.value = value;
      }
      syncPinPolicy();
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
          "standard_id",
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
      if (el.type === "radio" && !el.checked) continue;
      o[el.dataset.opt] =
        el.type === "checkbox"
          ? el.checked
          : el.type === "number"
            ? el.valueAsNumber
            : el.value.trim();
    }
    if (["classic", "tiers", "odds"].includes(o.workflow)) {
      o.combinedToggles = Object.fromEntries(
        ["ms2", "ms2query", "sirius", "retention", "preview"]
          .filter((key) => $("#am-opt-" + key).disabled)
          .map((key) => [key, $("#am-opt-" + key).dataset.prior === "true"]),
      );
    }
    // Keep the choice of the workflows that are not selected now.
    const policies = $("#am-opt-pinPolicy").dataset;
    if (o.workflow === "odds") o.combinedPolicy = policies.combined;
    else if (policies.odds !== "shared") o.oddsPolicy = policies.odds;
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
    exploreButton,
    reveal,
    options,
    payload,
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
