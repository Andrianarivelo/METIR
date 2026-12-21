"use strict";
// A chart is constructed as markup, then attached to its source rows. Keep
// numerical values out of the DOM, SVG and HTML reports. Weak keys let old
// views disappear without holding an entire study in memory.
const plotQueue = new Map(),
  plotRows = new WeakMap();
let nextPlot = 0;
function plotSource(rows) {
  if (!rows) return "";
  const id = String(++nextPlot);
  plotQueue.set(id, rows);
  setTimeout(() => plotQueue.delete(id), 0);
  return `data-plot-source="${id}"`;
}
function attachPlots() {
  for (const el of $$(
    "main svg[data-plot-source], #modal svg[data-plot-source]",
  )) {
    const rows = plotQueue.get(el.dataset.plotSource);
    if (rows) plotRows.set(el, rows);
    if (
      !plotRows.has(el) ||
      el.nextElementSibling?.classList.contains("plot-tools")
    )
      continue;
    el.classList.add("plot-export");
    const bar = document.createElement("div");
    bar.className = "plot-tools";
    for (const format of ["SVG", "PNG", "PDF", "CSV", "Style"]) {
      const b = document.createElement("button");
      b.type = "button";
      b.textContent = format;
      b.title =
        format === "Style"
          ? "Customize this chart or add to a multi-panel figure"
          : `Save ${el.getAttribute("aria-label")} as ${format}`;
      b.onclick = () => exportPlot(el, format).catch(fail);
      bar.append(b);
    }
    el.after(bar);
  }
}
async function exportPlot(el, format) {
  return figuresLab.open(el, format);
}

const figuresLab = (() => {
  const dialog = $("#figure-editor");
  const ns = "http://www.w3.org/2000/svg";
  const paper = [
    "#007b75",
    "#644abb",
    "#1a69b0",
    "#b74910",
    "#bd3861",
    "#127f99",
    "#667b14",
    "#983e88",
  ];
  const accessible = [
    "#0072b2",
    "#d55e00",
    "#009e73",
    "#cc79a7",
    "#56b4e9",
    "#e69f00",
    "#5f5f5f",
    "#762a83",
  ];
  const maps = {
    Diverging: ["#4239a6", "#b7b2f3", "#f6f7fa", "#73d5c1", "#007463"],
    Viridis: ["#440154", "#3b528b", "#21918c", "#5ec962", "#fde725"],
    Plasma: ["#0d0887", "#7e03a8", "#cc4778", "#f89540", "#f0f921"],
    Inferno: ["#000004", "#57106e", "#bc3754", "#f98e09", "#fcffa4"],
    Magma: ["#000004", "#51127c", "#b73779", "#fc8961", "#fcfdbf"],
    Cividis: ["#00224e", "#434e6c", "#7d7c78", "#bcae6c", "#fee838"],
    Turbo: ["#30123b", "#28bbec", "#a4fc3c", "#fb7e21", "#7a0403"],
    Gray: ["#222222", "#ffffff"],
  };
  const defaultStyle = () => ({
    theme: "Studio",
    background: "#111a28",
    text: ink,
    grid: true,
    transparent: false,
    palette: {},
    font: 100,
    size: 100,
    opacity: 100,
    line: 100,
    caption: "",
    notes: "",
    labels: {},
    scale: "Original",
    low: -2,
    high: 2,
  });
  let panels = [],
    edit = null,
    showBoard = false,
    columns = 2,
    width = 170,
    dpi = 300,
    template = null,
    loading,
    font;
  const styles = new Map();
  // Store drawing primitives with their plotted rows. Rebuild only inert SVG
  // geometry, never insert a project-supplied SVG fragment as markup.
  const drawingTags = new Set([
    "svg",
    "g",
    "path",
    "line",
    "circle",
    "ellipse",
    "rect",
    "polyline",
    "polygon",
    "text",
    "tspan",
    "title",
    "desc",
  ]);
  const drawingAttrs = new Set([
    "viewBox",
    "width",
    "height",
    "x",
    "y",
    "x1",
    "x2",
    "y1",
    "y2",
    "dx",
    "dy",
    "cx",
    "cy",
    "r",
    "rx",
    "ry",
    "d",
    "points",
    "data-z",
    "transform",
    "opacity",
    "fill",
    "fill-rule",
    "fill-opacity",
    "stroke",
    "stroke-width",
    "stroke-opacity",
    "stroke-linecap",
    "stroke-linejoin",
    "stroke-dasharray",
    "stroke-dashoffset",
    "font-size",
    "font-weight",
    "font-style",
    "text-anchor",
    "dominant-baseline",
  ]);
  function geometry(node) {
    if (node.nodeType === Node.TEXT_NODE) return node.data;
    if (!drawingTags.has(node.localName)) return null;
    const attrs = [...node.attributes]
      .filter((a) => drawingAttrs.has(a.name))
      .map((a) => [a.name, a.value]);
    return [
      node.localName,
      attrs,
      [...node.childNodes].map(geometry).filter(Boolean),
    ];
  }
  const safeColor = (value) =>
    typeof value === "string" &&
    /^(#[0-9a-f]{3,8}|[a-z]+|rgba?\([\d., %]+\))$/i.test(value);
  function drawing(spec, depth = 0) {
    if (typeof spec === "string") return document.createTextNode(spec);
    if (!Array.isArray(spec) || depth > 16 || !drawingTags.has(spec[0]))
      return null;
    const [tag, attrs, children] = spec;
    const node = document.createElementNS(ns, tag);
    for (const [k, v] of attrs) {
      if (!drawingAttrs.has(k) || typeof v !== "string") continue;
      if (["fill", "stroke"].includes(k) && !safeColor(v)) continue;
      node.setAttribute(k, v);
    }
    for (const item of children) {
      const child = drawing(item, depth + 1);
      if (child) node.append(child);
    }
    return node;
  }
  function readStyle(saved) {
    const st = defaultStyle();
    if (!saved) return st;
    for (const [key, original] of Object.entries(st)) {
      const value = saved[key];
      if (typeof value !== typeof original || typeof value === "object")
        continue;
      if (["text", "background"].includes(key) && !safeColor(value)) continue;
      if (key === "scale" && !Object.hasOwn(maps, value)) continue;
      st[key] = value;
    }
    for (const [key, v] of Object.entries(saved.palette || {}))
      if (safeColor(key) && safeColor(v)) st.palette[key] = v;
    for (const [key, v] of Object.entries(saved.labels || {}))
      if (
        /^\d+$/.test(key) &&
        typeof v?.text === "string" &&
        Number.isFinite(v.dx) &&
        Number.isFinite(v.dy)
      )
        st.labels[key] = v;
    return st;
  }
  function saveFigureState(rebuild = false, commit = true) {
    // Generate immutable geometry only on a board change, not each keystroke.
    if (rebuild)
      p.figureBoard = panels.map(({ title, key, pol, origin, rows, el }) => ({
        title,
        key,
        pol,
        origin,
        rows,
        geometry: geometry(el),
      }));
    p.figureSettings = {
      columns,
      width,
      dpi,
      template,
      styles: Object.fromEntries(styles),
      panels: panels.map((item) => item.style),
    };
    if (commit && !p.demo)
      journal("Updated figure board", { preserveDual: true });
  }
  // The snapshot includes even a focused edit. Only committed changes create
  // a library revision, so dragging a slider does not flood the history.
  dialog.addEventListener("input", () => saveFigureState(false, false));
  dialog.addEventListener("change", (event) => {
    // Theme changes commit via refresh() when they recreate the controls.
    if (event.target.id !== "fl-theme") saveFigureState();
  });
  const safe = (s) =>
    s.replace(/[^\p{L}\d.-]+/gu, "-").slice(0, 90) || "Figure";
  function source(el) {
    const title = el.dataset.title || el.getAttribute("aria-label") || page;
    // Standalone libraries can include mixed or unknown polarity. Their
    // source metadata, not the current study toggle, identifies each ion.
    const standalone = !!el.closest("#sp-figure");
    const rows = plotRows.get(el) || plotQueue.get(el.dataset.plotSource);
    if (!rows) throw Error("Reopen the chart to refresh plotted values.");
    const context = standalone
      ? [rows[0]?.source, rows[0]?.spectrum, rows.at(-1)?.spectrum]
      : [
          term,
          el.closest("aside") ? selected : "",
          page === "insights" ? rows[0]?.anchor : "",
        ];
    const polarity = page === "dual" ? "RPOS-RNEG" : mode;
    const key = JSON.stringify([polarity, page, title, ...context]);
    // Freeze the labels with this particular panel. A subsequent pin or
    // removal updates new plots, without silently relabeling saved figures.
    const snapshot = structuredClone(rows);
    if (!standalone && page !== "dual") {
      for (const row of snapshot) {
        const key = row.feature || row.key;
        const feature = key && p.features[key];
        if (feature && feature.key === key)
          Object.assign(row, featureAssignment(feature));
        if (row.anchor && p.features[row.anchor])
          row.anchor_name = featureLabel(p.features[row.anchor]);
      }
    }
    return {
      title,
      key,
      pol: standalone ? "Spectra" : polarity,
      origin: standalone ? "Spectra" : page,
      rows: snapshot,
      el: el.cloneNode(true),
      style: structuredClone(styles.get(key) || defaultStyle()),
    };
  }
  function csvFor(item) {
    const keys = [...new Set(item.rows.flatMap((row) => Object.keys(row)))];
    return csvText([
      ["plot", "polarity", "view", ...keys],
      ...item.rows.map((row) => [
        item.style.caption || item.title,
        item.pol === "Spectra" ? "" : item.pol,
        item.origin,
        ...keys.map((k) =>
          typeof row[k] === "object" && row[k] != null
            ? JSON.stringify(row[k])
            : row[k],
        ),
      ]),
    ]);
  }
  function gradient(style, z) {
    const ramp = maps[style.scale];
    const u =
      Math.max(0, Math.min(1, (z - style.low) / (style.high - style.low))) *
      (ramp.length - 1);
    const i = Math.min(Math.floor(u), ramp.length - 2);
    const component = (j, c) => parseInt(ramp[j].slice(c, c + 2), 16);
    return (
      "rgb(" +
      [1, 3, 5]
        .map((c) =>
          Math.round(
            component(i, c) * (1 - u + i) + component(i + 1, c) * (u - i),
          ),
        )
        .join(",") +
      ")"
    );
  }
  function svgNode(tag, attrs = {}, text) {
    const node = document.createElementNS(ns, tag);
    for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
    if (text !== undefined) node.textContent = text;
    return node;
  }
  const heading = (x, y, text, fill, size) =>
    svgNode("text", { x, y, fill, "font-size": size }, text);
  // Style a copy, preserving the original coordinates and analytical state.
  function paint(item) {
    const root = item.el.cloneNode(true),
      st = item.style;
    const { width: w, height: h } = root.viewBox.baseVal;
    const light = st.theme !== "Studio";
    // Wrap long headings on small panels instead of clipping them.
    function wrap(text, size) {
      if (!text) return [];
      const ctx = document.createElement("canvas").getContext("2d");
      ctx.font = size + 'px "DejaVu Sans",Arial,sans-serif';
      const lines = [];
      let current = "";
      for (const char of text) {
        if (ctx.measureText(current + char).width > w - 26) {
          const split = current.lastIndexOf(" ");
          const stop = split > (w / size) * 0.6 ? split : current.length;
          lines.push(current.slice(0, stop));
          current = current.slice(stop).trimStart();
        }
        current += char;
      }
      return [...lines, current];
    }
    const headings = wrap(st.caption, 16),
      notes = wrap(st.notes, 12);
    const top = headings.length ? 14 + 20 * headings.length : 0;
    const ramp = st.scale !== "Original" && root.querySelector("[data-z]");
    const bottom =
      (notes.length ? 11 + 16 * notes.length : 0) + (ramp ? 33 : 0);
    root.removeAttribute("class");
    root.setAttribute("font-family", "DejaVu Sans, Arial, sans-serif");
    root.setAttribute("viewBox", `0 0 ${w} ${h + top + bottom}`);
    const content = svgNode("g", { transform: `translate(0 ${top})` });
    let index = 0;
    for (const node of [...root.children])
      if (node.tagName !== "title") content.append(node);
    for (const el of content.querySelectorAll("*")) {
      for (const a of ["fill", "stroke"]) {
        const c = el.getAttribute(a);
        if (!c || c === "none" || c === "transparent") continue;
        if (c === grid && el.tagName === "line" && !st.grid) {
          el.remove();
          continue;
        }
        let replacement = st.palette[c];
        if (!replacement && [white, ink, muted, "white"].includes(c))
          replacement = st.theme === "Studio" && st.text === ink ? c : st.text;
        if (!replacement && light) {
          if (c === grid) replacement = "#d5dde6";
          else if (
            [
              "#162235",
              "#234454",
              "#253850",
              "#16293a",
              "#18283b",
              "#253349",
            ].includes(c)
          )
            replacement = "#e7edf3";
          else if (["#111a24", "#101928", "#0b1019"].includes(c))
            replacement = "#ffffff";
        }
        if (replacement) el.setAttribute(a, replacement);
      }
      if (el.hasAttribute("stroke") && el.getAttribute("stroke") !== "none")
        el.setAttribute(
          "stroke-width",
          (+(el.getAttribute("stroke-width") || 1) * st.line) / 100,
        );
      if (el.hasAttribute("data-z") && ramp) {
        el.setAttribute("fill", gradient(st, +el.dataset.z));
        el.removeAttribute("opacity");
      }
      if (
        el.tagName === "circle" &&
        !el.hasAttribute("stroke-dasharray") &&
        +el.getAttribute("r") < 24
      ) {
        el.setAttribute("r", (+el.getAttribute("r") * st.size) / 100);
        el.setAttribute(
          "opacity",
          (+(el.getAttribute("opacity") || 1) * st.opacity) / 100,
        );
      }
      if (el.tagName === "text") {
        const i = index++,
          change = st.labels[i];
        el.dataset.label = i;
        el.setAttribute(
          "font-size",
          (+el.getAttribute("font-size") * st.font) / 100,
        );
        if (change && change.original === el.textContent) {
          el.textContent = change.text;
          const x = +el.getAttribute("x") + change.dx,
            y = +el.getAttribute("y") + change.dy;
          el.setAttribute("x", x);
          el.setAttribute("y", y);
          if (el.getAttribute("transform")?.startsWith("rotate("))
            el.setAttribute(
              "transform",
              `rotate(${parseFloat(el.getAttribute("transform").slice(7))} ${x} ${y})`,
            );
        }
      }
    }
    if (!st.transparent)
      root.append(
        svgNode("rect", {
          x: 0,
          y: 0,
          width: w,
          height: h + top + bottom,
          fill: st.background,
        }),
      );
    headings.forEach((text, i) =>
      root.append(heading(12, 23 + i * 20, text, st.text, 16)),
    );
    root.append(content);
    if (ramp) {
      for (let i = 0; i < 100; i++)
        root.append(
          svgNode("rect", {
            x: w / 2 - 100 + i * 2,
            y: h + top + 8,
            width: 2.1,
            height: 10,
            fill: gradient(st, st.low + ((st.high - st.low) * i) / 99),
          }),
        );
      root.append(
        heading(w / 2 - 160, h + top + 17, "z " + st.low, st.text, 11),
        heading(w / 2 + 108, h + top + 17, st.high, st.text, 11),
      );
    }
    notes.forEach((text, i) =>
      root.append(
        heading(
          12,
          h + top + bottom - 9 - (notes.length - 1 - i) * 16,
          text,
          st.text,
          12,
        ),
      ),
    );
    // Detached SVGs must carry no study actions or private application state.
    for (const el of [root, ...root.querySelectorAll("*")])
      for (const k of Object.keys(el.dataset))
        if (k !== "label") delete el.dataset[k];
    return root;
  }
  function compose(items, board) {
    if (!board) return paint(items[0]);
    const list = items.map(paint),
      cols = Math.min(columns, list.length);
    const heights = [],
      cell = 600,
      gap = 20;
    list.forEach((v, i) => {
      const r = Math.floor(i / cols),
        b = v.viewBox.baseVal;
      heights[r] = Math.max(heights[r] || 0, (cell * b.height) / b.width);
    });
    const W = (cell + gap) * cols + gap,
      H = heights.reduce((s, n) => s + n + gap, gap);
    const out = svgNode("svg", {
      viewBox: `0 0 ${W} ${H}`,
      "font-family": "DejaVu Sans, Arial, sans-serif",
    });
    list.forEach((v, i) => {
      const r = Math.floor(i / cols),
        x = gap + (i % cols) * (cell + gap),
        y = heights.slice(0, r).reduce((s, n) => s + n + gap, gap);
      const g = svgNode("g", {
        transform: `translate(${x} ${y}) scale(${cell / v.viewBox.baseVal.width})`,
      });
      g.append(...v.children);
      out.append(g);
    });
    return out;
  }
  async function writers() {
    if (!loading)
      loading = new Promise((ok, no) => {
        const s = document.createElement("script");
        s.src = "writers.js";
        s.onload = () => ok(window.MetirWriters);
        s.onerror = () =>
          no(Error("Export library missing. Check the installation."));
        document.head.append(s);
      });
    return loading;
  }
  async function pdf(svg, w, h) {
    const { jsPDF } = await writers();
    if (Math.max(w, h) > 5000)
      throw Error("PDF page too tall. Reduce width or add another column.");
    if (!font) {
      const res = await fetch("DejaVuSans.ttf");
      if (!res.ok) throw Error("Missing PDF font.");
      const bytes = new Uint8Array(await res.arrayBuffer());
      let binary = "";
      for (let i = 0; i < bytes.length; i += 16000)
        binary += String.fromCharCode(...bytes.subarray(i, i + 16000));
      font = btoa(binary);
    }
    const doc = new jsPDF({
      orientation: w >= h ? "landscape" : "portrait",
      unit: "mm",
      format: [w, h],
      compress: true,
      putOnlyUsedFonts: true,
    });
    doc.addFileToVFS("DejaVuSans.ttf", font);
    doc.addFont("DejaVuSans.ttf", "DejaVu Sans", "normal");
    for (const el of svg.querySelectorAll("text")) {
      el.setAttribute("font-family", "DejaVu Sans");
      el.setAttribute("font-weight", "normal");
    }
    // svg2pdf walks paths and text. PDF generation never passes through canvas.
    await doc.svg(svg, { x: 0, y: 0, width: w, height: h });
    return doc.output("blob");
  }
  async function image(svg, format) {
    const view = svg.viewBox.baseVal,
      w = width,
      h = (width * view.height) / view.width;
    for (const el of svg.querySelectorAll("[data-label]"))
      el.removeAttribute("data-label");
    svg.setAttribute("width", w + "mm");
    svg.setAttribute("height", h + "mm");
    if (format === "PDF") return pdf(svg, w, h);
    const serialize = () => new XMLSerializer().serializeToString(svg);
    if (format === "SVG")
      return new Blob([serialize()], { type: "image/svg+xml" });
    const W = Math.round((w * dpi) / 25.4),
      H = Math.round((h * dpi) / 25.4);
    if (W * H > 32000000 || Math.max(W, H) > 16000)
      throw Error(
        "Reduce PNG width or DPI to stay below 32 megapixels and 16,000 px per side.",
      );
    svg.setAttribute("width", W);
    svg.setAttribute("height", H);
    const url = URL.createObjectURL(
      new Blob([serialize()], { type: "image/svg+xml" }),
    );
    try {
      const img = new Image();
      img.src = url;
      await img.decode();
      const canvas = document.createElement("canvas");
      canvas.width = W;
      canvas.height = H;
      canvas.getContext("2d").drawImage(img, 0, 0, W, H);
      const blob = await new Promise((ok) => canvas.toBlob(ok, "image/png"));
      if (!blob) throw Error("PNG export failed.");
      return blob;
    } finally {
      URL.revokeObjectURL(url);
    }
  }
  async function download(items, board, format, step) {
    const name = board
      ? "METIR-board"
      : "METIR-" +
        items[0].pol +
        "-" +
        safe(items[0].style.caption || items[0].title);
    if (!board && format === "CSV")
      return save(name + ".csv", csvFor(items[0]), "text/csv");
    if (!["CSV", "ZIP"].includes(format)) {
      const blob = await image(compose(items, board), format);
      return save(name + "." + format.toLowerCase(), blob, blob.type);
    }
    const { zipSync, strToU8 } = await writers(),
      files = {};
    items.forEach((item, i) => {
      files[`${i + 1}-${safe(item.title)}.csv`] = strToU8(csvFor(item));
    });
    if (format === "ZIP") {
      for (const f of ["SVG", "PDF", "PNG"]) {
        step(f);
        const blob = await image(compose(items, board), f);
        files[name + "." + f.toLowerCase()] = new Uint8Array(
          await blob.arrayBuffer(),
        );
      }
    }
    save(name + ".zip", zipSync(files, { level: 1 }), "application/zip");
  }

  const presets = {
    Studio: colors,
    Paper: paper,
    "Color safe": accessible,
    Mono: colors.map(
      (_, i) => ["#222222", "#777777", "#484848", "#999999"][i % 4],
    ),
  };
  function theme(st, name) {
    st.theme = name;
    st.text = name === "Studio" ? ink : "#23334a";
    st.background = name === "Studio" ? "#111a28" : "#ffffff";
    st.palette = Object.fromEntries(
      colors.map((c, i) => [c, presets[name][i]]),
    );
    st.palette["#55e2c6"] = presets[name][0];
  }
  const field = (title, body) => `<label>${title}${body}</label>`;
  const select = (key, values, active) =>
    `<select id="fl-${key}">${values.map((v) => `<option ${active === v ? "selected" : ""}>${esc(v)}</option>`).join("")}</select>`;
  const range = (key, title, val, min, max) =>
    field(
      title + ` <output>${val}%</output>`,
      `<input type="range" id="fl-${key}" min="${min}" max="${max}" value="${val}" step="5">`,
    );
  const button = (key, title, cls = "") =>
    `<button type="button" class="${cls}" id="fl-${key}">${title}</button>`;
  const input = (key, val, type = "text", extra = "") =>
    `<input id="fl-${key}" value="${esc(val)}" type="${type}" ${extra}>`;
  const get = (k) => dialog.querySelector("#fl-" + k);
  const click = (key, fn) => {
    if (get(key)) get(key).onclick = fn;
  };
  function draw() {
    const items = showBoard ? panels : [edit];
    const box = get("preview");
    box.replaceChildren();
    if (!items.length) {
      box.innerHTML =
        "<p>Use Style under a chart and choose Add to board. Combine up to eight snapshots from this study.</p>";
      return;
    }
    const svg = compose(items, showBoard);
    box.append(svg);
    const v = svg.viewBox.baseVal;
    get("dims").textContent =
      `${width} × ${((width * v.height) / v.width).toFixed(1)} mm   ·   ${Math.round((width * dpi) / 25.4)} × ${Math.round((((width * dpi) / 25.4) * v.height) / v.width)} px`;
    if (!showBoard)
      box.onclick = (e) => {
        const i = e.target.dataset.label;
        if (i == null) return;
        const st = edit.style;
        const original = edit.el.querySelectorAll("text")[i].textContent;
        const attr =
          st.labels[i]?.original === original
            ? st.labels[i]
            : { text: e.target.textContent, dx: 0, dy: 0 };
        get("labels").innerHTML =
          field(
            "Selected label",
            input("label", attr.text, "text", 'maxlength="120"'),
          ) +
          `<div class="fl-pair">${field("Move X", input("dx", attr.dx, "number"))}${field("Move Y", input("dy", attr.dy, "number"))}</div>`;
        for (const key of ["label", "dx", "dy"])
          get(key).oninput = () => {
            st.labels[i] = {
              original,
              text: get("label").value,
              dx: +get("dx").value,
              dy: +get("dy").value,
            };
            if (!panels.includes(edit))
              styles.set(edit.key, structuredClone(st));
            draw();
          };
      };
  }
  function render() {
    const n = panels.length;
    const editing = edit && panels.includes(edit);
    const st = edit?.style;
    const hasHeat = edit?.el.querySelector("[data-z]");
    const hues = edit
      ? [
          ...new Set(
            [...edit.el.querySelectorAll("[fill],[stroke]")]
              .flatMap((e) => [
                e.getAttribute("fill"),
                e.getAttribute("stroke"),
              ])
              .filter(
                (c) =>
                  c &&
                  /^#[a-f\d]{6}$/i.test(c) &&
                  ![
                    grid,
                    white,
                    ink,
                    muted,
                    "#162235",
                    "#234454",
                    "#111a24",
                    "#101928",
                    "#0b1019",
                  ].includes(c),
              ),
          ),
        ].slice(0, 12)
      : [];
    const options = showBoard
      ? field("Columns", select("columns", [1, 2, 3], columns)) +
        panels
          .map(
            (item, i) =>
              `<div class="fl-card"><b>${i + 1} · ${esc(item.pol)} · ${esc(item.style.caption || item.title)}</b><div class="row">${button("edit" + i, "Edit")}${i ? button("up" + i, "↑") : ""}${i < n - 1 ? button("down" + i, "↓") : ""}${button("delete" + i, "Remove", "ghost")}</div></div>`,
          )
          .join("") +
        "<p>Panels, styles and plotted values are saved with the study. Re-add panels after changing an analysis to refresh their values.</p>"
      : field(
          "Panel title",
          input(
            "caption",
            st.caption,
            "text",
            'maxlength="100" placeholder="Add a heading"',
          ),
        ) +
        field(
          "Caption",
          input(
            "notes",
            st.notes,
            "text",
            'maxlength="160" placeholder="Group • units • conditions"',
          ),
        ) +
        `<div id="fl-labels">Click a label in the preview to edit or reposition it.</div>` +
        field("Palette", select("theme", Object.keys(presets), st.theme)) +
        `<div class="fl-hues">${hues.map((c, i) => input("c" + i, st.palette[c] || c, "color", `aria-label="Series ${i + 1}" title="Replace ${c}"`)).join("")}</div>
       <div class="fl-pair">${field("Paper", input("background", st.background, "color"))}${field("Text", input("text", st.text, "color"))}</div>
       <div class="row">${["grid", "transparent"].map((k) => `<label><input id="fl-${k}" type="checkbox" ${st[k] ? "checked" : ""}> ${k === "grid" ? "Grid" : "Transparent"}</label>`).join("")}</div>` +
        (hasHeat
          ? field(
              "Heatmap",
              select("scale", ["Original", ...Object.keys(maps)], st.scale),
            ) +
            `<div class="fl-pair">${field("Low z", input("low", st.low, "number", 'step="any"'))}${field("High z", input("high", st.high, "number", 'step="any"'))}</div>`
          : "") +
        range("font", "Type size", st.font, 60, 160) +
        range("line", "Stroke width", st.line, 30, 300) +
        (edit.el.querySelector("circle:not([stroke-dasharray])")
          ? range("size", "Marker size", st.size, 35, 250) +
            range("opacity", "Marker opacity", st.opacity, 10, 100)
          : "") +
        `<div class="row wrap">${button("copy", "Copy style")}${template ? button("paste", "Paste style") : ""}${button("reset", "Reset", "ghost")}</div>`;
    dialog.innerHTML = `<header class="row"><div><div class="over">METIR  /  ${showBoard ? "COMPOSE" : "STYLE"}</div><h2>${showBoard ? "Figure board" : esc(edit.title)}</h2></div><b class="space"></b>
    ${showBoard ? "" : button("add", editing ? "Done" : "Add to board", "accent") + button("board", "Board · " + n)}
    ${button("close", "Close", "ghost")}</header>
    <div class="fl-layout"><div class="fl-stage"><div id="fl-preview" class="${showBoard ? "board" : ""}"></div><div class="row wrap fl-params">
      ${field("Width (mm)", input("width", width, "number", 'min="40" max="420"'))}${field("PNG DPI", select("dpi", [96, 150, 300, 600], dpi))}
      <span class="space"></span><span id="fl-dims"></span></div></div>
    <div class="fl-options">${options}</div></div>
    <footer class="row wrap"><span id="fl-info" role="status" class="space">${showBoard ? n + " panels" : edit.rows.length.toLocaleString() + " plotted rows · " + edit.pol}</span>
    ${showBoard && !n ? "" : ["SVG", "PNG", "PDF", "CSV", "ZIP"].map((f) => button(f, f === "ZIP" ? "All + CSV.zip" : f === "PDF" ? "Vector PDF" : f === "CSV" && showBoard ? "CSVs.zip" : f, f === "ZIP" ? "accent" : "")).join("")}</footer>`;
    const info = get("info");
    const error = (message) => (info.textContent = message);
    click("close", () => dialog.close());
    for (const key of ["dpi", "width", "columns"])
      if (get(key))
        get(key).oninput = (e) => {
          if (!e.target.checkValidity() || !e.target.value) return;
          const v = +e.target.value;
          if (key === "width") width = v;
          else if (key === "dpi") dpi = v;
          else columns = v;
          draw();
        };
    if (showBoard) {
      panels.forEach((item, i) => {
        click("edit" + i, () => {
          edit = item;
          showBoard = false;
          render();
        });
        click("delete" + i, () => {
          panels.splice(i, 1);
          saveFigureState(true);
          render();
        });
        for (const [name, j] of [
          ["up", i - 1],
          ["down", i + 1],
        ])
          click(name + i, () => {
            [panels[i], panels[j]] = [panels[j], panels[i]];
            saveFigureState(true);
            render();
          });
      });
    } else {
      const remember = () => {
        if (!editing) styles.set(edit.key, structuredClone(st));
      };
      const refresh = () => {
        remember();
        saveFigureState();
        render();
      };
      click("reset", () => {
        Object.assign(st, defaultStyle());
        refresh();
      });
      click("copy", () => {
        const { caption, notes, labels, ...visual } = st;
        template = structuredClone(visual);
        saveFigureState();
        render();
        error("Style copied. Paste on another plot.");
      });
      click("paste", () => {
        Object.assign(st, structuredClone(template));
        refresh();
      });
      get("theme").onchange = (e) => {
        theme(st, e.target.value);
        refresh();
      };
      hues.forEach(
        (c, i) =>
          (get("c" + i).oninput = (e) => {
            st.palette[c] = e.target.value;
            remember();
            draw();
          }),
      );
      for (const k of Object.keys(st)) {
        const control = get(k);
        if (!control || k === "theme" || k === "labels") continue;
        control.oninput = () => {
          const v =
            control.type === "checkbox"
              ? control.checked
              : typeof st[k] === "number"
                ? +control.value
                : control.value;
          if (["low", "high", "scale"].includes(k)) {
            const valid =
              get("scale").value === "Original" ||
              (get("low").value !== "" &&
                get("high").value !== "" &&
                +get("low").value < +get("high").value);
            if (!valid) {
              error("Set a low z below the high z.");
              return;
            }
            st.low = +get("low").value;
            st.high = +get("high").value;
            st.scale = get("scale").value;
            error("");
          }
          st[k] = v;
          if (control.type === "range")
            control.parentElement.querySelector("output").textContent = v + "%";
          remember();
          draw();
        };
      }
      click("add", () => {
        if (!editing) {
          if (n >= 8) return error("Remove a panel before adding another.");
          panels.push(edit);
          saveFigureState(true);
        }
        board();
      });
      click("board", board);
    }
    for (const fmt of ["SVG", "PNG", "PDF", "CSV", "ZIP"])
      click(fmt, async () => {
        if (!get("width").value || !get("width").reportValidity())
          return error("Choose a width from 40 to 420 mm.");
        if (
          get("scale") &&
          get("scale").value !== "Original" &&
          !(
            get("low").value &&
            get("high").value &&
            +get("low").value < +get("high").value
          )
        )
          return error("Check heatmap limits.");
        const controls = dialog.querySelectorAll("button,input,select");
        controls.forEach((n) => (n.disabled = true));
        try {
          error("Preparing " + fmt + "…");
          const meter = document.createElement("progress");
          meter.max = 3;
          meter.setAttribute("aria-label", "Figure export");
          info.after(meter);
          try {
            await download(showBoard ? panels : [edit], showBoard, fmt, (f) => {
              error("Preparing " + f + "…");
              meter.value = ["SVG", "PDF", "PNG"].indexOf(f);
            });
          } finally {
            meter.remove();
          }
          error("Ready · " + fmt);
        } catch (e) {
          error(e.message);
        } finally {
          controls.forEach((n) => (n.disabled = false));
        }
      });
    draw();
    if (!dialog.open) dialog.showModal();
  }
  function board() {
    showBoard = true;
    edit = null;
    render();
  }
  function open(el, format) {
    const item = source(el);
    if (format !== "Style") return download([item], false, format);
    edit = item;
    showBoard = false;
    render();
  }
  function reset() {
    panels = [];
    styles.clear();
    template = null;
    const saved = p.figureSettings || {};
    columns = [1, 2, 3].includes(saved.columns) ? saved.columns : 2;
    dpi = [96, 150, 300, 600].includes(saved.dpi) ? saved.dpi : 300;
    width =
      Number.isFinite(saved.width) && saved.width >= 40 && saved.width <= 420
        ? saved.width
        : 170;
    for (const [key, value] of Object.entries(saved.styles || {}))
      styles.set(key, readStyle(value));
    if (saved.template) {
      const { caption, notes, labels, ...visual } = readStyle(saved.template);
      template = visual;
    }
    if (Array.isArray(p.figureBoard))
      p.figureBoard.slice(0, 8).forEach((item, i) => {
        try {
          const el = drawing(item.geometry);
          if (
            el?.localName !== "svg" ||
            !el.viewBox.baseVal.width ||
            !el.viewBox.baseVal.height ||
            !Array.isArray(item.rows)
          )
            return;
          panels.push({
            title: String(item.title || ""),
            pol: String(item.pol || ""),
            key: String(item.key || ""),
            origin: String(item.origin || ""),
            rows: item.rows,
            el,
            style: readStyle(saved.panels?.[i]),
          });
        } catch {
          // A damaged optional panel must never prevent access to the study.
        }
      });
    edit = null;
    dialog.close();
    dialog.replaceChildren();
  }
  dialog.addEventListener("close", () => {
    if (!dialog.open) {
      dialog.replaceChildren();
      edit = null;
    }
  });
  return { board, open, reset };
})();
