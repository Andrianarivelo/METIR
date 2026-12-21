"use strict";
// Original ASCA+ fits stay separate from METIR's exploratory two-factor fit.
// Display saved values at their reported precision and never infer a q from a colour.
let resultTab = "Overview",
  comparison = "",
  subsetView = "All features",
  focusId = "";
const resultTabs = ["Overview", "Contrasts", "Ion links", "Profiles"];
const numberQ = (n) =>
  n == null
    ? "—"
    : Number(n)
        .toPrecision(3)
        .replace(/(\.\d*?)0+(e|$)/, "$1$2")
        .replace(/\.(e|$)/, "$1");
const prettyTerm = (x) =>
  String(x).replaceAll("_x_", " × ").replaceAll("_", " ");
const rtable = (cols, body) =>
  '<div class="scroll evidence-table"><table><thead><tr>' +
  cols.map((c) => "<th>" + esc(c) + "</th>").join("") +
  "</tr></thead><tbody>" +
  body +
  "</tbody></table></div>";
const rrow = (values, attrs = "") =>
  "<tr " +
  attrs +
  ">" +
  values.map((v) => "<td>" + v + "</td>").join("") +
  "</tr>";
function featureButton(id) {
  const f = featureAt(id);
  return `<button class="ghost mint" data-key="${esc(f.key)}" title="${esc(featureLegend(f))}">${esc(featureLegend(f, 26))}</button>`;
}
const smallBar = (x, end, color) =>
  '<span class="meter"><i style="background:' +
  color +
  ";width:" +
  Math.max(0, Math.min(100, (x * 100) / end)) +
  '%"></i></span>';
const resultData = () => p.results?.[mode];
const currentGroup = () =>
  resultData()?.groups.find((x) => x.name === comparison) ||
  resultData()?.groups[0];
function evidencePage() {
  const head = pageTop("Evidence", btn("import", "plus", "Import results"));
  const tabs =
    '<div class="tabs evidence-tabs">' +
    resultTabs
      .map((t, i) =>
        action("resulttab-" + i, t, t === resultTab ? "active" : ""),
      )
      .join("") +
    "</div>";
  return (
    head +
    tabs +
    wrap(
      [overviewPage, contrastPage, ionPage, profilePage][
        resultTabs.indexOf(resultTab)
      ](),
    )
  );
}
function overviewPage() {
  const study = p.saved?.[mode],
    result = resultData(),
    effects = study?.effects || [],
    profile = p.profiles?.[mode] || [];
  if (!effects.length && !study?.contrasts?.length && !result)
    return (
      card(
        "Study evidence",
        empty(
          "Open an ASCA+ notebook or results export",
          "View saved global tests, compare sensitivity to run order and investigate coeluting ions.",
          btn("import", "plus", "Import results", "accent"),
        ),
      ) + ionPage()
    );
  const tested = effects.filter((e) => e.Permutation_BH != null),
    hits = tested.filter((e) => e.Permutation_BH < 0.05);
  const max = Math.max(
    0.01,
    ...effects.flatMap((e) => [
      e.Adjusted_SS_percent,
      e.Adjusted_SS_percent_with_order,
    ]),
  );
  const links = p.ions?.[mode]?.edges || [];
  let html =
    '<div class="metrics large">' +
    metric(
      "Global BH < 0.05",
      tested.length ? hits.length + " / " + tested.length : "—",
    ) +
    metric("Figures", p.figures.filter((f) => f.mode === mode).length) +
    metric("Indexed IDs", all().length) +
    metric("Ion links", links.length) +
    metric("Unique contrasts", result?.groups.length ?? "—") +
    "</div>";
  if (effects.length)
    html += card(
      "Which effects survive the global test?",
      rtable(
        [
          "Effect",
          "Adjusted SS",
          "With order",
          "Rank ρ",
          "Permutation q",
          "Interpretation",
        ],
        effects
          .map((e) => {
            const q = e.Permutation_BH,
              termName = e.Effect;
            const name = all().some((f) => Object.hasOwn(f.effects, termName))
              ? action(
                  "effectrow-" + effects.indexOf(e),
                  esc(prettyTerm(termName)),
                  "ghost",
                )
              : esc(prettyTerm(termName));
            return rrow([
              name,
              smallBar(e.Adjusted_SS_percent, max, colors[0]) +
                val(e.Adjusted_SS_percent, 2),
              e.Adjusted_SS_percent_with_order == null
                ? "—"
                : smallBar(e.Adjusted_SS_percent_with_order, max, colors[1]) +
                  val(e.Adjusted_SS_percent_with_order, 2),
              fmt(e.Feature_rank_rho_with_order, 3),
              numberQ(q),
              q == null
                ? '<span class="tag warn">Descriptive</span>'
                : q < 0.05
                  ? '<span class="mint">Global signal</span>'
                  : "Inconclusive",
            ]);
          })
          .join(""),
      ) +
        '<div class="pad"><p>Adjusted sums of squares can overlap. Rank ρ compares feature rankings before and after injection-order adjustment. A global effect concerns the multivariate profile. Check individual contrasts for direction and sensitivity.</p>' +
        (effects.some((e) => e.Effect === "Nested_Series")
          ? '<p class="caution">Series are nested. Interpret sex, phase and their interaction descriptively when series are specific to those groups. Keep the saved blocked analysis for this design.</p>'
          : "") +
        "</div>",
      btn("go-figures", "figures", "Figures"),
    );
  if (result) {
    html += card(
      "Full results",
      '<div class="pad"><p>' +
        result.rows.toLocaleString() +
        " distinct feature–contrast pairs. " +
        result.duplicates.toLocaleString() +
        " repeated rows merged by their source comparison and ID.</p></div>",
      btn("label-csv", "download", "Figure IDs") +
        btn("resulttab-1", "fit", "Compare"),
    );
  }
  const rows = result
    ? result.groups
        .filter((g) => g.name.endsWith("|overall"))
        .map((g) => {
          const list = records(g);
          return {
            Contrast: g.name,
            N_features: list.length,
            N_BH_below_alpha: list.filter((x) => x.hit).length,
            N_robust: list.some((x) => x.checked)
              ? list.filter((x) => x.stable).length
              : null,
          };
        })
    : study?.contrasts;
  if (rows?.length) {
    const peak = Math.max(1, ...rows.map((r) => r.N_BH_below_alpha));
    html += card(
      "Overall comparisons · sensitivity to injection order",
      rtable(
        ["Comparison", "Features", "BH < 0.05", "Also stable", "Retained"],
        rows
          .map((r) =>
            rrow([
              esc(prettyTerm(r.Contrast.split("|")[0])),
              r.N_features,
              smallBar(r.N_BH_below_alpha, peak, colors[2]) +
                r.N_BH_below_alpha,
              r.N_robust ?? "—",
              r.N_BH_below_alpha && r.N_robust != null
                ? val((100 * r.N_robust) / r.N_BH_below_alpha)
                : "—",
            ]),
          )
          .join(""),
      ) +
        '<div class="pad"><p>One ion may appear in several comparisons. Read counts within each row. Stability requires the same direction and BH below 0.05 in both models when an order check is available.</p></div>',
    );
  }
  html +=
    '<div class="columns">' +
    card(
      "Review possible redundant ions",
      '<div class="pad"><p>' +
        links.length +
        " candidate mass relationships. Compare peak shape and check blanks before assigning biological roles.</p>" +
        btn("resulttab-2", "map", "Inspect ion links") +
        "</div>",
    ) +
    card(
      "Individual evidence",
      '<div class="pad"><p>' +
        (profile.length
          ? profile.length +
            " saved interaction profiles with their published contrast statistics."
          : "Review original figures and check the displayed peak labels.") +
        "</p>" +
        btn(
          profile.length ? "resulttab-3" : "go-figures",
          "figures",
          "Review profiles",
        ) +
        "</div>",
    ) +
    "</div>";
  return html;
}

// Evaluate both fits directly. Some exports set Robust to the original BH flag
// when the second model was never run, so that column alone is insufficient.
function records(g) {
  return Object.entries(g.data)
    .map(([id, [fc, pval, q, adj, qa, se]]) => {
      const hit = q != null && q < 0.05,
        checked =
          qa != null &&
          adj != null &&
          fc != null &&
          q != null &&
          !g.descriptive;
      const stable =
        checked &&
        hit &&
        qa < 0.05 &&
        Math.sign(fc) === Math.sign(adj) &&
        fc !== 0;
      return {
        id,
        fc,
        pval,
        q,
        adj,
        qa,
        se,
        hit,
        checked,
        stable,
        status: g.descriptive
          ? "Descriptive"
          : !hit
            ? q == null
              ? "Missing"
              : "Above cutoff"
            : !checked
              ? "Unchecked"
              : stable
                ? "Stable"
                : Math.sign(adj) !== Math.sign(fc)
                  ? "Sign change"
                  : "Order sensitive",
      };
    })
    .sort((a, b) => (a.q ?? 2) - (b.q ?? 2) || (a.pval ?? 2) - (b.pval ?? 2));
}
const subsetOptions = [
  "All features",
  "BH < 0.05",
  "Stable",
  "Order sensitive",
  "Selected for MS²",
];
function filteredRows(g) {
  return records(g).filter(
    (r) =>
      [
        true,
        r.hit,
        r.stable,
        r.checked && r.hit && !r.stable,
        p.features[mode + "/" + r.id]?.target,
      ][subsetOptions.indexOf(subsetView)],
  );
}
function orderPlot(rows) {
  const data = rows.filter((x) => x.fc != null && x.adj != null);
  if (!data.length)
    return empty(
      "No paired estimates",
      "This contrast has no injection-order sensitivity fit.",
    );
  const l = 64,
    r = 492,
    top = 18,
    b = 262,
    limit =
      Math.max(0.1, ...data.flatMap((x) => [Math.abs(x.fc), Math.abs(x.adj)])) *
      1.07;
  const x = (a) => l + ((r - l) * (1 + a / limit)) / 2,
    y = (a) => b - ((b - top) * (1 + a / limit)) / 2;
  let body =
    line(l, b, r, top, muted, 'stroke-dasharray="4 5"') +
    line(l, y(0), r, y(0)) +
    line(x(0), b, x(0), top);
  for (const k of [-1, -0.5, 0, 0.5, 1]) {
    const v = k * limit;
    body +=
      label(x(v), b + 17, short(v)) + label(l - 9, y(v) + 4, short(v), "end");
  }
  body +=
    label(276, 305, "Base model · log₂FC") +
    label(
      14,
      145,
      "With order · log₂FC",
      "middle",
      muted,
      12,
      'transform="rotate(-90 14 145)"',
    );
  for (const a of data.reverse()) {
    body +=
      '<g data-inspect="' +
      esc(a.id) +
      '"><title>' +
      esc(
        featureLegend(featureAt(a.id)) +
          " · " +
          a.status +
          " · " +
          fmt(a.fc) +
          " → " +
          fmt(a.adj),
      ) +
      "</title>" +
      circle(
        x(a.fc),
        y(a.adj),
        a.id === focusId ? 6 : a.hit ? 3.5 : 2,
        a.stable ? colors[0] : a.hit ? colors[3] : muted,
        a.id === focusId ? 'stroke="white" stroke-width="2"' : 'opacity=".76"',
      ) +
      "</g>";
  }
  return svg(
    523,
    315,
    body,
    "Order sensitivity by feature. Click a point for its other contrasts.",
    data.map((a) => ({
      id: a.id,
      feature: featureAt(a.id).key,
      status: a.status,
      base_log2FC: a.fc,
      adjusted_log2FC: a.adj,
      stable: a.stable,
      hit: a.hit,
      contrast: a.contrast,
    })),
  );
}
function contrastPage() {
  const g = currentGroup();
  if (!g)
    return card(
      "Paired estimates",
      empty(
        "Add the full results export",
        "Import an ASCA+ .xlsx or full contrast CSV. A notebook image alone cannot recover overlapping labels or exact fold changes.",
        btn("import", "plus", "Choose results", "accent"),
      ),
    );
  const list = filteredRows(g),
    record = list.find((x) => x.id === focusId) || list[0];
  focusId = record?.id || "";
  let caption = g.descriptive
    ? "Descriptive estimate. The series structure prevents an independent biological test."
    : g.name.includes("|diff_")
      ? "Interaction · a difference of contrasts. Zero means the two contrasts agree."
      : "Positive log₂FC means higher in the first named group.";
  let head =
    '<div class="row wrap evidence-controls">' +
    sel(
      "comparison",
      resultData().groups.map((g) => g.name),
      g.name,
    ) +
    sel("subsetview", subsetOptions, subsetView) +
    btn("contrast-csv", "download", "CSV · " + list.length) +
    "</div><p>" +
    esc(caption) +
    " BH is applied within each contrast. " +
    esc(g.aliases.join(", ")) +
    "</p>";
  const table = rtable(
    ["Feature", "log₂FC", "BH", "With order", "BH (order)", "Review"],
    list
      .map((a) =>
        rrow(
          [
            esc(featureLegend(featureAt(a.id), 32)),
            fmt(a.fc, 3),
            numberQ(a.q),
            fmt(a.adj, 3),
            numberQ(a.qa),
            esc(a.status),
          ],
          'data-inspect="' +
            esc(a.id) +
            '" class="' +
            (a.id === focusId ? "chosen" : "") +
            '"',
        ),
      )
      .join(""),
  );
  const others = record
    ? resultData().groups.flatMap((c) => {
        const item = c.data[record.id];
        if (
          !item ||
          c.descriptive ||
          c.name.split("|")[0] !== g.name.split("|")[0]
        )
          return [];
        return [
          rrow([
            esc(prettyTerm(c.name.split("|")[1] || c.name)),
            fmt(item[0], 3),
            numberQ(item[2]),
            fmt(item[3], 3),
            numberQ(item[4]),
          ]),
        ];
      })
    : [];
  return (
    head +
    '<div class="columns">' +
    card(
      "Injection order · paired estimates",
      orderPlot(list) +
        '<div class="pad">' +
        dot(colors[0], "Stable") +
        " " +
        dot(colors[3], "Other BH hits") +
        " " +
        dot(muted, "Other") +
        "<p>Points near the diagonal have similar estimates. Select a point or row to compare strata. Stability requires BH &lt; 0.05 and matching signs in both fits.</p></div>",
      tools(),
    ) +
    card(
      "Across strata",
      others.length
        ? rtable(
            ["Stratum", "Base", "BH", "Order", "BH (order)"],
            others.join(""),
          )
        : empty(
            "No linked strata",
            "Choose a phenotype comparison or broaden the filter.",
          ),
      record ? featureButton(record.id) : "",
    ) +
    "</div>" +
    card("Feature estimates · " + list.length, table)
  );
}
function downloadContrast() {
  const g = currentGroup();
  csv("contrasts", [
    [
      "Mode",
      "Source_Contrast",
      "Feature_ID",
      "mz",
      "RT",
      "Log2FC",
      "p",
      "BH",
      "Log2FC_with_order",
      "BH_with_order",
      "SE_log2",
      "Check",
      "Detection_fraction",
      ...Object.keys(featureAssignment()),
    ],
    ...filteredRows(g).map((r) => {
      const f = p.features[mode + "/" + r.id];
      return [
        mode,
        g.name,
        r.id,
        f.mz,
        f.rt,
        r.fc,
        r.pval,
        r.q,
        r.adj,
        r.qa,
        r.se,
        r.status,
        f.detection,
        ...Object.values(featureAssignment(f)),
      ];
    }),
  ]);
}
function ionPage() {
  const ions = p.ions?.[mode],
    links = ions?.edges || [];
  if (!ions?.measured)
    return card(
      "Ion relationships",
      empty(
        "Import m/z and retention time",
        "Use MZmine peak areas for a paired intensity check, or ASCA+ result tables for mass and RT screening.",
        btn("import", "plus", "Add measurements"),
      ),
    );
  const get = (id) => p.features[mode + "/" + id];
  const rows = links
    .map((e) =>
      rrow([
        featureButton(e.left),
        fmt(get(e.left).mz, 5),
        featureButton(e.right),
        fmt(get(e.right).mz, 5),
        esc(e.step),
        fmt(e.delta, 5),
        fmt(e.ppm, 2),
        fmt(e.dt, 3),
        e.n,
        fmt(e.rho, 3),
      ]),
    )
    .join("");
  const chains = repeatChains(links);
  let intro =
    '<div class="metrics large">' +
    metric("With coordinates", ions.measured + " / " + all().length) +
    metric("Ion pairs", links.length) +
    metric("Repeat series", chains.length) +
    metric("Mass window", "±" + ions.ppm + " ppm") +
    metric("RT window", ions.minutes + " min") +
    "</div>";
  for (const ids of chains.slice(0, 10)) {
    const chain = ids.map(get).sort((a, b) => a.mz - b.mz);
    const track = chain
      .map(
        (f, i) =>
          (i
            ? '<div class="step">+' + fmt(f.mz - chain[i - 1].mz, 4) + "</div>"
            : "") +
          '<div class="node">' +
          featureButton(f.id) +
          "<strong>" +
          fmt(f.mz, 4) +
          '</strong><span class="small">' +
          fmt(f.rt) +
          " min</span></div>",
      )
      .join("");
    const ranks = (p.saved?.[mode]?.effects || [])
      .map((e) => {
        const ranks = chain
          .map((f) => f.effects[e.Effect]?.rank)
          .filter((x) => x && x <= 15)
          .sort((a, b) => a - b);
        return ranks.length
          ? "<p>" +
              esc(prettyTerm(e.Effect)) +
              ' · top 15 by partial R² &nbsp; <strong class="mint">' +
              ranks.length +
              " / 15</strong> &nbsp; (ranks " +
              ranks.join(", ") +
              ")</p>"
          : "";
      })
      .join("");
    intro += card(
      "Possible ethoxylate series · " + chain.length + " features",
      '<div class="ion-chain">' +
        track +
        '</div><div class="pad">' +
        ranks +
        "<p>One or two C₂H₄O steps between connected peaks. Check charge, chromatograms, solvent blanks, carryover and pooled QC. Fit the original model again with this series withheld as a sensitivity check. Keep the original result.</p></div>",
    );
  }
  return (
    intro +
    card(
      "Candidate pairs · " + links.length,
      rtable(
        [
          "ID",
          "m/z",
          "ID",
          "m/z",
          "Hypothesis",
          "Δm/z",
          "ppm",
          "ΔRT min",
          "Paired n",
          "Spearman ρ",
        ],
        rows,
      ) +
        '<div class="pad"><p>Screen assumes singly charged ions. Ppm uses predicted target m/z. Links rely on pairwise tolerances and can arise by chance. Correlations use at least six shared positive areas. Check peak shape and MS² before grouping or excluding anything.</p></div>',
      links.length ? btn("ion-csv", "download", "CSV") : "",
    )
  );
}
// Disjoint connected components prevent counting a two-step edge as a new series.
function repeatChains(edges) {
  const graph = new Map();
  for (const e of edges.filter((e) => e.step.includes("C₂H₄O"))) {
    for (const [a, b] of [
      [e.left, e.right],
      [e.right, e.left],
    ]) {
      if (!graph.has(a)) graph.set(a, []);
      graph.get(a).push(b);
    }
  }
  const seen = new Set(),
    chains = [];
  for (const a of graph.keys()) {
    if (seen.has(a)) continue;
    const stack = [a],
      ids = [];
    while (stack.length) {
      const i = stack.pop();
      if (seen.has(i)) continue;
      seen.add(i);
      ids.push(i);
      stack.push(...graph.get(i));
    }
    if (ids.length >= 3) chains.push(ids);
  }
  return chains.sort((a, b) => b.length - a.length);
}
function profilePage() {
  const profiles = p.profiles?.[mode] || [];
  if (!profiles.length)
    return card(
      "Source evidence",
      empty(
        "Review saved plots",
        "Use Figures to confirm output labels, or Contrasts to compare exact estimates.",
        btn("go-figures", "figures", "View figures"),
      ),
    );
  return (
    card(
      "Individual contrasts · rounded values from figure titles",
      rtable(
        ["Feature", "Interaction", "Comparison", "p", "BH", "Source"],
        profiles
          .map((x) =>
            rrow([
              featureButton(x.id),
              esc(prettyTerm(x.effect)),
              esc(prettyTerm(x.comparison)),
              numberQ(x.p),
              numberQ(x.q),
              action("showfig-" + Number(x.index), "View plot"),
            ]),
          )
          .join(""),
      ) +
        '<div class="pad"><p>These are selected examples. A feature-level BH value applies to its specific contrast. Compare the corresponding global permutation test before generalising.</p></div>',
    ) +
    all()
      .filter((f) => f.notes)
      .map((f) =>
        card(
          esc(featureLegend(f, 32)) + " · " + fmt(f.mz, 4) + " m/z",
          '<div class="pad">' + esc(f.notes) + "</div>",
          featureButton(f.id),
        ),
      )
      .join("")
  );
}

// The two lists have different roles. A plotted label is not an MS² selection.
function downloadLabelIndex() {
  const out = [
    ["Mode", "Section", "Panel", "Source", "Feature_ID", "Description"],
  ];
  for (const r of resultData().selections || [])
    out.push([mode, ...r, "Workbook or reconstructed ranking"]);
  for (const g of resultData().groups) {
    const overall = g.name.endsWith("|overall");
    if (
      !overall &&
      !g.name.includes("|cell_") &&
      !g.aliases.length &&
      !(g.descriptive && !/^(Sex|Phase)_/.test(g.name))
    )
      continue;
    for (const r of records(g).filter((r) => r.hit))
      out.push([
        mode,
        overall ? "9" : "9bis",
        g.aliases[0] || g.name,
        g.name,
        r.id,
        r.status,
      ]);
  }
  // The original figure and its verified ID list remain the source of truth.
  out[0].push(...Object.keys(featureAssignment()));
  for (const row of out.slice(1))
    row.push(...Object.values(featureAssignment(featureAt(row[4]))));
  csv("figure-IDs", out);
}
