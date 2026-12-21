"use strict";
// A temporary comparison is invalidated on any edit. Only the two original
// modes are saved, so an old match can never silently follow a changed study.
sym.dual =
  "M2 5h4c6 0 6 14 12 14h4M2 19h4c6 0 6-14 12-14h4M19 2l3 3-3 3M19 16l3 3-3 3";
const dual = (() => {
  let result,
    settings = {},
    tab = "links",
    start = 0,
    search = "";
  const modes = ["POS", "NEG"],
    colors = ["#54e0c3", "#baa1ff"],
    limit = 80;
  const tabs = {
    links: "Shared candidates",
    changes: "Changes",
    ions: "Ion families",
    edges: "Grouping audit",
    panels: "Pathways",
    effects: "ASCA+",
    contrasts: "Contrasts",
  };
  const reset = () => {
    result = null;
    settings = {};
    tab = "links";
    start = 0;
    search = "";
  };
  const get = (id) => $("#du-" + id);
  const number = (x, n = 3) =>
    x == null
      ? "—"
      : Math.abs(x) > 0 && Math.abs(x) < 0.001
        ? x.toExponential(2)
        : fmt(x, n);
  const polData = (project, m) =>
    Object.values(project.features).some((f) => f.mode === m) ||
    Boolean(project.saved?.[m]);
  const columns = [
    "samples",
    "models",
    "processing",
    "areaColumns",
    "areaMapping",
    "sheets",
    "pca",
    "raw",
    "ions",
    "statistics",
    "insights",
    "matching",
    "matchSettings",
    "matchFiles",
    "pathways",
    "results",
    "saved",
    "profiles",
  ];
  async function merge(file, missing) {
    if (!file) return;
    const project = p;
    const other = JSON.parse(await file.text());
    if (
      p !== project ||
      other.version !== 1 ||
      !other.features ||
      !other.models ||
      !other.samples?.[missing] ||
      !Array.isArray(other.files) ||
      !Array.isArray(other.figures) ||
      !polData(other, missing)
    )
      throw Error("Choose a METIR study containing R" + missing + ".");
    if (
      other.demo ||
      other.raw?.[missing]?.simulated ||
      p.demo ||
      modes.some((m) => p.raw?.[m]?.simulated)
    )
      throw Error("Keep synthetic data separate from measured studies.");
    if (
      polData(p, missing) ||
      columns.some((k) => Object.keys(p[k]?.[missing] || {}).length) ||
      p.figures.some((f) => f.mode === missing)
    )
      throw Error(
        "That polarity already contains data. Use Import to add to it.",
      );
    const copy = structuredClone(project);
    for (const [k, f] of Object.entries(other.features))
      if (f.mode === missing) {
        if (k !== missing + "/" + f.id || k !== f.key || copy.features[k])
          throw Error("Check polarity and feature IDs in the second study.");
        copy.features[k] = f;
      }
    for (const k of columns)
      if (other[k]?.[missing] != null)
        (copy[k] ??= {})[missing] = other[k][missing];
    copy.files.push(...other.files.filter((row) => row.mode === missing));
    // Profile indices refer to the full figure array in the source study.
    // Rebase them after dropping the unrequested polarity and appending.
    const positions = new Map();
    other.figures.forEach((fig, i) => {
      if (fig.mode === missing) {
        positions.set(i, copy.figures.length);
        copy.figures.push(fig);
      }
    });
    if (copy.profiles?.[missing])
      copy.profiles[missing] = copy.profiles[missing]
        .filter((x) => positions.has(x.index))
        .map((x) => ({ ...x, index: positions.get(x.index) }));
    copy.title = String(p.title) + " + " + String(other.title);
    delete copy.history;
    await resetStudy(copy, null, "dual");
    journal("Combined studies into a new copy");
    notify("New combined study · source projects preserved");
  }
  function selectedPlots() {
    return p.figures.filter(
      (f) =>
        f.confirmed?.length === 1 &&
        p.features[f.mode + "/" + f.confirmed[0]]?.target &&
        f.image?.startsWith("data:image/"),
    );
  }
  function design() {
    const rows = modes.map((m) =>
      Object.values(p.samples[m] || {}).filter(
        (x) =>
          ![
            "blank",
            "qc",
            "exclude",
            String(p.processing?.[m]?.settings?.qcLabel || "QC").toLowerCase(),
          ].includes(String(x.sample_type || "").toLowerCase()),
      ),
    );
    const shared = Object.keys(rows[0][0] || {}).filter(
      (k) =>
        rows[1].length &&
        rows.every((a) => a.every((x) => String(x[k] ?? "").trim())),
    );
    const levels = (k) => {
      const b = new Set(rows[1].map((x) => String(x[k])));
      return [...new Set(rows[0].map((x) => String(x[k])))]
        .filter((x) => b.has(x))
        .sort();
    };
    const groups = shared.filter((k) => {
      const n = levels(k).length;
      return (
        n >= 2 &&
        n <= 24 &&
        rows.every((a) => new Set(a.map((x) => x[k])).size < a.length)
      );
    });
    return { shared, levels, groups };
  }
  function form() {
    const { shared, groups } = design(),
      o = settings;
    const field = (title, id, list, val) =>
      `<label>${title}${sel("du-" + id, list, val)}</label>`;
    const input = (title, id, defaultVal, low, high) =>
      `<label>${title}<input type="number" step="any" min="${low}" max="${high}" required id="du-${id}" value="${esc(o[id] ?? defaultVal)}"></label>`;
    const plots = selectedPlots();
    const common = (p.results?.POS?.groups || [])
      .filter(
        (g) =>
          !g.descriptive &&
          p.results?.NEG?.groups.some(
            (h) => !h.descriptive && h.name === g.name,
          ),
      )
      .map((g) => g.name);
    return `<form id="du-form">
    <div class="pw-controls">
    ${field("Match specimens by", "specimen", ["Exact sample name", ...shared], o.specimen)}
    ${field("Pathway contrast", "factor", ["Coverage only", ...groups], o.factor || (o.factor == null && groups.includes("Diet") ? "Diet" : "Coverage only"))}
    ${field("Reference", "base", [])}${field("Compare", "compare", [])}
    ${field("Test", "method", ["Welch", "Paired"], o.method)}
    ${field("Subject ID", "pair", shared, o.pair || "rat_id")}
    <button class="accent" type="submit" id="du-run">${icon("dual")}Combine modes</button></div>
    ${common.length ? `<div class="pw-controls">${field("Changes · saved ASCA+ source contrast", "contrast", ["Use active matrix", ...common], o.contrast)}</div>` : ""}
    ${plots.length ? `<label class="du-private">Include selected notebook images and review notes in the report · up to 8 ${sel("du-plots", ["No images or notes", "All selected", ...new Set(plots.map((f) => f.term).filter(Boolean))], o.plotFilter)}</label>` : ""}
    <details id="du-tune"><summary>Match tolerances, adducts &amp; custom pathways</summary>
    <div class="pw-controls">${input("Mass · ppm", "ppm", 5, 0.001, 100)}${input("RT window · min", "rt", 0.1, 0.001, 5)}${input("RNEG − RPOS · min", "shift", 0, -30, 30)}${input("Minimum ρ", "minimum", 0.5, -1, 1)}
    ${field("Unknown adducts", "forms", ["All eight forms", "Proton only"], o.wide === false ? "Proton only" : "All eight forms")}</div>
    <p>Use a measured RNEG time offset for comparable LC gradients. Each specimen ID must be unique within its mode. Duplicate labels are omitted. Spearman ρ screens pairs with at least six positive shared observations and varying ranks. A dash means unavailable.</p>
    <label>Optional KEGG GMT · paste one tab-separated panel per line<textarea id="du-gmt" placeholder="Panel name　Description　C00078　C00079">${esc(o.gmt || "")}</textarea></label>
    </details>${p.demo && !p.dualExample && !dirty ? `<button type="button" class="ghost" id="du-example">${icon("fit")}Try simulated ion families and shared pathways</button>` : ""}<p role="alert" id="du-error"></p></form>`;
  }
  function summary(r) {
    const cards = [
      [
        new Set(r.links.filter((x) => x.status === "Key").map((x) => x.key))
          .size,
        "Shared structure keys",
      ],
      [
        r.links.filter((x) => x.status === "Mass + RT").length,
        "Mass + RT hypotheses",
      ],
      [r.edges.filter((x) => x.status === "Grouped").length, "Grouped ions"],
      [r.matchedSamples, "Matched specimens"],
      [r.panels.filter((x) => x.used >= 2).length, "Scored panels"],
    ];
    return `<div class="du-summary">${cards.map(([n, t]) => `<div><b>${n}</b>${t}</div>`).join("")}</div>
    <div class="du-meta">${modes
      .map((m) => {
        const c = r.coverage[m];
        return `<span><b>R${m}</b> · ${c.coordinates} / ${c.total} with m/z + RT · ${c.keys} keys · ${c.skipped} held out · ${c.processed ? "processed" : "original"}</span>`;
      })
      .join("")}</div>
    ${r.warnings.map((x) => `<p class="du-warn">${esc(x)}</p>`).join("")}`;
  }
  function chart(r) {
    // All coordinates are screen-space only. Plot export receives the full
    // unrounded rows used for these marks, including units and coverage.
    if (tab === "changes" && r.changes.length) {
      const rows = r.changes.slice(0, 14),
        max = Math.max(
          0.01,
          ...rows.flatMap((s) => modes.map((m) => Math.abs(s[m + "delta"]))),
        );
      let b = line(565, 14, 565, rows.length * 32 + 18);
      rows.forEach((s, i) => {
        const y = 30 + 32 * i;
        b += label(
          10,
          y + 3,
          (s.name || s.code || s.pos).slice(0, 28),
          "start",
          "#d7e1ed",
        );
        modes.forEach((m, j) => {
          const dx = (s[m + "delta"] * 255) / max,
            v = y + 10 * j - 5;
          b +=
            line(565, v, 565 + dx, v, colors[j], 'stroke-width="3"') +
            circle(565 + dx, v, 4, colors[j]) +
            label(
              565 + dx + (dx >= 0 ? 9 : -9),
              v + 4,
              number(s[m + "delta"], 2),
              dx >= 0 ? "start" : "end",
              colors[j],
            );
        });
      });
      return card(
        r.settings.contrast
          ? "Saved log₂ fold changes"
          : "Δ log₂(1 + area) · linked candidates",
        svg(
          925,
          rows.length * 32 + 44,
          b +
            label(15, rows.length * 32 + 29, "RPOS", "start", colors[0]) +
            label(68, rows.length * 32 + 29, "RNEG", "start", colors[1]),
          "Direction across polarities",
          rows,
        ),
        legend(),
      );
    }
    if (tab === "effects" && r.effects.length) {
      const rows = r.effects.slice(0, 18).map((s) => ({
        effect: s.name,
        POS: s.POS?.Adjusted_SS_percent,
        NEG: s.NEG?.Adjusted_SS_percent,
        POS_order: s.POS?.Adjusted_SS_percent_with_order,
        NEG_order: s.NEG?.Adjusted_SS_percent_with_order,
      }));
      const max = Math.max(
        1,
        ...rows.flatMap((x) => [
          x.POS || 0,
          x.NEG || 0,
          x.POS_order || 0,
          x.NEG_order || 0,
        ]),
      );
      let b =
        label(246, 14, "RPOS", "start", colors[0]) +
        label(578, 14, "RNEG", "start", colors[1]);
      rows.forEach((s, i) => {
        const y = 30 + 36 * i;
        b += label(8, y + 5, s.effect.slice(0, 30), "start", "#cbd9e8");
        modes.forEach((m, j) => {
          if (s[m] == null) return;
          const x = 246 + 332 * j;
          b +=
            line(x, y, x + 205, y) +
            circle(
              x + (205 * s[m]) / max,
              y,
              5,
              "#111a28",
              `stroke="${colors[j]}" stroke-width="2"`,
            );
          if (s[m + "_order"] != null)
            b +=
              line(
                x + (205 * s[m]) / max,
                y,
                x + (205 * s[m + "_order"]) / max,
                y,
                colors[j],
              ) + circle(x + (205 * s[m + "_order"]) / max, y, 4, colors[j]);
          b += label(
            x + 221,
            y + 4,
            number(s[m], 2) + " → " + number(s[m + "_order"], 2),
            "start",
            colors[j],
          );
        });
      });
      return card(
        "Adjusted SS (%) · initial ○ → with injection order ●",
        svg(928, rows.length * 36 + 22, b, "ASCA+ sensitivity to order", rows),
        legend(),
      );
    }
    if (tab === "panels") {
      const rows = r.panels.filter((x) => x.pos || x.neg).slice(0, 12);
      if (!rows.length) return "";
      const scale = Math.max(
        0.1,
        ...rows.flatMap((s) =>
          modes.flatMap((m) =>
            ["low", "high", "delta"].map((k) => Math.abs(s[m + k] || 0)),
          ),
        ),
      );
      let b =
        label(12, 21, "Panel", "start") +
        label(250, 21, "Candidates / catalog", "start") +
        label(546, 21, "Shared") +
        label(758, 21, "Δ score · 95% CI");
      rows.forEach((s, i) => {
        const y = 49 + i * 36;
        b +=
          label(12, y + 4, s.name.slice(0, 31), "start", "#d7e1ed") +
          label(546, y + 4, s.shared) +
          line(758, y - 16, 758, y + 16);
        modes.forEach((m, j) => {
          const n = s[m.toLowerCase()],
            v = y - 5 + j * 11,
            x = (k) => 758 + (124 * s[m + k]) / scale;
          b +=
            line(253, v, 431, v, "#243249", 'stroke-width="6"') +
            line(
              253,
              v,
              253 + (178 * n) / s.expected,
              v,
              colors[j],
              'stroke-width="6"',
            ) +
            label(447, v + 4, n + "/" + s.expected, "start", colors[j], 11);
          if (s[m + "low"] != null)
            b +=
              line(x("low"), v, x("high"), v, colors[j], 'stroke-width="2"') +
              circle(x("delta"), v, 4, colors[j]);
        });
        if (!s.used) b += label(758, y + 4, "Coverage only");
        else if (s.POSlow == null && s.NEGlow == null)
          b += label(758, y + 4, "Untestable");
      });
      const bottom = rows.length * 36 + 47;
      for (const tick of [-1, 0, 1])
        b += label(758 + tick * 124, bottom, number(tick * scale, 2));
      b +=
        label(14, bottom, "RPOS", "start", colors[0]) +
        label(66, bottom, "RNEG", "start", colors[1]);
      return card(
        "Panel coverage & common-compound effects",
        svg(
          925,
          bottom + 11,
          b,
          "Shared panel coverage and score differences",
          rows,
        ),
        legend(),
      );
    }
    if (tab !== "links") return "";
    const rows = r.links.filter((x) => x.dt != null && x.ppm != null),
      { ppm, rt } = r.settings;
    if (!rows.length) return "";
    const xMax =
        Math.max(ppm, ...rows.slice(0, 5000).map((x) => Math.abs(x.ppm))) *
        1.12,
      yMax =
        Math.max(rt, ...rows.slice(0, 5000).map((x) => Math.abs(x.dt))) * 1.12;
    const x = (v) => 450 + (355 * v) / xMax,
      y = (v) => 126 - (87 * v) / yMax;
    let b =
      `<rect x="${x(-ppm)}" y="${y(rt)}" width="${x(ppm) - x(-ppm)}" height="${y(-rt) - y(rt)}" rx="6" stroke="#34736d" stroke-dasharray="4 4" fill="#153539"/>` +
      line(64, 126, 836, 126) +
      line(450, 20, 450, 226);
    for (const v of [-1, 0, 1])
      b +=
        label(x(v * ppm), 244, number(v * ppm, 2)) +
        label(59, y(v * rt) + 4, number(v * rt, 3), "end");
    b +=
      label(450, 263, "Neutral mass error · ppm") +
      label(14, 15, "Δ RT · min", "start");
    rows.slice(0, 5000).forEach((s, i) => {
      const c = {
        Key: colors[0],
        "Mass + RT": colors[1],
        Ambiguous: "#ffc46c",
        Conflict: "#ff8499",
      }[s.status];
      b += `<g><title>${esc(s.pos + " ↔ " + s.neg + " · " + s.name + " · " + s.status)}</title>${circle(x(s.ppm), y(s.dt), rows.length > 100 ? 3 : 6, c, 'opacity=".85"')}</g>`;
      if (rows.length <= 5)
        b += label(
          x(s.ppm) + 10,
          y(s.dt) - 10,
          (s.name || s.pos).slice(0, 20),
          x(s.ppm) > 690 ? "end" : "start",
          c,
          12,
        );
    });
    return card(
      "Mass and RT agreement" + (rows.length > 5000 ? " · first 5,000" : ""),
      svg(900, 270, b, "RNEG minus RPOS residuals", rows.slice(0, 5000)),
      `<div class="row wrap">${dot(colors[0], "Key")}${dot(colors[1], "Mass + RT")}${dot("#ffc46c", "Ambiguous")}${dot("#ff8499", "Conflict")}</div>`,
    );
  }
  const legend = () =>
    `<div class="row">${dot(colors[0], "RPOS")}${dot(colors[1], "RNEG")}</div>`;
  const flat = (x) =>
    x.map(({ name, POS, NEG }) =>
      Object.fromEntries([
        ["name", name],
        ...[POS, NEG].flatMap((a, i) =>
          Object.entries(a || {}).map(([k, v]) => [modes[i] + "_" + k, v]),
        ),
      ]),
    );
  const data = () =>
    ["effects", "contrasts"].includes(tab) ? flat(result[tab]) : result[tab];
  function download(rows) {
    if (!rows.length) return notify("No rows to export.");
    const keys = Array.from(new Set(rows.flatMap((r) => Object.keys(r))));
    save(
      "METIR-RPOS-RNEG-" + tab + ".csv",
      csvText([keys, ...rows.map((r) => keys.map((k) => r[k]))]),
      "text/csv",
    );
  }
  const ion = (k) =>
    `<button class="ghost" data-du-ion="${esc(k)}">${esc(k)}</button>`;
  function showPanel(name) {
    const panel = result.panels.find((x) => x.name === name);
    const members = new Set(
      (panel.posCodes + " " + panel.negCodes).split(" ").filter(Boolean),
    );
    const profiles = new Map();
    for (const f of result.ions) {
      if (!members.has(f.code)) continue;
      if (!profiles.has(f.code))
        profiles.set(f.code, { name: f.name || f.code, POS: [], NEG: [] });
      profiles.get(f.code)[f.mode].push(f.id);
    }
    const scored = panel.usedCodes.split(" "),
      common = panel.codes.split(" ");
    const body = [...profiles]
      .map(
        ([id, f]) =>
          `<tr><td>${esc(f.name)}</td><td>${esc(id)}</td>${modes.map((m) => `<td>${f[m].map(ion).join(" ") || "—"}</td>`).join("")}<td>${scored.includes(id) ? "Scored" : common.includes(id) ? "Shared" : "Coverage only"}</td></tr>`,
      )
      .join("");
    const el = get("members");
    el.innerHTML = `<div class="row"><h3>${esc(name)}</h3><b class="space"></b><button class="ghost" id="du-hide">Close</button></div><p>${esc(panel.context)}</p>${body ? `<div class="du-scroll"><table><thead><tr><th>Candidate</th><th>KEGG</th><th>RPOS</th><th>RNEG</th><th>Evidence</th></tr></thead><tbody>${body}</tbody></table></div>` : "No candidate from this panel was mapped."}`;
    el.hidden = false;
    get("hide").onclick = () => {
      el.hidden = true;
    };
    el.scrollIntoView({ block: "nearest" });
  }
  function table() {
    const r = result,
      all = data(),
      rows = search
        ? all.filter((x) =>
            Object.values(x)
              .join(" ")
              .toLowerCase()
              .includes(search.toLowerCase()),
          )
        : all;
    const spec = {
      links: [
        "status",
        "name",
        "pos",
        "neg",
        "posForm",
        "negForm",
        "mass",
        "ppm",
        "dt",
        "n",
        "rho",
        "reason",
        "key",
        "POSlog2Delta",
        "NEGlog2Delta",
        "POSq",
        "NEGq",
      ],
      changes: [
        "name",
        "pos",
        "neg",
        "pattern",
        "POSdelta",
        "NEGdelta",
        "POSq",
        "NEGq",
        "bothBH",
        ...(r.settings.contrast
          ? ["POSorder", "NEGorder", "POSorderQ", "NEGorderQ", "stable"]
          : []),
        "code",
        "key",
      ],
      ions: [
        "root",
        "id",
        "role",
        "adduct",
        "name",
        "mz",
        "rt",
        "ppm",
        "dt",
        "n",
        "rho",
        "reason",
        "code",
        "key",
      ],
      edges: [
        "parent",
        "child",
        "status",
        "role",
        "adduct",
        "ppm",
        "dt",
        "n",
        "rho",
      ],
      panels: [
        "name",
        "pattern",
        "pos",
        "neg",
        "shared",
        "used",
        "POSdelta",
        "POSq",
        "NEGdelta",
        "NEGq",
        "usedCodes",
        "context",
      ],
    };
    const cols = spec[tab] || Object.keys(rows[0] || {});
    const names = {
      rho: "ρ",
      n: "Pairs",
      dt: "Δ min",
      ppm: "ppm",
      pos: "RPOS",
      neg: "RNEG",
      posForm: "RPOS form",
      negForm: "RNEG form",
      key: "InChIKey",
      used: "Scored",
      usedCodes: "Scored KEGG IDs",
      mass: "Neutral Da",
      POSdelta: "Δ RPOS",
      NEGdelta: "Δ RNEG",
      POSq: "q RPOS",
      NEGq: "q RNEG",
      POSlog2Delta: "Δ log₂ RPOS",
      NEGlog2Delta: "Δ log₂ RNEG",
    };
    const cell = (x, k) =>
      tab === "panels" && k === "name"
        ? `<button class="ghost" data-du-panel="${esc(x)}">${esc(x)}</button>`
        : ["parent", "child", "root", "id", "pos", "neg"].includes(k) &&
            tab !== "panels"
          ? ion(x)
          : Number.isInteger(x) && !["rho", "dt", "ppm"].includes(k)
            ? String(x)
            : typeof x === "number"
              ? number(x, k === "mass" || k === "mz" ? 5 : 3)
              : esc(x ?? "—");
    return (
      `<div class="du-pager">${rows.length ? `${start + 1}–${Math.min(start + limit, rows.length)} of ${rows.length}` : "0 rows"}<button id="du-prev" ${start ? "" : "disabled"}>Previous</button><button id="du-next" ${start + limit < rows.length ? "" : "disabled"}>Next</button></div>` +
      (rows.length
        ? `<div class="du-scroll"><table><thead><tr>${cols.map((c) => `<th>${esc(names[c] || c.replaceAll("_", " "))}</th>`).join("")}</tr></thead><tbody>${rows
            .slice(start, start + limit)
            .map(
              (x) =>
                `<tr>${cols.map((c) => `<td class="${["context", "reason", "name", "key"].includes(c) ? "du-long" : "du-value"}">${cell(x[c], c)}</td>`).join("")}</tr>`,
            )
            .join("")}</tbody></table></div>`
        : `<div class="pad">${search ? "No matching rows." : tab === "links" ? "No qualifying pairs. Check LC compatibility, signed adducts and the number of rows with both m/z and RT. Review Ion families or the saved ASCA+ summaries." : "No records in this view."}</div>`)
    );
  }

  function output() {
    const r = result,
      o = r.settings;
    const contrast = o.factor
      ? `${esc(o.factor)} · ${esc(o.levels[1])} − ${esc(o.levels[0])} · ${esc(o.method)} ${r.counts.length ? `· RPOS n = ${r.counts[0].join(" / ")} · RNEG n = ${r.counts[1].join(" / ")}` : ""}`
      : "Coverage only";
    const hint = {
      links:
        "A shared full InChIKey is a candidate. The shaded box marks the selected tolerances. An annotation can come from just one mode. Click an ion ID to inspect it. " +
        contrast,
      changes:
        (o.contrast
          ? "Saved log₂FC · " +
            esc(o.contrast) +
            ". Stable requires q < 0.05 in all four fits and unchanged signs within each mode."
          : contrast +
            ". Differences in log₂(1 + area) are tested among matched KEGG compounds.") +
        " Both BH means q < 0.05 per mode. Direction is assessed separately.",
      ions: "Each original feature stays in the study. A family shares one root ID. Look for Parent, Adduct or ¹³C. The Grouping audit explains each decision.",
      edges:
        "Only unambiguous groups are accepted. M+2 requires a matching M+1. A blank ρ means too few positive pairs or constant ranks.",
      panels:
        contrast +
        ". Click a panel to see its candidate ions. Coverage counts unique KEGG compounds. Tests need ≥2 shared, complete compounds. Δ is a difference of mean standardized log₂(1 + area) scores. BH is applied within each mode. Check interval estimates and biology before inferring a mechanism.",
      effects:
        "Saved adjusted sums of squares in percent. Compare the ranking correlation after accounting for injection order. Missing tests are shown as dashes.",
      contrasts:
        "Counts are feature-level summaries from the saved notebooks. Individual contrasts may overlap.",
    };
    return (
      summary(r) +
      `<div id="du-tabs">${Object.entries(tabs)
        .filter(
          ([k]) =>
            !["effects", "contrasts", "changes"].includes(k) || r[k].length,
        )
        .map(
          ([k, v]) =>
            `<button data-du-tab="${k}" class="${k === tab ? "soft" : "ghost"}">${v}</button>`,
        )
        .join("")}</div>
    ${chart(r)}<section class="du-records"><p>${hint[tab]}</p>
    <div class="row wrap"><input type="search" id="du-search" aria-label="Filter results" value="${esc(search)}" placeholder="Find a molecule, ion or status…"><b class="space"></b><button id="du-csv">${icon("download")}All rows · CSV</button></div>
    <div id="du-members" hidden></div><div id="du-table">${table()}</div></section>`
    );
  }
  function pageView() {
    const missing = modes.filter((m) => !polData(p, m));
    const top = `<div class="top row"><h1>Combine</h1><span class="tag">RPOS + RNEG</span><b class="space"></b>${result ? `<button id="du-report" class="accent">${icon("download")}French report · HTML</button>` : ""}</div>`;
    if (missing.length)
      return (
        top +
        wrap(
          `<div id="du-start">${empty("Bring both modes into one study", "Add " + missing.map((m) => "R" + m).join(" and ") + " using Import. Keep the same LC method and assign the correct polarity. If you have two separate projects, open one first and choose the other here.", btn("import", "plus", "Import") + (missing.length === 1 ? `<button id="du-merge">Add R${missing[0]} from .metir to a new copy</button><input id="du-file" type="file" accept=".metir" hidden>` : ""))}</div>`,
        )
      );
    return (
      top +
      wrap(
        `<div id="dual">${form()}<div id="du-out">${result ? output() : `<section class="du-intro"><div class="du-art">${icon("dual", 68)}</div><div><h2>One study, two views of the chemistry</h2><p>Review common structures, adducts and isotope families without merging raw areas. Use a shared group column to compare biological pathways or start with coverage alone.</p><p>Save an illustrated report in French. Open it offline and choose Print → Save as PDF.</p></div></section>`}</div></div>`,
      )
    );
  }
  function bind() {
    if (get("merge")) {
      const missing = modes.find((m) => !polData(p, m));
      get("merge").onclick = () => get("file").click();
      get("file").onchange = (e) =>
        merge(e.target.files[0], missing).catch(fail);
    }
    if (!get("form")) return;
    if (get("example"))
      get("example").onclick = async () => {
        try {
          const previous = p;
          const example = await api("demo", { dual: true });
          if (previous !== p || dirty || page !== "dual") return;
          await resetStudy(example, null, "dual");
          get("form").requestSubmit();
        } catch (err) {
          fail(err);
        }
      };
    const { levels } = design();
    function update() {
      const factor = get("factor").value,
        off = factor === "Coverage only",
        a = off ? [] : levels(factor);
      get("base").innerHTML = options(a, settings.levels?.[0] || a[0]);
      get("compare").innerHTML = options(a, settings.levels?.[1] || a[1]);
      for (const id of ["base", "compare", "method"]) get(id).disabled = off;
      get("pair").disabled = off || get("method").value !== "Paired";
    }
    get("factor").onchange = update;
    get("method").onchange = () => {
      get("pair").disabled = get("method").value !== "Paired";
    };
    update();
    get("form").oninput = () => {
      if (result) {
        get("out").hidden = true;
        get("report").hidden = true;
        get("error").textContent =
          "Settings changed. Combine modes again to update the report.";
      }
    };
    get("form").onsubmit = async (e) => {
      e.preventDefault();
      try {
        get("error").textContent = "";
        const opts = Object.fromEntries(
          ["ppm", "rt", "shift", "minimum"].map((k) => [k, +get(k).value]),
        );
        Object.assign(opts, {
          contrast:
            get("contrast")?.selectedIndex > 0 ? get("contrast").value : "",
          plotFilter: get("plots")?.value || "No images or notes",
          wide: get("forms").selectedIndex === 0,
          specimen: get("specimen").selectedIndex ? get("specimen").value : "",
          factor: get("factor").selectedIndex ? get("factor").value : "",
          levels: [get("base").value, get("compare").value],
          method: get("method").value,
          pair: get("pair").value,
          gmt: get("gmt").value,
        });
        // Send only requested figures, never the entire notebook archive.
        const figures =
          opts.plotFilter === "No images or notes"
            ? []
            : selectedPlots()
                .filter(
                  (f) =>
                    opts.plotFilter === "All selected" ||
                    opts.plotFilter === f.term,
                )
                .slice(0, 8)
                .map((f) => {
                  const ion = p.features[f.mode + "/" + f.confirmed[0]];
                  return {
                    key: ion.key,
                    image: f.image,
                    title: f.title,
                    term: f.term,
                    caption: f.caption,
                    notes: ion.notes,
                  };
                });
        const { title, demo, samples, processing, saved } = p;
        const features = Object.fromEntries(
          Object.entries(p.features).map(([k, f]) => [
            k,
            Object.fromEntries(
              [
                "id",
                "mode",
                "key",
                "mz",
                "rt",
                "areas",
                "candidates",
                "ranking",
                "choice",
                "status",
                "aligned",
                "annotation",
                "reference",
                "matchPreview",
              ].map((x) => [x, f[x]]),
            ),
          ]),
        );
        const results = Object.fromEntries(
          modes.map((m) => [
            m,
            {
              groups: (p.results?.[m]?.groups || []).filter(
                (g) => g.name === opts.contrast,
              ),
            },
          ]),
        );
        const project = {
          title,
          demo,
          samples,
          features,
          processing,
          saved,
          figures,
          results,
        };
        const response = await background(
          "dual",
          { project, mode, settings: opts },
          "Matching ion families",
        );
        settings = opts;
        result = response;
        tab =
          !result.links.length && result.effects.length ? "effects" : "links";
        start = 0;
        search = "";
        await render();
      } catch (err) {
        if (get("error")) get("error").textContent = err.message;
        else fail(err);
      }
    };
    if (!result) return;
    get("report").onclick = () =>
      save("METIR-RPOS-RNEG.html", result.report, "text/html;charset=utf-8");
    function refresh() {
      get("table").innerHTML = table();
      get("prev").onclick = () => {
        start = Math.max(0, start - limit);
        refresh();
      };
      get("next").onclick = () => {
        start += limit;
        refresh();
      };
    }
    function bindOutput() {
      for (const el of $$("[data-du-tab]"))
        el.onclick = () => {
          tab = el.dataset.duTab;
          start = 0;
          search = "";
          get("out").innerHTML = output();
          bindOutput();
          attachPlots();
        };
      get("search").oninput = (e) => {
        search = e.target.value;
        start = 0;
        refresh();
      };
      get("csv").onclick = () => download(data());
      get("out").onclick = async (e) => {
        const panel = e.target.closest("[data-du-panel]")?.dataset.duPanel;
        if (panel) return showPanel(panel);
        const k = e.target.closest("[data-du-ion]")?.dataset.duIon;
        if (!k || !p.features[k]) return;
        if (p.features[k].mode !== mode)
          await act("mode-" + p.features[k].mode);
        clearFilters();
        term = "";
        selected = k;
        page = "explore";
        await render();
      };
      refresh();
    }
    bindOutput();
  }
  return {
    page: pageView,
    bind,
    reset,
    invalidate: () => {
      result = null;
    },
  };
})();
