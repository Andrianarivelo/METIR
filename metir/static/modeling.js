const modeling = (() => {
  "use strict";
  // A metadata-only preview is disposable. Only a completed fit enters history.
  const selectedFields = (kind) =>
    $$(`#model-options input[name="${kind}"]:checked:not(:disabled)`).map(
      (i) => i.value,
    );

  function chips(name, keys, selected = []) {
    // Metadata names are user data. Never use them as element IDs or selectors.
    return `<div class="model-chips">${keys
      .map(
        (key) =>
          `<label><input type="checkbox" name="${name}" value="${esc(key)}" ${selected.includes(key) ? "checked" : ""}>${esc(key)}</label>`,
      )
      .join("")}</div>`;
  }

  function field(title, control) {
    return `<label>${title}${control}</label>`;
  }

  function numericFields(rows) {
    // Include incomplete numeric columns so the diagnostics explain missing values.
    const keys = Object.keys(rows[0] || {}).filter((key) => {
      if (
        [
          "sample_id",
          "rat_id",
          "rat_number",
          "raw_filename",
          "sample_group",
          "replicate",
        ].includes(key)
      )
        return false;
      const values = rows
        .map((r) => String(r[key] ?? "").trim())
        .filter(Boolean);
      return (
        values.length &&
        values.every((v) => Number.isFinite(Number(v.replace(",", "."))))
      );
    });
    return keys.sort(
      (a, b) =>
        Number(b === "injection_order") - Number(a === "injection_order"),
    );
  }

  // Build once per opening. Only the diagnostic panel changes while editing.
  function setup(run) {
    if (sheetErrors().size)
      throw Error("Resolve the highlighted metadata errors before analysis.");
    const keys = fields();
    if (!keys.length)
      return overlay(
        "Sample sheet needed",
        "<p>Use a complete factor with 2 to 24 levels among biological samples.</p>" +
          btn("go-metadata", "metadata", "Open metadata"),
      );
    const rows = sampleRows().filter(isBiological);
    const numeric = numericFields(rows);
    const blockKeys = Object.keys(rows[0] || {}).filter((key) => {
      const levels = new Set(rows.map((s) => s[key]));
      return (
        levels.size > 1 &&
        levels.size < rows.length &&
        ![
          "sample_id",
          "raw_filename",
          "rat_id",
          "injection_order",
          "rat_number",
        ].includes(key)
      );
    });
    const old = (run ? p.models[mode][0] : p.statistics?.[mode]) || {};
    const d = old.design || {};
    const factors =
      d.factors || keys.filter((k) => k !== "sample_group").slice(0, 2);
    const factor = run ? factors[0] : old.factor;
    const second = factors[1] || "";
    const depth = d.depth ?? 2;
    const count = activeData()?.summary.retained ?? aligned().length;
    const choices = ["199", "999", "1999", "4999"];
    const nPerm = String(old.requestedPermutations ?? old.permutations ?? 999);
    const repeated = "Repeated measurements require a separate model.";
    const gap = {
      policy: "Replace missing",
      replacement: 0.5,
      maxMissing: 50,
      ...(run ? old.missing || {} : {}),
    };
    const gaps = run ? missingProfile() : null;
    const factorField = field(
      run ? "First factor" : "Compare by",
      sel("factor", keys, factor || keys[0]),
    );
    const more = `<div id="more-factors" class="model-line"><strong>Additional factors</strong> <span class="small">Up to five factors total</span>${chips("extra", keys, factors.slice(2))}</div>`;
    const covars = `<div class="model-line"><strong>Numeric covariates</strong>${
      numeric.length
        ? chips("covariate", numeric, run ? d.covariates : old.covariates)
        : "<p>No numeric predictors found. Add a column in Metadata.</p>"
    }<p>Adjust for linear trends only. Order adjustment cannot separate all sources of drift.</p></div>`;

    const asca = `<div class="model-pair">${factorField}
        ${field("Second factor", `<select id="second"><option value="">None</option>${options(keys, second)}</select>`)}</div>
        ${more}
        ${field(
          "Interactions",
          `<select id="depth">
          <option value="1">Main effects only</option>
          <option value="2">Up to two-way interactions</option>
          <option value="full">All interactions</option></select>`,
        )}
        ${covars}
        <div class="model-line"><strong>Permute within</strong>
          ${chips("block", blockKeys, d.blocks)}
          <p>Leave empty for unrestricted permutations. Select only fields justified by the randomization. Residuals stay within each combination of selected levels.</p>
        </div>
        <div class="model-pair">${field("Permutation draws", sel("perms", choices, choices.includes(nPerm) ? nPerm : "999"))}
          ${field("Random seed", `<input type="number" id="seed" min="0" max="4294967295" step="1" required value="${esc(old.seed ?? 82)}">`)}</div>
        <div class="model-pair">${field("Missing areas", sel("missing-policy", ["Replace missing", "Complete only"], gap.policy))}
          ${field("Max missing per feature (%)", `<input type="number" id="missing-max" min="0" max="90" step="any" required value="${esc(gap.maxMissing)}">`)}</div>
        <div class="model-pair" id="missing-fill">${field("Fill with × feature minimum", `<input type="number" id="missing-fraction" min="0.01" max="1" step="any" required value="${esc(gap.replacement)}">`)}</div>
        <p id="missing-summary" class="small"></p>`;

    const contrast = `${field(
      "Test",
      `<select id="contrast-method">
        <option value="welch">Welch · unadjusted</option><option value="adjusted">Adjusted linear model · HC3</option></select>`,
    )}
      ${factorField}
      <div class="model-pair"><label>Reference<select id="base"></select></label>
        <label>Comparison<select id="other"></select></label></div>
      <div id="adjustments" hidden>
        <div class="model-line"><strong>Adjust for categorical factors</strong>${chips("adjust", keys, old.adjust)}</div>
        ${covars}
      </div>
      <div class="model-pair">
      ${field("Normalization", sel("norm", ["None", "Total area"], old.normalization))}
      ${field("Missing entries", sel("missing", ["Complete only", "Half minimum"], old.missing))}</div>
      <p>Complete only retains zeros. Half minimum treats zeros as missing, removes features above 20% missing and replaces gaps with half the smallest positive area per feature.</p>`;

    overlay(
      run ? "Fit ASCA+" : "Compare two groups",
      `<div id="model-options">
        <div class="model-body">
          <div class="model-options">
            <div class="model-caption">${count.toLocaleString()} ${activeData() ? "filtered features" : "aligned features"} · ${rows.length} biological samples</div>
            ${run ? asca : contrast}
            ${field(run ? "ASCA+ scaling" : "PCA scaling", sel("scaling", ["Unit variance", "Center only"], old.scaling))}
            <p>Areas use log₂(1 + area). QC, blank and excluded rows are omitted. ${repeated}</p>
          </div>
          <div class="model-check">
            <div class="row"><strong>Design check</strong><b class="space"></b><span role="status" id="design-state"></span></div>
            <div id="design-preview"></div>
          </div>
        </div>
        <div class="model-footer"><span id="model-note"></span>
          ${btn(run ? "run" : "runstats", "fit", "Run analysis", "accent")}
        </div>
      </div>`,
      true,
    );
    const root = $("#model-options");
    if (run) $("#depth").value = depth > 2 ? "full" : String(depth);
    else {
      $("#contrast-method").value =
        old.method === "OLS HC3" ? "adjusted" : "welch";
      setGroups(old.contrasts);
    }
    const start = root.querySelector("[data-act]");
    // Reject late responses when a newer edit, a different study or a closed
    // modal has superseded this request. A failing preview never enables Run.
    let revision = 0,
      timer;
    function refresh(e) {
      if (e?.target.id === "factor" && !run) setGroups();
      const seq = ++revision;
      clearTimeout(timer);
      start.disabled = true;
      $("#err").textContent = "";
      const active = [$("#factor").value];
      if (run) {
        const second = $("#second");
        if (second.value === active[0]) second.value = "";
        for (const choice of second.options)
          choice.disabled = choice.value === active[0];
        if (second.value) active.push(second.value);
        $("#more-factors").hidden = !second.value || keys.length <= 2;
      } else
        $("#adjustments").hidden = $("#contrast-method").value !== "adjusted";
      // Prevent duplicate design columns without removing the block option.
      for (const input of root.querySelectorAll(
        'input[name="extra"],input[name="adjust"]',
      )) {
        input.disabled =
          active.includes(input.value) || !!input.closest("[hidden]");
        input.parentElement.hidden = active.includes(input.value);
      }
      active.push(...selectedFields(run ? "extra" : "adjust"));
      for (const input of root.querySelectorAll('input[name="covariate"]')) {
        input.disabled =
          active.includes(input.value) || !!input.closest("[hidden]");
        input.parentElement.hidden = active.includes(input.value);
      }
      if (run) {
        $("#depth").disabled = active.length < 2;
        const fill = $("#missing-policy").value === "Replace missing";
        $("#missing-fill").hidden = !fill;
        $("#missing-max").disabled = !fill;
      }
      const cfg = settings(run);
      const state = $("#design-state"),
        panel = $("#design-preview");
      const note = $("#model-note");
      const live = () =>
        seq === revision && root.isConnected && $("#modal").open;
      state.className = "small";
      state.textContent = "Checking…";
      panel.setAttribute("aria-busy", "true");
      note.textContent = "";
      const finish = (ok, html, message) => {
        if (!live()) return;
        panel.removeAttribute("aria-busy");
        const expanded = panel.querySelector(".cell-view")?.open;
        panel.innerHTML = html;
        if (expanded)
          panel.querySelector(".cell-view")?.setAttribute("open", "");
        const caution = panel.querySelector(".warn") !== null;
        state.textContent = !ok
          ? "Check settings"
          : caution
            ? "Review warnings"
            : "Ready";
        state.className = ok && !caution ? "mint" : "warn";
        panel.parentElement.scrollTop = 0;
        note.textContent = message;
        start.disabled = !ok;
      };
      timer = setTimeout(async () => {
        if (!live()) return;
        try {
          if (run && !$("#seed").validity.valid)
            throw Error("Enter an integer seed from 0 to 4,294,967,295.");
          if (run) {
            const replace = cfg.missing.policy === "Replace missing";
            if (
              replace &&
              (!$("#missing-fraction").validity.valid ||
                !$("#missing-max").validity.valid)
            )
              throw Error(
                "Use a fill fraction from 0.01 to 1 and a missing share from 0 to 90%.",
              );
            $("#missing-summary").textContent = missingText(gaps, cfg.missing);
            if (!missingKept(gaps, cfg.missing))
              throw Error(
                "No feature passes this missing area policy. Allow replacement or a higher missing share.",
              );
          }
          if (!run && cfg.method === "welch") {
            const counts = cfg.contrasts.map(
              (name) => rows.filter((s) => s[cfg.factor] === name).length,
            );
            if (
              cfg.contrasts[0] === cfg.contrasts[1] ||
              Math.min(...counts) < 2
            )
              throw Error(
                "Choose distinct groups with at least two samples each.",
              );
            finish(
              true,
              `<p>${esc(cfg.contrasts[1])} (n = ${counts[1]}) minus ${esc(cfg.contrasts[0])} (n = ${counts[0]})</p>
              <p>Welch compares two means without adjusting for other variables. Filtering, normalization and PCA use all biological samples.</p>${designWarning()}
              <p>Use the adjusted model to restrict the analysis to this pair and account for measured covariates.</p>`,
              "Independent groups · BH across features",
            );
            return;
          }
          const summary = await api("design", {
            task: run ? "fit" : "explore",
            settings: cfg,
            samples: p.samples[mode],
            qcLabel: activeData()?.settings.qcLabel || "QC",
          });
          const restriction = cfg.blocks?.length
            ? "Within " + cfg.blocks.join(" × ")
            : "Unrestricted";
          finish(
            summary.ok !== false,
            diagnostics(summary, run),
            summary.ok === false
              ? "Revise the design before fitting."
              : run
                ? restriction + " · reduced-model residuals"
                : "Adjusted difference · 95% HC3 interval",
          );
        } catch (error) {
          finish(
            false,
            `<p class="warn">${esc(error.message)}</p>`,
            "Revise the design before fitting.",
          );
        }
      }, 110);
    }
    // The seed already validates on input. Its blur event can otherwise
    // replace a preview just as the user opens a chart or presses Run.
    root.addEventListener("change", (e) => {
      if (e.target.id !== "seed") refresh(e);
    });
    root.querySelector("#seed")?.addEventListener("input", refresh);
    for (const id of ["#missing-fraction", "#missing-max"])
      root.querySelector(id)?.addEventListener("input", refresh);
    refresh();
  }

  // Count absent areas per feature over the biological samples that enter
  // the fit. Mirrors stats.response on the server, which remains authoritative.
  function missingProfile() {
    const names = Object.entries(p.samples[mode])
      .filter(([, row]) => isBiological(row))
      .map(([name]) => name);
    const result = activeData();
    const index = new Map((result?.samples || []).map((s, i) => [s, i]));
    const rows = result
      ? result.metrics
          .filter((r) => r.retained)
          .map((r) => names.map((s) => result.matrix[r.id][index.get(s)]))
      : aligned().map((f) => names.map((s) => f.areas[s]));
    const counts = new Uint16Array(rows.length);
    const positive = new Uint8Array(rows.length);
    rows.forEach((values, i) => {
      for (const v of values) {
        if (v == null || Number.isNaN(v)) counts[i]++;
        else if (v > 0) positive[i] = 1;
      }
    });
    return { n: names.length, counts, positive };
  }

  // Return [kept features, filled cells, features with gaps among kept].
  function missingKept(g, m, detail = false) {
    let kept = 0,
      cells = 0,
      gapped = 0;
    const replace = m.policy === "Replace missing";
    for (let i = 0; i < g.counts.length; i++) {
      const c = g.counts[i];
      const ok = replace
        ? 100 * c <= m.maxMissing * g.n && (!c || g.positive[i])
        : !c;
      if (!ok) continue;
      kept++;
      cells += c;
      gapped += c > 0;
    }
    return detail ? [kept, cells, gapped] : kept;
  }

  function missingText(g, m) {
    const total = g.counts.length;
    const withGaps = g.counts.reduce((a, c) => a + (c > 0), 0);
    const [kept, cells, gapped] = missingKept(g, m, true);
    const n = (x) => x.toLocaleString();
    const head = `${n(withGaps)} of ${n(total)} features miss at least one of ${g.n} samples.`;
    if (m.policy === "Complete only")
      return `${head} Complete only keeps ${n(kept)} features and drops ${n(total - kept)}.`;
    return (
      `${head} Keeps ${n(kept)}, fills ${n(cells)} cells in ${n(gapped)} features with ` +
      `${m.replacement} × their smallest area and drops ${n(total - kept)}. ` +
      "Filling ignores group labels, so permutations stay valid. Absence in a whole group becomes a large effect: check those features."
    );
  }

  // Human-readable record of the saved policy for summaries and exports.
  function missingDescription(m) {
    const g = m.missing;
    if (!g) return "complete areas";
    const n = (x) => x.toLocaleString();
    return g.policy === "Complete only"
      ? `complete features only · ${n(g.kept)} of ${n(g.input)} kept`
      : `missing filled with ${g.replacement} × feature minimum (≤ ${g.maxMissing}% missing) · ${n(g.kept)} of ${n(g.input)} kept · ${n(g.replaced)} cells in ${n(g.withGaps)} features filled`;
  }

  function setGroups(pair = []) {
    const values = [
      ...new Set(
        sampleRows()
          .filter(isBiological)
          .map((s) => s[$("#factor").value]),
      ),
    ].sort(byName);
    $("#base").innerHTML = options(values, pair[0] || values[0]);
    $("#other").innerHTML = options(values, pair[1] || values[1]);
  }

  // The exact same settings object shape is used for preview, launch and restore.
  function settings(run) {
    const factor = $("#factor").value,
      scaling = $("#scaling").value;
    const covariates = selectedFields("covariate");
    if (run) {
      const factors = [
        factor,
        $("#second").value,
        ...selectedFields("extra"),
      ].filter(Boolean);
      const k = $("#depth").value;
      return {
        factors,
        scaling,
        covariates,
        blocks: selectedFields("block"),
        depth:
          k === "full" ? factors.length : Math.min(factors.length, Number(k)),
        permutations: +$("#perms").value,
        seed: +$("#seed").value,
        missing: {
          policy: $("#missing-policy").value,
          replacement: +$("#missing-fraction").value,
          maxMissing: +$("#missing-max").value,
        },
      };
    }
    const method = $("#contrast-method").value;
    return {
      method,
      factor,
      scaling,
      contrasts: [$("#base").value, $("#other").value],
      normalization: $("#norm").value,
      missing: $("#missing").value,
      adjust: selectedFields("adjust"),
      covariates,
    };
  }

  // Always show design caveats beside the estimates and in exported tables.
  function warnings(d) {
    return [...new Set([...(d?.warnings || []), ...(d?.orderWarnings || [])])];
  }

  // Use the server's actual fitted rows, after excluding controls.
  // A point represents one biological injection. A count bar is used if
  // injection order is absent or invalid, with no manufactured positions.
  function cellView(d) {
    const view = d?.cellView;
    if (!view?.rows?.length) return "";
    const [first, last] = view.span;
    const timeline = last > first;
    const x = (n) => (1 + (98 * (n - first)) / (last - first)).toFixed(3);
    const truncated = d.cells > view.rows.length;
    const detail = (row) => {
      const { levels, n, orders } = row;
      const label = levels.map(esc).join(" / ");
      const graphic = !n
        ? ""
        : timeline
          ? orders
              .map(
                (value) =>
                  `<line x1="${x(value)}" x2="${x(value)}" y1="1" y2="11" />`,
              )
              .join("")
          : `<rect y="3" height="6" width="${(100 * n) / d.maxCell}" rx="1"/>`;
      const description = !n
        ? "Empty cell"
        : timeline
          ? "Injection numbers " + orders.join(", ")
          : n + " biological samples";
      return `<div class="cell-view-row${n < 2 ? " sparse" : ""}">
        <span>${label}</span><b>${n}</b>
        <svg viewBox="0 0 100 12" preserveAspectRatio="none" role="img" aria-label="${esc(description)}">
          <title>${esc(description)}</title>${graphic}
        </svg></div>`;
    };
    return `<details class="cell-view"><summary>${timeline ? "Samples by injection order" : "Sample counts by combination"}</summary>
      <p>${timeline ? "Each tick marks an injection. Gaps can include quality controls or excluded samples." : "Bar length shows the number of biological samples."}</p>
      ${truncated ? `<p>Showing ${view.rows.length} of ${d.cells.toLocaleString()} combinations, prioritizing up to eight empty cells and the smallest groups.</p>` : ""}
      <div class="cell-view-row"><span>${d.factors.map(esc).join(" / ")}</span><b>n</b>
      <span class="cell-axis"><span>${timeline ? first : 0}</span><span>${timeline ? last : d.maxCell}</span></span></div>
      ${view.rows.map(detail).join("")}</details>`;
  }

  // List every level with its sample count. Singletons are highlighted.
  const chip = (name, n) =>
    `<i class="${n < 2 ? "sparse" : ""}">${esc(name)} <b>${n}</b></i>`;

  // Main effects list their levels. The full interaction lists its cells.
  function termLevels(d, term) {
    const levels = d.levelCounts?.[term];
    if (levels)
      return `<small class="term-levels">${levels.map(([name, n]) => chip(name, n)).join("")}</small>`;
    const rows = d.cellView?.rows || [];
    if (term !== d.factors?.join(" × ") || rows.length !== d.cells) return "";
    return `<small class="term-levels">${rows
      .map((r) => chip(r.levels.join(" / "), r.n))
      .join("")}</small>`;
  }

  function diagnostics(d, run) {
    const rank = d.columns ? `${d.rank} / ${d.columns}` : "N/A";
    const metrics = [
      ["Samples", d.n],
      ["Rank", rank],
      ["Residual df", d.residualDf ?? d.df ?? "N/A"],
    ];
    const message = (s) => `<p class="warn">${esc(s)}</p>`;
    const rows = d.terms || [];
    const detail = run
      ? `<p>${d.observedCells} of ${d.cells} factor combinations present · ${d.emptyCells} empty · ${d.singletonCells} singletons</p>
         ${d.blocks.length ? `<p>${d.blockCount} blocks · ${d.movable} movable samples · ${d.withinDf ?? "N/A"} within-block residual df</p>` : ""}
         ${d.permutationsAvailable != null ? `<p>${d.permutationsAvailable.toLocaleString()} possible permutations including the original order</p>` : ""}`
      : `<p>${d.counts.join(" vs ")} observations · maximum leverage ${fmt(d.maxLeverage, 3)}</p>
         <p>Only this pair enters filtering and estimation. The coefficient compares groups at equal covariate values. The model assumes independent samples and additive effects.</p>`;
    const notes = warnings(d);
    const caution = d.orderWarnings?.length
      ? '<div class="order-caution">Some groups occupy separate parts of the injection sequence. Instrument drift could explain part of the difference. Treat group comparisons as exploratory.</div>'
      : "";
    return (
      (d.errors || []).map(message).join("") +
      caution +
      `<div class="model-numbers">${metrics.map(([key, value]) => `<div><span>${key}</span><strong>${esc(value)}</strong></div>`).join("")}</div>` +
      detail +
      cellView(d) +
      (d.condition == null
        ? ""
        : `<p>Condition number ${fmt(d.condition, 2)} · highest variance inflation factor ${fmt(d.maxVif, 2)}</p>`) +
      (rows.length
        ? `<div class="model-terms">${rows
            .map(
              (t) =>
                `<div class="model-term"><div><strong>${esc(t.term)}</strong>${termLevels(d, t.term)}</div><span>${t.df} df</span>
         ${t.testable ? '<span class="mint">Testable</span>' : '<span class="warn">Descriptive</span>'}</div>`,
            )
            .join("")}</div>`
        : "") +
      notes.map(message).join("") +
      (run
        ? "<p>Testable terms still require exchangeable errors within the allowed permutations. This check cannot verify randomization or independence.</p>"
        : "")
    );
  }

  // Transmit one active matrix. Large chromatograms, images and previous fits
  // stay local, and a successful result only replaces locally computed terms.
  function matrixProject() {
    const result = activeData();
    const rows = result?.metrics.filter((r) => r.retained);
    const features = rows
      ? rows.map((r) => p.features[mode + "/" + r.id])
      : aligned();
    const project = {
      samples: { [mode]: p.samples[mode] },
      models: {},
      features: {},
    };
    if (result) {
      project.processing = {
        [mode]: {
          metrics: rows.map(({ id }) => ({ id, retained: true })),
          matrix: Object.fromEntries(
            rows.map(({ id }) => [id, result.matrix[id]]),
          ),
          samples: result.samples,
          settings: { qcLabel: result.settings.qcLabel },
        },
      };
    }
    for (const f of features) {
      const effects = Object.fromEntries(
        Object.entries(f.effects)
          .filter(([, v]) => v.source !== "fit")
          .map(([k]) => [k, { source: "import" }]),
      );
      project.features[f.key] = {
        key: f.key,
        id: f.id,
        mode,
        aligned: true,
        effects,
        areas: result ? undefined : f.areas,
      };
    }
    return project;
  }

  async function runAnalysis(run) {
    if ($("#model-options [data-act]").disabled) return;
    const cfg = settings(run);
    const result = await background(
      run ? "fit" : "explore",
      { project: matrixProject(), mode, settings: cfg },
      run ? "ASCA+" : "Statistical analysis",
    );
    if (run) {
      for (const f of all()) {
        for (const [k, v] of Object.entries(f.effects))
          if (v.source === "fit") delete f.effects[k];
        for (const [k, v] of Object.entries(
          result.features[f.key]?.effects || {},
        ))
          if (v.source === "fit") f.effects[k] = v;
      }
      p.models[mode] = result.models[mode];
      // Fitting a new design invalidates the previous feature test, never a manual pin.
      if (p.matching?.[mode]?.screen) matching.invalidate(p, mode, true);
      term = (p.models[mode].find((m) => m.testable) || p.models[mode][0]).term;
      page = "asca";
    } else {
      (p.statistics ??= {})[mode] = result;
      statsTab = "PCA";
      page = "fit";
    }
    close();
    journal(
      run
        ? "Fitted ASCA+ · " + cfg.factors.join(", ")
        : "Fitted contrast · " +
            cfg.factor +
            " · " +
            (result.method || "Welch"),
    );
    await render();
  }

  function ascaDescription(m) {
    const d = m.design;
    if (!d) return "Legacy fit · unrestricted residual permutations";
    const terms =
      d.depth === 1 ? "main effects" : `interactions up to order ${d.depth}`;
    return (
      `${d.factors.join(", ")} · ${terms} · numeric adjustment ${d.covariates.join(", ") || "none"} · ` +
      `${d.blocks.length ? "permute within " + d.blocks.join(" × ") : "unrestricted permutations"} · ` +
      `rank ${d.rank}/${d.columns} · ${d.residualDf} residual df · ${missingDescription(m)}`
    );
  }

  function inference(m) {
    if (m.q == null) return "Descriptive only";
    return `${m.permutations} ${m.exact ? "exhaustive permutations" : "random draws"} · seed ${m.seed}`;
  }

  function interpretation(m) {
    if (m.q == null)
      return "Descriptive only. " + (m.reason || "No eligible permutations.");
    const label = m.q <= 0.05 ? "Profile q ≤ 0.05" : "Inconclusive at q ≤ 0.05";
    return m.design?.orderWarnings?.length ? "Exploratory · " + label : label;
  }

  function designSummary(m) {
    return (
      `<p>${esc(ascaDescription(m))}</p>` +
      warnings(m.design)
        .map((w) => `<p class="warn">${esc(w)}</p>`)
        .join("")
    );
  }

  function summaryTable(models) {
    const first = models[0];
    if (!first) return "";
    const rows = models
      .map(
        (m) =>
          `<tr><td>${esc(m.term)}</td><td>${m.df[0]}</td><td>${val(m.partial, 2)}</td><td>${fmt(m.F, 3)}</td>` +
          `<td>${fmt(m.p, 4)}</td><td>${fmt(m.q, 4)}</td><td>${esc(m.q == null ? m.reason || "Descriptive only" : inference(m))}</td></tr>`,
      )
      .join("");
    return `${designSummary(first)}${cellView(first.design)}<p>Log₂(1 + area) · ${esc(first.scaling)} · BH over testable terms only. Partial shares can overlap.</p>
      <div class="model-table"><table><thead><tr><th>Effect</th><th>df</th><th>Partial SS / total</th><th>Pseudo-F</th>
      <th>p</th><th>BH q</th><th>Permutation test</th></tr></thead><tbody>${rows}</tbody></table></div>`;
  }

  function ascaCSV() {
    return csv("asca", [
      [
        "effect",
        "effect_df",
        "residual_df",
        "partial_percent",
        "effect_PC1_percent",
        "pseudo_F",
        "p",
        "BH_q",
        "testable",
        "reason",
        "factors",
        "depth",
        "covariates",
        "permute_within",
        "permutations",
        "exhaustive",
        "seed",
        "scaling",
        "missing_areas",
        "n",
        "rank",
        "condition",
        "max_VIF",
        "warnings",
      ],
      ...p.models[mode].map((m) => {
        const d = m.design;
        return [
          m.term,
          ...m.df,
          m.partial,
          m.pc,
          m.F,
          m.p,
          m.q,
          m.q != null,
          m.reason,
          d?.factors.join(" | "),
          d?.depth,
          d?.covariates.join(" | "),
          d?.blocks.join(" | ") || "Unrestricted",
          m.permutations,
          !!m.exact,
          m.seed,
          m.scaling,
          missingDescription(m),
          m.ids.length,
          d?.rank,
          d?.condition,
          d?.maxVif,
          warnings(d).join(" | "),
        ];
      }),
    ]);
  }

  // Distinguish adjusted feature inference from the descriptive, observed PCA.
  function contrastText(r) {
    if (!r.method) return "Welch tests without adjustment for other factors";
    return `${r.method} · categorical adjustment ${r.adjust.join(", ") || "none"} · numeric adjustment ${r.covariates.join(", ") || "none"} · ${r.df} residual df`;
  }
  function contrastSummary(r) {
    return (
      `<p>${esc(contrastText(r))} · log₂(1 + area) · BH across features</p>` +
      (r.warnings || []).map((s) => `<p class="warn">${esc(s)}</p>`).join("")
    );
  }

  function intervals(r) {
    if (!r.method) return "";
    const ranked = r.tests
      .filter((t) => t.valid)
      .sort((a, b) => a.p - b.p)
      .slice(0, 20);
    const rows = ranked
      .map(
        (t) =>
          `<tr><td><button class="ghost" data-key="${esc(t.key)}" title="${esc(featureLegend(p.features[t.key]))}">${esc(featureLegend(p.features[t.key], 39))}</button></td>` +
          `<td>${fmt(t.delta, 5)}</td><td>${fmt(t.low, 5)}</td><td>${fmt(t.high, 5)}</td>` +
          `<td>${fmt(t.p, 5)}</td><td>${fmt(t.q, 5)}</td></tr>`,
      )
      .join("");
    return `<details class="model-output"><summary>Adjusted estimates · 95% confidence intervals</summary>
      <p>Up to 20 lowest p values. Intervals are per feature and use HC3 standard errors. Download all estimates with Results CSV.</p>
      <div class="model-table"><table><thead><tr><th>Feature</th><th>Difference</th><th>Lower</th><th>Upper</th><th>p</th><th>BH q</th></tr></thead><tbody>${rows}</tbody></table></div></details>`;
  }
  return {
    setup,
    runAnalysis,
    inference,
    interpretation,
    designSummary,
    summaryTable,
    ascaCSV,
    contrastText,
    contrastSummary,
    intervals,
  };
})();
