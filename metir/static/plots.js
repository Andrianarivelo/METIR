"use strict";
// Render the exact selected SVG locally. The PDF embeds a high-resolution
// lossless RGB image, while the SVG retains editable vectors and labels.
function attachPlots() {
  for (const el of $$("main svg.plot-export, #modal svg.plot-export")) {
    if (el.nextElementSibling?.classList.contains("plot-tools")) continue;
    const tools = document.createElement("div");
    tools.className = "plot-tools";
    for (const format of ["SVG", "PNG", "PDF"]) {
      const button = document.createElement("button");
      button.type = "button";
      button.title =
        "Save " +
        (el.dataset.title || el.getAttribute("aria-label")) +
        " as " +
        format;
      button.textContent = format;
      button.onclick = () => exportPlot(el, format).catch(fail);
      tools.append(button);
    }
    el.after(tools);
  }
}
async function exportPlot(el, format) {
  const view = el.viewBox.baseVal,
    clone = el.cloneNode(true);
  const title = el.dataset.title || el.getAttribute("aria-label") || page;
  const stem =
    "METIR-" + mode + "-" + title.replace(/[^\p{L}\d.-]+/gu, "-").slice(0, 100);
  const w = Math.ceil(view.width),
    h = Math.ceil(view.height);
  clone.setAttribute("width", w);
  clone.setAttribute("height", h);
  clone.insertAdjacentHTML(
    "afterbegin",
    '<rect width="100%" height="100%" fill="#111a28"/>',
  );
  const xml = new XMLSerializer().serializeToString(clone);
  if (format === "SVG") return save(stem + ".svg", xml, "image/svg+xml");
  const img = new Image(),
    url = URL.createObjectURL(new Blob([xml], { type: "image/svg+xml" }));
  try {
    img.src = url;
    await img.decode();
    const canvas = document.createElement("canvas");
    const scale = Math.min(3, 6000 / Math.max(w, h));
    canvas.width = w * scale;
    canvas.height = h * scale;
    canvas.getContext("2d").drawImage(img, 0, 0, canvas.width, canvas.height);
    if (format === "PNG") {
      const blob = await new Promise((resolve) =>
        canvas.toBlob(resolve, "image/png"),
      );
      if (!blob) throw Error("Image export failed.");
      return save(stem + ".png", blob, "image/png");
    }
    save(stem + ".pdf", await plotPDF(canvas, w, h), "application/pdf");
  } finally {
    URL.revokeObjectURL(url);
  }
}
// The PDF cross-reference table needs byte offsets, including binary streams.
async function plotPDF(canvas, w, h) {
  const { width, height } = canvas;
  const pixels = canvas.getContext("2d").getImageData(0, 0, width, height).data;
  const rgb = new Uint8Array(width * height * 3);
  for (let i = 0, j = 0; i < pixels.length; i += 4) {
    rgb[j++] = pixels[i];
    rgb[j++] = pixels[i + 1];
    rgb[j++] = pixels[i + 2];
  }
  const zipped = new Blob([rgb])
    .stream()
    .pipeThrough(new CompressionStream("deflate"));
  const data = await new Response(zipped).arrayBuffer();
  const parts = [],
    positions = [];
  let size = 0;
  function append(chunk) {
    parts.push(chunk);
    size += typeof chunk === "string" ? chunk.length : chunk.byteLength;
  }
  function object(id, body) {
    positions.push(size);
    append(id + " 0 obj\n" + body + "\nendobj\n");
  }
  append("%PDF-1.4\n");
  object(1, "<< /Type /Catalog /Pages 2 0 R >>");
  object(2, "<< /Type /Pages /Kids [3 0 R] /Count 1 >>");
  object(
    3,
    `<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${w} ${h}] /Resources << /XObject << /Plot 5 0 R >> >> /Contents 4 0 R >>`,
  );
  const draw = `q ${w} 0 0 ${h} 0 0 cm /Plot Do Q`;
  object(4, `<< /Length ${draw.length} >>\nstream\n${draw}\nendstream`);
  positions.push(size);
  append(
    `5 0 obj\n<< /Type /XObject /Subtype /Image /Width ${width} /Height ${height} /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /FlateDecode /Length ${data.byteLength} >>\nstream\n`,
  );
  append(data);
  append("\nendstream\nendobj\n");
  const start = size;
  append("xref\n0 6\n0000000000 65535 f \n");
  for (const offset of positions)
    append(String(offset).padStart(10, "0") + " 00000 n \n");
  append(`trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n${start}\n%%EOF\n`);
  return new Blob(parts, { type: "application/pdf" });
}
