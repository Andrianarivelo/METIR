"use strict";
sym.blocks = "M12 2a10 10 0 1 0 10 10H12z M16 2v6h6M5 10a7 7 0 0 0 9 9";
const blocks = (() => {
  // Views never refit or re-adjust tests after selecting a block. Custom
  // assignments live beside feature notes so they survive a project round-trip.
  const unknown = "Unclassified",
    roles = ["Unreviewed", "Of interest", "Background"];
  const newState = () => ({
    source: "",
    alpha: 0.05,
    min: 0,
    page: 0,
    focus: "",
    field: "",
    metric: "",
    show: "All features",
    offset: 0,
    search: "",
    grouping: "My blocks",
    tab: "Overview",
  });
  let state = newState(),
    view;
  function reset() {
    state = newState();
    view = null;
  }
  const valid = (x) => (Number.isFinite(x) ? x : null);
  const probability = (x) =>
    Number.isFinite(x) && x >= 0 && x <= 1 ? x : null;
  function sourcesFor(features) {
    const choices = [];
    const stats = p.statistics?.[mode],
      fit = p.insights?.[mode];
    function local(name, tests, field, levels) {
      const map = new Map(tests.map((t) => [t.key, t]));
      choices.push({
        name: `${name} · ${field} · ${levels[1]} − ${levels[0]}`,
        field,
        levels,
        read: (f) => {
          const row = map.get(f.key);
          return [row?.delta, row?.valid === false ? null : row?.q];
        },
      });
    }
    if (fit)
      local(
        "Insights HC3" +
          (fit.block ? " + " + fit.block : "") +
          (fit.order ? " + order" : ""),
        fit.rows,
        fit.factor,
        fit.levels,
      );
    if (stats) local("Welch", stats.tests, stats.factor, stats.contrasts);
    for (const g of resultData()?.groups || []) {
      const title = `${g.descriptive ? "Descriptive" : "Contrast"} · ${g.name}`;
      choices.push({
        name: title,
        read: (f) => {
          const r = g.data[f.id];
          return [r?.[0], g.descriptive ? null : r?.[2]];
        },
      });
      if (!g.descriptive && Object.values(g.data).some((r) => r[4] != null))
        choices.push({
          name: "Order adjusted · " + g.name,
          read: (f) => [g.data[f.id]?.[3], g.data[f.id]?.[4]],
        });
    }
    // Only the workbook's per-feature BH fields are eligible. Global ASCA
    // permutation tests and loading ranks must never become feature p values.
    const terms = new Set();
    for (const f of features)
      for (const [term, e] of Object.entries(f.effects)) {
        if (e.source !== "workbook") continue;
        for (const field of ["q", "qOrder"]) {
          if (probability(e[field]) === null) continue;
          const name =
            (field === "q" ? "ASCA+ exploratory · " : "ASCA+ with order · ") +
            term;
          if (!terms.has(name))
            choices.push({
              name,
              read: (f) => [
                null,
                f.effects[term]?.source === "workbook"
                  ? f.effects[term][field]
                  : null,
              ],
            });
          terms.add(name);
        }
      }
    choices.push({ name: "Detection only", read: () => [null, null] });
    return choices;
  }
  function calculate() {
    const features = all(),
      choices = sourcesFor(features),
      source = choices.find((c) => c.name === state.source) || choices[0];
    const samples = Object.entries(p.samples[mode])
      .filter(
        ([, s]) =>
          isBiological(s) &&
          (!source.levels || source.levels.includes(s[source.field])),
      )
      .map(([k]) => k);
    const grouped = new Map(),
      byKey = new Map();
    for (const f of features) {
      const base = family(f) || unknown,
        custom = f.block?.name || "";
      const block = state.grouping === "My blocks" && custom ? custom : base;
      const [effect, bh] = source.read(f),
        q = probability(bh);
      // Original positive areas prevent filled or normalized values from
      // turning an absent peak into an observation. A missing matrix is unknown.
      const measured = !!(
        samples.length &&
        f.aligned &&
        samples.every((s) => Object.hasOwn(f.areas, s))
      );
      const n = measured
        ? samples.reduce((n, k) => n + Number(valid(f.areas[k]) > 0), 0)
        : null;
      const pct = measured
        ? (100 * n) / samples.length
        : probability(f.detection) === null
          ? null
          : 100 * f.detection;
      const detected = pct === null ? null : pct > 0 && pct >= state.min;
      const r = {
        key: f.key,
        id: f.id,
        name:
          f.reference?.name || f.matchPreview?.name
            ? featureLabel(f)
            : compound(f)?.name || f.annotation || compound(f)?.formula || "",
        mz: f.mz,
        rt_min: f.rt,
        family: base,
        custom_block: custom,
        block,
        review: roles.includes(f.block?.review) ? f.block.review : roles[0],
        reason: f.block?.reason || "",
        source: source.name,
        change: valid(effect),
        q,
        significant: q === null ? null : q < state.alpha,
        q_cutoff: state.alpha,
        detection_pct: pct,
        positive: n,
        samples: measured ? samples.length : null,
        detection_source: measured
          ? "Original biological areas"
          : pct !== null
            ? "Reported fraction"
            : "Unavailable",
        min_detection_pct: state.min,
        detected,
        detection:
          detected === null ? "Unknown" : detected ? "Detected" : "Below rule",
        processing: activeData()
          ? Object.hasOwn(activeData().matrix, f.id)
            ? "Retained"
            : "Outside retained matrix"
          : "Original",
        decision: f.status,
      };
      if (!grouped.has(block)) grouped.set(block, []);
      grouped.get(block).push(r);
      byKey.set(f.key, r);
    }
    const compare = (a, b) =>
      (a.q ?? 2) - (b.q ?? 2) ||
      Math.abs(b.change) - Math.abs(a.change) ||
      (b.detection_pct ?? -1) - (a.detection_pct ?? -1) ||
      byName(a.id, b.id);
    const groups = Array.from(grouped, ([name, items]) => ({
      name,
      rows: items.sort(compare),
      hits: items.filter((r) => r.significant).length,
    }));
    groups.sort(
      (a, b) =>
        Number(a.name === unknown) - Number(b.name === unknown) ||
        b.hits - a.hits ||
        b.rows.length - a.rows.length ||
        byName(a.name, b.name),
    );
    const rows = [...byKey.values()].sort(compare);
    const focus = grouped.has(state.focus) ? state.focus : groups[0]?.name;
    const metric =
      state.metric ||
      (rows.some((r) => r.change !== null)
        ? "Change"
        : rows.some((r) => r.q !== null)
          ? "Significance"
          : "Detection");
    const names = fields(),
      field = names.includes(state.field)
        ? state.field
        : names.includes(source.field)
          ? source.field
          : names[0] || "";
    const pageSize = 12;
    state.page = Math.min(
      state.page,
      Math.max(0, Math.ceil(groups.length / pageSize) - 1),
    );
    return {
      choices,
      source,
      groups,
      rows,
      byKey,
      focus,
      block: grouped.get(focus),
      metric,
      field,
      names,
      visible: groups.slice(state.page * pageSize, (state.page + 1) * pageSize),
      pageSize,
    };
  }
  function control(label, content) {
    return `<label>${label}${content}</label>`;
  }
  const tab = (v) =>
    `<button data-blktab="${v}" class="${state.tab === v ? "on" : ""}">${v}</button>`;
  function toolbar() {
    const { rows, groups, source, choices } = view;
    const n = rows.filter((r) => r.detected).length,
      known = rows.filter((r) => r.detected !== null).length,
      hit = rows.filter((r) => r.significant).length,
      t = rows.filter((r) => r.q !== null).length;
    return `<div class="blk-controls row wrap">
      <div class="seg">${["Overview", "Inside a block", "Review"].map(tab).join("")}</div>
      ${control("Group by", sel("blk-group", ["My blocks", "Original families"], state.grouping))}
      ${control(
        "Evidence",
        sel(
          "blk-source",
          choices.map((c) => c.name),
          source.name,
        ),
      )}
      ${control("BH q below", `<input type="number" min=".000001" max="1" step="any" id="blk-alpha" value="${state.alpha}">`)}
      ${control("Min. detected %", `<input type="number" min="0" max="100" step="any" id="blk-min" value="${state.min}">`)}
      </div>
      <div class="blk-totals">${groups.length} blocks <i>·</i> ${rows.length} features <i>·</i> <b>${n}</b> detected of ${known} measured <i>·</i> <b>${hit}</b> significant of ${t} tested <i>·</i> ${rows.length - t} untested <i>·</i> ${rows.filter((r) => r.review === "Of interest").length} of interest</div>`;
  }
  const graph = (id, plot) =>
    `<div class="blk-plot" id="blk-${id}">${plot}</div>`;
  function overview() {
    const { groups, visible, source, pageSize } = view;
    const pages = Math.ceil(groups.length / pageSize);
    const nav =
      pages > 1
        ? sel(
            "blk-page",
            Array.from(
              { length: pages },
              (_, i) =>
                `Blocks ${1 + i * pageSize}–${Math.min((i + 1) * pageSize, groups.length)}`,
            ),
          )
        : "";
    const note =
      source.name === "Detection only"
        ? "Fit a contrast in Statistics or Insights, or import feature-level evidence to show significant changes."
        : source.name.startsWith("Descriptive")
          ? "Descriptive contrasts show direction only. No significance calls are made."
          : "Select a sector or row to inspect the individual features and sample scores.";
    return `<div class="blk-grid">${card("Evidence by block", graph("wheel", blockCharts.wheel(visible, state.alpha)), nav)}
      <div>${card("Feature counts", graph("summary", blockCharts.summary(visible, state.alpha)), btn("go-classes", "classes", "Classes", "ghost"))}
      <div class="blk-guide"><b>Reading the wheel</b><p>From outside in · detection, change, significance, biological review. Dark gaps mean unavailable or unreviewed. Large sectors combine neighboring ranks. The center counts the blocks on this page.</p>
      <p>${note}</p><div class="row wrap">${btn("go-fit", "fit", "Statistics")}${btn("go-insights", "insights", "Insights")}${btn("go-results", "results", "Evidence")}</div></div></div></div>`;
  }
  const blockSelector = () =>
    sel(
      "blk-focus",
      view.groups.map((g) => g.name),
      view.focus,
    );
  function details() {
    const { block, focus, metric, names, field } = view;
    const value = (r) =>
      metric === "Change"
        ? Math.abs(r.change ?? 0)
        : metric === "Detection"
          ? r.detection_pct
          : r.q === null
            ? null
            : -r.q;
    const ordered = block
      .filter((r) => (metric === "Change" ? r.change : value(r)) !== null)
      .sort((a, b) => value(b) - value(a));
    const samples = Object.entries(p.samples[mode]).filter(([, s]) =>
      isBiological(s),
    );
    const boxRows = (ordered.length ? ordered : block)
      .filter((r) => p.features[r.key].aligned)
      .slice(0, 6);
    const boxes = boxRows.length
      ? card(
          "Original areas · " + esc(field || "All samples"),
          graph(
            "boxes",
            blockCharts.distributions(boxRows, focus, field, samples),
          ) +
            '<p class="blk-note">Up to six ranked features · all biological samples with recorded areas. Each dot is one observation. Boxes show quartiles and median. Whiskers extend to observations within 1.5 IQR. These unadjusted areas can differ from modeled changes.</p>',
        )
      : "";
    const chart = ordered.length
      ? graph("rank", blockCharts.rank(ordered.slice(0, 15), focus, metric))
      : empty(
          "No values for this measure",
          "Choose another measure or a comparison with feature-level estimates.",
        );
    return `<div class="row wrap blk-choose">${blockSelector()}<span>${block.length} features · ${block.filter((r) => r.significant).length} significant · ${block.filter((r) => r.detected).length} detected</span><b class="space"></b>
      <button id="blk-members" class="soft">Review this block ${icon("right")}</button></div>
      <div class="blk-grid">${card("Ranked features", chart + '<p class="blk-note">Up to 15 features by absolute change, detection rate or smallest q. Select a row to inspect individual measurements in Explore.</p>', sel("blk-metric", ["Change", "Detection", "Significance"], metric))}
        ${card("Sample PCA", `<div id="blk-pca" class="blk-plot"><p>Computing sample scores…</p></div><p class="blk-note" id="blk-pca-note"></p>`, names.length ? sel("blk-field", names, field) : "")}</div>${boxes}`;
  }
  async function drawPCA() {
    const target = $("#blk-pca"),
      { block, focus, field } = view;
    if (!target) return;
    try {
      const processed = !!activeData(),
        source = processed ? "Retained · processed" : "Original";
      const r = await api("block-pca", {
        project: p,
        mode,
        keys: block.map((r) => r.key),
        factor: field,
      });
      if (!target.isConnected) return;
      if (new Set(r.groups).size > 12)
        throw Error("Choose a color field with 12 groups or fewer.");
      target.innerHTML = blockCharts.pca(r, focus, field, source);
      $("#blk-pca-note").textContent =
        `${r.used} of ${block.length} complete, varying features · ${source} · all biological samples. Unit-scaled log₂(1 + area). Outlines show two standard deviations for non-collinear groups of three or more. Descriptive only.`;
      attachPlots();
    } catch (error) {
      if (target.isConnected)
        target.innerHTML = empty("PCA unavailable", error.message);
    }
  }

  const screens = {
    "All features": () => true,
    Detected: (r) => r.detected === true,
    "Below rule": (r) => r.detected === false,
    "Unknown detection": (r) => r.detected === null,
    Significant: (r) => r.significant === true,
    "Detected + significant": (r) =>
      r.detected === true && r.significant === true,
    "Other tested": (r) => r.significant === false,
    Untested: (r) => r.significant === null,
    "Of interest": (r) => r.review === "Of interest",
    "Of interest + significant": (r) =>
      r.review === "Of interest" && r.significant === true,
    Background: (r) => r.review === "Background",
    Unreviewed: (r) => r.review === "Unreviewed",
  };
  function subset() {
    const term = state.search.trim().toLowerCase();
    return view.rows.filter(
      (r) =>
        (!state.inBlock || r.block === view.focus) &&
        screens[state.show](r) &&
        (!term ||
          [r.id, r.name, r.family, r.block, r.reason].some((s) =>
            s.toLowerCase().includes(term),
          )),
    );
  }
  function review() {
    const rows = subset(),
      size = 100;
    if (state.offset >= rows.length) state.offset = 0;
    const items = rows.slice(state.offset, state.offset + size);
    const heads = [
      "Feature",
      "Block",
      "Detection",
      "Δ log₂",
      "BH q",
      "Result",
      "Biological review",
      "Reason",
    ];
    const body = items
      .map((r) =>
        rrow(
          [
            `<button class="ghost" data-key="${esc(r.key)}" title="${esc(r.name)}">${esc(r.name ? crop(r.name, 36) + " · " : "")}#${esc(r.id)}</button>`,
            esc(r.block),
            `<span title="${esc(r.detection_source)}">${r.detection_pct === null ? "Unknown" : val(r.detection_pct) + (r.samples ? " · " + r.positive + "/" + r.samples : "")}${r.detected === false ? " · below" : ""}</span>`,
            fmt(r.change),
            numberQ(r.q),
            r.significant === null
              ? "Untested"
              : r.significant
                ? '<b class="blk-hit">Significant</b>'
                : "Other tested",
            `<button data-edit-ion="${esc(r.key)}" class="${r.review === "Of interest" ? "soft" : ""}">${esc(r.review)} · Edit</button>`,
            esc(r.reason),
          ],
          `data-member="${esc(r.key)}"`,
        ),
      )
      .join("");
    return `<div class="row wrap blk-choose"><label class="row"><input type="checkbox" id="blk-one" ${state.inBlock ? "checked" : ""}>Only</label>
      ${blockSelector()} ${sel("blk-show", Object.keys(screens), state.show)}
      <input id="blk-search" value="${esc(state.search)}" placeholder="Find ID, name or reason" aria-label="Find feature"><b class="space"></b>
      <button id="blk-edit-set" ${!rows.length ? "disabled" : ""}>Edit ${rows.length} matching</button><button id="blk-rows" ${!rows.length ? "disabled" : ""}>Filtered CSV</button></div>
      ${card(
        "Feature review",
        body
          ? rtable(heads, body)
          : empty(
              "No matches",
              "Try All features, clear the search or uncheck Only.",
            ),
        `<button class="ghost" id="blk-prev" ${!state.offset ? "disabled" : ""}>${icon("left")}</button>${state.offset + (items.length ? 1 : 0)}–${state.offset + items.length} / ${rows.length}<button class="ghost" id="blk-next" ${state.offset + size >= rows.length ? "disabled" : ""}>${icon("right")}</button>`,
      )}`;
  }
  function pageView() {
    const head = pageTop(
      "Molecular blocks",
      `<button id="blk-download">${icon("download")}All features CSV</button><button id="blk-edit" class="accent">${icon("plus")}Edit blocks</button>`,
    );
    view = calculate();
    if (!view.rows.length)
      return (
        pageTop("Molecular blocks") +
        wrap(
          empty(
            "Start with a feature list",
            "Import aligned areas, structures, CANOPUS or feature-level contrasts.",
            btn("import", "plus", "Import", "accent"),
          ),
        )
      );
    const html =
      state.tab === "Overview"
        ? overview()
        : state.tab === "Review"
          ? review()
          : details();
    return (
      head +
      wrap(`<div id="blocks">${toolbar()}${html}
      <p class="blk-help">Detection requires a positive original area in at least one biological sample and the minimum percentage shown. For detection, local contrasts use the two named groups. Otherwise the full biological matrix or a reported fraction is used. A missing q is untested. Biological interest is your assessment. Adducts and isotopes can represent the same molecule.</p>${designWarning()}</div>`)
    );
  }
  function download(rows) {
    if (!rows.length) return;
    const records = rows.map((r) => ({
      ...r,
      ...featureProvenance(p.features[r.key]),
    }));
    const columns = Object.keys(records[0]);
    csv("blocks", [columns, ...records.map((r) => columns.map((c) => r[c]))]);
  }
  function refresh(keep = false) {
    const y = keep ? $(".page").scrollTop : 0;
    render()
      .then(() => {
        $(".page").scrollTop = y;
      })
      .catch(fail);
  }
  function enter(name) {
    state.focus = name;
    state.tab = "Inside a block";
    state.metric = "";
    refresh();
  }
  // Bulk edits operate on the displayed polarity. Resolve every ID before
  // writing any feature, so a typo cannot cause a partial assignment.
  function editor(fixed = null) {
    const single = fixed?.length === 1 ? fixed[0] : null;
    const families = [...new Set(view.rows.map((r) => r.family))].sort(byName);
    const saved = [
      ...new Set(view.rows.map((r) => r.custom_block).filter(Boolean)),
    ].sort(byName);
    const parts = fixed
      ? `<p>${fixed.length} selected · ${esc(
          fixed
            .slice(0, 6)
            .map((r) => featureLegend(p.features[r.key], 28))
            .join(", "),
        )}${fixed.length > 6 ? "…" : ""}</p>`
      : `<p>Choose whole families, paste feature IDs, or combine both. Assignments apply to the current ${mode} study rows.</p>
      <div class="blk-families">${families.map((name, i) => `<label class="row"><input type="checkbox" value="${i}">${esc(name)}</label>`).join("")}</div>
      <label>Feature IDs <textarea id="blk-ids" placeholder="1042, 1079 or one ID per line"></textarea></label>`;
    overlay(
      "Edit blocks · " + mode,
      `<div class="blk-form">${parts}
      <label>Custom block <input id="blk-name" maxlength="80" list="blk-existing" placeholder="Keep current assignments" value="${esc(single?.custom_block || "")}"></label>
      <datalist id="blk-existing">${saved.map((name) => `<option value="${esc(name)}"></option>`).join("")}</datalist>
      <label class="row"><input type="checkbox" id="blk-clear">Restore original chemical families</label>
      <label>Biological review ${sel("blk-role", ["Keep current review", ...roles], single?.review)}</label>
      <label>Reason <input maxlength="400" id="blk-reason" value="${esc(single?.reason || "")}" placeholder="Optional · e.g. also present in blanks"></label>
      <label class="row"><input type="checkbox" id="blk-erase">Clear existing reasons</label>
      <p>Changes apply to each matched feature. Original annotations and statistics are preserved.</p>
      <div class="row"><span id="blk-count"></span><b class="space"></b>${action("close", "Cancel")}<button class="accent" id="blk-apply">Apply</button></div></div>`,
    );
    function matched() {
      if (fixed) return fixed;
      const chosen = new Set(
        $$(".blk-families input:checked").map((c) => families[+c.value]),
      );
      const ids = new Set(
        $("#blk-ids")
          .value.split(/[\s,;]+/)
          .filter(Boolean)
          .map((s) => s.replace(/^#/, "")),
      );
      const result = view.rows.filter(
        (r) => ids.delete(r.id) || chosen.has(r.family),
      );
      if (ids.size)
        throw Error(
          "Unknown " + mode + " ID · " + [...ids].slice(0, 5).join(", "),
        );
      return result;
    }
    function preview() {
      $("#blk-name").disabled = $("#blk-clear").checked;
      $("#blk-reason").disabled = $("#blk-erase").checked;
      $("#blk-count").textContent = "";
      $("#err").textContent = "";
      try {
        $("#blk-count").textContent = matched().length + " matched";
      } catch (e) {
        fail(e);
      }
    }
    $(".blk-form").oninput = preview;
    preview();
    $("#blk-apply").onclick = () => {
      try {
        const rows = matched();
        if (!rows.length) throw Error("Choose families or enter IDs first.");
        const name = $("#blk-name").value.trim(),
          role = $("#blk-role").value,
          reason = $("#blk-reason").value.trim(),
          reset = $("#blk-clear").checked,
          erase = $("#blk-erase").checked;
        if (!reset && !name && !roles.includes(role) && !erase && !reason)
          throw Error("Choose an edit to apply.");
        for (const row of rows) {
          const f = p.features[row.key];
          const update = {
            name: reset ? "" : name || row.custom_block,
            review: roles.includes(role) ? role : row.review,
            reason: erase ? "" : reason || row.reason,
          };
          if (!update.name && update.review === roles[0] && !update.reason)
            delete f.block;
          else f.block = update;
        }
        journal("Updated molecular blocks · " + rows.length + " features");
        close();
        if (reset || name) {
          state.grouping = "My blocks";
          state.page = 0;
          if (!reset) state.focus = name;
        }
        refresh(true);
        notify(
          "Updated " +
            rows.length +
            " features. Save a project copy to keep your assignments.",
        );
      } catch (e) {
        fail(e);
      }
    };
  }
  function bind() {
    if (!$("#blocks")) return;
    const on = (id, fn, event = "onclick") => {
      const el = $("#blk-" + id);
      if (el) el[event] = fn;
    };
    for (const el of $$("[data-blktab]"))
      el.onclick = () => {
        state.tab = el.dataset.blktab;
        state.inBlock = false;
        state.offset = 0;
        refresh();
      };
    for (const el of $$("#blocks [data-sector]"))
      el.onclick = () => enter(view.visible[+el.dataset.sector].name);
    for (const el of $$("[data-edit-ion]"))
      el.onclick = () => editor([view.byKey.get(el.dataset.editIon)]);
    for (const [id, key] of Object.entries({
      source: "source",
      group: "grouping",
      field: "field",
      metric: "metric",
      show: "show",
      focus: "focus",
      alpha: "alpha",
      min: "min",
      page: "page",
      one: "inBlock",
    })) {
      on(
        id,
        ({ target: t }) => {
          if (t.type === "number" && (!t.value || !t.checkValidity())) {
            t.value = state[key];
            return;
          }
          state[key] =
            id === "page"
              ? t.selectedIndex
              : id === "one"
                ? t.checked
                : t.type === "number"
                  ? +t.value
                  : t.value;
          if (id === "source") {
            state.metric = "";
            state.field = "";
          }
          if (["group", "source", "alpha"].includes(id)) state.page = 0;
          if (id === "focus") state.inBlock = true;
          state.offset = 0;
          refresh();
        },
        "onchange",
      );
    }
    if ($("#blk-page")) $("#blk-page").selectedIndex = state.page;
    on(
      "search",
      ({ target }) => {
        const pos = target.selectionStart;
        state.search = target.value;
        state.offset = 0;
        refresh();
        $("#blk-search").focus();
        $("#blk-search").setSelectionRange(pos, pos);
      },
      "oninput",
    );
    on("members", () => {
      state.tab = "Review";
      state.inBlock = true;
      state.show = "All features";
      state.search = "";
      state.offset = 0;
      refresh();
    });
    on("prev", () => {
      state.offset -= 100;
      refresh();
    });
    on("next", () => {
      state.offset += 100;
      refresh();
    });
    on("download", () => download(view.rows));
    on("rows", () => download(subset()));
    on("edit", () => editor());
    on("edit-set", () => editor(subset()));
    drawPCA().catch(fail);
  }
  // Copy a set through the existing review dialog. No assignments change
  // until the user confirms the complete matched list.
  function fromSet(keys, name) {
    view = calculate();
    const rows = keys.map((k) => view.byKey.get(k));
    if (!rows.length || rows.some((r) => !r))
      return notify("Study changed. Compare again before assigning a block.");
    editor(rows);
    $("#blk-name").value = name.slice(0, 80);
    const assigned = rows.filter((r) => r.custom_block).length;
    $("#blk-count").textContent =
      rows.length +
      " matched · " +
      assigned +
      " existing assignments will be replaced.";
  }
  return { page: pageView, bind, reset, fromSet };
})();
