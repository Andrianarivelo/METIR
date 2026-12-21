"use strict";
// Views share a single immutable fit. Changing the highlighted ion, tab or
// visible rows never changes the tested family, group labels or p-values.
sym.insights = "M4 20V4m0 16h16M8 7h8m-4-2v4M7 12h6m-2-2v4m0 3h8m-3-2v4";
const insights = (() => {
  let tab = "Effects",
    highlight = "",
    current = "",
    filter = "",
    position = 0;
  const tabs = [
    "Effects",
    "MA plot",
    "Detection",
    "Co-variation",
    "Scores",
    "Families",
    "Neural map",
    "Prediction",
  ];
  const fit = () => p.insights?.[mode];
  const id = (k) => p.features[k]?.id || k;
  const name = (k) => {
    const f = p.features[k];
    if (!f) return "";
    return f.reference?.name || f.matchPreview?.name
      ? featureLabel(f)
      : compound(f)?.name || f.annotation || family(f) || "Unassigned";
  };
  const shortName = (k, n = 12) => featureLabel(p.features[k], n);
  const legendFor = (k, n = 0) => featureLegend(p.features[k], n);
  const link = (k) =>
    `<button class="soft" data-key="${esc(k)}" title="${esc(legendFor(k))}">Explore ${esc(legendFor(k, 24))} ${icon("right")}</button>`;
  const significant = (r) => r.q != null && r.q < 0.05;
  const tag = (k, tooltip) =>
    `data-ion="${esc(k)}"><title>${esc(tooltip)}</title>`;
  const point = (x, y, r, color, key, title) =>
    `<circle cx="${x}" cy="${y}" r="${r}" fill="${color}" ${tag(key, title)}</circle>`;
  const plot = (w, h, body, title, records) =>
    svg(w, h, body, title, records).replace(
      "<svg ",
      '<svg class="plot-export" ',
    );
  const info = (heading, text) =>
    `<div class="ins-note"><strong>${esc(heading)}</strong><span>${esc(text)}</span></div>`;
  const reset = () => {
    tab = "Effects";
    current = highlight = filter = "";
    position = 0;
  };
  function matrix(k, r) {
    // Use identical sample order and source as the fitted contrast.
    const active = activeData(),
      row = p.features[k];
    const areas = active
      ? Object.fromEntries(
          active.samples.map((s, i) => [s, active.matrix[row.id][i]]),
        )
      : row.areas;
    return r.ids.map((s) =>
      areas[s] == null ? null : Math.log2(1 + areas[s]),
    );
  }
  function parameters() {
    const r = fit(),
      names = fields();
    const factor = r?.factor || names[0];
    const samples = sampleRows().filter(isBiological);
    const numeric = Object.keys(samples[0] || {}).filter((field) => {
      if (
        [...coreColumns, "rat_id", "rat_number", "raw_filename"].includes(
          field.toLowerCase(),
        )
      )
        return false;
      const filled = samples
        .map((v) => v[field])
        .filter(
          (v) => v && !["na", "nan", "n/a", "null"].includes(v.toLowerCase()),
        );
      return (
        new Set(filled).size >= 3 &&
        filled.every((v) => Number.isFinite(Number(v.replace(",", "."))))
      );
    });
    const score = r
      ? r.score?.field
      : numeric.find((v) => v.toLowerCase() === "score_test");
    const s = `<div class="ins-setup">
      <div class="row wrap">
      <label>Factor${sel("ins-factor", names, factor)}</label>
      <label>Reference<select id="ins-base"></select></label>
      <label>Compare<select id="ins-other"></select></label>
      <label>Adjust for<select id="ins-block"></select></label>
      <label class="inline"><input type="checkbox" id="ins-order" ${r?.order ? "checked" : ""}>Injection order</label>
      <label class="inline"><input type="checkbox" id="ins-net" ${!r || r.neural ? "checked" : ""}>Neural views</label>
      <b class="space"></b><button class="accent" id="ins-run">${icon("insights")} ${r ? "Rerun" : "Run insights"}</button></div>
      <div class="row wrap small"><span id="ins-count"></span><b class="space"></b><label>Numeric score <select id="ins-score"><option value="">None</option>${options(numeric, score)}</select></label><label>Co-variation anchor <input id="ins-anchor" placeholder="Auto · lowest p" value="${esc(r?.anchor ? id(r.anchor) : p.features[selected]?.mode === mode ? id(selected) : "")}" title="Optional feature ID. Blank selects the lowest abundance p-value."></label></div>
      ${designWarning()}</div>`;
    return `<section>${s}</section>`;
  }
  function pageView() {
    const title = pageTop(
      "Study insights",
      btn("go-blocks", "blocks", "Compare blocks", "soft") +
        btn("go-metadata", "metadata", "Metadata"),
    );
    if (!aligned().length || !fields().length)
      return (
        title +
        wrap(
          empty(
            "Choose a group comparison",
            "Load aligned areas. Fill a categorical field for the biological samples, with three independent samples per group or more.",
            btn("go-metadata", "metadata", "Open Metadata", "accent"),
          ),
        )
      );
    const intro = `<div class="ins-welcome">
      ${info("How large is the difference?", "Compare log areas with 95% intervals. Add a factor or acquisition order to check how the estimate changes.")}
      ${info("Which signals move together?", "Inspect detection frequencies, co-varying features and overrepresented families. Pick an ion in any chart.")}
      ${info("Can profiles separate groups?", "Explore an unlabeled two-coordinate map, inspect unusual profiles and compare held-out predictions with shuffled labels.")}
      </div><p>Use independent samples only. QC, blanks and exclusions are removed. Neural training runs locally. Check sample balance and the sequence plot before interpreting a pattern.</p>`;
    return (
      title +
      wrap(parameters() + `<div id="ins-results">${fit() ? "" : intro}</div>`)
    );
  }
  function bind() {
    if (!$("#ins-run")) return;
    const field = $("#ins-factor"),
      base = $("#ins-base"),
      other = $("#ins-other"),
      block = $("#ins-block");
    const rows = sampleRows().filter(isBiological);
    function counts() {
      const n = [base.value, other.value].map(
        (v) => rows.filter((r) => r[field.value] === v).length,
      );
      $("#ins-count").textContent =
        `${activeData() ? "Processed areas" : "Original areas"} · n = ${n.join(" / ")} · ${rows.length - n[0] - n[1]} other biological samples omitted`;
      if (base.value === other.value)
        $("#ins-count").textContent = "Choose two different groups.";
    }
    function groups() {
      const r = fit(),
        levels = [...new Set(rows.map((s) => s[field.value]))].sort(byName);
      const last = r?.factor === field.value ? r.levels : levels;
      base.innerHTML = options(levels, last[0]);
      other.innerHTML = options(levels, last[1]);
      block.innerHTML =
        '<option value="">None</option>' +
        options(
          fields().filter((k) => k !== field.value),
          r?.block,
        );
      counts();
    }
    groups();
    if (fit()) {
      const form = $(".ins-setup");
      const mark = () => {
        if (!$("#ins-pending"))
          form.insertAdjacentHTML(
            "beforeend",
            '<p id="ins-pending" class="warn">Settings changed. The results and downloads below still use the last fit. Rerun to apply these settings.</p>',
          );
      };
      form.oninput = mark;
    }
    field.onchange = groups;
    base.onchange = other.onchange = counts;
    $("#ins-run").onclick = () => run().catch(fail);
    if (fit()) draw();
  }
  async function run() {
    if (sheetErrors().size)
      throw Error("Resolve the highlighted rows in Metadata first.");
    const anchor = $("#ins-anchor").value.trim();
    const settings = {
      factor: $("#ins-factor").value,
      levels: [$("#ins-base").value, $("#ins-other").value],
      score: $("#ins-score").value,
      block: $("#ins-block").value,
      order: $("#ins-order").checked,
      neural: $("#ins-net").checked,
      anchor: anchor ? mode + "/" + anchor : "",
    };
    if (anchor && !p.features[settings.anchor])
      throw Error("Use an existing feature ID or leave the anchor blank.");
    // Omit notebook images, LC-MS traces and unrelated polarities. For
    // processed studies, only the retained corrected rows are needed.
    const proc = activeData();
    const features = Object.fromEntries(
      aligned().map((f) => [
        f.key,
        {
          key: f.key,
          id: f.id,
          mode,
          aligned: true,
          areas: proc ? {} : f.areas,
          family: family(f),
        },
      ]),
    );
    const processing = {};
    if (proc) {
      const metrics = proc.metrics
        .filter((row) => row.retained)
        .map(({ id }) => ({ id, retained: true }));
      processing[mode] = {
        settings: proc.settings,
        samples: proc.samples,
        metrics,
        matrix: Object.fromEntries(
          metrics.map((m) => [m.id, proc.matrix[m.id]]),
        ),
      };
    }
    const result = await background(
      "insights",
      {
        mode,
        settings,
        project: { features, processing, samples: { [mode]: p.samples[mode] } },
      },
      "Study insights",
    );
    (p.insights ??= {})[mode] = result;
    reset();
    if (!result.rows.length) tab = "Detection";
    journal("Insights · " + result.factor + " · " + result.levels.join(" / "));
    await render();
    if (anchor && result.anchor !== settings.anchor)
      notify(
        "The anchor was unavailable in the complete matrix. Check the co-variation tab for the active ID.",
      );
  }
  function draw() {
    const r = fit(),
      node = $("#ins-results");
    const adjusted = [r.block, r.order ? "injection order" : ""]
      .filter(Boolean)
      .join(" + ");
    const n = r.rows.filter(significant).length;
    node.innerHTML = `<div class="ins-result-head"><div><div class="over">${esc(r.factor)} · ${esc(r.source)}</div>
      <h2>${esc(r.levels[1])} vs ${esc(r.levels[0])}</h2><span class="small">${r.counts[1]} vs ${r.counts[0]} samples · ${adjusted ? "Adjusted for " + esc(adjusted) : "Unadjusted"} · ${r.df} residual df</span></div>
      ${metric("Varying, complete", r.rows.length + " / " + r.detection.length)}
      ${metric("Area q < 0.05", n)}${metric("Detection q < 0.05", r.detection.filter(significant).length)}
      <button id="ins-csv">${icon("download")} View CSV</button></div>
      <div class="tabs wrap">${tabs.map((t) => `<button data-ins-tab="${t}" class="${tab === t ? "active" : ""}">${t}</button>`).join("")}</div>
      <div id="ins-body"></div>`;
    for (const b of $$("[data-ins-tab]"))
      b.onclick = () => {
        tab = b.dataset.insTab;
        position = 0;
        filter = "";
        draw();
      };
    $("#ins-csv").onclick = () => download(r);
    const root = $("#ins-body");
    if (
      ["Effects", "MA plot", "Co-variation", "Scores", "Detection"].includes(
        tab,
      )
    ) {
      if (tab === "Scores" && !r.score?.rows)
        root.innerHTML = empty(
          "Link a numeric score",
          r.score?.reason ||
            "In Metadata, enter a numeric column such as score_test. Select it above and rerun Insights.",
        );
      else if (tab === "Co-variation" && !r.neighbors.length)
        root.innerHTML = empty(
          "No estimable associations",
          "Use an anchor with within-group variation and another complete ion.",
        );
      else if (tab !== "Detection" && !r.rows.length)
        root.innerHTML = empty(
          "No complete varying ions",
          "Check the detection tab and inspect zeros or missing values.",
        );
      else renderFeatures(r, root);
    } else if (tab === "Families") families(r, root);
    else neural(r, root);
    attachPlots();
  }
  function dataset(r) {
    if (tab === "Detection")
      return [...r.detection].sort(
        (a, b) => a.p - b.p || Math.abs(b.change) - Math.abs(a.change),
      );
    if (tab === "Scores") return r.score?.rows || [];
    if (tab === "Co-variation") return r.neighbors;
    return r.rows;
  }
  function renderFeatures(r, root) {
    const data = dataset(r);
    if (!data.some((d) => d.key === highlight)) highlight = data[0].key;
    const score = tab === "Scores",
      corr = score || tab === "Co-variation",
      det = tab === "Detection";
    const title = score
      ? "Rank associations · " + esc(r.score.field)
      : corr
        ? "Neighbors of " + esc(legendFor(r.anchor, 32))
        : det
          ? "Fraction detected"
          : tab === "MA plot"
            ? "Mean abundance and effect"
            : "Group difference · 95% CI";
    root.innerHTML = `<div class="ins-grid">${card(title, '<div class="ins-plot" id="ins-plot"></div>')}
      <section id="ins-profile"></section></div>
      ${card(corr ? "Partial Spearman" : det ? "Fisher exact tests" : "Feature estimates", '<div id="ins-table"></div>', `<div class="row"><input id="ins-filter" aria-label="Filter results" placeholder="ID, name or family" value="${esc(filter)}"><span class="small" id="ins-page"></span><button id="ins-prev">${icon("left")}</button><button id="ins-next">${icon("right")}</button></div>`)}`;
    function table() {
      const rows = data.filter(
        (row) =>
          !filter ||
          [row.key, name(row.key), row.family]
            .join(" ")
            .toLowerCase()
            .includes(filter),
      );
      const columns = corr
        ? ["ID", "Candidate / family", "Partial ρ", "p (approx.)", "BH q"]
        : det
          ? [
              "ID",
              "Candidate / family",
              ...r.levels,
              "Difference (pp)",
              "p",
              "BH q",
            ]
          : [
              "ID",
              "Candidate / family",
              "Unadjusted",
              "Model Δ",
              "95% CI",
              "p",
              "BH q",
            ];
      const body = rows
        .slice(position, position + 100)
        .map((row) => {
          const cells = corr
            ? [fmt(row.rho, 3)]
            : det
              ? [
                  row.a + "/" + r.counts[0],
                  row.b + "/" + r.counts[1],
                  fmt(row.change * 100, 1),
                ]
              : [
                  fmt(row.raw, 3),
                  fmt(row.delta, 3),
                  row.low == null
                    ? "—"
                    : fmt(row.low, 3) + " to " + fmt(row.high, 3),
                ];
          return rrow(
            [
              esc(id(row.key)),
              esc(crop(name(row.key), 48)),
              ...cells,
              numberQ(row.p),
              significant(row)
                ? '<strong class="mint">' + numberQ(row.q) + "</strong>"
                : numberQ(row.q),
            ],
            `data-ion="${esc(row.key)}" class="${row.key === highlight ? "chosen" : ""}"`,
          );
        })
        .join("");
      $("#ins-table").innerHTML = rtable(columns, body);
      $("#ins-page").textContent = rows.length
        ? `${position + 1}–${Math.min(rows.length, position + 100)} / ${rows.length}`
        : "0 matches";
      $("#ins-prev").disabled = !position;
      $("#ins-next").disabled = position + 100 >= rows.length;
    }
    function figures() {
      const row = data.find((d) => d.key === highlight);
      const plotDiv = $("#ins-plot");
      if (score)
        plotDiv.innerHTML =
          scoreBars(data) +
          info(
            r.score.n +
              " measured scores · " +
              (r.ids.length - r.score.n) +
              " missing",
            "Correlations use residual ranks after accounting for the two groups and selected adjustments. BH q applies to this score only. An association cannot establish causation.",
          );
      else if (corr)
        plotDiv.innerHTML =
          network(data, r) +
          info(
            "Shared variation after adjustment",
            "Rank residuals remove the fitted design. BH q applies to this anchor only. Shared adducts or drift can also explain a high correlation.",
          );
      else if (det)
        plotDiv.innerHTML =
          rates(data, r) +
          info(
            "Presence and absence",
            "Positive area counts as detected. Zero or missing counts as absent. Two-sided Fisher tests include all ions and use the two original groups without covariates.",
          );
      else if (tab === "MA plot")
        plotDiv.innerHTML =
          ma(data) +
          info(
            "Check low-intensity effects",
            "The x-axis is mean log₂(1 + area). The y-axis is the modeled group difference. Colored points have BH q < 0.05.",
          );
      else
        plotDiv.innerHTML =
          forest(data) +
          info(
            "Comparison minus reference",
            "Dots show model effects. Lines show individual 95% HC3 intervals on log₂(1 + area). BH q controls for testing many ions. Hollow circles mark unadjusted estimates.",
          );
      const title = esc(crop(name(row.key), 29));
      const desc = det
        ? `${fmt(100 * row.change, 1)} percentage points · q ${numberQ(row.q)}`
        : corr
          ? `Partial ρ ${fmt(row.rho, 3)} · q ${numberQ(row.q)}`
          : `Δ ${fmt(row.delta, 3)} · q ${numberQ(row.q)}`;
      $("#ins-profile").innerHTML =
        `<div class="bar row"><h3>${title}</h3><b class="space"></b>${link(row.key)}</div><div class="ins-plot">
        <div class="ins-contrast">${esc(desc)}</div>${score ? scorePlot(r, row) : corr ? pairs(r, row) : profile(r, row)}
        <div class="row wrap">${legend(r)}</div>${score ? info("Measured scores and log areas", "The plot shows observations before adjustment. Group counts include samples with missing scores. Hover for IDs.") : info(corr ? "Observed log areas" : "Individual observations", corr ? "Axes show log₂(1 + area) before removing the design. Hover over points to see sample IDs." : (r.block ? "Split by " + r.block + ". " : "") + "Bars mark means before adjustment. Missing values are omitted from this plot. Hover for IDs.")}</div>`;
      attachPlots();
    }
    root.onclick = (e) => {
      const key = e.target.closest("[data-ion]")?.dataset.ion;
      if (!key) return;
      highlight = key;
      figures();
      for (const row of $$("#ins-table tr[data-ion]"))
        row.classList.toggle("chosen", row.dataset.ion === key);
    };
    $("#ins-filter").oninput = (e) => {
      filter = e.target.value.toLowerCase();
      position = 0;
      table();
    };
    $("#ins-prev").onclick = () => {
      position -= 100;
      table();
    };
    $("#ins-next").onclick = () => {
      position += 100;
      table();
    };
    table();
    figures();
  }
  const legend = (r) =>
    r.levels.map((v, i) => dot(colors[i], v + " · " + r.counts[i])).join("");
  const first = (data, n = 10) => {
    const a = data.slice(0, n);
    if (!a.some((v) => v.key === highlight))
      a[a.length - 1] = data.find((v) => v.key === highlight);
    return a;
  };
  const color = (r) =>
    significant(r) ? (r.delta > 0 ? colors[0] : colors[1]) : muted;
  function forest(data) {
    const rows = first(data);
    const extent =
      Math.max(
        0.01,
        ...rows.flatMap((r) => [r.low, r.high, r.delta, r.raw].map(Math.abs)),
      ) * 1.12;
    const X = (v) => 337 + (v * 221) / extent;
    let body = "";
    for (const j of [-1, -0.5, 0, 0.5, 1]) {
      const x = X(j * extent);
      body +=
        line(x, 7, x, 282, j ? grid : muted) +
        label(x, 301, fmt(j * extent, 2));
    }
    rows.forEach((r, i) => {
      const y = 20 + 27 * i,
        c = color(r);
      body += `<g ${tag(r.key, id(r.key) + " · " + name(r.key) + " · q " + numberQ(r.q))}
        <rect x="2" width="578" y="${y - 13}" height="26" fill="${r.key === highlight ? "#234454" : "transparent"}"/>
        ${label(102, y + 4, shortName(r.key), "end", ink, 13)}
        ${r.low == null ? "" : line(X(r.low), y, X(r.high), y, c, 'stroke-width="2.5"')}
        ${circle(X(r.delta), y, 5, c)}${circle(X(r.raw), y, 7, "none", 'stroke="' + white + '" stroke-width="1"')}</g>`;
    });
    return plot(
      590,
      330,
      body + label(337, 325, "Difference in log₂(1 + area)"),
      "Group differences with 95% intervals",
      rows,
    );
  }
  function rates(data, r) {
    const rows = first(data);
    let body = "";
    for (const v of [0, 0.25, 0.5, 0.75, 1])
      body +=
        line(112 + v * 430, 9, 112 + v * 430, 286) +
        label(112 + v * 430, 309, 100 * v + "%");
    rows.forEach((row, i) => {
      const y = 20 + 27 * i;
      body += `<g ${tag(row.key, legendFor(row.key) + " · q " + numberQ(row.q))}<rect x="2" width="570" y="${y - 13}" height="26" fill="${row.key === highlight ? "#234454" : "transparent"}"/>${label(102, y + 5, shortName(row.key), "end", ink, 13)}`;
      [row.a, row.b].forEach((value, g) => {
        body += `<rect x="112" y="${y - 8 + g * 9}" width="${(430 * value) / r.counts[g]}" height="7" rx="2" fill="${colors[g]}"/>`;
      });
      body += "</g>";
    });
    return (
      plot(
        580,
        323,
        body,
        "Detection rate by group",
        rows.flatMap((row) =>
          [row.a, row.b].map((detected, i) => ({
            feature: row.key,
            group: r.levels[i],
            detected,
            total: r.counts[i],
            fraction: detected / r.counts[i],
            q: row.q,
          })),
        ),
      ) + legend(r)
    );
  }
  function network(data, r) {
    const rows = first(data, 12);
    let body = "";
    rows.forEach((row, i) => {
      const angle = (Math.PI * 2 * i) / rows.length,
        x = 285 + 190 * Math.cos(angle),
        y = 160 + 122 * Math.sin(angle);
      const c = row.rho > 0 ? colors[0] : colors[1];
      body +=
        line(
          285,
          160,
          x,
          y,
          c,
          `stroke-width="${1 + 5 * Math.abs(row.rho)}" opacity=".6"`,
        ) +
        `<g ${tag(row.key, legendFor(row.key) + " · ρ " + fmt(row.rho, 3))}
      ${circle(x, y, row.key === highlight ? 11 : 7, c, row.key === highlight ? 'stroke="white" stroke-width="2"' : "")}
      ${label(x, y + (y >= 160 ? 24 : -14), shortName(row.key), "middle", ink, 13)}</g>`;
    });
    body +=
      circle(285, 160, 29, "#18283b", 'stroke="' + muted + '"') +
      label(285, 165, shortName(r.anchor, 7), "middle", white, 12);
    return (
      plot(
        570,
        322,
        body,
        "Partial rank correlation network",
        rows.map((row) => ({ anchor: r.anchor, ...row })),
      ) +
      dot(colors[0], "Positive") +
      dot(colors[1], "Negative")
    );
  }
  // Common linear axes keep labels and hover values in the exported SVG.
  function scatter(points, xTitle, yTitle, title, zero = false) {
    const xs = points.map((a) => a.x),
      ys = points.map((a) => a.y);
    if (zero) ys.push(0);
    const span = (a) => {
      const min = Math.min(...a),
        max = Math.max(...a),
        pad = (max - min) * 0.07 || 0.5;
      return [min - pad, max + pad];
    };
    const [a, b] = span(xs),
      [c, d] = span(ys);
    const X = (x) => 78 + (442 * (x - a)) / (b - a),
      Y = (y) => 276 - (252 * (y - c)) / (d - c);
    const axis = (v, span) =>
      span < 0.05
        ? Number(v.toPrecision(3)).toString()
        : Math.abs(v) < 0.005
          ? "0"
          : fmt(v, 2);
    let body =
      label(293, 323, xTitle) +
      label(
        16,
        150,
        yTitle,
        "middle",
        muted,
        12,
        'transform="rotate(-90 16 150)"',
      );
    for (let i = 0; i < 5; i++) {
      const tx = a + (i * (b - a)) / 4,
        ty = c + (i * (d - c)) / 4;
      body +=
        line(X(tx), 24, X(tx), 276) +
        label(X(tx), 296, axis(tx, b - a)) +
        line(78, Y(ty), 520, Y(ty)) +
        label(71, Y(ty) + 4, axis(ty, d - c), "end");
    }
    if (zero) body += line(78, Y(0), 520, Y(0), muted);
    for (const v of points) {
      body += v.key
        ? point(
            X(v.x),
            Y(v.y),
            v.key === highlight ? 7 : 3.6,
            v.key === highlight ? white : v.color,
            v.key,
            v.title,
          )
        : `<circle cx="${X(v.x)}" cy="${Y(v.y)}" r="${v.active ? 8 : 5}" fill="${v.color}" stroke="${v.active ? white : "#101928"}" ${v.sample != null ? 'data-sample="' + v.sample + '"' : ""}><title>${esc(v.title)}</title></circle>`;
    }
    return plot(
      550,
      331,
      body,
      title,
      points.map((v) => ({
        feature: v.key,
        sample: v.sid,
        group: v.group,
        x_axis: xTitle,
        x: v.x,
        y_axis: yTitle,
        y: v.y,
        error: v.error,
      })),
    );
  }
  function ma(data) {
    const shown = first(data, 5000);
    return (
      scatter(
        shown.reverse().map((v) => ({
          x: v.mean,
          y: v.delta,
          key: v.key,
          color: color(v),
          title: id(v.key) + " · " + name(v.key) + " · Δ " + fmt(v.delta),
        })),
        "Mean log₂(1 + area)",
        "Group difference",
        "MA plot",
        true,
      ) +
      (data.length > 5000
        ? '<p class="small">Showing 5,000 features by p, including the highlighted ion. Export includes all.</p>'
        : "")
    );
  }
  function scoreBars(data) {
    let body =
      line(318, 8, 318, 289, muted) +
      label(112, 309, "−1") +
      label(318, 309, "0") +
      label(524, 309, "+1");
    first(data).forEach((row, i) => {
      const y = 21 + 27 * i,
        dx = 206 * row.rho;
      body += `<g ${tag(row.key, legendFor(row.key) + " · ρ " + fmt(row.rho, 3) + " · q " + numberQ(row.q))}
      <rect x="2" width="577" y="${y - 13}" height="26" fill="${row.key === highlight ? "#234454" : "transparent"}"/>
      ${label(103, y + 4, shortName(row.key), "end", ink, 13)}
      <rect x="${318 + Math.min(0, dx)}" width="${Math.abs(dx)}" y="${y - 5}" height="10" rx="3" fill="${dx > 0 ? colors[0] : colors[1]}"/></g>`;
    });
    return plot(
      575,
      330,
      body + label(318, 326, "Partial Spearman ρ"),
      "Rank association with the numeric score",
      first(data),
    );
  }
  function scorePlot(r, row) {
    const y = matrix(row.key, r);
    return scatter(
      r.score.values.flatMap((x, i) =>
        x == null
          ? []
          : [
              {
                x,
                y: y[i],
                sid: r.ids[i],
                group: r.levels[r.groups[i]],
                color: colors[r.groups[i]],
                title: r.ids[i] + " · " + x + " / " + fmt(y[i]),
              },
            ],
      ),
      r.score.field,
      shortName(row.key, 25),
      "Score versus log area",
    );
  }
  function pairs(r, row) {
    const x = matrix(r.anchor, r);
    return scatter(
      matrix(row.key, r).map((y, i) => ({
        x: x[i],
        y,
        sid: r.ids[i],
        group: r.levels[r.groups[i]],
        color: colors[r.groups[i]],
        title: r.ids[i] + " · " + fmt(x[i]) + " / " + fmt(y),
      })),
      shortName(r.anchor, 25),
      shortName(row.key, 25),
      "Paired ion observations",
    );
  }
  function profile(r, row) {
    const values = matrix(row.key, r),
      present = values.filter((v) => v !== null);
    if (!present.length)
      return empty("No observed areas", "All values are missing.");
    const strata = [...new Set(r.strata)].sort(byName),
      w = Math.max(450, strata.length * 100 + 80);
    const min = Math.min(...present),
      max = Math.max(...present);
    const Y = (v) =>
      max === min ? 125 : 208 - (172 * (v - min)) / (max - min);
    let body = label(
      13,
      123,
      "log₂(1 + area)",
      "middle",
      muted,
      12,
      'transform="rotate(-90 13 123)"',
    );
    for (let i = 0; i < (min === max ? 1 : 5); i++) {
      const v = min + ((max - min) * i) / 4;
      body +=
        line(60, Y(v), w - 14, Y(v)) + label(53, Y(v) + 4, fmt(v, 1), "end");
    }
    strata.forEach((s, j) => {
      const x = 60 + ((w - 74) * (j + 0.5)) / strata.length;
      body += label(x, 243, crop(s || "All samples", 14), "middle", ink);
      for (const g of [0, 1]) {
        const middle =
          x + (g ? 1 : -1) * Math.min(52, (w - 74) / strata.length / 4);
        const indexes = values.flatMap((v, i) =>
          v !== null && r.groups[i] === g && r.strata[i] === s ? [i] : [],
        );
        for (const [a, i] of indexes.entries())
          body += `<circle cx="${middle + (((a * 17 + 10) % 21) - 10)}" cy="${Y(values[i])}" r="4" fill="${colors[g]}" fill-opacity=".72"><title>${esc(r.ids[i] + " · " + r.levels[g] + " · " + fmt(values[i], 3))}</title></circle>`;
        if (indexes.length) {
          const y = Y(mean(indexes.map((i) => values[i])));
          body += line(
            middle - 15,
            y,
            middle + 15,
            y,
            white,
            'stroke-width="2"',
          );
        }
      }
    });
    return `<div class="ins-observations" style="--width:${w}px">${plot(
      w,
      257,
      body,
      "Log area profile " + legendFor(row.key),
      values.flatMap((v, i) =>
        v === null
          ? []
          : [
              {
                feature: row.key,
                sample: r.ids[i],
                stratum: r.strata[i],
                group: r.levels[r.groups[i]],
                log_area: v,
              },
            ],
      ),
    )}</div>`;
  }

  function families(r, node) {
    const e = r.enrichment;
    if (!e.total) {
      node.innerHTML = empty(
        "No tested features have a class",
        "Import SIRIUS / CANOPUS annotations or classify candidate structures, then rerun Insights.",
        btn("go-classes", "classes", "Open Classes"),
      );
      return;
    }
    const rows = e.rows.slice(0, 12);
    const baseline = e.hits / e.total;
    let chart = line(
      240 + 280 * baseline,
      7,
      240 + 280 * baseline,
      rows.length * 28 + 9,
      muted,
      'stroke-dasharray="4 4"',
    );
    for (const [i, v] of rows.entries()) {
      const y = 24 + 28 * i;
      chart +=
        label(224, y, crop(v.family, 29), "end", ink, 13) +
        `<rect x="240" y="${y - 11}" width="${(v.hits / v.size) * 280}" height="12" rx="3" fill="${significant(v) ? colors[0] : colors[2]}"><title>${esc(v.family)} · ${v.hits}/${v.size}</title></rect>` +
        label(529, y, v.hits + "/" + v.size, "start", ink);
    }
    const n = 28 * rows.length + 38;
    chart += label(240, n - 5, "0%") + label(520, n - 5, "100%");
    node.innerHTML = `<div class="ins-grid">${card(
      "Share of features with area q < 0.05",
      `<div class="ins-plot">${plot(
        600,
        n,
        chart,
        "Chemical family overrepresentation",
        rows.map((v) => ({ ...v, fraction: v.hits / v.size, baseline })),
      )}${info(e.hits + " hits among " + e.total + " classified features", "The dashed line is the overall hit fraction. The chart shows up to 12 families by enrichment p. Mint indicates family q < 0.05.")}</div>`,
    )}
    ${card("Fisher enrichment", rtable(["Family", "Hits", "Tested", "p", "BH q"], e.rows.map((v, i) => rrow([esc(crop(v.family, 35)), v.hits, v.size, numberQ(v.p), numberQ(v.q)], `data-class-index="${i}"`)).join("")))}</div>
    ${info("Annotated background only", "One-sided tests use assigned classes from the analysis snapshot. Multiple ions may represent one compound. A class enrichment does not establish a pathway change. Click a family to review its members.")}
    <div id="ins-members"></div>`;
    for (const tr of $$("[data-class-index]"))
      tr.onclick = () => {
        const v = e.rows[+tr.dataset.classIndex];
        $("#ins-members").innerHTML = card(
          esc(v.family),
          `<div class="pad row wrap">${r.rows
            .filter((t) => t.family === v.family && t.q != null)
            .map(
              (t) =>
                `<button data-key="${esc(t.key)}" title="${esc(legendFor(t.key))}">${esc(legendFor(t.key, 28))} · q ${numberQ(t.q)}</button>`,
            )
            .join("")}</div>`,
        );
      };
  }
  function neural(r, node) {
    const net = r.neural,
      enc = net?.encoder,
      cv = net?.classifier;
    if (!enc || (tab === "Prediction" && !cv)) {
      node.innerHTML = empty(
        "Neural analysis unavailable",
        net?.reason ||
          "Select Neural views and rerun. Use independent biological replicates.",
      );
      return;
    }
    const indexes = r.ids.map((_, i) => i);
    if (tab === "Neural map") {
      indexes.sort((a, b) => enc.errors[b] - enc.errors[a]);
      if (!r.ids.includes(current)) current = r.ids[indexes[0]];
      node.innerHTML = `<div class="ins-grid">${card("Denoising autoencoder", '<div class="ins-plot" id="ins-latent"></div>')}
      ${card("Reconstruction error", rtable(["Sample", "Group", "Mean squared error"], indexes.map((i) => rrow([esc(r.ids[i]), esc(r.levels[r.groups[i]]), fmt(enc.errors[i], 3)], `data-sample="${i}"`)).join("")) + '<div id="ins-drivers" class="pad"></div>')}</div>
      ${info("What is unusual about this sample?", "This two-coordinate map fits all samples without group labels, using " + enc.width + " varying features. High reconstruction error flags unusual combinations to inspect for technical or biological causes. It is not a reason to discard a sample.")}`;
      function chooseSample(i) {
        current = r.ids[i];
        $("#ins-latent").innerHTML =
          scatter(
            enc.xy.map(([x, y], j) => ({
              x,
              y,
              color: colors[r.groups[j]],
              sample: j,
              sid: r.ids[j],
              group: r.levels[r.groups[j]],
              error: enc.errors[j],
              active: i === j,
              title: r.ids[j] + " · error " + fmt(enc.errors[j], 3),
            })),
            "Latent coordinate 1",
            "Latent coordinate 2",
            "Denoising encoder map",
          ) + legend(r);
        $("#ins-drivers").innerHTML =
          `<h3>${esc(current)} · largest residuals</h3><div class="row wrap">${enc.drivers[i].map(link).join("")}</div>`;
        for (const row of $$("tr[data-sample]"))
          row.classList.toggle("chosen", +row.dataset.sample === i);
        attachPlots();
      }
      chooseSample(r.ids.indexOf(current));
      node.onclick = (e) => {
        const el = e.target.closest("[data-sample]");
        if (el) chooseSample(+el.dataset.sample);
      };
    } else {
      const threshold = cv.balanced;
      const bins = Array(20).fill(0);
      for (const score of cv.null) bins[Math.min(19, Math.floor(score * 20))]++;
      let chart = "";
      const max = Math.max(...bins);
      bins.forEach((v, i) => {
        const h = (v * 143) / max;
        chart += `<rect x="${30 + i * 21}" y="${171 - h}" width="18" height="${h}" rx="2" fill="${colors[2]}"><title>${v} shuffles</title></rect>`;
        if (v) chart += label(39 + i * 21, 165 - h, v);
      });
      chart +=
        line(
          30 + 420 * threshold,
          10,
          30 + 420 * threshold,
          174,
          colors[0],
          'stroke-width="3"',
        ) + line(30, 172, 450, 172, muted);
      for (let j = 0; j <= 4; j++)
        chart += label(30 + j * 105, 192, j * 25 + "%");
      chart += label(240, 219, "Balanced accuracy");
      const matrix = cv.matrix
        .map((row, i) =>
          rrow([
            esc(r.levels[i]),
            ...row.map((v, j) =>
              i === j ? `<strong class="mint">${v}</strong>` : String(v),
            ),
          ]),
        )
        .join("");
      node.innerHTML = `<div class="ins-grid">${card(
        "Observed vs shuffled labels",
        `<div class="ins-plot"><div class="row wrap ins-scores">${metric("Balanced accuracy", val(cv.balanced * 100))}${metric("ROC AUC", fmt(cv.auc, 3))}${metric("Shuffle p", fmt(cv.p, 3))}</div>
      ${plot(
        485,
        225,
        chart,
        "Label permutation benchmark",
        bins.map((count, i) => ({
          lower: i / 20,
          upper: (i + 1) / 20,
          count,
          observed: threshold,
        })),
      )}${dot(colors[0], "Observed")}${dot(colors[2], cv.null.length + " shuffled runs")}</div>`,
      )}
      <div>${card("Held-out counts", rtable(["Actual ↓ / Prediction →", ...r.levels], matrix) + info("Four stratified folds", "Each prediction comes from a model trained on other samples. Feature selection and scaling are repeated inside each training fold."))}
      ${info("Exploratory and unadjusted", "These scores can reflect batch, injection order or sex. Shuffling assumes exchangeable labels. No external validation. Do not use the scores as diagnostic probabilities.")}</div></div>
      ${card(
        "Inspect predictions",
        rtable(
          ["Sample", "Fold", "Actual", "Predicted", "Score · " + r.levels[1]],
          indexes
            .sort((a, b) => cv.scores[b] - cv.scores[a])
            .map((i) =>
              rrow([
                esc(r.ids[i]),
                cv.folds[i],
                esc(r.levels[r.groups[i]]),
                esc(r.levels[+(cv.scores[i] >= 0.5)]),
                fmt(cv.scores[i], 3),
              ]),
            )
            .join(""),
        ),
      )}`;
    }
  }
  function download(r) {
    const net = r.neural,
      enc = net?.encoder,
      cv = net?.classifier;
    let cols, rows;
    if (tab === "Neural map" && enc) {
      cols = [
        "sample",
        "group",
        "axis_1",
        "axis_2",
        "mse",
        "largest_residuals",
        "largest_residual_names",
        "seed",
        "input_width",
      ];
      rows = r.ids.map((s, i) => [
        s,
        r.levels[r.groups[i]],
        ...enc.xy[i],
        enc.errors[i],
        enc.drivers[i].join("|"),
        enc.drivers[i].map((k) => featureLabel(p.features[k])).join("|"),
        net.seed,
        enc.width,
      ]);
    } else if (tab === "Prediction" && cv) {
      cols = [
        "sample",
        "observed",
        "fold",
        "score",
        "prediction",
        "balanced_accuracy",
        "auc",
        "permutation_p",
        "shuffles",
        "seed",
      ];
      rows = r.ids.map((s, i) => [
        s,
        r.levels[r.groups[i]],
        cv.folds[i],
        cv.scores[i],
        r.levels[+(cv.scores[i] >= 0.5)],
        cv.balanced,
        cv.auc,
        cv.p,
        cv.null.length,
        net.seed,
      ]);
    } else if (tab === "Families") {
      cols = [
        "class",
        "hits",
        "size",
        "p",
        "bh_q",
        "background_hits",
        "background_total",
      ];
      rows = r.enrichment.rows.map((d) => [
        d.family,
        d.hits,
        d.size,
        d.p,
        d.q,
        r.enrichment.hits,
        r.enrichment.total,
      ]);
    } else if (tab === "Detection") {
      cols = [
        "feature",
        "reference_detected",
        "comparison_detected",
        "difference_fraction",
        "p",
        "bh_q",
      ];
      rows = r.detection.map((d) => [d.key, d.a, d.b, d.change, d.p, d.q]);
    } else if (tab === "Scores") {
      cols = [
        "score",
        "n_measured",
        "feature",
        "partial_rho",
        "approx_p",
        "bh_q",
      ];
      rows = r.score?.rows?.map((d) => [
        r.score.field,
        r.score.n,
        d.key,
        d.rho,
        d.p,
        d.q,
      ]);
    } else if (tab === "Co-variation") {
      cols = ["anchor", "feature", "partial_rho", "approx_p", "bh_q"];
      rows = r.neighbors.map((d) => [r.anchor, d.key, d.rho, d.p, d.q]);
    } else if (tab === "Effects" || tab === "MA plot") {
      cols = [
        "feature",
        "family",
        "log_mean",
        "unadjusted_delta",
        "delta",
        "ci95_low",
        "ci95_high",
        "p",
        "bh_q",
      ];
      rows = r.rows.map((d) => [
        d.key,
        d.family,
        d.mean,
        d.raw,
        d.delta,
        d.low,
        d.high,
        d.p,
        d.q,
      ]);
    }
    if (!rows?.length) return notify("Nothing to export for this view.");
    const feature = cols.indexOf("feature");
    if (feature >= 0) {
      const anchor = cols.indexOf("anchor");
      cols.push(...Object.keys(featureAssignment()));
      if (anchor >= 0) cols.push("anchor_name");
      for (const row of rows) {
        row.push(...Object.values(featureAssignment(p.features[row[feature]])));
        if (anchor >= 0) row.push(featureLabel(p.features[row[anchor]]));
      }
    }
    const adjusted = [
      "Co-variation",
      "Scores",
      "Families",
      "Effects",
      "MA plot",
    ].includes(tab);
    csv("insights-" + tab, [
      [
        "mode",
        "source",
        "factor",
        "reference",
        "comparison",
        "n_reference",
        "n_comparison",
        "adjust_for",
        "order_adjusted",
        "demo",
        ...cols,
      ],
      ...rows.map((row) => [
        mode,
        r.source,
        r.factor,
        ...r.levels,
        ...r.counts,
        adjusted ? r.block : "",
        adjusted && r.order,
        !!p.demo,
        ...row,
      ]),
    ]);
  }
  function report() {
    const r = fit(),
      pinned = all().filter((f) => f.reference);
    let html = "";
    if (r) {
      const adjusted = [r.block, r.order ? "injection order" : ""]
        .filter(Boolean)
        .join(" + ");
      const cv = r.neural?.classifier;
      html += `<h2>Study insights · ${esc(r.levels[1])} vs ${esc(r.levels[0])}</h2>
      <p>${esc(r.factor)} · ${esc(r.source)} · n = ${esc(r.counts[1])} vs ${esc(r.counts[0])} · ${adjusted ? "Adjusted for " + esc(adjusted) : "Unadjusted"}. Across the full comparison, ${r.rows.filter(significant).length} of ${r.rows.length} complete varying ions have area q &lt; 0.05. ${r.detection.filter(significant).length} of ${r.detection.length} ions have detection q &lt; 0.05 by a separate unadjusted Fisher test.</p>`;
      if (r.rows.length)
        html += `<p>First ten ions by area p. Differences are in log₂(1 + area) with individual 95% HC3 intervals.</p>
       <table><tr><th>Ion</th><th>Candidate or class</th><th>Raw Δ</th><th>Model Δ</th><th>Low</th><th>High</th><th>BH q</th></tr>
       ${r.rows
         .slice(0, 10)
         .map((d) =>
           rrow([
             esc(id(d.key)),
             esc(name(d.key)),
             fmt(d.raw, 3),
             fmt(d.delta, 3),
             fmt(d.low, 3),
             fmt(d.high, 3),
             numberQ(d.q),
           ]),
         )
         .join("")}</table>`;
      if (r.score?.rows)
        html += `<p>${esc(r.score.field)} · ${esc(r.score.n)} measured scores · ${r.score.rows.filter(significant).length} of ${r.score.rows.length} partial rank associations with BH q &lt; 0.05. Interpret as exploratory.</p>`;
      if (cv)
        html += `<p>Unadjusted exploratory classifier · four folds · balanced accuracy ${val(100 * cv.balanced)} · ROC AUC ${fmt(cv.auc, 3)} · ${cv.null.length} label shuffles · p ${fmt(cv.p, 3)}. No external validation. Check for confounding.</p>`;
    }
    if (pinned.length) {
      const chebi = pinned.filter(
        (f) => (f.reference.source || "ChEBI") === "ChEBI",
      );
      const title =
        chebi.length === pinned.length
          ? "Pinned ChEBI hypotheses"
          : "Pinned hypotheses";
      const attribution = chebi.length
        ? ' ChEBI data from EMBL-EBI, filtered by METIR under <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>.'
        : "";
      html += `<h2>${title}</h2><p>All pinned ions in ${mode}. Scores summarize evidence. Check adducts, MS² and retention against standards before assigning an identity.${attribution}</p>
      <table><tr><th>Ion</th><th>Source</th><th>Accession</th><th>Name</th><th>Formula</th><th>Adduct</th><th>ppm</th><th>Method</th><th>Score</th><th>Release</th></tr>
      ${pinned
        .map((f) => {
          const h = f.reference;
          return rrow(
            [
              f.id,
              h.source || "ChEBI",
              h.id,
              h.name,
              h.formula,
              h.adduct,
              fmt(h.ppm, 3),
              h.method || "manual",
              h.score ?? "",
              h.release,
            ].map(esc),
          );
        })
        .join("")}</table>`;
    }
    return html;
  }
  return { page: pageView, bind, reset, report };
})();
