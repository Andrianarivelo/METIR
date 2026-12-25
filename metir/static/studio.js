"use strict";
// The active project has a local revision history. External queries remain opt-in.
// The remaining variables describe view state and never change the underlying fit.
let p,
  mode = "POS",
  page = "explore",
  term = "",
  selected = "",
  query = "",
  filter = "",
  order = "effect",
  asc = false,
  tab = "map",
  fig = 0,
  hosted = false,
  statsTab = "PCA",
  reviewTab = "Overview",
  dirty = false;
let noticeTimer;
function notify(s) {
  const el = $(".toast");
  clearTimeout(noticeTimer);
  el.textContent = s;
  el.hidden = false;
  noticeTimer = setTimeout(() => (el.hidden = true), 4700);
}
function fail(err) {
  const box = $("#modal").open && $("#err");
  if (!box) return notify(err.message);
  box.textContent = err.message;
  // A long dialog can hide its message far below the button.
  box.scrollIntoView({ block: "nearest" });
}
async function api(action, payload = {}) {
  const done = activity.begin();
  try {
    const res = await fetch("/api/" + action, {
      method: "POST",
      headers: { "X-Metir": "studio", "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const d = await res.json();
    if (!res.ok) throw Error(d.error);
    return d;
  } finally {
    done();
  }
}
function save(filename, content, type = "text/plain") {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([content], { type }));
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 60000);
}
function overlay(title, html, wide = false) {
  const m = $("#modal");
  m.className = wide ? "wide" : "";
  m.innerHTML = `<div class="row"><h2>${esc(title)}</h2><b class="space"></b>${action("close", icon("close"), "ghost", "Close")}</div>${html}<div id="err"></div>`;
  if (!m.open) m.showModal();
}
const close = () => $("#modal").close();
const empty = (title, text, button = "") =>
  `<div class="empty"><strong>${esc(title)}</strong><p>${esc(text)}</p>${button}</div>`;
const options = (a, v) =>
  a
    .map((k) => `<option ${k === v ? "selected" : ""}>${esc(k)}</option>`)
    .join("");
const sel = (id, a, v, attr = "") =>
  `<select id="${id}" ${attr}>${options(a, v)}</select>`;
const btn = (a, ic, text, cls = "") => action(a, icon(ic) + text, cls);
const compound = (f) => f?.candidates?.[f.choice ?? 0];
// Only promote a prediction when the structure agrees with its basic chemistry.
function family(f) {
  const c = f.reference && f.reference.inchikey !== compound(f)?.inchikey ? f.reference : compound(f),
    cp = f.canopus;
  const compatible = !(c?.formula && cp?.formula && cp.formula !== c.formula);
  return (
    (compatible && cp?.family) ||
    (!c?.np?.alert && c?.np?.class?.join(", ")) ||
    c?.family ||
    ""
  );
}
const display = (f) =>
  f?.reference?.name ||
  compound(f)?.name ||
  compound(f)?.iupac ||
  compound(f)?.formula ||
  (f?.matchPreview?.name && "? " + f.matchPreview.name) ||
  "Unassigned";
const all = () => Object.values(p.features).filter((f) => f.mode === mode);
const importance = (f) =>
  f.effects[term]?.share ??
  (f.effects[term]?.rank
    ? 1 / f.effects[term].rank
    : Math.abs(f.effects[term]?.loading ?? 0));
const sources = () => [
  ...new Set(all().flatMap((f) => Object.keys(f.effects))),
];
const model = () => p.models[mode].find((m) => m.term === term);
const fields = () => analysisFields();
const groupNames = () => [
  ...new Set(Object.values(p.samples[mode]).map((s) => s[fields()[0]])),
];
const statuses = ["Open", "Prioritise", "Hold", "Exclude"];
// Search and filter a copy so exports still have access to every row.
function sorted() {
  const retained =
    filter === "Retained"
      ? new Set(
          activeData()
            ?.metrics.filter((m) => m.retained)
            .map((m) => m.id),
        )
      : null;
  // Evaluate only the chosen sort key for large raw alignments.
  const values =
    {
      name: display,
      family,
      effect: importance,
      review: (f) => f.status,
    }[order] || ((f) => f[order]);
  return all()
    .filter(
      (f) =>
        (!term || f.effects[term]) &&
        (!query ||
          [
            f.id,
            display(f),
            f.mz,
            compound(f)?.formula,
            compound(f)?.inchikey,
            family(f),
            f.notes,
            f.matchPreview?.name,
            f.reference?.inchikey,
            f.reference?.formula,
            f.reference?.name,
            f.reference?.id,
          ]
            .join(" ")
            .toLowerCase()
            .includes(query.toLowerCase())) &&
        (!filter ||
          retained?.has(f.id) ||
          (filter === "Selected" && f.target) ||
          (filter === "Pinned hypotheses" && f.reference) ||
          (filter === "With structure" && (f.reference || compound(f))) ||
          (filter === "No structure" && !f.reference && !compound(f)) ||
          filter === f.status ||
          filter === "family:" + family(f)),
    )
    .sort((a, b) => {
      const x = values(a),
        y = values(b);
      if (x == null || y == null) return (x == null) - (y == null);
      return (
        (asc ? 1 : -1) *
        (typeof x === "number" ? x - y : byName(String(x), String(y)))
      );
    });
}
function header() {
  $("#head").innerHTML =
    `<div class="logo"><img src="mark.svg" alt="">METIR</div>${studyFiles.bar()}<div class="divider"></div>
 <button class="ghost title" data-act="project" title="${esc(studyFiles.linked()?.path || "Study manager")}">${icon("files")}<span>${esc(p.title)}</span>⌄</button>
 ${p.demo ? '<span class="tag warn">Synthetic demo</span>' : `<button id="save-state" class="ghost small" data-act="history">${esc(saveState())}</button>`}
 <b class="space"></b>${hosted ? btn("release", "download", "Get desktop", "soft") : ""}
 ${action("tour", icon("compass") + "Tour", "ghost", "Guided tour: explains this page and every analysis step")}${btn("import", "plus", "Import")}${btn("save", "save", "Save", "ghost")}${btn("export", "export", "Export", "accent")}`;
  let pages = {
    pipeline: "Pipeline",
    mzmine: "MZmine",
    metadata: "Metadata",
    processing: "Processing",
    pca: "Study PCA",
    explore: "Explore",
    search: "Search",
    results: "Evidence",
    asca: "ASCA+",
    fit: "Statistics",
    insights: "Insights",
    pathways: "Pathways",
    dual: "Combine",
    blocks: "Blocks",
    classes: "Classes",
    figures: "Figures",
    transfer: "SIRIUS",
    files: "Study",
    help: "Guide",
  };
  $("nav").innerHTML = Object.entries(pages)
    .map(([id, title]) =>
      action(
        "go-" + id,
        icon(id, 21) + title,
        page === id ? "active" : "",
        title,
      ),
    )
    .join("");
}
function pageTop(title, tools = "", factor = false) {
  const terms = sources();
  return `<div class="top row"><h1>${esc(title)}</h1><b class="space"></b>${tools}${factor && terms.length ? `<span class="small">Effect</span><select id="term" aria-label="ASCA effect"><option value="">All features</option>${options(terms, term)}</select>` : ""}<div class="seg">${["POS", "NEG"].map((x) => action("mode-" + x, x === "POS" ? "+ POS" : "− NEG", x === mode ? "on" : "")).join("")}</div></div>`;
}
const card = (heading, body, tools = "", cls = "") =>
  `<section class="${cls}"><div class="bar row"><h3>${heading}</h3><b class="space"></b>${tools}</div>${body}</section>`;
const tools = () =>
  action("svg", icon("download"), "icon", "Download charts as SVG, PNG or PDF");
// Limit table DOM size while keeping the map, keyboard navigation, search,
// rankings and exports on the full filtered list. Follow the selected ion.
const rowsPerPage = 400;
function featureRange(data) {
  if (data.length <= rowsPerPage) return "";
  const current = Math.floor(
    Math.max(
      0,
      data.findIndex((f) => f.key === selected),
    ) / rowsPerPage,
  );
  const ranges = Array.from(
    { length: Math.ceil(data.length / rowsPerPage) },
    (_, i) =>
      `<option value="${i}" ${i === current ? "selected" : ""}>${i * rowsPerPage + 1}–${Math.min(data.length, (i + 1) * rowsPerPage)}</option>`,
  );
  return `<select id="feature-range" aria-label="Visible feature rows" title="Visible feature rows">${ranges.join("")}</select>`;
}
function explore() {
  const data = sorted();
  if (!data.find((f) => f.key === selected)) selected = data[0]?.key || "";
  let f = p.features[selected];
  return (
    pageTop("Feature explorer", "", true) +
    `<div class="split"><div class="workspace">${card(
      "Feature map",
      '<div id="cloud"></div>',
      `<div class="row legends">${dot(colors[0], "Structure")}${dot(colors[1], "Class only")}${dot("#7290b7", "Unknown")}</div><b class="space"></b>${sel("map", ["RT × m/z", "Loading × m/z"], tab === "map" ? "RT × m/z" : "Loading × m/z")}${tools()}`,
      "mapcard",
    )}
 ${card(`Features <em>${data.length}</em>`, table(data), `${featureRange(data)}<div class="searchbox">${icon("search")}<input id="query" placeholder="Search ID, name, m/z…" value="${esc(query)}"></div>${sel("filter", ["All rows", ...(activeData() ? ["Retained"] : []), "Selected", "Pinned hypotheses", "With structure", "No structure", ...statuses, ...(filter.startsWith("family:") ? [filter] : [])], filter)}`, "listcard")}
 </div><aside>${f ? detail(f) : empty("No selection", "Choose a row or change the filter.")}</aside></div>`
  );
}
function table(data) {
  if (!data.length)
    return empty(
      "No matching rows",
      "Clear filters or import a feature list.",
      action("reset", "Clear filters"),
    );
  const mx = data.reduce((m, f) => Math.max(m, importance(f)), 1e-10);
  const i = Math.max(
    0,
    data.findIndex((f) => f.key === selected),
  );
  const start = i - (i % rowsPerPage);
  data = data.slice(start, start + rowsPerPage);
  return `<div class="scroll"><table><thead><tr>${Object.entries({
    id: "ID",
    name: "Candidate",
    mz: "m/z",
    rt: "RT (min)",
    effect: "ASCA+",
    review: "Review",
  })
    .map(
      ([k, v]) =>
        `<th data-act="sort-${k}">${v}${order === k ? (asc ? " ↑" : " ↓") : ""}</th>`,
    )
    .join("")}</tr></thead><tbody>${data
    .map((f) => {
      const e = f.effects[term],
        v =
          e?.share != null
            ? val(e.share, 2)
            : e?.rank
              ? "Rank " + esc(e.rank)
              : fmt(e?.loading, 3);
      return `<tr data-key="${esc(f.key)}" class="${selected === f.key ? "chosen" : ""}"><td class="mono">${esc(f.id)}</td><td title="${esc(family(f))}">${dot((f.reference || compound(f)) ? colors[0] : family(f) ? colors[1] : "#7290b7", display(f) !== "Unassigned" ? display(f) : family(f) || "Unassigned")}</td><td>${fmt(f.mz, 4)}</td><td>${fmt(f.rt)}</td><td title="Contribution (%), inverse rank bar, or signed PC1 loading"><div class="row"><div class="track"><div style="width:${(100 * importance(f)) / mx}%"></div></div>${v}</div></td><td>${f.target ? '<span class="mint">● </span>' : ""}${esc(f.status)}${matching.exploreButton(f)}</td></tr>`;
    })
    .join("")}</tbody></table></div>`;
}
let areaView = "Processed";
function group(f) {
  const m = model(),
    field = fields()[0],
    result = activeData();
  const metric = result?.metrics.find((row) => row.id === f.id);
  const processed = areaView === "Processed" && metric?.retained;
  let pairs = (
    processed
      ? result.samples
          .map((id, i) => [id, result.matrix[f.id][i]])
          .filter(([id]) => isBiological(p.samples[mode][id]))
      : Object.entries(f.areas)
  ).filter(([, v]) => v != null);
  let g = pairs.map(([id]) =>
    m
      ? m.group[m.ids.indexOf(id)] || "Other"
      : p.samples[mode][id]?.[field] ||
        p.samples[mode][id]?.sample_type ||
        "All",
  );
  return {
    ids: pairs.map(([id]) => id),
    values: pairs.map(([, a]) => a),
    g,
    processed,
    metric,
  };
}
function detail(f) {
  let c = f.reference || compound(f) || f.matchPreview,
    e = f.effects[term],
    { ids, values, g, processed, metric: screen } = group(f);
  let sections = ["Overview", "Evidence", "Review"];
  let info = `<div class="row"><span class="over">${mode} &nbsp; / &nbsp; FEATURE ${esc(f.id)}</span><b class="space"></b>${action("prev", icon("left"), "icon", "Previous feature")}${action("next", icon("right"), "icon", "Next feature")}</div>
 <h2>${esc(display(f))}</h2><div class="row wrap">${family(f) ? `<span class="tag">${esc(family(f))}</span>` : ""}<span class="small">${c ? "Tentative" : f.canopus ? "Class prediction" : "No structure"}</span></div>
 <div class="tabs">${sections.map((s) => action("detail-" + s, s, s === reviewTab ? "active" : "")).join("")}</div>`;
  if (reviewTab === "Overview") {
    info += `<div class="structure">${c?.smiles ? '<img id="structure" alt="Molecular structure">' : empty("Structure unavailable", "Import a candidate with SMILES.")}${c?.formula ? `<span>${esc(c.formula).replace(/\d+/g, (n) => "<sub>" + n + "</sub>")}</span>` : ""}</div>
 <div class="metrics">${metric("m/z", fmt(f.mz, 5))}${metric("RT (min)", fmt(f.rt))}${metric("Adduct", esc(c?.adduct || "—"))}</div>
 ${f.notes ? '<p class="caution">' + esc(f.notes) + "</p>" : ""}
 ${f.annotation ? "<p>MZmine annotation · " + esc(f.annotation) + "</p>" : ""}
 ${e?.rank ? "<p>" + esc(term) + " · partial R² rank " + esc(e.rank) + " · feature BH " + numberQ(e.q) + "</p>" : ""}
 ${e?.figures?.length ? action("showfig-" + Number(e.figures[0]), "View source plot") : ""}
 ${screen ? `<p class="${screen.retained ? "mint" : "warn"}">${screen.retained ? "Retained" : esc(screen.reasons.join(", "))} · QC RSD* ${val(screen.rsdStar)}</p>` : ""}
 <div class="row"><h3>Peak area</h3><b class="space"></b>${screen?.retained ? sel("area-view", ["Processed", "Original"], areaView) : ""}<span class="small">${values.length} samples</span></div>
 ${values.length ? strips(values, g, 317, 164, processed ? "Processed biological areas" : "Raw sample peak areas", ids, f.key) + `<div class="small center">${processed ? "Biological samples" : "Original areas"} · mean ± SD</div>` : empty("No intensities", "Load sample peak areas.")}
 <div class="rule"></div>${e && (e.share != null || e.loading != null) ? `<div class="row"><h3>${esc(term)}</h3><b class="space"></b><span class="small">${e.share == null ? "PC1 loading" : "Contribution"}</span><strong class="mint">${e.share == null ? fmt(e.loading, 3) : val(e.share, 2)}</strong></div>` : ""}
 <p>${esc(c?.context || "Review blanks, adducts and MS² support before assigning biological meaning.")}</p>`;
  } else if (reviewTab === "Evidence") {
    info += evidence(f);
  } else {
    info += `<h3>Rat plasma review</h3><p>${esc(c?.plasma || "No context assigned")} · ${esc(c?.basis || "Independent review needed")}</p><p>${esc(c?.context || "Check diet, handling, anticoagulants and blank samples.")}</p>
   <label>Decision${sel("decision", statuses, f.status)}</label><label>Notes and references<textarea id="notes" rows="6" placeholder="Record evidence, alternative identities or caveats…">${esc(f.notes)}</textarea></label>
   <p>${esc(
     Object.entries(f.effects)
       .map(
         ([k, v]) =>
           k + " · " + v.source + (v.section ? " section " + v.section : ""),
       )
       .join(" / "),
   )}</p>${btn("save", "save", "Save project")}`;
  }
  if (f.reference)
    info += `<div class="ins-note"><strong>Pinned hypothesis · ${esc(f.reference.source || "ChEBI")} ${esc(f.reference.id)}</strong><span>${esc(f.reference.name)} · ${f.reference.method === "auto" ? "Auto · " : "Manual · "}${esc(f.reference.adduct)} · ${fmt(f.reference.ppm, 3)} ppm. Confirm against a standard.</span>${action("unpin", "Remove pin", "ghost")}</div>`;
  return `<div class="inspect">${info}</div><div class="foot row">${action("target", icon(f.target ? "check" : "plus") + (f.target ? "Selected" : "Select for MS²"), f.target ? "soft" : "")}<b class="space"></b>${btn("lookup", "search", "Research")}</div>`;
}
const metric = (t, v) =>
  `<div><div class="small">${t}</div><strong>${v}</strong></div>`;
function evidence(f) {
  const c = compound(f),
    s = f.spectra || [],
    np = c?.np;
  let out = `<p>${esc(f.ranking || "No ranked candidates")} · ${f.candidates.length} structures</p>`;
  if (f.candidates.length > 1)
    out += `<select id="candidate">${f.candidates.map((a, i) => `<option value="${i}" ${compound(f) === a ? "selected" : ""}>${esc((a.rank ?? "—") + " · " + (a.name || a.formula || "Unnamed") + " · " + (a.score ?? "—"))}</option>`).join("")}</select>`;
  if (c) {
    if (["Unresolved order", "Tied leaders"].includes(f.ranking))
      out +=
        '<p class="warn">Ambiguous ranking. The first listed structure is only a preview.</p>';
    out += `<div class="metrics">${metric("Rank", esc(c.rank || "—"))}${metric("CSI score", fmt(c.score))}${metric("Exact conf.", fmt(c.confidence, 3))}</div>${c.warning ? `<p class="warn">${esc(c.warning)}</p>` : ""}
   <h3>Structural evidence</h3><p class="mono">${esc(c.inchikey || "No InChIKey")}</p><p>${esc(c.iupac || "IUPAC name pending")}</p>
   ${c.cid ? `<p>PubChem CID ${esc(c.cid)}</p>` : c.inchikey?.length === 27 ? btn("iupac", "search", "Get IUPAC from PubChem") : ""}
   <h3>Classification</h3><p>${esc(c.family || "No local family")} · ${esc(c.basis || "Imported")}</p>
   ${np ? `<p>NPClassifier<br>${esc([np.pathway.join(", "), np.superclass.join(", "), np.class.join(", ")].filter(Boolean).join(" → ") || "No prediction")}</p><p class="warn">${esc(np.alert)}</p>` : c.smiles ? btn("classify", "classes", "Run NPClassifier") : ""}`;
  }
  return (
    out +
    `<p>CANOPUS · ${esc(f.canopus?.family || "No result")}${f.canopus?.formula && c?.formula && f.canopus.formula !== c.formula ? '<br><span class="warn">Formula mismatch. Review the class separately.</span>' : ""}</p><h3>Spectral matches</h3>${s.map((a) => `<p>${esc(a.name)} · cosine ${fmt(a.cosine)} · ${a.analog ? "analog only" : "library hit"}${a.key && c?.inchikey && a.key.slice(0, 14) !== c.inchikey.slice(0, 14) ? " · conflicting connectivity" : ""}</p>`).join("") || "<p>No library evidence loaded.</p>"}<p>Assignments are tentative. Confirm with a reference standard, retention time and MS².</p>`
  );
}
function drawMap() {
  const el = $("#cloud");
  if (el) {
    const size = el.clientWidth + "x" + el.clientHeight;
    if (el.dataset.size === size) return;
    el.dataset.size = size;
    el.innerHTML = cloud(
      sorted(),
      selected,
      tab,
      Math.max(520, el.clientWidth),
      Math.max(225, el.clientHeight - 30),
    );
    attachPlots();
  }
}
const observe = new ResizeObserver(drawMap);
async function render(keep = false) {
  const offset = keep ? $(".scroll")?.scrollTop : 0;
  const inspectOffset = keep ? $(".inspect")?.scrollTop : 0;
  if (term && !sources().includes(term)) term = sources()[0] || "";
  header();
  observe.disconnect();
  $("#main").innerHTML =
    stageBar() +
    {
      pipeline: pipelinePage,
      metadata: metadataPage,
      processing: processingPage,
      pca: studyPca.page,
      mzmine: mzminePage,
      explore,
      results: evidencePage,
      asca,
      classes,
      pathways: pathways.page,
      dual: dual.page,
      blocks: blocks.page,
      figures,
      transfer,
      files,
      help,
      search: searchPage,
      insights: insights.page,
      fit: statistics,
    }[page]();
  if (page === "blocks") blocks.bind();
  if (page === "pathways") pathways.bind();
  if (page === "dual") dual.bind();
  if (page === "transfer") spectralStudio.bind();
  if (page === "search") {
    references.bind();
    matching.bind();
  }
  if (page === "insights") insights.bind();
  if (page === "metadata") bindGrid();
  if (page === "processing") bindProcessing();
  if (page === "pca") studyPca.bind();
  if (["fit", "asca", "classes"].includes(page)) {
    for (const chart of $$("main svg[role=img]"))
      chart.classList.add("plot-export");
  }
  attachPlots();
  if ($("#cloud")) {
    observe.observe($("#cloud"));
    drawMap();
    if ($(".inspect")) $(".inspect").scrollTop = inspectOffset || 0;
    if ($(".scroll")) $(".scroll").scrollTop = offset || 0;
    const el = $("#structure");
    if (el) {
      let r = await api("draw", {
        smiles: (p.features[selected].reference || compound(p.features[selected]) || p.features[selected].matchPreview).smiles,
      });
      if (r.svg)
        el.src =
          "data:image/svg+xml;charset=utf-8," + encodeURIComponent(r.svg);
      else el.alt = "Invalid or unsupported SMILES";
    }
  }
}

const wrap = (s) => '<div class="page">' + s + "</div>";
function asca() {
  if (p.saved?.[mode]?.effects && !model())
    return (
      pageTop(
        "ASCA+ · saved tests",
        btn("resulttab-0", "results", "Evidence"),
        true,
      ) + wrap(matching.asca(null,all().filter(f=>f.effects[term]))+overviewPage())
    );
  const m = model(),
    data = all()
      .filter((f) => f.effects[term])
      .sort((a, b) => importance(b) - importance(a));
  const title = pageTop(
    "ASCA+",
    (p.saved?.[mode]?.effects
      ? btn("resulttab-0", "results", "Saved tests")
      : "") + btn("fit", "settings", "Fit model"),
    true,
  );
  if (!data.length)
    return (
      title +
      wrap(
        empty(
          "Start with an effect",
          "Import an ASCA+ selection or fit a model with categorical factors and optional covariates.",
          btn("import", "plus", "Import data"),
        ),
      )
    );
  const largest = Math.max(importance(data[0]), 1e-10);
  const contributors=matching.contributors(data);
  const drivers = contributors.rows
    .slice(0, 20)
    .map((f) => {
      const e = f.effects[term];
      return `<button data-key="${esc(f.key)}" class="driver" title="${esc(featureLegend(f))}"><span>${esc(featureLabel(f))}${matching.qLabel(f)}</span><div class="track"><div style="width:${(100 * importance(f)) / largest}%"></div></div><b>${e.share == null ? fmt(e.loading, 3) : val(e.share, 2)}</b></button>`;
    })
    .join("");
  const title2 = m
    ? `<div class="metrics large">${metric("Partial SS / total", val(m.partial, 2))}${metric("Effect PC1", val(m.pc))}${metric("Pseudo-F", fmt(m.F, 3))}${metric("Permutation p", fmt(m.p, 4))}${metric("BH q", fmt(m.q, 4))}</div>`
    : "";
  const text = m
    ? `<div class="pad"><h3>${esc(term)} · ${esc(modeling.interpretation(m))}</h3>
 ${m.design ? modeling.designSummary(m) : designWarning()}
 <p>${term.includes(" × ") ? "An interaction asks whether an effect changes across combinations of other factor levels. " : ""}The unique sum of squares is ${val(m.partial, 2)} of total variation. The first component captures ${val(m.pc)} of the fitted effect. ${esc(display(data[0]) === "Unassigned" ? "Feature " + data[0].id : display(data[0]))} contributes ${val(data[0].effects[term].share, 2)} of effect energy.</p>
 <p>The test concerns the whole profile. Inspect each group’s peak areas to assess direction. Component signs are arbitrary. Correlated ions may reflect one molecule.</p></div>`
    : `<div class="pad"><h3>Imported selection</h3><p>${data.length} features linked to ${esc(term)}. The table shows supplied contributions (%) or signed loadings where available. Selection alone gives no direction or significance.</p></div>`;
  return (
    title +
    wrap(
      title2 +
      matching.asca(m,data) +
      (m ? `<details class="model-output"><summary>Experimental design and all effects</summary>${modeling.summaryTable(p.models[mode])}${btn("asca-csv","download","Effects CSV")}</details>` : "") +
        `<div class="columns"><div>${card("Effect scores", m ? `<div class="pad">${strips(m.scores, m.group, 615, 292, "ASCA PC1 scores with residuals", m.ids)}<p>Projected residuals show individual samples. Lines and bands show mean ± SD.</p></div>` : text, m ? tools() : "")}${m ? card("Interpretation", text) : ""}${m ? `<p>Log₂(1 + area) · ${esc(m.scaling)} · ${esc(modeling.inference(m))} · BH over testable terms. Partial shares can overlap.</p>` : ""}</div>${card("Features by contribution or |loading|", contributors.tools + '<div class="drivers">' + drivers + "</div>")}</div>`,
    )
  );
}
function statistics() {
  const r = p.statistics?.[mode],
    t = pageTop(
      "Statistics",
      btn("go-blocks", "blocks", "Blocks") +
        btn("go-insights", "insights", "Insights", "soft") +
        btn("stats", "settings", "Analysis settings"),
    );
  if (!r)
    return (
      t +
      wrap(
        empty(
          "Compare two independent groups",
          "Compare groups with Welch tests or adjust for factors and numeric covariates. Explore PCA, volcano and heatmap plots.",
          btn("stats", "fit", "Set up analysis", "accent"),
        ),
      )
    );
  const levels = [...new Set(r.groups)].sort(byName),
    vol = statsTab === "Volcano",
    heat = statsTab === "Heatmap";
  const chart = heat ? heatmap(r) : scatterStats(r, vol);
  const leg = vol
    ? dot(colors[1], "Lower · q < 0.05") +
      dot(colors[0], "Higher · q < 0.05") +
      dot("#7893b7", "Other")
    : levels.map((x, i) => dot(colors[i % 8], x)).join("");
  const desc = vol
    ? "Select a dot to inspect a feature. Positive differences indicate higher values in the comparison group."
    : heat
      ? "Lowest raw p values, up to 25 features. Rows clustered by average linkage and Euclidean distance. Violet indicates lower z, mint higher z. Samples grouped by metadata."
      : r.method ? "PCA shows the observed pair without adjusting the scores for covariates." : "PCA uses all retained samples. Group separation alone is descriptive.";
  return (
    t +
    wrap(
      (r.method ? "" : designWarning()) + modeling.contrastSummary(r) + modeling.intervals(r) +
        `<div class="metrics large">${metric("Samples", r.ids.length)}${metric("Features retained", r.tests.length)}${metric("Excluded", r.excluded)}${metric("q < 0.05", r.tests.filter((t) => t.valid && t.q < 0.05).length)}${metric("Contrast", esc(r.contrasts[1] + " − " + r.contrasts[0]))}</div>` +
        card(
          ["PCA", "Volcano", "Heatmap"]
            .map((k) =>
              action("stat-" + k, k, k === statsTab ? "soft" : "ghost"),
            )
            .join(""),
          `<div class="chart">${chart}</div><div class="row wrap center">${leg}</div><div class="pad"><p>${desc}</p><p>${esc([r.factor, r.normalization + " normalization", r.missing, r.scaling + " for PCA"].join(" · "))}</p></div>`,
          btn("statscsv", "download", "Results CSV") + tools(),
        ),
    )
  );
}
function classes() {
  const data = all(),
    counts = new Map();
  for (const f of data)
    if (family(f)) counts.set(family(f), (counts.get(family(f)) || 0) + 1);
  let a = [...counts].sort((a, b) => b[1] - a[1]),
    n = data.filter((f) => family(f)).length;
  const t = pageTop(
    "Molecular classes",
    btn("go-blocks", "blocks", "Compare blocks", "soft") +
      btn("batch", "classes", "Classify structures") +
      btn("import", "plus", "Import CANOPUS"),
  );
  if (!n)
    return (
      t +
      wrap(
        empty(
          "No classes yet",
          "Import CANOPUS or structure results, then run NPClassifier from Evidence.",
        ),
      )
    );
  return (
    t +
    wrap(`<div class="columns"><div>${card("Chemical families", `<div class="donut">${ring(a, n)}</div>${a.map(([name, v], i) => `<button class="familyrow" data-family="${esc(name)}">${dot(colors[i % 8], name)}<b class="space"></b>${v} ${icon("right")}</button>`).join("")}<div class="pad"><p>${data.length - n} without a class. Counts are features. Adducts and isotopes may repeat a compound.</p></div>`)}</div>
 ${card(
   "Rat plasma review",
   `<div class="pad"><p>Class display uses CANOPUS first, then NPClassifier, then an imported or reference family. Context comes from a small review list. Confirm occurrence in rat plasma using independent evidence.</p></div>${data
     .filter((f) => f.reference || compound(f))
     .map(
       (f) =>
         `<button class="familyrow" data-key="${esc(f.key)}"><div>${esc(display(f))}<div class="small">${esc((f.reference || compound(f))?.plasma || "Unassessed")} · ${esc(family(f))}</div></div><b class="space"></b>${icon("right")}</button>`,
     )
     .join("")}`,
 )}</div>`)
  );
}
function figures() {
  const a = p.figures
      .map((f, i) => ({ ...f, i }))
      .filter((f) => f.mode === mode),
    t = pageTop("Notebook figures", btn("import", "plus", "Load notebook"));
  if (!a.length)
    return (
      t +
      wrap(
        empty(
          "Review sections 8, 9, 9bis and 9ter",
          "Open a saved .ipynb or the original .eml with both notebooks. Code is never run.",
          btn("import", "plus", "Import notebook", "accent"),
        ),
      )
    );
  if (!a.find((f) => f.i === fig)) fig = a[0].i;
  const f = p.figures[fig];
  return (
    t +
    wrap(`<div class="columns">${card(esc(f.title), `<div class="pad">${f.image && /^data:image\/(jpeg|png);base64,/.test(f.image) ? `<img class="figure" data-act="zoom" title="View at original resolution" src="${esc(f.image)}">` : ""}<pre>${esc(f.caption)}</pre></div>`)}
 ${card("Verify feature labels", `<div class="pad"><select id="figure">${a.map((x) => `<option value="${x.i}" ${fig === x.i ? "selected" : ""}>Section ${esc(x.section)} · cell ${x.cell} · output ${x.output} ${x.confirmed.length ? "✓" : ""}</option>`).join("")}</select><p>${esc(f.file)}</p><p>Compare every label with the figure. For image-only outputs, enter the IDs manually. Exclude row indices, loadings and axis values.</p><label>Factor or comparison<input id="figterm" value="${esc(f.term || "")}"></label><label>Verified IDs<textarea rows="5" id="figids">${esc((f.confirmed.length ? f.confirmed : f.proposed).join(", "))}</textarea></label>${f.confirmed.length ? "Selection recorded" : btn("confirm", "check", "Add selection", "accent")}</div>`)}</div>`)
  );
}
// Count distinct feature IDs, including imports that failed to join the
// current alignment. MZmine annotations and library hits are separate sources.
function siriusCoverage() {
  const rows = all();
  const aligned = rows.filter((f) => f.aligned);
  const hits = rows.filter((f) => f.candidates?.length);
  const linked = hits.filter((f) => f.aligned).length;
  const count = (n) => n.toLocaleString("en-US");
  if (!hits.length)
    return `No SIRIUS structures linked for ${mode}. Attach measured MS², then run SIRIUS here or import results.`;
  if (!aligned.length)
    return `SIRIUS structures for ${count(hits.length)} ${mode} feature IDs. No aligned rows to compare.`;
  const unmatched = hits.length - linked;
  return `SIRIUS structures linked to ${count(linked)} of ${count(aligned.length)} aligned ${mode} features.` +
    (unmatched ? ` ${count(unmatched)} imported IDs have no matching row. Check polarity and mappingFeatureId.` : "");
}

function transfer() {
  return spectralStudio.layout();
}
function files() {
  let d = all();
  return (
    pageTop("Study files", btn("project", "files", "Study manager") + (localLibrary ? btn("doctor","settings","Doctor and setup") : "")) +
    wrap(
      `<div class="metrics large">${metric("Aligned", d.filter((f) => f.aligned).length)}${metric("Samples", Object.keys(p.samples[mode]).length)}${metric("Structures", d.filter(compound).length)}${metric("Unmatched IDs", d.filter((f) => !f.aligned).length)}${metric("Selected", d.filter((f) => f.target).length)}</div>` +
        card(
          esc(p.title),
          `<div class="pad">${p.demo ? "<p>Simulated diet and sex effects with example structures. All intensities, scores and matches are synthetic.</p>" : ""}${p.files.map((f) => `<p>${esc(f.name)} · ${esc(f.mode)} · ${esc(f.kind)} · ${f.rows} rows or outputs · ${f.new} new IDs</p>`).join("")}<p>${esc(
            d
              .filter((f) => !f.aligned)
              .slice(0, 100)
              .map((f) => f.id)
              .join(", "),
          )}</p>${btn("import", "plus", "Import data", "accent")}</div>`,
        ),
    )
  );
}
function help() {
  // Each chapter button opens the guided tour at its first card.
  const chapters = tour
    .chapterStarts()
    .map(
      (c, i) =>
        `<button data-act="tour-${c.index}"><b>${String(i + 1).padStart(2, "0")}</b><span>${esc(c.name)}<small>${esc(c.title)}</small></span></button>`,
    )
    .join("");
  const index = card(
    "Guided tour · the analysis step by step",
    `<div class="pad"><p>Choose a chapter to see what the step does, why it matters and what to check before moving on. Use the arrow keys to move and Esc to return to where you were.</p><div class="tour-index">${chapters}</div></div>`,
    action("tour-0", icon("compass") + "Start the tour", "accent"),
  );
  return (
    pageTop(
      "Quick guide",
      btn("manual", "help", "Illustrated manual", "accent"),
    ) +
    wrap(
      index +
        `<div class="columns">${card("A first analysis", `<div class="pad"><h3>1 · Explore the demo</h3><p>Select a dot or row. Inspect the group spread, switch to Evidence and check the candidate. A feature is an ion signal. Several signals can come from one molecule.</p><h3>2 · Start a study</h3><p>In Pipeline, choose an aligned MZmine table or a batch of injections. Join the sample sheet and acquisition sequence in Metadata. Check the Sequence plot for separate injection blocks. Optional ASCA+ notebook outputs appear under Figures.</p><h3>3 · Test an effect</h3><p>Check the standard and QC thresholds in Processing. Run Process + PCA, then inspect rejected features and trends with injection order. Use ASCA+ for categorical effects or Statistics for a two-group contrast with independent replicates.</p>${btn("go-explore", "arrow", "Explore features", "accent")}</div>`)}
 ${card("From feature to evidence", `<div class="pad"><h3>4 · Match spectra</h3><p>In SIRIUS &amp; MS², link local injections or attach an MGF. Match against GNPS, add optional spectral models or run SIRIUS. For existing summary files, preserve mappingFeatureId.</p><h3>5 · Review candidates</h3><p>Inspect rank, spectral evidence, class and alternatives. Search by full InChIKey or ask NPClassifier about a structure. Consult the source before treating a name as evidence.</p><h3>6 · Save the decisions</h3><p>Use Review to record notes. The desktop saves changes to real projects locally. Use Projects to resume a study or recover an earlier revision as a copy. Save downloads a portable .metir file.</p>${btn("export", "export", "Export options")}</div>`)}</div>`,
    )
  );
}

// URLs are constructed only after a deliberate search. Never put a study file in a URL.
function links(q) {
  const s = encodeURIComponent(q),
    key = /^[A-Z]{14}-[A-Z]{10}-[A-Z]$/.test(q);
  return Object.entries({
    PubChem: "https://pubchem.ncbi.nlm.nih.gov/#query=" + s,
    HMDB: "https://hmdb.ca/unearth/q?query=" + s + "&searcher=metabolites",
    KEGG: "https://www.kegg.jp/kegg-bin/search_compound?keyword=" + s,
    "LIPID MAPS": "https://www.lipidmaps.org/search/quicksearch.php?Name=" + s,
    MassBank: "https://massbank.eu/MassBank/",
    GNPS: "https://library.gnps2.org/",
    "Rat plasma literature":
      "https://pubmed.ncbi.nlm.nih.gov/?term=" + s + "+rat+plasma",
    ...(key
      ? { ClassyFire: "https://classyfire.wishartlab.com/entities/" + s }
      : {}),
  })
    .map(
      ([name, url]) =>
        `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${name} ↗</a>`,
    )
    .join("");
}
let lastSearch = "";
function searchPage() {
  const f = p.features[selected],
    c = f?.reference || compound(f),
    q = lastSearch || c?.inchikey || c?.name || "";
  return (
    pageTop("Auto-match", matching.buttons()) +
    wrap(
      matching.layout() + references.layout() +
        card(
          "Online lookup · PubChem and KEGG",
          `<div class="pad"><div class="row"><input id="lookup" class="space" value="${esc(q)}" placeholder="Name, formula, PubChem CID, InChIKey or KEGG C number">${btn("find", "search", "Search online", "soft")}</div>
 <p>Only the query is sent to PubChem or KEGG when you search. Formula hits can include many isomers. Compare by full InChIKey.</p><div class="row wrap">${[
   c?.name,
   c?.formula,
   c?.inchikey,
 ]
   .filter(Boolean)
   .map((s) => `<button data-q="${esc(s)}">${esc(s)}</button>`)
   .join("")}</div>
 <div class="row wrap links" id="links">${links(q)}</div><div id="results"></div></div>`,
        ),
    )
  );
}
const tableFormats = ".xlsx,.ods,.json,.jsonl,.ndjson,.csv,.tsv,.txt";
const alignedFormats =
  tableFormats +
  ",.featureXML,.consensusXML,.featurexml,.consensusxml,.mztab,.mztabm";
const formats = {
  results: "ASCA+ results workbook or full contrast CSV",
  notebook: "Jupyter notebook or Gmail .eml",
  mzmine: "MZmine, OpenMS or mzTab-M features",
  mapped: "Map columns · XCMS, MS-DIAL or custom matrix",
  spectra: "Browse spectra · MGF, MSP, MS2, DTA or peak list",
  samples: "Sample metadata",
  injection: "Injection order",
  asca: "ASCA+ selection or loadings",
  sirius: "SIRIUS structures",
  canopus: "CANOPUS classes",
  spectral: "Spectral matches · GNPS or SIRIUS",
};
const hints = {
  mapped:
    "Choose the ID, m/z, retention time, time unit and sample columns. Use one header row or an MS-DIAL tab export with Alignment ID.",
  spectra:
    "Open a separate spectrum viewer. Compare peaks without changing your project.",
  results:
    "Complete ASCA+ .xlsx with Contrasts_all_features or full contrast CSV. Select polarity. Import one results file per mode. Repeated comparisons are reconciled via Source_Contrast.",
  notebook:
    "Saved text, HTML tables and PNG / JPEG figures from sections 8, 9, 9bis and 9ter. RPPOS and RNEG filenames set polarity automatically.",
  mzmine:
    "OpenMS featureXML or consensusXML, mzTab-M features, CSV, TSV, XLSX, ODS, JSON or JSONL. Use the first worksheet with row ID, row m/z, row retention time (minutes) and optional sample Peak area columns.",
  samples:
    "XLSX, ODS, JSON, JSONL, CSV or TSV. Link each row to a sample ID or acquisition filename.",
  injection:
    "XLSX, ODS, JSON, JSONL, CSV or TSV with a unique sample ID and the original injection number. Sequence gaps are retained.",
  asca: "Table with feature_id, effect and optional loading, contribution (%), section and feature_q. Use only a feature-level BH q for Match significant.",
  sirius:
    "structure_identifications.tsv with mappingFeatureId. For multiple hits, include rank or CSI:FingerIDScore.",
  canopus:
    "canopus_structure_summary.tsv with mappingFeatureId and most specific class. Use a single top result per feature.",
  spectral:
    "GNPS or SIRIUS table with feature_id or mappingFeatureId, name, full InChIKey or SMILES, cosine or MQScore, matchedPeaks, adduct, SpectrumID and optional analogHit. Map feature IDs explicitly, never by scan number alone.",
};
function importDialog() {
  overlay(
    "Import study data",
    `<p>${p.demo ? "Your first import starts a clean study and removes the simulated rows." : "New files join the study by polarity and row ID."}${hosted ? " Files will be processed on this private cloud computer. For local analysis, use the desktop ZIP." : ""}</p>
 ${p.demo ? '<label>Study name<input value="Plasma study" id="studytitle"></label>' : ""}
 <div class="row"><label class="space">File type<select id="kind">${Object.entries(
   formats,
 )
   .map(
     ([id, label]) =>
       `<option value="${id}" ${(page === "results" ? "results" : page === "figures" ? "notebook" : page === "classes" ? "canopus" : page === "transfer" ? "sirius" : "mzmine") === id ? "selected" : ""}>${label}</option>`,
   )
   .join(
     "",
   )}</select></label><label>Polarity${sel("importmode", ["POS", "NEG"], mode)}</label></div><p id="hint"></p>${btn("choose", "files", "Choose file", "accent")} ${action("open", "Reopen .metir")}`,
  );
  $("#hint").textContent = hints[$("#kind").value];
}
function choose(accept, callback) {
  const input = $("#file");
  input.value = "";
  input.accept = accept;
  input.onchange = async () => {
    if (!input.files.length) return;
    try {
      const file = input.files[0];
      const limit = accept.includes(".metir") ? 128 : 85;
      if (file.size > limit * 1024 ** 2)
        throw Error("Choose a file under " + limit + " MiB.");
      await callback(file);
    } catch (e) {
      fail(e);
    }
  };
  input.click();
}
async function bytes(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result.split(",")[1]);
    reader.onerror = reject;
    reader.readAsDataURL(file);
  });
}
function clearFilters() {
  query = filter = "";
  reviewTab = "Overview";
  order = "effect";
  asc = false;
  tab = "map";
}
async function resetStudy(newp, book = null, destination = "") {
  if (
    newp.version !== 1 ||
    !newp.features ||
    !newp.samples ||
    !newp.models ||
    !newp.files ||
    !newp.figures
  )
    throw Error("Choose a METIR v1 project.");
  const switching = book !== activeBook;
  if (switching) {
    await finishWrites();
    selectBook(book?.id, book?.revision);
  }
  p = newp;
  matching.reset();
  rawOffset = 0;
  rawFocus = "";
  rawMode = "All ions";
  rawSample = 0;
  comparison = focusId = "";
  subsetView = "All features";
  resultTab = "Overview";
  mode = all().length
    ? mode
    : Object.values(p.features)[0]?.mode || p.figures[0]?.mode || "POS";
  clearFilters();
  term = sources()[0] || "";
  selected = "";
  page =
    destination ||
    (rawInfo()
      ? "mzmine"
      : p.saved?.[mode]?.effects || p.results?.[mode]
        ? "results"
        : all().length
          ? "explore"
          : p.figures.length
            ? "figures"
            : "pipeline");
  if (book?.id && !destination) page = "pipeline";
  fig = 0;
  lastSearch = "";
  // Restore only known navigation targets. Imported files cannot control
  // local save preferences, file paths or external programs.
  const resume = switching && !destination && p.workspace;
  if (resume) {
    if (["POS","NEG"].includes(resume.mode)) mode = resume.mode;
    if (["pipeline","mzmine","metadata","processing","pca","explore","search","results","asca","fit","insights","pathways","dual","blocks","classes","figures","transfer","files","help"].includes(resume.page)) page = resume.page;
    term = sources().includes(resume.term) ? resume.term : sources()[0] || "";
    if (p.features[resume.selected]?.mode === mode) selected = resume.selected;
    if (["PCA","Volcano","Heatmap"].includes(resume.statsTab)) statsTab = resume.statsTab;
    if (["Overview","Evidence","Review"].includes(resume.reviewTab)) reviewTab = resume.reviewTab;
    if (Number.isInteger(resume.fig) && p.figures[resume.fig]) fig = resume.fig;
  }
  figuresLab.reset();
  dual.reset();
  blocks.reset();
  pathways.reset();
  references.reset();
  insights.reset();
  dirty = false;
  close();
  await render();
}
// Keep user text inert in spreadsheets, even if a cell starts with a formula.
function csvText(rows) {
  const cell = (x) => {
    const s =
      typeof x === "string" &&
      /^\s*[=+\-@]/.test(x) &&
      !/^[+-]?\d+(?:\.\d+)?(?:e[+-]?\d+)?$/i.test(x)
        ? "'" + x
        : String(x ?? "");
    return '"' + s.replaceAll('"', '""') + '"';
  };
  return rows.map((r) => r.map(cell).join(",")).join("\r\n");
}
function csv(name, rows) {
  save("METIR-" + mode + "-" + name + ".csv", csvText(rows), "text/csv");
}
function exportTable(only = false) {
  const rows = [
    [
      "polarity",
      "feature_id",
      "aligned",
      "mz",
      "rt_min",
      "effect",
      "source",
      "section",
      "loading",
      "contribution_percent",
      "candidate",
      "formula",
      "adduct",
      "rank",
      "CSI_score",
      "exact_confidence",
      "inchikey",
      "iupac",
      "pubchem_cid",
      "class",
      "CANOPUS",
      "NPClassifier",
      "spectral_evidence",
      "context",
      "review",
      "notes",
      "selected",
      "pinned_hypothesis_chebi",
      "pinned_name",
      "pinned_adduct",
      "pinned_ppm",
      "pinned_release",
      "demo",
      ...Object.keys(featureAssignment()),
    ],
  ];
  for (const f of all().filter((f) => !only || f.target)) {
    const c = compound(f) || {};
    for (const [k, e] of Object.entries(
      Object.keys(f.effects).length ? f.effects : { "": {} },
    )) {
      rows.push([
        mode,
        f.id,
        !!f.aligned,
        f.mz,
        f.rt,
        k,
        e.source,
        e.section || e.figures?.map((i) => p.figures[i].section).join(" / "),
        e.loading,
        e.share,
        c.name,
        c.formula,
        c.adduct,
        c.rank,
        c.score,
        c.confidence,
        c.inchikey,
        c.iupac,
        c.cid,
        family(f),
        f.canopus?.family,
        c.np && JSON.stringify(c.np),
        f.spectra && JSON.stringify(f.spectra),
        c.context,
        f.status,
        f.notes,
        f.target,
        (!f.reference?.source || f.reference.source === "ChEBI") ? f.reference?.id : "",
        f.reference?.name,
        f.reference?.adduct,
        f.reference?.ppm,
        f.reference?.release,
        p.demo,
        ...Object.values(featureAssignment(f)),
      ]);
    }
  }
  csv("review", rows);
}
function report() {
  const m = model(),
    r = p.statistics?.[mode],
    data = all()
      .filter((f) => !term || f.effects[term])
      .sort((a, b) => importance(b) - importance(a));
  const title =
    esc(p.title) + " · " + mode + (p.demo ? " · Synthetic demo" : "");
  const plot = cloud(data, selected, "map", 940, 370);
  save(
    "METIR-" + mode + ".html",
    `<!doctype html><meta charset="utf-8"><title>${title}</title><style>body{font:15px/1.5 system-ui;color:#162338;max-width:980px;margin:40px auto}svg{background:#121c2c;border-radius:12px;margin:8px 0}td,th{padding:7px;border-bottom:1px solid #ddd;text-align:left}table{width:100%;font-size:13px;border-collapse:collapse}tr{break-inside:avoid}h2{break-after:avoid}
 .cell-view summary{cursor:pointer;font-weight:600}
 .cell-view-row{display:grid;grid-template-columns:30% 3em 1fr;gap:12px;align-items:center;font-size:13px;padding:3px 0;border-bottom:1px solid #dae3ec;overflow-wrap:anywhere;break-inside:avoid}
 .cell-view-row b{text-align:right}.cell-view-row.sparse b{color:#a3481c}
 .cell-axis{display:flex;justify-content:space-between}
 .cell-view-row svg{height:14px;width:100%;background:#eef3f6;fill:#146b77;border-radius:0;margin:0}
 .cell-view-row line{stroke:#146b77;stroke-width:2;vector-effect:non-scaling-stroke}
 </style>
 <h1>METIR · ${title}</h1><p>${data.length} features · ${esc(term || "All rows")} · Candidate identities require verification.</p>${plot}
 ${pipelineReport()}${insights.report()}
 <h2>ASCA+</h2>${modeling.summaryTable(p.models[mode]) || "No local fit. Imported feature selections alone do not establish significance."}
 ${m ? strips(m.scores, m.group, 860, 265, "PC1 scores with residuals") : ""}
 ${r ? `<h2>Statistics · ${esc(r.contrasts[1] + " − " + r.contrasts[0])}</h2><p>${esc([r.factor, r.normalization + " normalization", r.missing, r.scaling + " PCA"].join(" · "))}</p>${modeling.contrastSummary(r)}${scatterStats(r, false)}${scatterStats(r, true)}${heatmap(r)}` : ""}
 <h2>Review · ${esc(term)}</h2><table><tr><th>ID<th>Candidate<th>Class<th>m/z<th>RT<th>Share<th>Review<th>Notes</tr>${data.map((f) => `<tr>${[f.id, display(f), family(f), fmt(f.mz, 5), fmt(f.rt), val(f.effects[term]?.share, 2), f.status, f.notes].map((x) => "<td>" + esc(x) + "</td>").join("")}</tr>`).join("")}</table><p>${esc(p.files.map((f) => f.name).join(" · "))}</p>`,
    "text/html",
  );
}

// Event delegation keeps dynamically rebuilt tables and plotting marks keyboard friendly.
async function act(a) {
  if (pendingJob) {
    if (a === "cancel-job") pendingJob.abort = true;
    return;
  }
  flushNote();
  if (a === "raw-cancel") return cancelRaw();
  if (rawBusy) return;
  if (a === "tour" || a.startsWith("tour-"))
    return tour.start(a === "tour" ? undefined : Number(a.slice(5)));
  const f = p.features[selected],
    c = compound(f);
  if (a.startsWith("resulttab-")) {
    resultTab = resultTabs[Number(a.split("-")[1])];
    page = "results";
    return render();
  }
  if(a.startsWith("match-list-"))return matching.setDriverFilter(a.slice(11));
  if (a.startsWith("effectrow-")) {
    term = p.saved[mode].effects[Number(a.split("-")[1])].Effect;
    clearFilters();
    page = "explore";
    selected = "";
    return render();
  }
  if (a.startsWith("showfig-")) {
    fig = Number(a.split("-")[1]);
    page = "figures";
    return render();
  }
  if (a.startsWith("go-")) {
    close();
    page = a.slice(3);
    if (page === "metadata" && !p.demo && !p.sheets?.[mode])
      await initializeSheet(mode);
    if (page === "search") lastSearch = "";
    return render();
  }
  if (a.startsWith("mode-")) {
    mode = a.slice(5);
    blocks.reset();
    pathways.reset();
    references.reset();
    insights.reset();
    resetGrid();
    resetProcessingView();
    if (page === "metadata" && !p.demo && !p.sheets?.[mode])
      await initializeSheet(mode);
    rawOffset = 0;
    rawMode = "All ions";
    rawSample = 0;
    focusId = "";
    clearFilters();
    selected = "";
    term = sources()[0] || "";
    lastSearch = "";
    return render();
  }
  if (a.startsWith("detail-")) {
    reviewTab = a.slice(7);
    return render(true);
  }
  if (a.startsWith("stat-")) {
    statsTab = a.slice(5);
    return render();
  }
  if (a.startsWith("sort-")) {
    asc = order === a.slice(5) ? !asc : true;
    order = a.slice(5);
    return render();
  }
  switch (a) {
    case "pipeline-table": {
      const title = $("#pipeline-title")?.value;
      return choose(alignedFormats, (file) => importAligned(file, mode, title));
    }
    case "pipeline-raw": {
      const pol = mode;
      if (p.demo) {
        await resetStudy(
          await api("new", { title: $("#pipeline-title")?.value || "LC-MS" }),
        );
        mode = pol;
        journal("Created study");
      }
      page = "mzmine";
      await render();
      return rawDialog();
    }
    case "raw-prev":
    case "raw-next":
      rawOffset = Math.max(0, rawOffset + (a === "raw-next" ? 250 : -250));
      await render();
      $(".evidence-table")?.scrollIntoView({ block: "nearest" });
      return;
    case "raw-example":
      return tryRaw();
    case "raw-open":
      return rawDialog();
    case "raw-defaults":
      return rawDefaults();
    case "raw-run":
      return runRaw(false);
    case "raw-samples":
      return samplesDialog();
    case "samples-add":
      return $("#sample-files").click();
    case "samples-remove":
    case "samples-keep":
      return sampleMark(a === "samples-remove");
    case "samples-apply":
      return samplesApply();
    case "samples-clear":
      return samplesClear();
    case "raw-clean": {
      const pol = mode;
      await resetStudy(await api("new", { title: "LC-MS" }));
      mode = pol;
      page = "mzmine";
      await render();
      return rawDialog();
    }
    case "raw-csv":
      return rawAreas();
    case "raw-qc":
      return rawQC();
    case "raw-mgf":
      return rawMgf(false);
    case "raw-subset":
      return rawMgf(true);
    case "raw-settings":
      return overlay(
        "Processing settings",
        "<p>" +
          esc(rawInfo().engine) +
          "</p>" +
          rawSettingsSummary(rawInfo()) +
          rtable(
            ["Parameter", "Value"],
            rawFields
              .map(([k, t]) => rrow([t, esc(rawInfo().settings[k])]))
              .join(""),
          ) +
          "<p>Intensities are measured in the input file units. The table contains " +
          all().filter((f) => f.trace).length +
          " of " +
          rawInfo().before +
          " aligned features.</p>",
      );
    case "zoom":
      return overlay(
        "Original resolution",
        '<div class="expanded"><img alt="Notebook output" src="' +
          esc($(".figure").src) +
          '"></div>',
        true,
      );
    case "label-csv":
      return downloadLabelIndex();
    case "contrast-csv":
      return downloadContrast();
    case "ion-csv":
      return csv("ion-links", [
        [
          "Mode",
          "ID1",
          "ID2",
          "Step",
          "Delta_mz",
          "ppm",
          "Delta_RT_min",
          "n",
          "Spearman_rho",
        ],
        ...p.ions[mode].edges.map((e) => [
          mode,
          e.left,
          e.right,
          e.step,
          e.delta,
          e.ppm,
          e.dt,
          e.n,
          e.rho,
        ]),
      ]);
    case "reset":
      clearFilters();
      term = "";
      break;
    case "close":
      return close();
    case "release":
      return overlay(
        "METIR · development build",
        `<p>Download the source kit for Windows, macOS or Linux. Extract it, then use Install METIR with Python 3.11–3.14. Python 3.12 is recommended.</p>
 <a class="download" href="/METIR.zip" download>${icon("download")} Installer, source &amp; Git history</a>
 <p>On Linux x86-64, extract the compiled folder and run METIR. Keep its _internal folder beside the executable.</p>
 <a class="download" href="/METIR-linux-x86_64.tar.gz" download>${icon("download")} Linux build</a>
 <div class="row links"><a href="/tour.gif" target="_blank">Watch the tour ↗</a><a href="/SHA256SUMS" target="_blank">SHA-256 checksums ↗</a></div>`,
      );
    case "import":
      return importDialog();
    case "doctor":
      return setupDoctor.open();
    case "project":
      return libraryDialog();
    case "history":
      return libraryDialog(true);
    case "fork":
      await finishWrites();
      p.title = ($("#newtitle").value || p.title) + " · copy";
      selectBook();
      journal("Copied study");
      close();
      break;
    case "new": {
      await resetStudy(
        await api("new", { title: $("#newtitle").value || "New study" }),
      );
      journal("Created study");
      return;
    }
    case "rename":
      p.title = $("#newtitle").value || p.title;
      journal("Renamed study");
      close();
      break;
    case "demo":
      mode = "POS";
      return resetStudy(await api("demo"));
    case "open":
      // Native dialog on the desktop, browser file chooser elsewhere (menus.js).
      return studyFiles.open();
    case "save":
      // The whole study, including Auto-match results and pins (menus.js).
      return studyFiles.save();
    case "manual":
      return overlay(
        "METIR Studio · User manual",
        '<iframe title="Illustrated user manual" class="guide-frame" src="manual.html" allowfullscreen></iframe>',
        true,
      );
    case "spectra":
      return spectrumDialog();
    case "choose":
      if ($("#kind").value === "spectra") return spectrumDialog();
      if ($("#kind").value === "mapped")
        return choose(tableFormats, (file) =>
          mapColumns(file, $("#importmode").value, $("#studytitle")?.value),
        );
      return choose(
        $("#kind").value === "notebook"
          ? ".ipynb,.eml"
          : $("#kind").value === "results"
            ? ".xlsx,.csv,.tsv"
            : $("#kind").value === "mzmine"
              ? alignedFormats
              : tableFormats,
        async (file) => {
          const kind = $("#kind").value,
            pol = $("#importmode").value;
          if (kind === "mzmine")
            return importAligned(file, pol, $("#studytitle")?.value);
          if (["samples", "injection"].includes(kind)) {
            if (p.demo)
              throw Error(
                "Start with an aligned feature table or raw injections.",
              );
            if (mode !== pol) resetGrid();
            mode = pol;
            if (!p.sheets?.[pol]) await initializeSheet(pol);
            return importMetadata(file, kind, true);
          }
          const pr = p.demo
            ? await api("new", { title: $("#studytitle").value || "New study" })
            : p;
          let result = await api("add", {
            project: pr,
            kind,
            mode: pol,
            name: file.name,
            bytes: await bytes(file),
          });

          const nextMode =
            kind === "notebook" ? result.figures.at(-1).mode : pol;
          if (mode !== nextMode) resetGrid();
          mode = nextMode;
          if (["sirius", "canopus"].includes(kind))
            delete result.insights?.[pol];
          if (["sirius", "canopus", "spectral", "results"].includes(kind))
            matching.invalidate(result, pol);
          await resetStudy(result, p.demo ? null : activeBook);
          journal("Imported " + file.name);
          page =
            kind === "results" ||
            (kind === "notebook" && p.saved?.[mode]?.effects)
              ? "results"
              : kind === "notebook"
                ? "figures"
                : "explore";
          await render();
          notify(
            "Imported " +
              file.name +
              " · " +
              result.files.at(-1).rows +
              " rows or outputs",
          );
        },
      );
    case "confirm":
      p = await api("confirm", {
        project: p,
        index: fig,
        term: $("#figterm").value,
        ids: $("#figids").value,
      });
      journal("Confirmed feature selection");
      notify("Selection added");
      break;
    case "match-run":
      return matching.run();
    case "match-asca":
      return matching.run(term);
    case "match-review-all":
      return matching.run(term, true);
    case "match-settings":
      return matching.settings();
    case "fit":
      return modeling.setup(true);
    case "stats":
      return modeling.setup(false);
    case "run":
    case "runstats":
      return modeling.runAnalysis(a === "run");
    case "asca-csv":
      return modeling.ascaCSV();
    case "target":
      f.target = !f.target;
      journal((f.target ? "Selected " : "Deselected ") + f.key);
      return render(true);
    case "prev":
    case "next": {
      const list = sorted();
      selected =
        list[
          (list.indexOf(f) + (a === "prev" ? -1 : 1) + list.length) %
            list.length
        ].key;
      await render(true);
      $(".chosen")?.scrollIntoView({ block: "nearest" });
      return;
    }
    case "unpin":
      matching.unpin(f);
      journal("Removed hypothesis · " + f.id);
      return render(true);
    case "lookup":
      matching.focus(f);
      references.focus(f);
      lastSearch = f.reference?.inchikey || c?.inchikey || c?.name || "";
      page = "search";
      break;
    case "batch": {
      const unique = new Set(
        all()
          .map(compound)
          .filter((c) => c?.smiles && !c.np)
          .map((c) => c.smiles),
      );
      return overlay(
        "Classify structures",
        `<p>${unique.size} unique unclassified structures in ${mode}. Each request sends a SMILES to GNPS NPClassifier. Files, study names, areas and IDs stay out of these requests. Run only if you can share the structures.</p><p>Natural product predictions are tentative. Review the class and structural checks in Evidence.</p>${unique.size ? action("send-batch", "Classify up to 25", "accent") : "No pending structures."}`,
      );
    }
    case "send-batch": {
      const candidates = all()
        .map(compound)
        .filter((c) => c?.smiles && !c.np);
      const unique = [...new Set(candidates.map((c) => c.smiles))].slice(0, 25);
      let count = 0,
        failed = 0;
      $('#modal [data-act="send-batch"]').disabled = true;
      const el = $("#err");
      for (const smiles of unique) {
        if (!$("#modal").open || !el.isConnected) break;
        el.textContent =
          "Processing " +
          (count + failed + 1) +
          " / " +
          unique.length +
          ". Close to stop after this request.";
        try {
          const np = await api("classify", { smiles });
          for (const candidate of candidates)
            if (candidate.smiles === smiles) candidate.np = np;
          count++;
          delete p.insights?.[mode];
          journal("Classified structure");
        } catch {
          failed++;
        }
        await new Promise((resolve) => setTimeout(resolve, 500));
      }
      if (el.isConnected && $("#modal").open) close();
      notify(count + " classified · " + failed + " unavailable");
      break;
    }
    case "find": {
      const q = $("#lookup").value;
      lastSearch = q;
      $("#results").textContent = "Searching…";
      const dest = $("#results");
      try {
        const r = await api("search", { query: q });
        dest.innerHTML = r.kegg
          ? "<pre>" + esc(r.kegg) + "</pre>"
          : r.results
              .map(
                (x) =>
                  `<div class="hit"><h3>${esc(x.Title)} · ${esc(x.MolecularFormula)} · ${fmt(x.ExactMass, 5)} Da</h3><p>${esc(x.IUPACName)}<br>${esc(x.InChIKey)} ${x.InChIKey && x.InChIKey === c?.inchikey ? " · Exact key match" : ""}</p><a target="_blank" rel="noopener" href="https://pubchem.ncbi.nlm.nih.gov/compound/${encodeURIComponent(x.CID)}">PubChem CID ${esc(x.CID)} ↗</a></div>`,
              )
              .join("");
      } catch (e) {
        dest.textContent = e.message;
      }
      return;
    }
    case "classify":
    case "iupac":
      return overlay(
        a === "classify" ? "Classify this structure" : "Resolve the IUPAC name",
        `<p>${a === "classify" ? "Send only this SMILES to GNPS NPClassifier. Its natural product categories are predictions and may conflict with structural evidence." : "Send only this full InChIKey to PubChem. A name is saved only for an exact match."}</p><pre>${esc(a === "classify" ? c.smiles : c.inchikey)}</pre>${action("send-" + a, "Continue", "accent")}`,
      );
    case "send-classify":
    case "send-iupac":
      $("#err").textContent = "Looking up structure…";
      if (a.endsWith("classify"))
        c.np = await api("classify", { smiles: c.smiles });
      else Object.assign(c, await api("pubchem", { key: c.inchikey }));
      close();
      if (a.endsWith("classify")) delete p.insights?.[mode];
      journal("Updated structure evidence");
      return render(true);
    case "idcsv":
      return csv("ids", [
        ["feature_id", "polarity"],
        ...all()
          .filter((f) => f.target)
          .map((f) => [f.id, mode]),
      ]);
    case "subset":
      return choose(".mgf", async (file) => {
        const ids = all()
          .filter((f) => f.target)
          .map((f) => f.id);
        if (!ids.length) throw Error("Select at least one feature.");
        const r = await api("subset", { ids, mode, bytes: await bytes(file) });
        $("#mgfresult").textContent =
          `${r.matched} matched, ${r.blocks} blocks, ${r.untagged} untagged. Missing IDs · ${r.missing.join(", ") || "none"}`;
        save("METIR-" + mode + ".mgf", r.text);
      });
    case "board":
      return figuresLab.board();
    case "export":
      return overlay(
        "Export · " + mode,
        `<p>Review CSV contains all rows in this polarity, one row per effect. Reports use the active effect. Save the project to preserve every alternative and both modes.</p><div class="row wrap">${btn("board", "figures", "Figure board")}${btn("csv", "download", "Review CSV")}${btn("report", "export", "HTML report", "accent")}${btn("idcsv", "target", "Selected IDs")}${btn("save", "save", "Save project")}</div>`,
      );
    case "svg": {
      const plots = $$("main svg[role=img]");
      if (!plots.length) return notify("No chart to export.");
      overlay(
        "Download charts",
        plots
          .map((el, i) => {
            const name = el.getAttribute("aria-label") || page;
            const id =
              page === "explore" && el.closest("aside") ? " · #" + f.id : "";
            return `<div class="row"><strong>${esc(name + id)}</strong><b class="space"></b>
          ${["SVG", "PNG", "PDF", "CSV", "Style"].map((format) => `<button data-plot="${i}" data-format="${format}">${format}</button>`).join("")}</div>`;
          })
          .join("<br>"),
      );
      for (const button of $$("#modal [data-plot]"))
        button.onclick = () =>
          exportPlot(plots[+button.dataset.plot], button.dataset.format).catch(
            fail,
          );
      return;
    }
    case "csv":
      return exportTable();
    case "report":
      return report();
    case "statscsv": {
      let r = p.statistics[mode];
      return csv("statistics", [
        [
          "feature",
          "delta_log2_area",
          "p",
          "BH_q",
          "testable",
          "PC1_loading",
          "PC2_loading",
          "reference",
          "comparison",
          "normalization",
          "missing",
          "scaling",
          "method", "factor", "adjusted_for", "numeric_covariates", "residual_df",
          "CI_95_low", "CI_95_high", "warnings",
          ...Object.keys(featureAssignment()),
        ],
        ...r.tests.map((t) => [
          t.key,
          t.delta,
          t.valid ? t.p : "",
          t.valid ? t.q : "",
          t.valid,
          t.pc1,
          t.pc2,
          ...r.contrasts,
          r.normalization,
          r.missing,
          r.scaling,
          r.method || "Welch", r.factor, r.adjust?.join(" | "), r.covariates?.join(" | "),
          r.df, t.low, t.high, (r.warnings || []).join(" | "),
          ...Object.values(featureAssignment(p.features[t.key])),
        ]),
      ]);
    }
  }
  return render();
}
document.addEventListener("click", (e) => {
  const focus = e.target.closest("[data-inspect]");
  if (focus) {
    focusId = focus.dataset.inspect;
    const pos = $(".page").scrollTop,
      scroll = $$(".evidence-table").at(-1)?.scrollTop;
    render()
      .then(() => {
        $(".page").scrollTop = pos;
        const t = $$(".evidence-table").at(-1);
        if (t) t.scrollTop = scroll || 0;
      })
      .catch(fail);
    return;
  }
  const el = e.target.closest("[data-act],[data-key],[data-family],[data-q]");
  if (!el) return;
  const d = el.dataset;
  if (d.act === "review-feature") {
    selected = d.feature;
    matching.focus(p.features[selected]);
    page = "search";
    return render().then(matching.reveal).catch(fail);
  }
  if (d.act) return act(d.act).catch(fail);
  if (d.key) {
    if (page !== "explore") {
      clearFilters();
      page = "explore";
      if (!p.features[d.key].effects[term]) term = "";
    }
    selected = d.key;
    render(true)
      .then(() => $(".chosen")?.scrollIntoView({ block: "nearest" }))
      .catch(fail);
  } else if (d.family) {
    clearFilters();
    filter = "family:" + d.family;
    page = "explore";
    term = "";
    render();
  } else if (d.q) {
    $("#lookup").value = d.q;
    $("#links").innerHTML = links(d.q);
  }
});
document.addEventListener("input", (e) => {
  const { id, value } = e.target;
  if (id === "query") {
    query = value;
    render();
    $("#query").focus();
    $("#query").setSelectionRange(query.length, query.length);
  }
  if (id === "notes") {
    p.features[selected].notes = value;
    noteEdited();
  }
  if (id === "lookup") $("#links").innerHTML = links(value);
});
document.addEventListener("change", (e) => {
  const { id, value } = e.target;
  switch (id) {
    case "injection":
      rawSample = rawInfo().runs.findIndex((r) => r.name === value);
      break;
    case "rawfilter":
      rawOffset = 0;
      rawMode = value;
      break;
    case "comparison":
      comparison = value;
      focusId = "";
      break;
    case "subsetview":
      subsetView = value;
      break;
    case "kind":
      $("#hint").textContent = hints[value];
      return;
    case "term":
      term = value;
      clearFilters();
      break;
    case "map":
      tab = value.startsWith("RT") ? "map" : "loading";
      break;
    case "feature-range":
      selected = sorted()[Number(value) * rowsPerPage].key;
      break;
    case "filter":
      filter = value === "All rows" ? "" : value;
      break;
    case "figure":
      fig = +value;
      break;
    case "decision":
      p.features[selected].status = value;
      if (["Exclude","Hold"].includes(value)) matching.clearAuto(p.features[selected]);
      journal("Review " + selected + " · " + value);
      break;
    case "candidate":
      matching.clearAuto(p.features[selected]);
      p.features[selected].choice = +value;
      delete p.insights?.[mode];
      references.reset();
      journal("Changed candidate for " + selected);
      break;
    case "area-view":
      areaView = value;
      break;
    default:
      return;
  }
  render();
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && e.target.id === "lookup")
    return act("find").catch(fail);
  if (
    e.target.closest("#figure-editor") ||
    e.target.matches("input,textarea,select") ||
    $("#modal").open
  )
    return;
  if (
    page === "explore" &&
    selected &&
    ["ArrowDown", "ArrowUp"].includes(e.key)
  ) {
    e.preventDefault();
    act(e.key === "ArrowUp" ? "prev" : "next");
  }
});
async function start() {
  const info = await (await fetch("/api/info")).json();
  hosted = info.download;
  localLibrary = info.local;
  await studyFiles.init();
  await resetStudy(await api("demo"), null, "pipeline");
}
start().catch(fail);
