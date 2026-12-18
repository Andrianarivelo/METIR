"use strict";
// A mass, time or sample column is a scientific choice. Show representative
// values before importing and require explicit selection of abundances.
async function mapColumns(file, pol, title) {
  const { columns, first, count } = await api("area-preview", {
    name: file.name,
    bytes: await bytes(file),
  });
  const guess = (re) =>
    columns.find((c) => re.test(c.toLowerCase().replace(/[^a-z]/g, ""))) || "";
  const rt = guess(
    /^(?:rt|rtmed|rtmin|rtsec|retentiontime|averagertmin|averagert|rowretentiontime)$/,
  );
  const column = (id, caption, value) =>
    `<label>${caption}${sel("map-" + id, ["", ...columns], value)}</label>`;
  overlay(
    "Map feature columns · " + pol,
    `<p>${esc(file.name)} · ${count.toLocaleString()} features · Check the suggested columns and the time unit against your export.</p>
 <div class="raw-form">${column("id", "Feature ID", guess(/^(?:rowid|featureid|id|alignmentid|feature|name)$/))}
 ${column("mz", "m/z", guess(/^(?:mz|mzmed|averagemz|rowmz)$/))}
 ${column("rt", "Retention time", rt)}
 <label>RT unit${sel("map-unit", ["min", "s"], /rtmed|sec/i.test(rt) ? "s" : "min")}</label></div>
 <div class="row wrap"><h3>Sample intensities</h3><span id="map-count" class="mint"></span><b class="space"></b><input type="search" id="map-filter" placeholder="Filter columns" aria-label="Filter columns"><button id="map-visible">Select visible</button><button id="map-clear">Clear</button></div>
 <p class="small">Only tick sample columns. Leave out QC summaries, p values, annotations and internal statistics. The right-hand values come from the first feature.</p>
 <div id="map-list">${columns.map((c, i) => `<label><input type="checkbox" value="${i}"><strong>${esc(c)}</strong><span>${esc(crop(String(first[c] ?? ""), 32))}</span></label>`).join("")}</div>
 <button id="map-confirm" class="accent">Import mapped table</button>`,
    true,
  );
  const inputs = $$("#map-list input");
  function spec() {
    return Object.fromEntries(
      ["id", "mz", "rt", "unit"].map((k) => [k, $("#map-" + k).value]),
    );
  }
  function samples() {
    return inputs.filter((i) => i.checked).map((i) => columns[i.value]);
  }
  function update() {
    const { id, mz, rt } = spec();
    const q = $("#map-filter").value.toLowerCase();
    inputs.forEach((i, j) => {
      i.disabled = [id, mz, rt].includes(columns[j]);
      if (i.disabled) i.checked = false;
      i.parentElement.hidden = !columns[j].toLowerCase().includes(q);
    });
    $("#map-count").textContent = samples().length + " selected";
    $("#map-confirm").disabled =
      !samples().length ||
      ![id, mz, rt].every(Boolean) ||
      new Set([id, mz, rt]).size !== 3;
  }
  for (const i of $$("#modal input,#modal select")) i.oninput = update;
  $("#map-visible").onclick = () => {
    for (const i of inputs)
      if (!i.disabled && !i.parentElement.hidden) i.checked = true;
    update();
  };
  $("#map-clear").onclick = () => {
    for (const i of inputs) i.checked = false;
    update();
  };
  $("#map-confirm").onclick = () =>
    importAligned(file, pol, title, { ...spec(), samples: samples() }).catch(
      fail,
    );
  update();
}

// Spectra are inspected separately from aligned features. Scan numbers, file
// order and names are deliberately never used as feature joins.
function spectrumDialog() {
  const records = [];
  overlay(
    "Spectrum viewer",
    `<div class="row wrap"><button class="accent" id="sp-load">Open peak list</button><button id="sp-demo">Try example pair</button><button id="sp-study">Study fragments</button></div>
 <p>MGF, MSP, MS2, DTA or two-column m/z and intensity lists · 16 MiB per file. Open another file to compare. Spectra stay here until you close this window.</p>
 <div id="sp-controls" hidden><div class="raw-form"><label>Upper spectrum<select id="sp-a"></select></label><label>Lower spectrum<select id="sp-b"></select></label><label>Minimum % of base peak<input id="sp-min" type="number" step="any" min="0" max="100" value="0"></label>
 <label>Low m/z<input id="sp-lo" type="number" min="0" step="any" placeholder="Auto"></label><label>High m/z<input id="sp-hi" type="number" min="0" step="any" placeholder="Auto"></label><label>Labels${sel("sp-labels", ["0", "3", "5", "10"], "3")}</label></div>
 <div id="sp-figure"></div><p class="small">Each side uses its own base peak as 100%. CSV includes the original intensity and signed display value for every visible peak. Visual overlap alone cannot establish identity.</p></div>`,
    true,
  );
  function draw() {
    $("#err").textContent = "";
    const a = records[+$("#sp-a").value],
      b = records[+$("#sp-b").value];
    const rows = [];
    const low = +$("#sp-lo").value,
      high = +$("#sp-hi").value || Infinity;
    for (const [item, sign] of [
      [a, 1],
      [b, -1],
    ]) {
      if (!item) continue;
      const max = item.peaks.reduce((m, p) => Math.max(m, p[1]), 0);
      for (const [mz, intensity] of item.peaks) {
        const relative = (100 * intensity) / (max || 1);
        if (mz >= low && mz <= high && relative >= +$("#sp-min").value)
          rows.push({
            source: item.file,
            spectrum: item.title,
            precursor: item.precursor,
            ion: item.polarity,
            side: sign === 1 ? "upper" : "lower",
            mz,
            intensity,
            percent: relative,
            display: sign * relative,
          });
      }
    }
    if (
      !rows.length ||
      rows.length > 15000 ||
      !$$("#sp-controls input").every((v) => v.checkValidity())
    ) {
      $("#sp-figure").innerHTML = empty(
        "Check the range",
        "Choose a valid intensity and m/z window with 1 to 15,000 peaks.",
      );
      return;
    }
    const min = $("#sp-lo").value
      ? low
      : Math.max(0, Math.floor(Math.min(...rows.map((x) => x.mz))) - 5);
    const max =
      high === Infinity
        ? Math.ceil(Math.max(...rows.map((x) => x.mz))) + 5
        : high;
    if (max <= min) {
      $("#sp-figure").textContent = "Increase the high m/z.";
      return;
    }
    const base = b ? 190 : 280,
      span = b ? 128 : 220,
      H = b ? 417 : 338;
    const X = (m) => 70 + (740 * (m - min)) / (max - min),
      Y = (v) => base - (span * v) / 100;
    let body = "";
    for (let i = 0; i < 6; i++)
      body += label(70 + 148 * i, H - 28, short(min + ((max - min) * i) / 5));
    body += label(430, H - 6, "m/z", "middle", ink, 14);
    for (const v of b ? [-100, -50, 0, 50, 100] : [0, 25, 50, 75, 100])
      body +=
        line(70, Y(v), 810, Y(v), v ? grid : muted) +
        label(60, Y(v) + 4, Math.abs(v) + "%", "end");
    for (const [item, side, c] of [
      [a, "upper", colors[0]],
      [b, "lower", colors[1]],
    ]) {
      if (!item) continue;
      body += label(
        70,
        side === "upper" ? 22 : 366,
        crop(
          item.title +
            (item.precursor ? " · precursor " + item.precursor : "") +
            " · " +
            item.polarity,
          85,
        ),
        "start",
        c,
        14,
      );
      const peaks = rows
        .filter((v) => v.side === side)
        .sort((a, b) => b.intensity - a.intensity);
      peaks.forEach(({ mz, intensity, display }, i) => {
        const x = X(mz),
          y = Y(display);
        body += `<g><title>${esc(mz + " · " + intensity)}</title>${line(x, base, x, y, c, 'stroke-width="1.7"')}</g>`;
        if (i < +$("#sp-labels").value)
          body += label(
            x,
            y + (side === "upper" ? -7 : 15),
            fmt(mz, 4),
            "middle",
            ink,
            11,
          );
      });
    }
    $("#sp-figure").innerHTML = svg(
      860,
      H,
      body,
      b ? "Mirror spectra" : "Mass spectrum",
      rows,
    );
    attachPlots();
  }
  function add(data, name) {
    if (!data.length)
      throw Error("No measured fragments in this study. Try the example pair.");
    if (records.length + data.length > 5000)
      throw Error("Open fewer than 5,001 records at once.");
    const old = records.length,
      upper = $("#sp-a").value;
    records.push(...data.map((row) => ({ ...row, file: name })));
    const list = records
      .map(
        (s, i) =>
          `<option value="${i}">${i + 1} · ${esc(s.title)} · ${esc(s.file)}</option>`,
      )
      .join("");
    $("#sp-a").innerHTML = list;
    $("#sp-a").value = upper || "0";
    $("#sp-b").innerHTML = '<option value="-1">None</option>' + list;
    $("#sp-b").value = old ? String(old) : records.length > 1 ? "1" : "-1";
    $("#sp-controls").hidden = false;
    draw();
  }
  $("#sp-load").onclick = () =>
    choose(".mgf,.msp,.ms2,.dta,.csv,.tsv,.txt", async (file) => {
      if (file.size > 16 * 1024 ** 2)
        throw Error("Select a peak list up to 16 MiB.");
      add(
        await api("spectra", { name: file.name, bytes: await bytes(file) }),
        file.name,
      );
    });
  $("#sp-demo").onclick = () =>
    add(
      [0, 1].map((i) => ({
        title: "Simulated " + (i ? "reference" : "query"),
        precursor: "205.0972",
        polarity: "+",
        peaks: i
          ? [
              [77, 19],
              [118.065, 38],
              [146.06, 50],
              [188.071, 86],
            ]
          : [
              [76, 7],
              [118.064, 24],
              [146.061, 66],
              [188.07, 100],
            ],
      })),
      "Demo",
    );
  $("#sp-study").onclick = () => {
    try {
      add(
        all()
          .filter((f) => f.fragment)
          .map((f) => ({
            title: f.key + " · " + f.fragment.sample,
            precursor: f.fragment.precursor,
            polarity: f.mode,
            peaks: f.fragment.peaks,
          })),
        p.title,
      );
    } catch (e) {
      fail(e);
    }
  };
  for (const field of $$("#sp-controls input,#sp-controls select"))
    field.oninput = draw;
}
