"use strict";
const $ = (q) => document.querySelector(q),
  $$ = (q) => [...document.querySelectorAll(q)];
const esc = (v) =>
  String(v ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
const fmt = (n, d = 2) =>
  n == null || !Number.isFinite(+n) ? "—" : Number(n).toFixed(d);
const val = (v, n = 1) => (v == null ? "—" : fmt(v, n) + "%");
const colors = [
  "#54e0c3",
  "#a995ff",
  "#61aeff",
  "#f9bd70",
  "#f788a8",
  "#5ad3ed",
  "#c7df79",
  "#ee91e2",
];
const ink = "#d7e3f2",
  muted = "#92a5bf",
  grid = "#263349",
  white = "#f7fcff";
const sym = {
  mzmine: "M2 19h20M3 16h3l2-7 2 7h3l3-14 2 14h3",
  results: "M3 19h18 M4 15l4-7 5 5 6-10 M12 18v-3 M19 18V9",
  explore: "M3 3v18h18 M7 14l4-5 4 3 6-8 M7 18v-1m5 1v-5m5 5v-2",
  asca: "M3 18h18 M6 14V9m6 5V4m6 10V7",
  classes: "M10 3a9 9 0 1 0 11 11H10z M14 2v8h8a9 9 0 0 0-8-8",
  figures: "M4 3h16v18H4z M7 7h10 M7 11h4m-4 6 3-3 3 2 4-5",
  transfer: "M2 7h19l-4-4M2 17h19M6 13l-4 4 4 4",
  files: "M3 6a2 2 0 0 1 2-2h5l2 3h8a1 1 0 0 1 1 1v11H3z",
  help: "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0 M9 9a3 3 0 1 1 5 2l-2 2v1m0 3v.2",
  plus: "M12 5v14M5 12h14",
  export: "M12 16V3m-5 5 5-5 5 5 M4 14v6h16v-6",
  download: "M12 3v13m-5-5 5 5 5-5M4 17v4h16v-4",
  save: "M4 3h13l4 4v14H3V3z M8 3v6h8V3M7 21v-8h10v8",
  left: "M15 5l-7 7 7 7",
  right: "M9 5l7 7-7 7",
  search: "M18 10a7.5 7.5 0 1 1-15 0 7.5 7.5 0 1 1 15 0 M16 16l5 5",
  close: "M6 6l12 12M6 18 18 6",
  check: "M4 12l5 5L20 6",
  target:
    "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M16 12a4 4 0 1 1-8 0 4 4 0 1 1 8 0",
  arrow: "M5 12h14m-6-6 6 6-6 6",
  fit: "M4 4v16h16M8 16l4-6 3 3 5-9",
  settings: "M4 7h6m4 0h6M4 17h11m4 0h1M10 5h4v4h-4zM15 15h4v4h-4z",
  more: "M5 12h.2M12 12h.2M19 12h.2",
  map: "M3 3v18h18 M8 14h.1M16 8h.1M13 11h.1M9 7h.1M17 16h.1",
};
const icon = (name, size = 17) =>
  `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round"><path d="${sym[name]}"/></svg>`;
const dot = (color, txt) =>
  `<span class="legend"><i style="background:${color}"></i>${esc(txt)}</span>`;
const action = (a, txt, cls = "", title = "") =>
  `<button data-act="${a}" class="${cls}" title="${esc(title)}">${txt}</button>`;
const pick = (data, key) => data?.[key];
const circle = (x, y, r, color, attr = "") =>
  `<circle cx="${x}" cy="${y}" r="${r}" fill="${color}" ${attr}/>`;
const line = (x, y, u, v, c = grid, attr = "") =>
  `<line x1="${x}" y1="${y}" x2="${u}" y2="${v}" stroke="${c}" ${attr}/>`;
const label = (
  x,
  y,
  t,
  align = "middle",
  color = muted,
  size = 12,
  attr = "",
) =>
  `<text x="${x}" y="${y}" text-anchor="${align}" fill="${color}" font-size="${size}" ${attr}>${esc(t)}</text>`;
const svg = (w, h, body, desc, records) =>
  `<svg ${plotSource(records)} xmlns="http://www.w3.org/2000/svg" aria-label="${esc(desc)}" role="img" width="100%" viewBox="0 0 ${w} ${h}" font-family="Inter,Segoe UI,Arial,sans-serif"><title>${esc(desc)}</title>${body}</svg>`;
function ticks(min, max, n = 6) {
  const step = Math.max((max - min) / n, 1e-10),
    scale = 10 ** Math.floor(Math.log10(step));
  const d = [1, 2, 2.5, 5, 10].find((i) => i * scale >= step) * scale;
  const lo = Math.floor(min / d) * d,
    hi = Math.ceil(max / d) * d || d;
  return Array.from(
    { length: Math.min(25, 1 + Math.round((hi - lo) / d)) },
    (_, i) => +(lo + d * i).toPrecision(8),
  );
}
const mean = (a) => a.reduce((s, n) => s + n, 0) / a.length;
const short = (v) =>
  Math.abs(v) >= 1e6
    ? +(v / 1e6).toFixed(2) + "M"
    : Math.abs(v) >= 1e3
      ? +(v / 1e3).toFixed(2) + "k"
      : +v.toPrecision(4);
const byName = (a, b) => a.localeCompare(b, undefined, { numeric: true });
const crop = (s, k) => (s.length > k ? s.slice(0, k - 1) + "…" : s);
function cloud(data, selected, type, w, h) {
  const load = type === "loading",
    xx = (f) => (load ? f.effects[term]?.loading : f.rt),
    yy = (f) => f.mz;
  const points = data.filter((f) => xx(f) != null && yy(f) != null);
  if (!points.length)
    return empty(
      load ? "No numeric loadings" : "No aligned coordinates",
      "Import an MZmine table with m/z and RT. The loading view also requires numeric ASCA loadings.",
    );
  const L = 68,
    R = w - 26,
    T = 20,
    B = h - 51;
  const xt = ticks(
    Math.min(0, ...points.map(xx)),
    Math.max(0.001, ...points.map(xx)),
    Math.round(w / 112),
  );
  const yt = ticks(
    Math.min(...points.map(yy)) * 0.94,
    Math.max(...points.map(yy)) * 1.02,
    6,
  );
  const x = (v) => L + ((R - L) * (v - xt[0])) / (xt.at(-1) - xt[0]),
    y = (v) => B - ((B - T) * (v - yt[0])) / (yt.at(-1) - yt[0]);
  let body = xt
    .map(
      (t) =>
        line(x(t), T, x(t), B, t === 0 && load ? muted : grid) +
        label(x(t), B + 19, short(t)),
    )
    .join("");
  body += yt
    .map(
      (t) => line(L, y(t), R, y(t)) + label(L - 10, y(t) + 4, short(t), "end"),
    )
    .join("");
  body += label(
    (L + R) / 2,
    h - 7,
    load ? "Signed loading  ·  PC1" : "Retention time (min)",
    "middle",
    ink,
    12,
  );
  body += label(
    16,
    (T + B) / 2,
    "m/z",
    "middle",
    ink,
    13,
    `transform="rotate(-90 16 ${(T + B) / 2})"`,
  );
  let sel = "";
  const pinned = [],
    reserved = [];
  const max = Math.max(...points.map(importance), 1e-12);
  for (const f of points) {
    const u = x(xx(f)),
      v = y(yy(f)),
      is = f.key === selected;
    const named = f.reference || compound(f);
    const c = named ? colors[0] : family(f) ? colors[1] : "#7290b7";
    const r = 3 + 5 * Math.sqrt(importance(f) / max);
    const desc = `${featureLegend(f)} · m/z ${fmt(f.mz, 5)} · ${fmt(f.rt)} min`;
    let mark = `<g data-key="${esc(f.key)}"><title>${esc(desc)}</title>${circle(u, v, r, c, `fill-opacity="${is ? 1 : named ? 0.92 : 0.76}" stroke="${c}" stroke-width="0.8"`)}</g>`;
    if (is) {
      const fit = fitFeatureText(f, 23, 12, Math.max(R - u, u - L) - 42);
      const t = fit.text,
        tw = fit.width + 24;
      const dx = u > R - tw - 18 ? -1 : 1,
        dy = v < T + 46 ? 1 : -1;
      const start = u + 18 * dx - (dx < 0 ? tw : 0);
      reserved.push([start, v + 24 * dy - 13, start + tw, v + 24 * dy + 13]);
      reserved.push([u - r - 7, v - r - 7, u + r + 7, v + r + 7]);
      sel =
        line(u, v, u, B, c, 'stroke-dasharray="3 4" opacity=".55"') +
        line(L, v, u, v, c, 'stroke-dasharray="3 4" opacity=".55"') +
        circle(u, v, r + 7, c, 'opacity=".13"') +
        circle(u, v, r + 4, "none", `stroke="${white}" stroke-width="1.5"`) +
        mark +
        `<g pointer-events="none">${line(u + 8 * dx, v + 8 * dy, u + 20 * dx, v + 20 * dy, c)}<rect x="${u + 18 * dx - (dx < 0 ? tw : 0)}" y="${v + 24 * dy - 13}" width="${tw}" height="26" rx="6" fill="#16293a" stroke="${c}"/>${label(u + (18 + tw / 2) * dx, v + 24 * dy + 4, t, "middle", white, 12)}</g>`;
    } else {
      body += mark;
      if (f.reference?.name || f.matchPreview?.name)
        pinned.push({ f, x: u, y: v, priority: importance(f) });
    }
  }
  return svg(
    w,
    h,
    body + featureCallouts(pinned, L, T, R, B, reserved) + sel,
    load ? "ASCA loading versus m/z" : "Feature map by retention time and m/z",
    points.map((f) => ({
      feature: f.key,
      name: featureLabel(f),
      family: family(f),
      mz: f.mz,
      rt_min: f.rt,
      effect: term,
      loading: f.effects[term]?.loading,
      importance: importance(f),
      selected: f.key === selected,
    })),
  );
}
function strips(vals, groups, width, height, desc, ids, feature) {
  let levels = [...new Set(groups)].sort(byName);
  if (!vals.length || !levels.length) return "";
  const lower = Math.min(...vals),
    upper = Math.max(...vals),
    span = Math.max(upper - lower, 0.01);
  const ts = ticks(lower - 0.08 * span, upper + 0.08 * span, 4);
  const L = 53,
    R = width - 10,
    B = height - 26,
    T = 12,
    step = (R - L) / levels.length;
  const y = (v) => B - ((v - ts[0]) * (B - T)) / (ts.at(-1) - ts[0]);
  let body = ts
    .map(
      (t) =>
        line(L, y(t), R, y(t)) +
        label(L - 9, y(t) + 4, short(t), "end", muted, 11),
    )
    .join("");
  levels.forEach((g, i) => {
    const a = vals.filter((_, k) => groups[k] === g),
      mid = L + (i + 0.5) * step,
      c = colors[i % colors.length],
      r = Math.min(32, step * 0.26);
    const m = mean(a),
      sd =
        a.length > 1
          ? Math.sqrt(a.reduce((s, v) => s + (v - m) ** 2, 0) / (a.length - 1))
          : 0;
    body += `<rect x="${mid - r}" y="${y(m + sd)}" width="${r * 2}" height="${y(m - sd) - y(m + sd)}" fill="${c}" opacity=".10" rx="4"/>`;
    body += a
      .map((v, k) =>
        circle(
          mid + Math.sin(7.5 * k) * r * 0.85,
          y(v),
          a.length > 80 ? 2 : 3.3,
          c,
          'fill-opacity=".79"',
        ),
      )
      .join("");
    body +=
      line(mid - r, y(m), mid + r, y(m), c, 'stroke-width="2.5"') +
      label(
        mid,
        B + 18,
        crop(g, Math.max(4, Math.floor(step / 6))),
        "middle",
        ink,
        11,
      );
  });
  return svg(
    width,
    height,
    body,
    feature ? featureLegend(p.features[feature]) + " · " + desc : desc,
    vals.map((value, i) => ({
      sample: ids?.[i],
      group: groups[i],
      value,
      feature,
      effect: term,
    })),
  );
}
function ring(counts, total) {
  let a = 0,
    body = circle(110, 110, 80, "none", 'stroke="#253349" stroke-width="26"');
  for (const [i, [name, v]] of counts.entries()) {
    const n = (v / total) * 2 * Math.PI * 80;
    body += `<circle cx="110" cy="110" r="80" fill="none" stroke="${colors[i % colors.length]}" stroke-dasharray="${Math.max(0.5, n - 3)} 600" stroke-dashoffset="-${a}" stroke-width="26" transform="rotate(-90 110 110)"><title>${esc(name)} · ${v}</title></circle>`;
    a += n;
  }
  return svg(
    220,
    220,
    body +
      label(110, 112, total, "middle", white, 32) +
      label(110, 132, "classified"),
    "Classified features",
    counts.map(([family, count]) => ({
      family,
      count,
      total,
      percent: (100 * count) / total,
    })),
  );
}

function scatterStats(result, volcano) {
  const W = 850,
    H = 420,
    L = 80,
    R = W - 40,
    T = 23,
    B = H - 62;
  const levels = [...new Set(result.groups)].sort(byName);
  const data = volcano
    ? result.tests
        .filter((t) => t.valid)
        .map((t) => [
          t.delta,
          -Math.log10(Math.max(1e-300, t.q)),
          t.key,
          t.q < 0.05 ? (t.delta > 0 ? colors[0] : colors[1]) : "#7893b7",
        ])
    : result.scores.map(([a, b], i) => [
        a,
        b,
        result.ids[i] + " · " + result.groups[i],
        colors[levels.indexOf(result.groups[i]) % 8],
      ]);
  if (!data.length)
    return empty("No testable features", "Check within-group variation.");
  const xs = data.map((t) => t[0]),
    ys = data.map((t) => t[1]),
    xt = ticks(Math.min(-0.01, ...xs), Math.max(0.01, ...xs)),
    yt = ticks(Math.min(0, ...ys), Math.max(volcano ? 1.5 : 0.01, ...ys));
  const x = (v) => L + ((R - L) * (v - xt[0])) / (xt.at(-1) - xt[0]),
    y = (v) => B - ((B - T) * (v - yt[0])) / (yt.at(-1) - yt[0]);
  let body = xt
    .map(
      (t) =>
        line(x(t), T, x(t), B, t === 0 ? "#495370" : grid) +
        label(x(t), B + 20, short(t)),
    )
    .join("");
  body += yt
    .map(
      (t) => line(L, y(t), R, y(t)) + label(L - 12, y(t) + 4, short(t), "end"),
    )
    .join("");
  body += label(
    (L + R) / 2,
    H - 12,
    volcano
      ? (result.method
          ? "Adjusted Δ log₂(1 + area)  ·  "
          : "Δ mean log₂(1 + area)  ·  ") +
          result.contrasts[1] +
          " − " +
          result.contrasts[0]
      : "PC1  ·  " + val(result.variances[0]),
    "middle",
    ink,
    14,
  );
  body += label(
    20,
    (B + T) / 2,
    volcano ? "−log₁₀ BH q" : "PC2  ·  " + val(result.variances[1]),
    "middle",
    ink,
    14,
    `transform="rotate(-90 20 ${(B + T) / 2})"`,
  );
  if (volcano)
    body +=
      line(L, y(1.30103), R, y(1.30103), colors[3], 'stroke-dasharray="5 6"') +
      label(R, y(1.30103) - 7, "q = 0.05", "end", colors[3]);
  const pinned = [];
  for (const [a, b, id, c] of data) {
    const f = volcano && p.features[id];
    if (f?.reference?.name || f?.matchPreview?.name)
      pinned.push({ f, x: x(a), y: y(b), priority: b });
    body += `<g ${volcano ? 'data-key="' + esc(id) + '"' : ""}><title>${esc(f ? featureLegend(f) : id)} · ${fmt(a, 3)} / ${fmt(b, 3)}</title>${circle(x(a), y(b), volcano ? 4.8 : 6.4, c, 'opacity=".87" stroke="#111a24" stroke-width="1"')}</g>`;
  }
  if (volcano)
    body += featureCallouts(pinned, L, T, R, B, [
      [R - 70, y(1.30103) - 22, R, y(1.30103)],
    ]);
  return svg(
    W,
    H,
    body,
    volcano ? "Differential abundance" : "PCA scores",
    volcano
      ? result.tests
          .filter((t) => t.valid)
          .map((t, i) => ({
            feature: t.key,
            delta: t.delta,
            p: t.p,
            q: t.q,
            minus_log10_q: data[i][1],
            reference: result.contrasts[0],
            comparison: result.contrasts[1],
          }))
      : data.map(([pc1, pc2], i) => ({
          sample: result.ids[i],
          group: result.groups[i],
          pc1,
          pc2,
        })),
  );
}
function heatmap(result) {
  const W = 940,
    L = 182,
    R = W - 32,
    T = 62,
    H = T + result.heat.length * 21 + 26;
  const levels = [...new Set(result.groups)].sort(byName);
  const ids = result.ids
    .map((_, i) => i)
    .sort((a, b) => byName(result.groups[a], result.groups[b]));
  let body = "",
    step = (R - L) / ids.length;
  ids.forEach((j, i) => {
    let x = L + (i + 0.5) * step;
    if (step > 10)
      body += label(
        x,
        T - 15,
        crop(result.ids[j], 7),
        "start",
        muted,
        10,
        `transform="rotate(-62 ${x} ${T - 15})"`,
      );
    body += line(
      x - step * 0.48,
      T - 6,
      x + step * 0.48,
      T - 6,
      colors[levels.indexOf(result.groups[j]) % 8],
      'stroke-width="5"',
    );
  });
  result.heat.forEach(({ key, values }, i) => {
    const f = p.features[key],
      legend = esc(featureLegend(f)),
      y = T + i * 21;
    const fit = fitFeatureText(f, 25, 12, L - 15, true);
    body += `<g data-key="${esc(key)}"><title>${legend}</title>${label(L - 10, y + 14, fit.text, "end", ink, 12)}`;
    ids.forEach((j, k) => {
      body += `<rect data-z="${values[j]}" x="${L + step * k}" y="${y}" width="${step * 0.97}" height="20" fill="${values[j] < 0 ? colors[1] : colors[0]}" opacity="${Math.min(0.98, 0.08 + Math.abs(values[j]) * 0.4)}"><title>${legend} · ${esc(result.ids[j])} · z ${fmt(values[j])}</title></rect>`;
    });
    body += "</g>";
  });
  return svg(
    W,
    H,
    body,
    "Standardized feature heatmap",
    result.heat.flatMap(({ key, values }) =>
      ids.map((j) => ({
        feature: key,
        sample: result.ids[j],
        group: result.groups[j],
        z: values[j],
      })),
    ),
  );
}
