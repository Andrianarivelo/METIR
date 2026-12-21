"use strict";
// Pure SVG plots share the same rows as the tables and the export editor.
// Only fixed colors and numeric positions enter attributes. Labels are escaped.
const blockCharts = (() => {
  const up = "#52ddc2",
    down = "#ffa078",
    hit = "#fbc965",
    quiet = "#718ea9",
    missing = "#364459",
    interest = "#cf9aff",
    background = "#f281aa",
    present = "#67baff",
    absent = "#50627a";
  const tint = (i) =>
    [...colors, "#73d3ad", "#ff9778", "#93adf8", "#cab68a"][i % 12];
  const trim = (s, n) => (s.length > n ? s.slice(0, n - 1) + "…" : s);
  const bold = 'font-weight="600"';
  const rect = (x, y, w, h, fill, attr = "") =>
    `<rect x="${x}" y="${y}" width="${w}" height="${h}" fill="${fill}" ${attr}/>`;
  const sum = (rows, fn) => rows.reduce((a, r) => a + Number(fn(r)), 0);
  const hits = (rows) => sum(rows, (r) => r.significant === true);
  const tested = (rows) => sum(rows, (r) => r.q !== null);
  const legend = (x, y, color, name) =>
    rect(x, y - 10, 10, 10, color, 'rx="2"') +
    label(x + 16, y, name, "start", ink, 12);
  const xy = (r, a) => [260 + r * Math.sin(a), 239 - r * Math.cos(a)];
  // Trace both arcs in opposite directions, including sectors over 180 degrees.
  function band(a, b, lo, hi, color, opacity = 1) {
    const arc = (r, d, t) =>
      `A${r} ${r} 0 ${+(b - a > Math.PI)} ${d} ${xy(r, t)}`;
    return `<path d="M${xy(hi, a)} ${arc(hi, 1, b)} L${xy(lo, b)} ${arc(lo, 0, a)} Z" fill="${color}" opacity="${opacity}"/>`;
  }
  function wheel(groups, alpha) {
    const part = (2 * Math.PI) / groups.length,
      rows = groups.flatMap((g) => g.rows);
    let marks = "",
      data = [];
    groups.forEach(({ name, rows }, i) => {
      const start = i * part + 0.017,
        end = (i + 1) * part - 0.017,
        mid = (start + end) / 2;
      const [x, y] = xy(218, mid),
        angle = (mid * 180) / Math.PI;
      const rotate = angle > 90 && angle < 270 ? angle - 180 : angle;
      const color = tint(i);
      marks +=
        `<g data-sector="${i}"><title>${esc(name)} · ${rows.length} features</title>` +
        band(start, end, 191, 202, color) +
        label(
          x,
          y + 5,
          trim(name, Math.min(23, Math.floor(166 / groups.length))),
          "middle",
          color,
          14,
          `${bold} transform="rotate(${rotate} ${x} ${y})"`,
        );
      // Large blocks use contiguous bins, never random subsampling. A shared
      // bin ID in the CSV makes each visible wedge reproducible.
      const bins = Math.min(rows.length, Math.floor(240 / groups.length));
      for (let j = 0; j < bins; j++) {
        const items = rows.slice(
          Math.floor((j * rows.length) / bins),
          Math.floor(((j + 1) * rows.length) / bins),
        );
        const first = items[0],
          a = start + (j * (end - start)) / bins,
          b = start + ((j + 1) * (end - start)) / bins - 0.003;
        data.push(...items.map((r) => ({ ...r, sector: i + 1, bin: j + 1 })));
        const desc =
          items.length === 1
            ? `#${first.id} ${first.name} · ${first.detection} · q ${numberQ(first.q)} · ${first.review}`
            : `${items.length} features · ${hits(items)} significant · ${tested(items)} tested`;
        marks += `<g><title>${esc(name + " · " + desc)}</title>`;
        // For binned values, fractions occupy adjacent angular spans. Keep
        // missing measurements separate from real zeroes or negative changes.
        function fractions(lo, hi, splits) {
          let left = a;
          for (const [color, predicate] of splits) {
            const count = sum(items, predicate);
            if (!count) continue;
            const right = left + ((b - a) * count) / items.length;
            marks += band(left, right, lo, hi, color);
            left = right;
          }
        }
        fractions(165, 188, [
          [present, (r) => r.detected === true],
          [absent, (r) => r.detected === false],
          [missing, (r) => r.detected === null],
        ]);
        fractions(128, 162, [
          [up, (r) => r.change > 0],
          [down, (r) => r.change < 0],
          [quiet, (r) => r.change === 0],
          [missing, (r) => r.change === null],
        ]);
        fractions(99, 125, [
          [hit, (r) => r.significant === true],
          [quiet, (r) => r.significant === false],
          [missing, (r) => r.significant === null],
        ]);
        fractions(81, 96, [
          [interest, (r) => r.review === "Of interest"],
          [background, (r) => r.review === "Background"],
          [missing, (r) => r.review === "Unreviewed"],
        ]);
        marks += "</g>";
      }
      marks += "</g>";
    });
    marks +=
      label(
        260,
        230,
        `${hits(rows)} / ${tested(rows)}`,
        "middle",
        white,
        23,
        bold,
      ) +
      label(260, 252, `q < ${alpha}`, "middle", hit, 15, bold) +
      label(260, 270, "of tested", "middle", muted, 12);
    marks +=
      legend(23, 483, present, "Detected") +
      legend(139, 483, absent, "Below rule") +
      legend(263, 483, up, "Higher") +
      legend(384, 483, down, "Lower") +
      legend(23, 506, hit, "Significant") +
      legend(139, 506, quiet, "Other tested") +
      legend(263, 506, interest, "Of interest") +
      legend(384, 506, background, "Background");
    return svg(
      520,
      522,
      marks,
      "Molecular blocks · " + groups[0].name + " · q < " + alpha,
      data,
    );
  }
  function summary(groups, alpha) {
    let body =
      label(12, 21, "Block", "start", muted, 13) +
      label(434, 21, "q hits / tested", "end", muted, 13) +
      label(513, 21, "Total", "end", muted, 13);
    const data = [],
      max = Math.max(...groups.map((g) => g.rows.length));
    groups.forEach(({ name, rows }, i) => {
      const y = 49 + i * 32,
        n = rows.length,
        k = hits(rows),
        t = tested(rows),
        w = 169 / max;
      data.push({
        block: name,
        features: n,
        detected: sum(rows, (r) => r.detected === true),
        unknown_detection: sum(rows, (r) => r.detected === null),
        significant: k,
        other_tested: t - k,
        untested: n - t,
        of_interest: sum(rows, (r) => r.review === "Of interest"),
        background: sum(rows, (r) => r.review === "Background"),
        source: rows[0].source,
        q_cutoff: alpha,
        min_detection_pct: rows[0].min_detection_pct,
      });
      body +=
        `<g data-sector="${i}"><title>${esc(name)} · ${k} significant, ${t} tested, ${n} total</title>` +
        rect(6, y - 19, 510, 30, "transparent") +
        rect(12, y - 11, 6, 13, tint(i), 'rx="2"') +
        label(27, y, trim(name, 20), "start", ink, 13) +
        rect(184, y - 12, w * n, 14, missing) +
        rect(184, y - 12, w * t, 14, quiet) +
        rect(184, y - 12, w * k, 14, hit) +
        label(435, y, `${k} / ${t}`, "end", k ? hit : muted, 13, bold) +
        label(511, y, n, "end", ink, 13) +
        "</g>";
    });
    const h = 32 * groups.length + 69;
    body +=
      legend(12, h - 11, hit, `q < ${alpha}`) +
      legend(155, h - 11, quiet, "Other tested") +
      legend(337, h - 11, missing, "Untested");
    return svg(
      526,
      h,
      body,
      "Feature counts by block · " + groups[0].name,
      data,
    );
  }
  function rank(rows, block, metric) {
    const change = metric === "Change",
      vals = rows.map((r) =>
        change
          ? r.change
          : metric === "Detection"
            ? r.detection_pct
            : r.q === null
              ? null
              : -Math.log10(Math.max(r.q, 1e-300)),
      );
    const max =
      metric === "Detection" ? 100 : Math.max(0.001, ...vals.map(Math.abs));
    const axis = change ? 329 : 212,
      scale = (change ? 101 : 214) / max,
      h = 93 + 30 * rows.length;
    let body =
      label(10, 21, "Feature", "start", muted, 13) +
      label(
        329,
        21,
        change
          ? "Δ log₂"
          : metric === "Detection"
            ? "Positive areas (%)"
            : "−log₁₀ q",
        "middle",
        ink,
        13,
      ) +
      label(544, 21, "BH q", "end", muted, 13);
    rows.forEach((r, i) => {
      const y = 50 + 30 * i,
        v = vals[i],
        w = scale * Math.abs(v),
        col = change ? (v < 0 ? down : up) : present;
      const value = v === null ? "—" : fmt(v, metric === "Detection" ? 0 : 2);
      body +=
        `<g data-key="${esc(r.key)}"><title>${esc(r.name)} · #${esc(r.id)} · ${value} · ${r.review}</title>` +
        rect(2, y - 18, 546, 28, "transparent") +
        label(10, y, trim(r.name || "#" + r.id, 22), "start", ink, 13) +
        rect(v < 0 ? axis - w : axis, y - 11, w, 13, col, 'rx="2"') +
        label(
          v < 0 ? axis - w - 5 : axis + w + 5,
          y,
          value,
          v < 0 ? "end" : "start",
          v === null ? muted : col,
          12,
        ) +
        label(544, y, numberQ(r.q), "end", r.significant ? hit : muted, 12) +
        "</g>";
    });
    body +=
      line(axis, 29, axis, h - 50, muted) +
      legend(12, h - 17, hit, `q < ${rows[0].q_cutoff}`) +
      label(536, h - 17, trim(rows[0].source, 49), "end", muted, 12);
    return svg(
      558,
      h,
      body,
      block + " · " + metric,
      rows.map((r, i) => ({ ...r, metric, plotted: vals[i] })),
    );
  }
  // An ellipse shows two sample standard deviations along each principal
  // direction of the within-group covariance. It is descriptive, not a CI.
  function pca(r, block, field, source) {
    const levels = [...new Set(r.groups)].sort(byName);
    const points = r.scores.map(([x, y], i) => ({
      x,
      y,
      id: r.ids[i],
      group: r.groups[i],
    }));
    const outlines = [];
    levels.forEach((g, i) => {
      const pts = points.filter((p) => p.group === g),
        n = pts.length;
      if (n < 3) return;
      const x = sum(pts, (p) => p.x) / n,
        y = sum(pts, (p) => p.y) / n;
      const xx = sum(pts, (p) => (p.x - x) ** 2) / (n - 1),
        yy = sum(pts, (p) => (p.y - y) ** 2) / (n - 1),
        xy = sum(pts, (p) => (p.x - x) * (p.y - y)) / (n - 1);
      const theta = 0.5 * Math.atan2(2 * xy, xx - yy),
        d = Math.hypot(xx - yy, 2 * xy);
      if (xx + yy - d <= 1e-10) return;
      const a = 2 * Math.sqrt((xx + yy + d) / 2),
        b = 2 * Math.sqrt((xx + yy - d) / 2);
      outlines.push({
        color: tint(i),
        path: Array.from({ length: 96 }, (_, j) => {
          const u = a * Math.cos((j * Math.PI) / 48),
            v = b * Math.sin((j * Math.PI) / 48);
          return {
            x: x + u * Math.cos(theta) - v * Math.sin(theta),
            y: y + u * Math.sin(theta) + v * Math.cos(theta),
          };
        }),
      });
    });
    const all = [...points, ...outlines.flatMap((o) => o.path)];
    const xmax = Math.max(...all.map((p) => Math.abs(p.x))) * 1.06,
      ymax = Math.max(...all.map((p) => Math.abs(p.y))) * 1.06;
    const X = (x) => 296 + (218 * x) / xmax,
      Y = (y) => 161 - (130 * y) / ymax;
    let body = "";
    for (const f of [-1, -0.5, 0, 0.5, 1]) {
      const x = xmax * f,
        y = ymax * f;
      body +=
        line(X(x), 31, X(x), 291, f ? grid : muted) +
        line(78, Y(y), 514, Y(y), f ? grid : muted) +
        label(X(x), 308, fmt(x, 1)) +
        label(68, Y(y) + 4, fmt(y, 1), "end");
    }
    for (const o of outlines)
      body += `<path d="M${o.path.map((p) => X(p.x) + "," + Y(p.y)).join(" L")} Z" fill="${o.color}" fill-opacity=".09" stroke="${o.color}" stroke-width="1.4"/>`;
    points.forEach((p) => {
      body += `<g><title>${esc(p.id + " · " + p.group)}</title>${circle(X(p.x), Y(p.y), 4.6, tint(levels.indexOf(p.group)), 'stroke="#111a24"')}</g>`;
    });
    body +=
      label(296, 330, `PC1 (${fmt(r.variance[0], 1)}%)`, "middle", ink, 13) +
      label(
        18,
        161,
        `PC2 (${fmt(r.variance[1], 1)}%)`,
        "middle",
        ink,
        13,
        'transform="rotate(-90 18 161)"',
      );
    levels.forEach(
      (l, i) =>
        (body += legend(
          61 + 237 * (i % 2),
          357 + 20 * Math.floor(i / 2),
          tint(i),
          trim(l, 29),
        )),
    );
    return svg(
      558,
      350 + 20 * Math.ceil(levels.length / 2),
      body,
      block + " · PCA by " + (field || "sample"),
      points.map(({ id, group, x, y }) => ({
        sample: id,
        block,
        source,
        field,
        group,
        pc1: x,
        pc2: y,
        pc1_percent: r.variance[0],
        pc2_percent: r.variance[1],
        used: r.used,
      })),
    );
  }
  // Type-7 quantiles match NumPy's linear interpolation. Keep every observed
  // point, including zeros and values beyond the 1.5 IQR whiskers, in the CSV.
  function distributions(rows, block, field, samples) {
    const groups = [
      ...new Set(samples.map(([, s]) => (field ? s[field] : "All samples"))),
    ].sort(byName);
    if (!groups.length || groups.length > 6)
      return '<p class="blk-note">Choose a field with one to six groups to compare measured areas.</p>';
    const marks = [],
      data = [];
    for (const row of rows) {
      const areas = p.features[row.key].areas;
      for (const [sample, s] of samples) {
        const area = areas[sample];
        if (!Number.isFinite(area) || area < 0) continue;
        data.push({
          block,
          feature: row.key,
          name: row.name,
          field,
          sample,
          group: field ? s[field] : "All samples",
          area,
          log2_area: Math.log2(1 + area),
        });
      }
    }
    if (!data.length)
      return '<p class="blk-note">Load the original area matrix to see sample distributions.</p>';
    const vals = data.map((r) => r.log2_area);
    const lo = Math.floor(vals.reduce((a, b) => Math.min(a, b))),
      hi = Math.max(lo + 1, Math.ceil(vals.reduce((a, b) => Math.max(a, b))));
    const y = (v) => 258 - (204 * (v - lo)) / (hi - lo),
      width = 860 / rows.length;
    marks.push(
      label(
        18,
        156,
        "log₂(1 + area)",
        "middle",
        ink,
        14,
        'transform="rotate(-90 18 156)"',
      ),
    );
    for (let i = 0; i < 5; i++) {
      const v = lo + (i * (hi - lo)) / 4;
      marks.push(
        line(70, y(v), 930, y(v)),
        label(60, y(v) + 4, fmt(v, 2), "end"),
      );
    }
    groups.forEach((g, i) =>
      marks.push(
        legend(
          75 + (855 * i) / groups.length,
          23,
          tint(i),
          trim(g, Math.min(50, Math.floor(108 / groups.length))),
        ),
      ),
    );
    rows.forEach((r, j) => {
      const center = 70 + (j + 0.5) * width;
      marks.push(
        label(
          center,
          280,
          trim(r.name || "#" + r.id, 16),
          "middle",
          ink,
          13,
          bold,
        ),
        label(center, 299, r.name ? "#" + trim(r.id, 15) : ""),
      );
      groups.forEach((group, i) => {
        const pts = data.filter(
          (v) => v.feature === r.key && v.group === group,
        );
        if (!pts.length) return;
        const values = pts.map((p) => p.log2_area).sort((a, b) => a - b);
        function q(f) {
          const k = (values.length - 1) * f,
            lo = Math.floor(k);
          return values[lo] + (k - lo) * (values[Math.ceil(k)] - values[lo]);
        }
        const med = q(0.5),
          u = q(0.75),
          l = q(0.25),
          fence = 1.5 * (u - l);
        const top = values.findLast((t) => t <= u + fence),
          bottom = values.find((t) => t >= l - fence);
        const gap = Math.min(60, (width * 0.86) / groups.length),
          w = gap * 0.31,
          x = center + gap * (i - (groups.length - 1) / 2),
          c = tint(i);
        marks.push(
          line(x, y(top), x, y(bottom), c),
          line(x - w / 2, y(top), x + w / 2, y(top), c),
          line(x - w / 2, y(bottom), x + w / 2, y(bottom), c),
          rect(
            x - w,
            y(u),
            2 * w,
            y(l) - y(u),
            c,
            `stroke="${c}" fill-opacity=".12"`,
          ),
          line(x - w, y(med), x + w, y(med), white, 'stroke-width="2"'),
        );
        // Deterministic horizontal jitter never changes the measured ordinate.
        pts.forEach((p, k) => {
          Object.assign(p, {
            q25: l,
            median: med,
            q75: u,
            low_whisker: bottom,
            high_whisker: top,
          });
          const dx = 2 * w * ((((k + 1) * 0.61803398875) % 1) - 0.5);
          marks.push(
            `<g><title>${esc(p.sample + " · " + group + " · " + p.area)}</title>${circle(x + dx, y(p.log2_area), 2.6, c, 'opacity=".72"')}</g>`,
          );
        });
      });
    });
    return svg(
      960,
      312,
      marks.join(""),
      block + " · Original areas by " + (field || "sample"),
      data,
    );
  }
  return { wheel, summary, rank, pca, distributions };
})();
