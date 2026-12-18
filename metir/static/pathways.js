"use strict";
// A fit is a snapshot. All tabs share one tested family, including when a
// display filter hides sets. Nothing on this page contacts an external API.
sym.pathways =
  "M6 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0M18 5a3 3 0 1 1-6 0 3 3 0 1 1 6 0M23 18a3 3 0 1 1-6 0 3 3 0 1 1 6 0M6 11l6-5m4 2 3 7M6 13l11 5";
const pathways = (() => {
  const kinds = {
    panels: "Pathway panels",
    blocks: "My blocks",
    tree: "Spearman clusters",
    som: "Neural map",
    gmt: "KEGG GMT",
    ids: "Feature GMT",
  };
  const help = {
    panels:
      "24 focused panels · Unique full structure keys via ChEBI. Duplicate ions count once per compound. No mass-only matches.",
    blocks:
      "Compare your saved blocks and chemical families. Each feature contributes once. Unassigned features stay in the background.",
    tree: "Group ions by average-linkage clustering of Spearman correlations. Up to 3,500 features.",
    som: "Learn a line of neighboring profiles with a small Kohonen network. Only occupied neurons appear. Group labels are hidden during training.",
    gmt: "Use one line per set. Separate name, description and KEGG compound IDs with tabs. Overlap between sets is allowed.",
    ids: "Use one line per set. Separate name, description and original feature IDs with tabs. Keep the current polarity.",
  };
  let index = 0,
    tab = "Effects",
    start = 0;
  const reset = () => {
    index = 0;
    tab = "Effects";
    start = 0;
  };
  const fit = () => p.pathways?.[mode];
  const prob = (n) =>
    n == null ? "—" : n < 0.001 ? n.toExponential(1) : fmt(n, 3);
  const cut = (s, n) => (s.length > n ? s.slice(0, n - 1) + "…" : s);
  const field = (title, html, id = "") =>
    `<label id="pw-f-${id}">${title}${html}</label>`;
  const select = (id, values, v) =>
    field(id[0], sel("pw-" + id[1], values, v), id[1]);
  const graph = (w, h, marks, name, data) =>
    svg(w, h, marks, name, data).replace("<svg ", '<svg class="plot-export" ');
  const rect = (x, y, w, h, fill, attr = "") =>
    `<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="3" fill="${fill}" ${attr}/>`;
  const line = (x, y, u, v, c, width = 1) =>
    `<path d="M${x} ${y}L${u} ${v}" fill="none" stroke="${c}" stroke-width="${width}" stroke-linecap="round"/>`;
  const dot = (x, y, r, c, n) =>
    `<circle cx="${x}" cy="${y}" r="${r}" fill="${c}" fill-opacity=".85"><title>${esc(n)}</title></circle>`;
  function setup() {
    const r = fit(),
      o = r?.settings || {},
      names = fields(),
      ids = Object.keys(sampleRows().find(isBiological) || {});
    const first = names.includes(o.factor) ? o.factor : names[0];
    return `<form id="pw-form">
    <div class="pw-controls">
      ${field(
        "Group features",
        `<select id="pw-kind">${Object.entries(kinds)
          .map(
            ([v, n]) =>
              `<option value="${v}" ${v === o.kind ? "selected" : ""}>${n}</option>`,
          )
          .join("")}</select>`,
        "kind",
      )}
      ${select(["Comparison", "method"], ["Welch", "Paired", "Kruskal–Wallis"], o.method)}
      ${select(["Factor", "factor"], names, first)}
      ${select(["Reference", "base"], [])}
      ${select(["Compare", "other"], [])}
      ${select(["Pair ID", "pair"], ids, o.pair || "rat_id")}
      ${field("Groups", `<input id="pw-k" type="number" min="2" max="24" value="${+o.k || 6}">`, "k")}
      <button class="accent" id="pw-run" type="submit">${icon("pathways")}Compare sets</button>
    </div>
    <div class="pw-meta"><div id="pw-hint"></div><details id="pw-tune"><summary>Score &amp; thresholds</summary>
     <div class="pw-controls">${select(["Average of", "scale"], ["Standardized", "Log area"], o.scale)}
     ${field("Min. members", `<input type="number" id="pw-min" min="2" max="100" required value="${+o.min || 2}">`, "min")}
     ${field("BH q below", `<input type="number" id="pw-alpha" step="any" min=".000001" max="1" required value="${+o.alpha || 0.05}">`, "alpha")}</div>
     <label id="pw-pins-label"><input type="checkbox" id="pw-pins" ${o.pins ? "checked" : ""}> Include pinned ChEBI hypotheses when the candidate lacks a key</label>
     <p>Use complete, varying log₂(1 + area) profiles. Standardizing gives members equal variance. Zeros stay in the matrix. Excluded features, blanks and QC are omitted.</p>
    </details></div>
    <div id="pw-custom"><textarea id="pw-gmt" spellcheck="false" aria-label="Custom sets">${esc(o.gmt || "")}</textarea>
    <div class="row wrap"><input type="file" id="pw-file" accept=".gmt,.txt,.tsv"><button type="button" class="soft" id="pw-example">Use demo sets</button></div></div>
    <div id="pw-error" role="alert"></div></form>`;
  }
  const intro =
    () => `<div class="pw-intro"><div class="over">FROM IONS TO BIOLOGY</div><h2>Which groups change together?</h2>
  <div class="pw-steps">${[
    [
      "search",
      "Identify",
      "Use pathway panels for structure candidates. If you have only peak areas, start with the neural map or use your own IDs.",
    ],
    [
      "pathways",
      "Compare",
      "Choose Welch for independent groups, Paired for matched subjects or Kruskal–Wallis to compare all groups.",
    ],
    [
      "blocks",
      "Check the drivers",
      "Look for opposing shifts and duplicate ions. Test whether a result depends on a single member before following it up.",
    ],
  ]
    .map(
      ([ic, title, text]) =>
        `<article>${icon(ic, 23)}<strong>${title}</strong><p>${text}</p></article>`,
    )
    .join("")}</div>
  ${p.demo ? "<b>Try the demo</b> · Compare sets, then inspect Aromatic amino acids using the Diet contrast." : "Select a grouping above to begin."}</div>`;
  function summary(t, r) {
    return {
      set: t.name,
      factor: r.factor,
      comparison: r.method,
      groups: r.levels.join(" / "),
      counts: r.counts.join(" / "),
      source: r.source,
      scale: r.scale,
      matched: t.size,
      defined: t.expected,
      delta: t.delta,
      low: t.low,
      high: t.high,
      H: t.H,
      p: t.p,
      q: t.q,
      hits: t.hits,
      tested: t.tested,
      ora_p: t.ora,
      ora_q: t.oraQ,
      mean_r: t.coherence,
      omit_min: t.loo?.[0],
      omit_max: t.loo?.[1],
      min_size: r.minimum,
      q_cutoff: r.alpha,
      background_hits: r.hits,
      background_tested: r.tested,
    };
  }
  // Each page uses one scale with room for its confidence limits.
  // Rows are interactive, but the export retains all displayed values.
  function forest(r, rows) {
    const H = rows.length * 39 + 74,
      multi = r.method === "Kruskal–Wallis";
    const peak = Math.max(
      1e-8,
      ...rows.flatMap((t) =>
        multi
          ? [t.H || 0]
          : [Math.abs(t.low), Math.abs(t.high), Math.abs(t.delta)],
      ),
    );
    const x = (n) => (multi ? 240 + (240 * n) / peak : 360 + (120 * n) / peak);
    let m =
      label(12, 21, "Set · coverage", "start") +
      label(360, 21, multi ? "Kruskal–Wallis H" : "Difference · 95% CI") +
      label(570, 21, "BH q", "end");
    m += line(x(0), 33, x(0), H - 32, muted);
    rows.forEach((t, i) => {
      const y = 49 + 39 * i,
        v = multi ? t.H : t.delta,
        c = multi ? colors[1] : v >= 0 ? colors[0] : colors[3];
      m +=
        `<g data-pick="${start + i}"><title>${esc(t.name)}</title>` +
        rect(
          4,
          y - 18,
          578,
          36,
          start + i === index ? "#1b3943" : "transparent",
        );
      m +=
        label(12, y - 1, cut(t.name, 29), "start", ink, 13) +
        label(
          12,
          y + 13,
          `${t.size} / ${t.expected} matched`,
          "start",
          muted,
          11,
        );
      if (v != null) {
        if (t.low != null) m += line(x(t.low), y, x(t.high), y, c, 2);
        if (multi) m += line(x(0), y, x(v), y, c, 2);
        m += dot(x(v), y, 5, c, fmt(v, 4));
      }
      m +=
        label(
          570,
          y + 4,
          prob(t.q),
          "end",
          t.q != null && t.q < r.alpha ? colors[0] : muted,
          12,
        ) + "</g>";
    });
    for (const v of multi ? [0, peak / 2, peak] : [-peak, 0, peak])
      m += label(x(v), H - 9, fmt(v, 2));
    return graph(
      588,
      H,
      m,
      "Set comparisons · " + r.factor,
      rows.map((t) => summary(t, r)),
    );
  }
  function heatmap(r, rows) {
    const w = Math.max(560, 212 + 55 * r.levels.length),
      h = 112 + rows.length * 32,
      cw = (w - 212) / r.levels.length;
    let m = "",
      data = [];
    r.levels.forEach((g, j) => {
      let x = 198 + (j + 0.5) * cw;
      m += label(
        x,
        82,
        cut(g, 13),
        "start",
        ink,
        11,
        `transform="rotate(-45 ${x} 82)"`,
      );
    });
    rows.forEach((t, i) => {
      const y = 93 + i * 32;
      m +=
        `<g data-pick="${start + i}">` +
        label(
          6,
          y + 18,
          cut(t.name, 26),
          "start",
          start + i === index ? colors[0] : ink,
          12,
        );
      const mid = t.means.length ? mean(t.means) : 0;
      for (let j = 0; j < r.levels.length; j++) {
        const v = t.means[j],
          d = v == null ? null : v - mid,
          x = 198 + j * cw;
        m += rect(
          x,
          y,
          cw - 2,
          29,
          d == null ? grid : d > 0 ? colors[0] : colors[3],
          `fill-opacity="${d == null ? 1 : Math.min(0.94, 0.1 + Math.abs(d) * 0.7)}"`,
        );
        m += label(
          x + cw / 2,
          y + 19,
          fmt(v, 2),
          "middle",
          Math.abs(d) > 0.66 ? "#101c2a" : ink,
          11,
        );
        data.push({
          set: t.name,
          group: r.levels[j],
          n: r.counts[j],
          mean_score: v,
          centered: d,
          scale: r.scale,
        });
      }
      m += "</g>";
    });
    return graph(w, h, m, "Mean set scores by " + r.factor, data);
  }
  function sampleRowsFor(r, t) {
    let k = 0;
    return r.levels.flatMap((group, g) =>
      Array.from({ length: r.counts[g] }, (_, i) => {
        const j = k++;
        return {
          set: t.name,
          sample: r.ids[j],
          group,
          pair: r.pairs[i] || "",
          score: t.scores[j],
          scale: r.scale,
        };
      }),
    );
  }
  function strip(r, t) {
    const rows = sampleRowsFor(r, t),
      lo = Math.min(...t.scores),
      hi = Math.max(...t.scores);
    const scale = Math.max(hi - lo, 1e-9),
      x = (v) => 95 + (339 * (v - lo)) / scale;
    let m = "",
      i = 0;
    if (r.pairs.length)
      r.pairs.forEach((s, j) => {
        m += line(
          x(t.scores[j]),
          35,
          x(t.scores[j + r.pairs.length]),
          86,
          "#40516d",
        );
      });
    r.levels.forEach((g, j) => {
      const y = 35 + 51 * j,
        c = colors[j % colors.length];
      m += label(83, y + 4, cut(g, 11), "end", ink) + line(95, y, 434, y, grid);
      for (let n = 0; n < r.counts[j]; n++) {
        const v = rows[i++];
        m += dot(
          x(v.score),
          y + (r.pairs.length ? 0 : ((n * 17) % 23) - 11),
          3.6,
          c,
          v.sample + " · " + fmt(v.score, 3),
        );
      }
      const a = x(t.means[j]);
      m += line(a, y - 16, a, y + 16, white, 2.4);
    });
    const H = r.levels.length * 51 + 38;
    for (const v of hi === lo ? [lo] : [lo, (lo + hi) / 2, hi])
      m += label(x(v), H - 6, fmt(v));
    return graph(460, H, m, "Sample scores · " + t.name, rows);
  }

  function interpretation(r, t) {
    const parts = [];
    if (!t.scores.length)
      parts.push(
        `${t.size} matched. Need at least ${r.minimum} to compare this set. Check the absent IDs and audit before interpreting coverage.`,
      );
    else {
      if (t.q == null)
        parts.push(
          "No reliable variance estimate. This score was left untested.",
        );
      else if (r.method === "Kruskal–Wallis")
        parts.push(
          (t.q < r.alpha
            ? "Evidence of a difference across groups."
            : "No clear difference across groups at this cutoff.") +
            " The omnibus test does not identify which pairs differ. Check the group distributions.",
        );
      else {
        const direction =
          t.delta > 0 ? "higher" : t.delta < 0 ? "lower" : "unchanged";
        parts.push(
          `${r.levels[1]} vs ${r.levels[0]} · ${direction} mean score (Δ ${fmt(t.delta)}, 95% CI ${fmt(t.low)} to ${fmt(t.high)}). ${t.q < r.alpha ? "Meets the selected BH cutoff." : "The adjusted comparison is inconclusive."}`,
        );
        if (t.loo)
          parts.push(
            (t.loo[0] <= 0 && t.loo[1] >= 0
              ? "Removing one member can erase or reverse the direction. Inspect individual members."
              : "The direction holds after dropping each member in turn.") +
              ` Omission range ${fmt(t.loo[0])} to ${fmt(t.loo[1])}.`,
          );
      }
      if (t.coherence != null)
        parts.push(
          `Mean pairwise r = ${fmt(t.coherence)}. ${t.coherence < 0.15 ? "Weak or opposing profiles may cancel in an average." : "Shared profiles may also reflect batch or injection order."}`,
        );
    }
    if (t.size < t.expected / 2)
      parts.push(
        "Less than half the defined set is represented. Limit conclusions to measured members.",
      );
    if (["tree", "som"].includes(r.kind))
      parts.push(
        "These groups were learned from the same measurements. Validate the membership and comparison in independent data.",
      );
    if (r.settings.pins)
      parts.push(
        "Pinned hypotheses were allowed. Repeat without pins to check sensitivity.",
      );
    const selectedMembers = new Set(t.indices);
    const related = r.results.filter(
      (g) => g !== t && g.size && g.indices.some((i) => selectedMembers.has(i)),
    );
    if (related.length)
      parts.push(
        `Shares members with ${related.length} other sets, including ${related[0].name}. Overlap can repeat one signal.`,
      );
    return `<div class="pw-reading"><div class="over">INTERPRETATION CHECKS</div>${parts.map((s) => `<p>${esc(s)}</p>`).join("")}
    ${t.context ? `<div class="pw-context">${esc(t.context)}</div>` : ""}
    ${/^\d{5}$/.test(t.map) ? `<a href="https://www.kegg.jp/pathway/map${t.map}" target="_blank" rel="noopener">Related KEGG map ${t.map} ↗</a>` : ""}
   </div>`;
  }
  function enrichment(r, rows) {
    return `<div class="pw-table"><table><thead><tr><th>Set</th><th>Matched</th><th>Hits / tested</th><th>ORA p</th><th>ORA q</th></tr></thead><tbody>${rows.map((t, i) => `<tr data-pick="${start + i}" class="${index === start + i ? "chosen" : ""}"><td>${esc(t.name)}</td><td>${t.size} / ${t.expected}</td><td>${t.hits} / ${t.tested}</td><td>${prob(t.ora)}</td><td>${prob(t.oraQ)}</td></tr>`).join("")}</tbody></table></div>
    <p class="pw-note">One-sided overrepresentation · ${r.hits} of ${r.tested} tested ${r.compound ? "compounds" : "features"} meet q &lt; ${r.alpha}. Blank tests require more coverage, both hits and non-hits, and a background outside the set. This comparison ignores direction. Correlated ions can inflate evidence.</p>`;
  }
  function results(r) {
    const t = r.results[index] || r.results[0],
      rows = r.results.slice(start, start + 12);
    const contrast =
      r.levels.length === 2 && r.method !== "Kruskal–Wallis"
        ? [...r.levels].reverse().join(" − ")
        : r.levels.join(" / ");
    const panel =
      tab === "Effects"
        ? forest(r, rows)
        : tab === "Group means"
          ? heatmap(r, rows)
          : enrichment(r, rows);
    const members = t.indices
      .map((i) => r.members[i])
      .sort((a, b) => (a.q ?? 2) - (b.q ?? 2));
    const desc =
      tab === "Effects"
        ? r.method === "Kruskal–Wallis"
          ? "Omnibus rank test. Larger H indicates stronger separation."
          : "Group difference and unadjusted 95% intervals. Mint is higher, apricot lower."
        : tab === "Group means"
          ? "Numbers are mean scores. Mint is above the unweighted row mean, apricot below. Color saturates at ±1.2."
          : "";
    return `<div id="pw-output">
    ${r.stale ? `<p class="pw-note warn">Study evidence has changed. This is a saved snapshot. Compare again to refresh membership.</p>` : ""}<div class="pw-runline"><b>${esc(kinds[r.kind])} · ${esc(r.method)} · ${esc(r.factor)} · ${esc(contrast)}</b>
    <span>${esc(r.source)} · ${esc(r.scale)} · n = ${r.counts.join(" / ")} · ${r.omitted} omitted · minimum ${r.minimum} · q &lt; ${r.alpha}</span></div>
    <div class="pw-metrics">${[
      [r.matched + " / " + r.mapping.length, "Eligible ions"],
      [r.members.length, r.compound ? "Distinct candidate IDs" : "Profiles"],
      [r.eligible + " / " + r.results.length, "Sets scored"],
      [
        r.results.filter((g) => g.q != null && g.q < r.alpha).length,
        "Sets below q cutoff",
      ],
    ]
      .map(([v, n]) => `<div><b>${v}</b>${n}</div>`)
      .join("")}</div>
    <div class="pw-board">
    <div>${card(
      "Set comparison",
      `<div class="pw-chart" id="pw-main">${panel}</div>
     <div class="pw-pager row"><button id="pw-prev" ${start ? "" : "disabled"}>${icon("left")}</button>${start + 1}–${start + rows.length} of ${r.results.length}<button id="pw-next" ${start + rows.length >= r.results.length ? "disabled" : ""}>${icon("right")}</button><span>Choose a row to inspect it</span></div>
     <p class="pw-note">${desc} Sets appear in score q order. Missing tests stay blank.</p>`,
      sel("pw-tab", ["Effects", "Group means", "Enrichment"], tab),
    )}
    ${card(
      "Member evidence",
      `<div class="pw-table"><table><thead><tr><th>Member</th><th>Ion IDs</th><th>${r.method === "Kruskal–Wallis" ? "H" : "Δ log₂"}</th><th>BH q</th></tr></thead><tbody>
    ${members
      .slice(0, 100)
      .map(
        (m) =>
          `<tr><td>${esc(m.name)}<div class="small">${esc(m.unit)} · ${esc(m.evidence)}</div></td><td>${m.keys.map((k, i) => `<button class="soft" data-key="${esc(k)}">#${esc(m.ids[i])}</button>`).join("")}</td><td>${fmt(m.H ?? m.delta)}</td><td>${prob(m.q)}</td></tr>`,
      )
      .join("")}</tbody></table></div>
    <p class="pw-note">${members.length > 100 ? "Showing the first 100 by q. " : ""}Member estimates use log₂(1 + area). Compound profiles combine duplicate ions by their median log area. Verify spectra and isomers.</p>
    ${t.absent.length ? `<details class="pw-note"><summary>${t.absent.length} unmatched IDs</summary>${esc(t.absent.join(", "))}</details>` : ""}`,
      `<button id="pw-block" ${t.size ? "" : "disabled"}>Edit as block</button><button id="pw-members">Members CSV</button>`,
    )}
    </div><div>${card(
      "Inspect",
      `<div class="pw-name">${esc(t.name)}</div>
     ${t.scores.length ? `<div class="pw-chart" id="pw-strip">${strip(r, t)}</div><p class="pw-note">One dot per sample. White ticks show means. ${r.pairs.length ? "Lines connect pairs." : ""}</p>` : ""}
      ${interpretation(r, t)}`,
      sel(
        "pw-set",
        r.results.map((g) => g.name),
        t.name,
      ),
    )}
      <div class="pw-foot">${r.compound ? "Panels represent selected candidate compounds." : "These groups count ion features."} Abundance patterns alone cannot establish pathway activation or flux. Check QC and confounding before interpreting any difference.</div></div></div>
      ${designWarning()}</div>`;
  }
  function pageView() {
    const r = fit();
    const head = pageTop(
      "Pathways",
      r
        ? `<button id="pw-audit">Mapping CSV</button><button id="pw-results">Sets CSV</button><button id="pw-scores">Scores CSV</button>`
        : "",
    );
    if (!aligned().length || !fields().length)
      return (
        head +
        wrap(
          empty(
            "Add areas and a group column",
            "Use Metadata to provide a complete group field with at least two levels.",
            btn("go-metadata", "metadata", "Metadata"),
          ),
        )
      );
    return (
      head +
      wrap(`<div id="pathways">${setup()}${r ? results(r) : intro()}</div>`)
    );
  }
  function download(name, rows) {
    if (!rows.length) return notify("There are no rows for this export.");
    const columns = [...new Set(rows.flatMap((r) => Object.keys(r)))];
    csv("pathways-" + name, [
      columns,
      ...rows.map((row) => columns.map((c) => row[c])),
    ]);
  }
  function bind() {
    if (!$("#pw-form")) return;
    const r = fit(),
      o = r?.settings || {},
      el = (id) => $("#pw-" + id),
      value = (id) => el(id).value;
    function groups() {
      const factor = value("factor"),
        levels = [
          ...new Set(
            sampleRows()
              .filter(isBiological)
              .map((s) => s[factor]),
          ),
        ].sort(byName);
      const selected = o.factor === factor ? o.levels : null;
      el("base").innerHTML = options(levels, selected?.[0] ?? levels[0]);
      el("other").innerHTML = options(levels, selected?.[1] ?? levels[1]);
    }
    function toggle() {
      const kind = value("kind"),
        method = value("method");
      el("f-k").hidden = !["tree", "som"].includes(kind);
      el("k").disabled = el("f-k").hidden;
      el("f-pair").hidden = method !== "Paired";
      el("f-base").hidden = el("f-other").hidden = method === "Kruskal–Wallis";
      el("custom").hidden = !["gmt", "ids"].includes(kind);
      el("pins-label").hidden = !["gmt", "panels"].includes(kind);
      el("hint").textContent = help[kind];
    }
    groups();
    toggle();
    el("kind").onchange = el("method").onchange = toggle;
    el("factor").onchange = groups;
    el("example").onclick = () => {
      el("gmt").value =
        value("kind") === "ids"
          ? "Aromatic ions\tDemo POS\t1042\t1079\t1116\nOther amino acids\tDemo POS\t1153\t1190"
          : "Aromatic pool\tExample\tC00078\tC00079\tC00082\nCarnitines\tExample\tC00318\tC02571";
      el("form").oninput();
    };
    el("file").onchange = async (e) => {
      const f = e.target.files[0];
      if (!f) return;
      if (f.size > 300000) return notify("Choose a GMT file below 300 kB.");
      try {
        el("gmt").value = await f.text();
        el("form").oninput();
      } catch (err) {
        fail(err);
      }
    };
    el("form").oninput = () => {
      if (r)
        el("error").textContent =
          "Settings changed. Compare again to update the results below.";
    };
    el("form").onsubmit = async (e) => {
      e.preventDefault();
      const kind = value("kind"),
        settings = {
          kind,
          method: value("method"),
          pair: value("pair"),
          factor: value("factor"),
          levels: [value("base"), value("other")],
          k: +value("k"),
          min: +value("min"),
          alpha: +value("alpha"),
          scale: value("scale"),
          pins: !el("pins-label").hidden && el("pins").checked,
          gmt: el("custom").hidden ? "" : value("gmt"),
        };
      if (kind === "blocks")
        settings.families = Object.fromEntries(
          aligned().map((f) => [f.key, family(f)]),
        );
      try {
        el("error").textContent = "";
        // Send only the active study inputs, never a previous set result or large
        // unrelated notebook, chromatogram or opposite polarity.
        const project = {
          samples: { [mode]: p.samples[mode] },
          features: Object.fromEntries(aligned().map((f) => [f.key, f])),
          processing: { [mode]: activeData() },
        };
        const result = await background(
          "pathways",
          { project, mode, settings },
          "Compare molecular sets",
        );
        (p.pathways ??= {})[mode] = result;
        reset();
        journal("Compared sets · " + kinds[kind] + " · " + settings.factor);
        await render();
      } catch (err) {
        if (el("error")) el("error").textContent = err.message;
        else fail(err);
      }
    };
    if (!r) return;
    function redraw() {
      const scroll = $("#pathways").closest(".page"),
        top = scroll.scrollTop;
      el("output").outerHTML = results(r);
      bindOutput();
      attachPlots();
      scroll.scrollTop = top;
    }
    function bindOutput() {
      el("tab").onchange = () => {
        tab = value("tab");
        redraw();
      };
      const choose = (i) => {
        index = i;
        start = Math.floor(i / 12) * 12;
        redraw();
      };
      el("set").onchange = () => choose(el("set").selectedIndex);
      el("prev").onclick = () => choose(start - 12);
      el("next").onclick = () => choose(start + 12);
      for (const node of $$("#pw-main [data-pick]"))
        node.onclick = () => choose(+node.dataset.pick);
      el("block").onclick = () => {
        const t = r.results[index];
        blocks.fromSet(
          t.indices.flatMap((i) => r.members[i].keys),
          t.name,
        );
      };
      el("members").onclick = () => {
        const t = r.results[index];
        download(
          "members",
          t.indices.map((i) => {
            const m = r.members[i];
            return {
              set: t.name,
              ...m,
              means: m.means.join(" | "),
              keys: m.keys.join(" | "),
              ids: m.ids.join(" | "),
              groups: r.levels.join(" | "),
            };
          }),
        );
      };
    }
    bindOutput();
    el("results").onclick = () =>
      download(
        "sets",
        r.results.map((t) => ({
          ...summary(t, r),
          units: t.indices.map((i) => r.members[i].unit).join(" | "),
          absent: t.absent.join(" | "),
        })),
      );
    el("scores").onclick = () =>
      download(
        "scores",
        r.results
          .filter((t) => t.scores.length)
          .flatMap((t) => sampleRowsFor(r, t)),
      );
    el("audit").onclick = () => download("audit", r.mapping);
  }
  return { page: pageView, bind, reset };
})();
