"use strict";
// Search stays local unless the user explicitly follows a link or requests
// the existing PubChem / KEGG lookup. Keep the last measured scan per polarity
// as a snapshot. A text lookup never changes saved assignments or scan results.
const references = (() => {
  const adducts = {
    POS: ["[M+H]+", "[M+Na]+", "[M+NH4]+", "[M+K]+"],
    NEG: ["[M-H]-", "[M+Cl]-", "[M+HCOO]-", "[M+CH3COO]-"],
  };
  let scan,
    hits,
    active,
    offset,
    scope,
    focused,
    text,
    corroborated,
    tolerance,
    forms,
    manualMass;
  const pageSize = 80;
  function reset() {
    scan = hits = active = null;
    offset = 0;
    scope = "All measured ions";
    text = "";
    corroborated = false;
    tolerance = 5;
    forms = adducts[mode].slice(0, 1);
    focused = "";
    manualMass = "";
    const saved = p.referenceScans?.[mode];
    if (saved?.settings && Array.isArray(saved.scan?.rows) && saved.scan.refs) {
      scan = saved.scan;
      const options = saved.settings;
      scope = options.scope;
      focused = options.focused;
      tolerance = options.ppm;
      forms = options.adducts;
      manualMass = options.manualMass ?? "";
    }
  }
  function focus(feature) {
    reset();
    scan = null;
    if (feature?.mode === mode && feature.mz > 0) {
      focused = feature.key;
      scope = "Current ion";
    }
  }
  function layout() {
    const f = p.features[focused || selected];
    const scopes = [
      "All measured ions",
      "Selected for MS²",
      ...(activeData() ? ["Retained"] : []),
      ...(f?.mode === mode && f.mz > 0 ? ["Current ion"] : []),
      "Enter m/z",
    ];
    if (!scopes.includes(scope)) scope = scopes[0];
    const controls = `<div class="ref-controls pad">
      <div class="row wrap">
      <label>Scan scope${sel("ref-scope", scopes, scope)}</label>
      <label id="ref-manual-label" ${scope === "Enter m/z" ? "" : "hidden"}>Measured m/z<input id="ref-mass" type="number" step="any" min="0" value="${esc(manualMass)}" placeholder="205.09715"></label>
      <label>Tolerance (ppm)<input id="ref-ppm" type="number" min=".1" max="50" step=".1" value="${esc(tolerance)}"></label>
      <div class="row wrap">${adducts[mode].map((a) => `<label class="ref-form"><input type="checkbox" name="ref-form" value="${a}" ${forms.includes(a) ? "checked" : ""}>${a}</label>`).join("")}</div>
      <b class="space"></b><button class="accent" id="ref-run">${icon("search")} Scan offline</button>
      </div>
      <div class="small" id="ref-summary"></div></div>`;
    return (
      card("ChEBI · mass scan", controls, `<span class="tag">Offline</span>`) +
      card(
        "Find a reference",
        `<div class="pad"><div class="row"><input class="space" id="ref-query" placeholder="Name, formula, class, InChIKey, KEGG or ChEBI ID" aria-label="Local ChEBI query" value="${esc(lastSearch)}"><button id="ref-find" class="soft">Search offline</button></div>
      <div class="row wrap suggest">${["Tryptophan", "C6H13NO2", "bile acid", "C00078"].map((q) => `<button data-example="${q}">${q}</button>`).join("")}</div></div>`,
      ) +
      '<div id="ref-results"></div>' +
      '<p class="small">ChEBI 258 · 33,352 curated neutral entries · selected and standardized by METIR. <a target="_blank" rel="noopener" href="https://www.ebi.ac.uk/chebi/">EMBL-EBI ↗</a> · <a target="_blank" rel="noopener" href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0 ↗</a>. A match suggests candidates. Establish identity with fragmentation and a retention-time standard.</p>'
    );
  }
  function ions() {
    const retained =
      scope === "Retained"
        ? new Set(
            activeData()
              ?.metrics.filter((m) => m.retained)
              .map((m) => m.id),
          )
        : null;
    return all().filter(
      (f) =>
        f.mz > 0 &&
        (scope === "Current ion"
          ? f.key === (focused || selected)
          : scope === "Selected for MS²"
            ? f.target
            : retained
              ? retained.has(f.id)
              : true),
    );
  }
  function summary() {
    const one =
      scope === "Current ion" ? p.features[focused || selected] : null;
    $("#ref-manual-label").hidden = scope !== "Enter m/z";
    $("#ref-summary").textContent =
      scope === "Enter m/z"
        ? "Test one m/z without adding a study feature."
        : one
          ? `#${one.id} · m/z ${fmt(one.mz, 5)}`
          : `${ions().length.toLocaleString()} ions in ${mode} · only masses and candidate identifiers are compared locally.`;
  }
  async function run() {
    forms = $$('input[name="ref-form"]:checked').map((el) => el.value);
    tolerance = Number($("#ref-ppm").value);
    const list =
      scope === "Enter m/z"
        ? [{ key: "manual", mode, mz: Number($("#ref-mass").value) }]
        : ions().map((f) => ({
            key: f.key,
            mode,
            mz: f.mz,
            inchikey: compound(f)?.inchikey || "",
            formula: compound(f)?.formula || f.canopus?.formula || "",
          }));
    if (!forms.length || !(tolerance >= 0.1 && tolerance <= 50))
      throw Error("Choose an adduct and 0.1–50 ppm.");
    if (!list.length || !list[0].mz)
      throw Error("Choose measured ions or enter an m/z.");
    const study = p;
    const result = await background(
      "scan",
      {
        project: { ions: list },
        mode,
        settings: { ppm: tolerance, adducts: forms },
      },
      "Searching local ChEBI",
    );
    if (p !== study) return;
    scan = result;
    manualMass = scope === "Enter m/z" ? list[0].mz : "";
    (p.referenceScans ??= {})[mode] = {
      scan,
      settings: {
        scope,
        focused: scope === "Current ion" ? list[0].key : "",
        manualMass,
        ppm: tolerance,
        adducts: forms,
      },
    };
    if (!p.demo) journal("Saved offline ChEBI scan", { preserveDual: true });
    hits = null;
    text = "";
    corroborated = false;
    offset = 0;
    results();
  }
  async function find() {
    const input = $("#ref-query");
    const q = input.value.trim();
    const found = await api("offline", { query: q });
    if (!input.isConnected || q !== input.value.trim()) return;
    lastSearch = q;
    hits = found;
    scan = null;
    offset = 0;
    results();
  }
  function filtered() {
    if (!scan) return hits?.records || [];
    return scan.rows.filter((r) => {
      if (corroborated && r.basis === "Mass only") return false;
      const ref = scan.refs[r.ref];
      return (
        !text ||
        [r.key, ref.id, ref.name, ref.formula, ref.key, ...ref.parents]
          .join(" ")
          .toLowerCase()
          .includes(text)
      );
    });
  }
  function results() {
    const target = $("#ref-results");
    if (!scan && !hits) return;
    const heading = scan
      ? `${esc(scan.matched)} of ${esc(scan.scanned)} ions matched · ${scan.rows.length.toLocaleString()} pairs`
      : `${hits.total.toLocaleString()} references · ${esc(lastSearch)}`;
    const settings = scan
      ? `±${esc(scan.ppm)} ppm · ${esc(scan.adducts.join(" / "))} · Snapshot of candidate keys and formulas at scan time. Scan again after changes. Isomers can have the same mass.`
      : hits.total > 100
        ? "Showing the first 100 records. Narrow your search for more specific results."
        : "Reference records, independent of the study.";
    const filters = scan
      ? `<div class="row wrap ref-filters"><input placeholder="Filter ID, name or formula" id="ref-filter" aria-label="Filter scan results"><label class="ref-form"><input type="checkbox" id="ref-confirm">Key or formula agreement</label><b class="space"></b><button id="ref-csv">${icon("download")} Matches CSV</button></div>`
      : "";
    target.innerHTML = card(
      heading,
      `<div class="pad"><div class="small">${settings}</div>${filters}</div><div class="ref-split"><div id="ref-list"></div><div id="ref-detail"></div></div>`,
    );
    if (scan) {
      $("#ref-filter").value = text;
      $("#ref-confirm").checked = corroborated;
      $("#ref-filter").oninput = (e) => {
        text = e.target.value.toLowerCase();
        offset = 0;
        list();
      };
      $("#ref-confirm").onchange = (e) => {
        corroborated = e.target.checked;
        offset = 0;
        list();
      };
      $("#ref-csv").onclick = () =>
        csv("ChEBI-scan", [
          [
            "polarity",
            "feature",
            "observed_mz",
            "adduct",
            "theoretical_mz",
            "ppm",
            "matches_per_ion",
            "agreement",
            "ChEBI",
            "name",
            "formula",
            "inchikey",
            "parent_classes",
            "source_release",
            "tolerance_ppm",
            "demo",
          ],
          ...filtered().map((r) => {
            const f = scan.refs[r.ref];
            return [
              mode,
              r.key,
              r.mz,
              r.adduct,
              r.theory,
              r.ppm,
              esc(r.count),
              r.basis,
              f.id,
              f.name,
              f.formula,
              f.key,
              f.parents.join(" / "),
              scan.release,
              scan.ppm,
              !!p.demo,
            ];
          }),
        ]);
    }
    list();
    target.scrollIntoView({ block: "nearest" });
  }
  function list() {
    const data = filtered();
    const shown = data.slice(offset, offset + pageSize);
    const headers = scan
      ? ["Ion", "Candidate", "Ion form", "ppm", "Agreement", "Pairs"]
      : ["ChEBI", "Name", "Formula", "Neutral Da"];
    const body = shown
      .map((r, i) => {
        const f = scan ? scan.refs[r.ref] : r;
        const cells = scan
          ? [
              esc(p.features[r.key]?.id || "Manual"),
              esc(crop(f.name, 31)),
              esc(r.adduct),
              fmt(r.ppm, 2),
              esc(r.basis),
              r.count,
            ]
          : [esc(f.id), esc(crop(f.name, 33)), esc(f.formula), fmt(f.mass, 5)];
        return `<tr data-ref="${i}" tabindex="0">${cells.map((c) => "<td>" + c + "</td>").join("")}</tr>`;
      })
      .join("");
    const controls =
      data.length > pageSize
        ? `<div class="row ref-pages"><button id="ref-prev" ${!offset ? "disabled" : ""}>Previous</button>${offset + 1}–${offset + shown.length} of ${data.length}<button id="ref-next" ${offset + shown.length === data.length ? "disabled" : ""}>Next</button></div>`
        : "";
    $("#ref-list").innerHTML = body
      ? `<div class="scroll"><table><thead><tr>${headers.map((h) => "<th>" + h + "</th>").join("")}</tr></thead><tbody>${body}</tbody></table></div>${controls}`
      : empty(
          "No matches",
          "Check the spelling, polarity, adduct or mass calibration. The offline subset has limited coverage.",
        );
    if (controls) {
      $("#ref-prev").onclick = () => {
        offset -= pageSize;
        list();
      };
      $("#ref-next").onclick = () => {
        offset += pageSize;
        list();
      };
    }
    $("#ref-detail").innerHTML = "";
    for (const tr of $$("[data-ref]")) {
      tr.onclick = () => {
        $(".ref-split .chosen")?.classList.remove("chosen");
        tr.classList.add("chosen");
        detail(shown[+tr.dataset.ref]).catch(fail);
      };
      tr.onkeydown = (e) => {
        if (e.key === "Enter") tr.click();
      };
    }
    $("[data-ref]")?.click();
  }
  async function detail(r) {
    active = r;
    const f = scan ? scan.refs[r.ref] : r,
      ion = scan && p.features[r.key]?.mz === r.mz && p.features[r.key];
    const pinned =
      ion?.reference?.id === f.id && ion?.reference?.adduct === r.adduct;
    const website = (title, base, value) =>
      `<a href="${base}${encodeURIComponent(value)}" target="_blank" rel="noopener noreferrer">${esc(title)} ↗</a>`;
    $("#ref-detail").innerHTML =
      `<div class="over">CHEBI:${esc(f.id)} · ${esc(f.formula)}</div><h3>${esc(f.name)}</h3>
      <img alt="Reference structure" id="ref-drawing">
      <div class="small">${fmt(f.mass, 6)} Da${scan ? " · theoretical m/z " + fmt(r.theory, 6) + "<br>Measured " + fmt(r.mz, 6) + " · " + fmt(r.ppm, 3) + " ppm" : ""}</div>
      <p>${esc(f.parents.join(" · "))}</p><p class="small">${esc(f.roles.join(" · "))}</p><div class="mono small">${esc(f.key)}</div>
      <div class="row wrap links">${website("ChEBI", "https://www.ebi.ac.uk/chebi/searchId.do?chebiId=", "CHEBI:" + f.id)}${f.kegg ? website("KEGG", "https://www.kegg.jp/entry/", f.kegg) : ""}${website("PubChem", "https://pubchem.ncbi.nlm.nih.gov/#query=", f.key)}</div>
      ${ion ? `<div class="row wrap"><button class="soft" id="ref-pin">${pinned ? "Unpin" : "Pin hypothesis"}</button><button data-key="${esc(ion.key)}">Explore #${esc(ion.id)}</button></div><p class="small">One pin per ion. Pinning replaces its previous hypothesis and leaves SIRIUS candidates intact.</p>` : ""}`;
    if (ion)
      $("#ref-pin").onclick = () => {
        if (pinned) matching.unpin(ion);
        else {
          delete ion.matchPreview;
          delete ion.matchLocked;
          ion.reference = {
            method: "manual",
            source: "ChEBI",
            smiles: f.smiles,
            id: f.id,
            name: f.name,
            formula: f.formula,
            inchikey: f.key,
            adduct: r.adduct,
            ppm: r.ppm,
            release: scan.release,
          };
        }
        journal(
          (pinned ? "Removed" : "Pinned") + " ChEBI hypothesis · #" + ion.id,
        );
        matching.refresh();
        detail(r).catch(fail);
      };
    const img = $("#ref-drawing"),
      out = await api("draw", { smiles: f.smiles });
    if (img.isConnected && active === r && out.svg)
      img.src =
        "data:image/svg+xml;charset=utf-8," + encodeURIComponent(out.svg);
  }
  function bind() {
    $("#ref-scope").onchange = (e) => {
      scope = e.target.value;
      summary();
    };
    $("#ref-run").onclick = () => run().catch(fail);
    $("#ref-find").onclick = () => find().catch(fail);
    $("#ref-query").onkeydown = (e) => {
      if (e.key === "Enter") $("#ref-find").click();
    };
    for (const example of $$("[data-example]"))
      example.onclick = () => {
        $("#ref-query").value = example.dataset.example;
        $("#ref-find").click();
      };
    summary();
    if (scan || hits) results();
  }
  return { layout, bind, reset, focus };
})();
