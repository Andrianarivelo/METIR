"use strict";
// Study PCA is independent from the two-group contrast in Statistics.
// Change the presentation locally, then rerun only for new analysis choices.
const studyPca = (() => {
  const data = () => p.pca?.[mode];
  const quality = () => p.processing?.[mode]?.quality;
  const samples = () => p.samples[mode];
  const value = (name, field) => String(samples()[name]?.[field] ?? "").trim();
  const fields = () => {
    const ids = Object.keys(samples());
    const names = new Set(ids.flatMap((id) => Object.keys(samples()[id])));
    return [...names].filter((key) => ids.some((id) => value(id, key)));
  };
  const displayName = (key) =>
    key.replaceAll("_", " ").replace(/^\w/, (a) => a.toUpperCase());
  const probability = (x) =>
    x == null ? "·" : x < 0.0001 ? x.toExponential(1) : fmt(x, 4);
  const download = (kind, text) =>
    `<button type="button" class="ghost" data-pca-csv="${kind}">${icon("download")}${text}</button>`;

  // Serialize named controls only. Use explicit option values so that custom
  // column names, mixed case and spaces survive a round trip through the form.
  function select(key, title, choices, current, emptyChoice) {
    const option = (v, text) =>
      `<option value="${esc(v)}" ${String(current) === String(v) ? "selected" : ""}>${esc(text)}</option>`;
    return `<label>${title}<select id="pca-${key}" name="${key}">
      ${emptyChoice ? option("", emptyChoice) : ""}
      ${choices.map((item) => (Array.isArray(item) ? option(...item) : option(item, item))).join("")}
    </select></label>`;
  }

  function settingsForm() {
    const cols = fields();
    const settings = p.pcaSettings?.[mode] ??
      data()?.settings ?? {
        strata: ["sex", "phase"].filter((key) => cols.includes(key)),
        order: "injection_order",
        subject: "rat_id",
        components: 10,
        transform: "Log10",
        scaling: "Unit variance",
        missing: "Complete only",
        replacement: 0.5,
        permutations: 1999,
      };
    const number = (key, title, min, max, step = 1) =>
      `<label>${title}<input type="number" required id="pca-${key}" name="${key}" value="${esc(settings[key])}" min="${min}" max="${max}" step="${step}"></label>`;
    return `<section><form id="pca-form">
      <div class="pca-config">
        <div><h3>${p.processing?.[mode] ? "Filtered" : "Aligned"} peak areas</h3>
        <span class="small">Refit each subset separately</span></div>
        ${select("first", "Stratify by", cols, settings.strata[0], "All samples")}
        ${select("second", "Then split by", cols, settings.strata[1], "None")}
        ${number("components", "Components", 2, 25)}
        <button class="accent" type="submit" id="pca-run">${icon("fit")}Run PCA</button>
      </div>
      <details>
        <summary>Transform, scaling and injection order</summary>
        <div class="pca-extra">
          ${select("transform", "Transform", ["Log10", "None"], settings.transform)}
          ${select("scaling", "Scaling", ["Unit variance", "Pareto", "Center only"], settings.scaling)}
          ${select("missing", "Missing peaks", ["Complete only", "Replace missing"], settings.missing)}
          ${number("replacement", "Fraction of minimum", 0.001, 1, "any")}
          ${select("order", "Order column", cols, settings.order, "Off")}
          ${select("subject", "Subject ID", cols, settings.subject, "Assume unique rows")}
          ${select("orderBlock", "Permute order within", cols, settings.orderBlock, "All independent rows")}
          ${number("permutations", "Permutations", 99, 9999)}
        </div>
        <p>Each fit excludes absent and constant features. Log10 replaces zeros with a fraction of each feature’s smallest positive area. Complete only omits features with missing areas. Replace missing applies the same fraction to missing areas.</p>
        <p>Choose subject IDs to detect repeated measurements. Select a block only if order labels are exchangeable inside each level. Restricted tests use ranks centered within levels. Repeated subjects, serial drift and unmeasured confounding still require caution.</p>
      </details>
      <p class="warn" id="pca-stale" hidden>Settings changed. Run PCA to update the results below.</p>
    </form></section>`;
  }

  function settings() {
    const form = Object.fromEntries(new FormData($("#pca-form")));
    return {
      strata: [form.first, form.second].filter(Boolean),
      transform: form.transform,
      scaling: form.scaling,
      missing: form.missing,
      order: form.order,
      subject: form.subject,
      orderBlock: form.orderBlock,
      components: +form.components,
      replacement: +form.replacement,
      permutations: +form.permutations,
    };
  }

  // Every plot includes axis units, subset, sample count and an embedded
  // legend so exported SVG, PNG and PDF versions remain interpretable.
  function figure(width, height, body, title, records) {
    return svg(width, height, body, title, records).replace(
      "<svg ",
      `<svg class="plot-export" data-title="${esc(title)}" `,
    );
  }

  function mark(x, y, color, shape) {
    const border = 'stroke="#0b1019" stroke-width="1"';
    if (shape === 1)
      return `<rect x="${x - 4.5}" y="${y - 4.5}" width="9" height="9" fill="${color}" ${border}/>`;
    if (shape === 2 || shape === 3) {
      const path =
        shape === 2 ? "M0 -6 L5.5 4 H-5.5Z" : "M0 -6 L5 0 L0 6 L-5 0Z";
      return `<path transform="translate(${x},${y})" d="${path}" fill="${color}" ${border}/>`;
    }
    return circle(x, y, 5, color, border);
  }

  function palette(index) {
    return (
      colors[index] ||
      ["#ff976c", "#e7d0ac", "#c5e0ff", "#93ba70"][index - colors.length] ||
      muted
    );
  }

  // Use one range across all sample subsets to make the order gradient stable.
  function orderColor(fraction) {
    const stops = [
      [160, 124, 255],
      [81, 171, 235],
      [67, 218, 183],
      [238, 219, 108],
    ];
    const s = Math.min(3, Math.max(0, fraction * 3)),
      i = Math.min(2, Math.floor(s));
    return (
      "rgb(" +
      stops[i]
        .map((v, j) => Math.round(v + (stops[i + 1][j] - v) * (s - i)))
        .join(",") +
      ")"
    );
  }

  function scatter(model, title, xKey, yKey, color, shape = "") {
    if (model.warning || !model.scores.length)
      return empty(title, model.warning || "No scores available.");
    const { ids, scores, variance } = model;
    const orderKey = data()?.settings.order;
    const xs = xKey === "order" ? model.order : scores.map((s) => s[xKey]);
    const ys = scores.map((s) => s[yKey]);
    const xt = ticks(Math.min(...xs), Math.max(...xs), 6);
    const yt = ticks(Math.min(...ys), Math.max(...ys), 5);
    const axis = (key) =>
      key === "order"
        ? "Injection order"
        : `PC${+key + 1} · ${val(variance[key])}`;
    const width = 614,
      left = 73,
      right = 589,
      top = 60,
      bottom = 313;
    const scale = (ticks, a, b) => (n) =>
      a + ((n - ticks[0]) / (ticks.at(-1) - ticks[0])) * (b - a);
    const x = scale(xt, left, right),
      y = scale(yt, bottom, top);
    const test = xKey === "order" && model.tests[yKey];
    const annotation = test
      ? `${model.orderBlock ? "Within-block ρ " + fmt(test.conditionalRho, 3) : "ρ " + fmt(test.rho, 3)}   p ${probability(test.p)}   BH q ${probability(test.q)}`
      : `${model.used.toLocaleString()} features`;
    let body =
      label(left, 22, crop(title, 56), "start", ink, 15, 'font-weight="600"') +
      label(left, 42, `n = ${ids.length} · ${annotation}`, "start", muted, 13);
    for (const t of xt)
      body +=
        line(x(t), top, x(t), bottom, t ? grid : "#465975") +
        label(x(t), bottom + 18, short(t));
    for (const t of yt)
      body +=
        line(left, y(t), right, y(t), t ? grid : "#465975") +
        label(left - 10, y(t) + 4, short(t), "end");
    body +=
      label((left + right) / 2, bottom + 41, axis(xKey), "middle", ink, 13) +
      label(
        17,
        187,
        axis(yKey),
        "middle",
        ink,
        13,
        'transform="rotate(-90 17 187)"',
      );

    // Keep categorical colors and marker shapes consistent between strata.
    // Annotate only levels present in the current scatterplot.
    const allIds = Object.keys(samples());
    const get = (id, field) => value(id, field) || "Missing";
    const category = (field, names) =>
      [...new Set(names.map((s) => get(s, field)))].sort(byName);
    const orderScale =
      color && (color === orderKey || color === "injection_order");
    const colorKeys = category(color, allIds),
      shapeKeys = category(shape, allIds);
    const nums = allIds
      .map((id) => Number(value(id, color)))
      .filter((v) => Number.isFinite(v) && v > 0);
    const lo = Math.min(...nums),
      hi = Math.max(...nums);
    const shade = (v) => {
      if (!color) return colors[0];
      if (orderScale)
        return +v > 0 ? orderColor((+v - lo) / (hi - lo || 1)) : muted;
      return palette(colorKeys.indexOf(v));
    };
    ids.forEach((id, i) => {
      const details = [
        id,
        `${axis(xKey)} = ${fmt(xs[i], 3)}`,
        `${axis(yKey)} = ${fmt(ys[i], 3)}`,
      ];
      const keys = new Set([
        color,
        shape,
        "injection_order",
        "replicate",
        "rat_id",
        "group",
      ]);
      for (const key of keys)
        if (key && value(id, key))
          details.push(`${displayName(key)} = ${value(id, key)}`);
      const symbol = mark(
        x(xs[i]),
        y(ys[i]),
        shade(get(id, color)),
        shape ? shapeKeys.indexOf(get(id, shape)) : 0,
      );
      body += `<g data-pca-point="${esc(id)}" opacity="0.9"><title>${esc(details.join("\n"))}</title>${symbol}</g>`;
    });

    let row = bottom + 66;
    for (const key of [color, shape]) {
      if (!key) continue;
      body += label(left, row, crop(displayName(key), 15), "start", muted, 12);
      if (key === color && orderScale && nums.length) {
        for (let i = 0; i < 80; i++)
          body += `<rect x="${left + 178 + 3 * i}" y="${row - 10}" width="3.1" height="10" fill="${orderColor(i / 79)}"/>`;
        body +=
          label(left + 170, row, lo, "end", ink) +
          label(left + 426, row, hi, "start", ink);
      } else {
        const labels = category(key, ids);
        labels.forEach((v, i) => {
          if (i && i % 3 === 0) row += 20;
          const cx = left + 122 + (i % 3) * 133;
          body +=
            mark(
              cx,
              row - 4,
              key === color ? shade(v) : ink,
              key === shape ? shapeKeys.indexOf(v) : 0,
            ) + label(cx + 10, row, crop(v, 15), "start", ink);
        });
      }
      row += 22;
    }
    return figure(
      width,
      row + 3,
      body,
      `PCA · ${title} · ${axis(xKey)} × ${axis(yKey)}`,
      ids.map((sample, i) => ({
        sample,
        x_axis: axis(xKey),
        x: xs[i],
        y_axis: axis(yKey),
        y: ys[i],
        color_by: color,
        color_value: color ? value(sample, color) : "",
        shape_by: shape,
        shape_value: shape ? value(sample, shape) : "",
      })),
    );
  }

  // Pair the variance and rank correlation with p values on the same row.
  // Clicking an axis plots its scores against order for visual assessment.
  function diagnostics(model) {
    const hasOrder = model.tests.length > 0;
    const rows = model.variance;
    let h = 91 + 26 * rows.length;
    let body = label(
      15,
      23,
      crop(model.title, 44),
      "start",
      ink,
      15,
      'font-weight="600"',
    );
    body += label(
      15,
      44,
      `n = ${model.ids.length} · ${model.used.toLocaleString()} of ${model.input.toLocaleString()} features`,
      "start",
    );
    const headers = hasOrder
      ? [
          [15, "PC"],
          [99, "Var. %"],
          [162, model.orderBlock ? "All ρ" : "|ρ|"],
          [257, model.orderBlock ? "Within ρ" : "ρ"],
          [329, "p"],
          [402, "BH q"],
        ]
      : [
          [15, "PC"],
          [99, "Var. %"],
          [402, "Explained variance"],
        ];
    headers.forEach(([x, t]) => {
      body += label(x, 72, t, x === 15 ? "start" : "end");
    });
    rows.forEach((v, i) => {
      const y = 93 + 26 * i,
        test = model.tests[i];
      const color = !test || (test.q != null && test.q <= 0.05) ? colors[0] : colors[1];
      body +=
        `<g ${hasOrder ? `data-pca-axis="${i}"` : ""}>` +
        `<rect x="7" y="${y - 16}" width="405" height="25" rx="4" fill="${i % 2 ? "#162235" : "transparent"}"/>` +
        label(15, y, `PC${i + 1}`, "start", ink, 13) +
        label(99, y, fmt(v, 2), "end", ink, 13);
      if (test) {
        body +=
          label(257, y, fmt(model.orderBlock ? test.conditionalRho : test.rho, 3), "end", ink, 13) +
          label(329, y, probability(test.p), "end", ink, 13) +
          label(402, y, probability(test.q), "end", color, 13);
      }
      if (test && model.orderBlock) {
        body += label(162, y, fmt(test.rho, 3), "end", ink, 13) + "</g>";
        return;
      }
      const width = hasOrder ? 77 : 282;
      body +=
        `<rect x="118" y="${y - 8}" width="${width}" height="6" rx="3" fill="#253850"/>` +
        `<rect x="118" y="${y - 8}" width="${width * (test ? Math.abs(test.rho) : v / 100)}" height="6" rx="3" fill="${color}"/></g>`;
    });
    if (model.orderBlock) {
      body += label(15, h + 3, crop("Within " + model.orderBlock + " · centered ranks", 54), "start");
      h += 21;
    }
    if (model.draws) {
      body += label(
        15,
        h + 3,
        `Spearman ρ · ${model.draws.toLocaleString()} permutations · BH across ${data().tests} tests`,
        "start",
      );
      h += 21;
    }
    if (model.blocks?.length) {
      body += label(
        15,
        h + 3,
        "Grouped injections may confound biology and drift.",
        "start",
        "#efc37d",
      );
      h += 21;
    }
    return figure(
      420,
      h,
      body,
      `${hasOrder ? "Spearman order check" : "Explained variance"} · ${model.title}`,
      rows.map((variance, i) => ({
        component: i + 1,
        variance_percent: variance,
        ...model.tests[i],
      })),
    );
  }

  // Chart choices do not change the fitted data, even when showing another
  // component or a different color factor. Persist them alongside the fit.
  const view = () => p.pcaView?.[mode] ?? {};
  function scorePanel() {
    const { models, settings, notes } = data();
    const current = view();
    const selected = models[current.model] ? current.model : 0;
    const model = models[selected];
    const common = select(
      "model",
      "PCA fit",
      models.map((m, i) => [i, `${m.title} (n = ${m.ids.length})`]),
      selected,
    );
    if (model.warning)
      return `<section><div class="pca-controls">${common}</div>${empty("Subset skipped", model.warning)}</section>`;

    const cols = fields();
    const ids = Object.keys(samples());
    const few = (field, limit) => {
      const categories = new Set(
        ids.map((id) => value(id, field) || "Missing"),
      );
      return categories.size <= limit;
    };
    const colors = cols.filter((k) => few(k, 12) || k === settings.order);
    const shapes = cols.filter((k) => few(k, 4));
    const fallback = model.kind === "combined" ? "sample_type" : "group";
    const color =
      colors.includes(current.color) || current.color === ""
        ? current.color
        : colors.includes(fallback)
          ? fallback
          : colors[0] || "";
    const shape =
      shapes.includes(current.shape) && current.shape !== color
        ? current.shape
        : "";
    const yChoices = model.variance.map((_, i) => [i, "PC" + (i + 1)]);
    const xChoices = [...yChoices];
    if (model.order) xChoices.unshift(["order", "Injection order"]);
    const single = yChoices.length < 2;
    const x =
      single && model.order
        ? "order"
        : xChoices.some(([i]) => i === current.x)
          ? current.x
          : 0;
    let y = model.variance[current.y] ? current.y : 1;
    if (single || x === y) y = x === 0 && !single ? 1 : 0;
    const message = model.order_note || (model.orderBlock
      ? `p and q test the within-block correlation only. ${model.blockCount} blocks by ${model.orderBlock}, ${model.movable} movable samples.`
      : "Mint highlights q ≤ 0.05. Select a row to plot that component against order.");
    const blocked = model.blocks?.length
      ? `<div class="pca-blocks"><strong>Injections are grouped by factor.</strong>
      Separate ranges for ${esc(model.blocks.join(", "))}. Biological differences and drift may be confounded. Treat unrestricted p and q values as exploratory.</div>`
      : "";
    const context = `${data().source} · ${settings.transform === "None" ? "Untransformed" : "Log10"} · ${settings.scaling} · ${model.replaced.toLocaleString()} replacements`;
    const scores =
      single && !model.order
        ? empty("One varying component", "Use the scores CSV to inspect PC1.")
        : scatter(model, model.title, x, y, color, shape);
    return `<section>
      <div class="pca-controls">
        ${common}
        ${select("color", "Color", colors, color, "Uniform")}
        ${select(
          "shape",
          "Shape",
          shapes.filter((s) => s !== color),
          shape,
          "Circle",
        )}
        ${select("x", "Horizontal", xChoices, x)}
        ${select("y", "Vertical", yChoices, y)}
      </div>
      ${blocked}
      <div class="pca-plots">
        <div>
          ${scores}
          <div class="pca-caption small" id="pca-caption">${esc(context)} · Select a point to inspect it.</div>
        </div>
        <div>
          <h3>${model.tests.length ? "Spearman correlation with injection order" : "Explained variance"}</h3>
          ${diagnostics(model)}
          <div class="pca-caption small">${esc(message)}</div>
        </div>
      </div>
      ${notes.length ? `<p class="warn pca-caption">${esc(notes.join(" "))}</p>` : ""}
      <div class="row wrap pca-footer">
        <span class="small">All fits · ${models.length} subsets</span><b class="space"></b>
        ${download("scores", "Scores CSV")}${download("tests", "Diagnostics CSV")}
      </div>
    </section>`;
  }

  function qcPanel() {
    const stages = Object.entries(quality());
    if (!stages.some(([, q]) => q.all.ids.length)) return "";
    const subset = view().qc === "pure" ? "pure" : "all";
    const cohort = subset === "pure" ? "Reference QC" : "All QC";
    const charts = stages.map(([stage, q]) => {
      const m = q[subset];
      const color =
        subset === "pure" && fields().includes("injection_order")
          ? "injection_order"
          : "dilution";
      return `<div>${scatter(m, `${cohort} · ${stage}`, 0, 1, color)}</div>`;
    });
    return `<section>
      <div class="bar row wrap">
        <h3>QC across processing stages</h3><b class="space"></b>
        ${select(
          "qc",
          "Injections",
          [
            ["all", "All dilutions"],
            ["pure", "Reference only"],
          ],
          subset,
        )}
        ${download("qc", "QC scores CSV")}
      </div>
      <p class="pca-caption">Each panel fits the same QC injections separately. Areas are untransformed and scaled to unit variance. Missing QC values are filled with zero for these plots only. Hover over points for replicate and order.</p>
      <div class="pca-qcs">${charts.join("")}</div>
    </section>`;
  }

  function page() {
    const heading = pageTop("Study PCA");
    if (!all().some((f) => f.aligned) || !Object.keys(samples()).length)
      return (
        heading +
        wrap(
          empty(
            "Prepare the sample matrix",
            "Import an aligned feature table and match sample metadata. Run preprocessing first to compare QC injections and use filtered areas.",
            btn("import", "plus", "Import data"),
          ),
        )
      );
    return (
      heading +
      `<div class="page" id="study-pca">
      ${settingsForm()}
      <div id="pca-results">${data() ? scorePanel() : activeData()?.pcaIssue ? `<p class="warn">Processing completed. Study PCA skipped. ${esc(activeData().pcaIssue)} Review the settings before running PCA again.</p>` : ""}</div>
      <div id="pca-quality">${quality() ? qcPanel() : ""}</div>
    </div>`
    );
  }

  // Include all subsets in each CSV, not just the one currently on screen.
  // Keep the notebook's approximate p alongside permutation p and adjusted q.
  function exportRows(kind) {
    const meta = fields();
    const scores = (model, fields, size) =>
      model.scores.map((row, i) => [
        ...fields,
        model.ids[i],
        ...meta.map((k) => value(model.ids[i], k)),
        ...Array.from({ length: size }, (_, j) => row[j]),
      ]);
    if (kind === "qc") {
      const rows = [
        [
          "stage",
          "cohort",
          "input_features",
          "features_used",
          "missing_filled",
          "PC1_percent",
          "PC2_percent",
          "area_key",
          ...meta,
          "PC1",
          "PC2",
        ],
      ];
      for (const [stage, tests] of Object.entries(quality()))
        for (const [name, m] of Object.entries(tests))
          rows.push(
            ...scores(
              m,
              [
                stage,
                name,
                m.input,
                m.used,
                m.filled,
                m.variance[0],
                m.variance[1],
              ],
              2,
            ),
          );
      return csv("qc-pca", rows);
    }
    const { models, settings: opts, seed, source } = data();
    if (kind === "scores") {
      const axes = Array.from(
        { length: opts.components },
        (_, i) => "PC" + (i + 1),
      );
      return csv("study-pca-scores", [
        ["subset", "source", "area_key", ...meta, ...axes],
        ...models.flatMap((m) => scores(m, [m.title, source], axes.length)),
      ]);
    }
    const rows = [
      [
        "subset",
        "source",
        "n",
        "n_input_features",
        "n_features_used",
        "replaced",
        "PC",
        "variance_percent",
        "rho",
        "abs_rho",
        "p_asymptotic",
        "p_permutation",
        "BH_q",
        "permutations",
        "exact",
        "seed",
        "order",
        "subject",
        "transform",
        "scaling",
        "missing",
        "replacement_fraction",
        "note",
        "nonoverlapping_order_ranges",
        ...(opts.orderBlock ? ["order_block", "block_count", "movable_rows", "conditional_rho", "p_and_q_test"] : []),
      ],
    ];
    for (const m of models) {
      for (let i = 0; i < Math.max(m.variance.length, 1); i++) {
        const t = m.tests[i];
        rows.push([
          m.title,
          source,
          m.ids.length,
          m.input,
          m.used,
          m.replaced,
          m.variance.length ? "PC" + (i + 1) : "",
          m.variance[i],
          t?.rho,
          t ? Math.abs(t.rho) : null,
          t?.asymptotic,
          t?.p,
          t?.q,
          m.draws,
          m.exact,
          m.exact === false ? seed : null,
          opts.order,
          opts.subject,
          opts.transform,
          opts.scaling,
          opts.missing,
          opts.replacement,
          m.warning || m.order_note,
          m.blocks?.join(", "),
          ...(opts.orderBlock ? [opts.orderBlock, m.blockCount, m.movable, t?.conditionalRho, t?.p == null ? "" : "conditional_rho"] : []),
        ]);
      }
    }
    csv("study-pca-diagnostics", rows);
  }

  function bind() {
    const root = $("#study-pca");
    if (!root) return;
    const form = $("#pca-form");
    const flag = () => {
      const submitted = data()?.settings;
      $("#pca-stale").hidden =
        !submitted ||
        Object.entries(settings()).every(
          ([k, v]) => JSON.stringify(submitted[k] ?? "") === JSON.stringify(v),
        );
    };
    flag();
    form.onsubmit = async (e) => {
      e.preventDefault();
      try {
        await runPipeline("pca", settings());
      } catch (error) {
        fail(error);
      }
    };
    function update(changes) {
      const state = (p.pcaView ??= {});
      state[mode] = { ...view(), ...changes };
      const qc = "qc" in changes;
      $(qc ? "#pca-quality" : "#pca-results").innerHTML = qc
        ? qcPanel()
        : scorePanel();
      attachPlots();
      journal("PCA view");
    }
    root.onchange = (e) => {
      const { name, value } = e.target;
      if (e.target.form === form) {
        (p.pcaSettings ??= {})[mode] = settings();
        flag();
        journal("PCA settings");
        return;
      }
      if (name === "model")
        return update({ model: +value, color: null, shape: "", x: 0, y: 1 });
      if (name === "x" || name === "y") {
        const x = $("#pca-x").value,
          y = +$("#pca-y").value;
        const axes = { x: x === "order" ? x : +x, y };
        if (axes.x === axes.y) axes[name === "x" ? "y" : "x"] = y === 0 ? 1 : 0;
        return update(axes);
      }
      if (["shape", "color", "qc"].includes(name)) update({ [name]: value });
    };
    root.onclick = (e) => {
      const target = e.target.closest(
        "[data-pca-csv],[data-pca-axis],[data-pca-point]",
      );
      if (!target) return;
      const { pcaCsv, pcaAxis, pcaPoint } = target.dataset;
      if (pcaCsv) return exportRows(pcaCsv);
      if (pcaAxis) return update({ x: "order", y: +pcaAxis });
      if (pcaPoint) {
        const details = target
          .querySelector("title")
          .textContent.replaceAll("\n", " · ");
        if (target.closest("#pca-results"))
          $("#pca-caption").textContent = details;
        else notify(details);
      }
    };
  }
  return { page, bind };
})();
