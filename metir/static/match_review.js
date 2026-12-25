"use strict";

// Evidence, the reviewer's choice and the statistical comparison are three
// independent axes. A manual pin must never add points or alter a feature q.
const matchReview = (() => {
  const count = (n) => n.toLocaleString("en-US");
  // Large isomer lists share identical evidence by index within this run.
  const resolved = new WeakMap();
  function checks(r, row) {
    const base = row?.evidenceOf == null ? row : r.rows[row.evidenceOf];
    if (!base?.evidenceParts) return base?.evidence;
    if (!resolved.has(base)) {
      const evidence = {};
      for (const [i, idx] of base.evidenceParts.entries())
        evidence[r.evidenceOrder[i]] = r.evidencePool[idx];
      resolved.set(base, evidence);
    }
    return resolved.get(base);
  }
  const isPin = (f, row) =>
    Boolean(
      row &&
        f.reference?.inchikey === row.ref &&
        f.reference.adduct === row.adduct,
    );
  function confidence(r, row) {
    if (!row) return "Poor";
    if (row.confidence) return row.confidence;
    // Projects saved with scorer 1.0 still have the raw checks.
    if (row.eligible) return "Good";
    const e = checks(r, row);
    const support = [
      "ms2",
      "ms2query",
      "mist",
      "retention",
      "sirius",
      "isotope",
      "adduct",
    ].some((k) => e[k]?.status === "support");
    return row.score >= 45 &&
      support &&
      !row.isotopeChild &&
      !Object.values(e).some((v) => v.status === "conflict")
      ? "Average"
      : "Poor";
  }
  const badge = (value) =>
    `<span class="am-badge" data-grade="${value}">${value}</span>`;
  function decision(f) {
    if (f.reference?.kind === "shared") return "Shared MS² pin";
    if (f.reference)
      return f.reference.method === "auto" ? "Auto-pinned" : "Manually pinned";
    if (f.matchLocked) return "Unpinned · locked";
    if (f.choice != null) return "Imported choice";
    if (["Hold", "Exclude"].includes(f.status)) return f.status;
    if (f.matchPreview?.kind === "review") return "Ambiguous review";
    return f.matchPreview ? "Provisional" : "Unassigned";
  }
  // Imported q values belong to their own effect. Never use an ASCA+ profile
  // q, a loading, an invalid test or a database score as a feature test.
  const valid = (q) => Number.isFinite(q) && q >= 0 && q <= 1;
  function comparisons(r, features, stats) {
    const s = r.screen;
    if (s) return [{ ...s, label: "ASCA+ · " + s.term }];
    const out = [];
    if (stats?.tests) {
      const term = stats.contrasts[1] + " − " + stats.contrasts[0];
      out.push({
        label: "Statistics · " + term,
        term,
        method: (stats.method || "Welch") + " · BH",
        alpha: 0.05,
        strict: true,
        tests: Object.fromEntries(
          stats.tests
            .filter((t) => t.valid && valid(t.q))
            .map((t) => [t.key, t]),
        ),
      });
    }
    const imported = new Map();
    for (const f of features) {
      for (const [effect, test] of Object.entries(f.effects || {})) {
        if (test.source === "fit" || !valid(test.q)) continue;
        if (!imported.has(effect))
          imported.set(effect, {
            label: "Imported · " + effect,
            term: effect,
            method: "Imported feature q",
            alpha: r.settings.alpha,
            tests: Object.create(null),
          });
        imported.get(effect).tests[f.key] = test;
      }
    }
    return out.concat([...imported.values()]);
  }
  function windowFor(test, settings) {
    if (!test) return null;
    const percent = settings.nearPercent ?? 20;
    const upper =
      test.nearLimit ??
      Math.min(1, Number((test.alpha * (1 + percent / 100)).toPrecision(15)));
    return { ...test, upper, percent };
  }
  function significance(test, key) {
    const q = test?.tests[key]?.q;
    if (!valid(q)) return "No feature q";
    if (test.strict ? q < test.alpha : q <= test.alpha) return "Significant";
    if (test.percent > 0 && q <= test.upper) return "Near significance";
    return "Above window";
  }
  function threshold(test) {
    if (!test)
      return "No feature q available. Run Statistics, import feature q values or use ASCA+ → Review all.";
    const cutoff = `Significant q ${test.strict ? "<" : "≤"} ${test.alpha}`;
    return (
      cutoff +
      (test.percent && test.upper > test.alpha
        ? ` · Near ${test.alpha} ${test.strict ? "≤" : "<"} q ≤ ${test.upper}`
        : " · Near window off")
    );
  }
  function summary(r, group, test) {
    const { rows, f, key } = group;
    const pin = f.reference ? rows.find((x) => isPin(f, x)) : null;
    const row = pin || rows[0];
    const grade = confidence(r, row);
    const state = decision(f),
      significanceFlag = significance(test, key);
    const sharedInRun =
      f.reference?.kind === "shared" &&
      rows.some((x) =>
        f.reference.connectivity?.split(" / ").includes(x.ref.slice(0, 14)),
      );
    return {
      row,
      grade,
      state,
      significanceFlag,
      review:
        !f.reference &&
        (grade !== "Good" ||
          significanceFlag === "Near significance" ||
          !r.settings.autoPin),
      outside: Boolean(f.reference && !pin && !sharedInRun),
    };
  }
  const filters = [
    "All ions",
    "Strong leaders",
    "Average leaders",
    "Needs review",
    "Good",
    "Average",
    "Poor",
    "Near significance",
    "Significant",
    "No feature q",
    "Above window",
    "Pinned",
    "Auto-pinned",
    "Shared MS² pin",
    "Ambiguous review",
    "Manually pinned",
    "Unpinned · locked",
    "Provisional",
    "HMDB candidates",
    "LIPID MAPS",
    "METLIN",
    "MS-DIAL lipid leads",
    "MS-DIAL screen passed",
    "Matched",
    "Unmatched",
    "Multiple candidates",
    "MS2Query neighbors",
    "MS2Query support",
    "MIST support",
    "Verified MS²",
  ];
  function accepts(g, filter) {
    switch (filter) {
      case "All ions":
        return true;
      case "Strong leaders":
        return Boolean(g.rows[0]?.eligible);
      case "Average leaders":
        return g.leaderGrade === "Average";
      case "Needs review":
        return g.review;
      case "Pinned":
        return Boolean(g.f.reference);
      case "Multiple candidates":
        return g.rows.length > 1;
      case "HMDB candidates":
        return g.human >= 0;
      case "MS2Query neighbors":
        return g.hasNeighbors;
      case "MS-DIAL lipid leads":
        return g.lipidLeads;
      case "MS-DIAL screen passed":
        return g.hasLipids;
      case "LIPID MAPS":
      case "METLIN":
      case "MS2Query support":
      case "MIST support":
      case "Verified MS²":
        return g.ranks?.[filter] >= 0;
      case "Matched":
        return !!g.rows.length;
      case "Unmatched":
        return !g.rows.length;
      default:
        return [g.grade, g.significanceFlag, g.state, g.level].includes(filter);
    }
  }

  // Many isomers can share a mass. Cache the connectivity check per feature
  // so a CSV export with thousands of alternatives stays linear.
  const ambiguous = new WeakMap();
  function sharedConnectivity(rows, row) {
    if (!ambiguous.has(rows)) {
      const first = new Map(),
        shared = new Set();
      for (const { ref } of rows) {
        const prefix = ref.slice(0, 14);
        if (first.has(prefix) && first.get(prefix) !== ref) shared.add(prefix);
        else first.set(prefix, ref);
      }
      ambiguous.set(rows, shared);
    }
    return ambiguous.get(rows).has(row.ref.slice(0, 14));
  }

  // First resolve contradictory measurements. Only then suggest additional
  // evidence. Scores, cutoffs and alternatives come from the recorded run.
  function advice(r, rows, row, f) {
    if (!row)
      return f.mz > 0
        ? "Check polarity and the expected ion form. Verify calibration against a known peak, then check library coverage or predict a formula."
        : "Import a precursor m/z for this feature ID before attempting a mass search.";
    const e = checks(r, row),
      cfg = r.settings;
    const conflicts = {
      quality:
        "Compare the blank and pooled QC traces with the sample peak. Check for carryover and unstable integration.",
      retention:
        "Check that the standard used the same LC method and retention time units. Compare the chromatograms for a second peak.",
      isotope:
        "Inspect the M+1 and M+2 peak shapes for overlap or a different charge state.",
      adduct:
        "Compare coelution and peak shapes for the proposed ion partners.",
      formula:
        "Check the neutral formula, charge, adduct and any salts in the reference structure.",
      ms2: "Inspect the fragment spectrum for co-isolation, precursor mismatch or a different adduct.",
      sirius:
        "Compare the imported full key, formula and adduct with this reference.",
    };
    if (row.isotopeChild)
      return "Inspect the lighter coeluting ion and isotope spacing before treating this as a separate molecule.";
    for (const [name, text] of Object.entries(conflicts))
      if (e[name]?.status === "conflict") return text;
    if (cfg.workflow === "tiers" && row.rank===1 && row.spectralGap != null && (row.spectralGap<=0 || row.spectralGap+1e-12 < cfg.minSpectralGap))
      return "Competing spectra are too similar. Compare diagnostic ions and run the competing standards on the same method.";
    if (cfg.workflow === "odds" && !row.eligible) {
      if (rows[0].odds?.confidence == null)
        return "Link a measured MS² spectrum to this ion. Check that its precursor and ion form agree with the feature.";
      if (row.rank > 1 && !row.odds?.leader)
        return "Compare this structure with the leader. Look for a fragment that only one of them can form.";
    }
    if (row.eligible)
      return "Check diagnostic fragments and retention time against an authentic standard before reporting this structure.";
    if (row.pinLabel?.unresolved === "Tautomer")
      return "The candidates are tautomers. Their hydrogens move in solution and fragments rarely separate them. Report the shared name.";
    if (sharedConnectivity(rows, row))
      return "Several structures share connectivity. Compare stereochemistry and use standards on a method that separates these isomers. Mass alone cannot resolve them.";
    if (
      cfg.requireQC &&
      (e.quality.qcRsd == null || e.quality.blankRatio == null)
    )
      return "Label the blanks and pooled QCs in Metadata and reprocess to check background and reproducibility.";
    if (
      cfg.workflow !== "odds" &&
      (row.rank > 1 || (row.gap != null && row.gap < cfg.margin))
    )
      return (
        "Compare ranks " +
        (row.rank > 1 ? "1 and " + row.rank : "1 and 2") +
        " for diagnostic fragments, adducts and same-method retention times. If they tie, retain the shared family."
      );
    if (e.formula.status !== "support") return conflicts.formula;
    if (["Hold", "Exclude"].includes(f.status))
      return "Inspect the held or excluded feature in Explore and review its quality before changing its status.";
    if (cfg.workflow === "odds")
      return "Confirm with a same-method standard. A reference spectrum of this structure in a local library can also raise a low confidence.";
    if (e.ms2.status === "disabled")
      return "Enable MS² in Settings and compare a measured spectrum with a reference for this adduct.";
    if (!e.ms2.verified) {
      if (cfg.workflow==="tiers") return "Link the measured fragments and check the experimental reference ion, matched peaks and explained intensity. A prediction or imported score alone leaves the structure open.";
      if (cfg.workflow === "classic") {
        if (e.ms2.coverage != null && e.ms2.coverage < cfg.minLipidCoverage)
          return `Only ${fmt(e.ms2.coverage * 100, 1)}% of reference peaks matched. Classic requires ${fmt(cfg.minLipidCoverage * 100, 1)}%. Check signal quality, collision energy and ion form.`;
        return "Classic needs locally paired fragments. Link a measured scan, check the exact reference ion and inspect the combined similarity and coverage. A reported score or RT alone cannot qualify.";
      }
      if (e.retention.authentic && e.retention.status === "support")
        return "Check isotope and adduct partners or a leading full-key SIRIUS result to corroborate the standard.";
      return "Link a measured MS² spectrum by feature ID or add an authentic same-method standard with supporting ion evidence.";
    }
    if (cfg.workflow==="tiers") return "Check same-method retention, isotope or adduct support, a separated MIST result or compatible MS2Query. Compare points within the same evidence tier.";
    if (e.mist?.measured && !row.evidencePath) {
      if (e.mist.score == null)
        return "Check MIST in SIRIUS & MS², the instrument and the number of assigned fragments. Missing coverage cannot support a library-only decision.";
      if (e.mist.gap != null && !e.mist.separated)
        return "Compare other structures with the same formula and ion form. A diagnostic fragment or an authentic standard can help resolve a close fingerprint match.";
      if (e.mist.status !== "support")
        return "The measured fragments provide limited fingerprint support. Review the spectrum and check a same-method standard before naming this feature.";
    }
    return "Check coeluting ion forms, isotope ratios and a same-method standard for independent corroboration.";
  }

  function description(ref, row, f) {
    const families = ref.families || [];
    const roles = ref.roles || [];
    const parts = [
      `<b>${esc(families.join(" · ") || "Family unassigned")}</b>`,
      roles.length ? "Reference roles · " + esc(roles.join(", ")) : "",
      !families.length && !roles.length && !ref.context
        ? "This record has no chemical class or biological role. Verify the full structure key before assigning a family."
        : "",
      ref.locations?.length
        ? "HMDB · human specimens · " +
          esc(ref.locations.slice(0, 5).join(", "))
        : "",
      ref.context ? "Panel note · " + esc(ref.context) : "",
      ref.aliases?.length
        ? "Also recorded as " + esc(ref.aliases.join(", "))
        : "",
      f.canopus?.family
        ? "CANOPUS prediction for this ion · " + esc(f.canopus.family)
        : "",
    ];
    return `<div class="am-bio">${parts.filter(Boolean).join("<br>")}</div>
    <div class="small am-identifiers">${Object.entries(row.sources)
      .map(([db, id]) => esc(db + " " + id))
      .join(
        " · ",
      )}${ref.kegg ? " · KEGG " + esc(ref.kegg) : ""} · ${fmt(ref.mass, 5)} Da</div>`;
  }

  function overview(r, groups, test) {
    // One vote per feature per source, regardless of the number of adducts
    // and isomers it returned. Denominators never follow the search filter.
    const outsideNear = !r.settings.reviewAll && r.screen?.nearKeys?.length;
    const n = groups.length,
      sources = new Map(),
      evidence = new Map();
    const add = (map, k) => map.set(k, (map.get(k) || 0) + 1);
    const totals = new Map(filters.map((k) => [k, 0]));
    const distinct = new Set();
    for (const g of groups) {
      for (const k of filters) if (accepts(g, k)) add(totals, k);
      const dbs = new Set();
      for (const row of g.rows) {
        distinct.add(row.ref);
        for (const db of Object.keys(row.sources)) dbs.add(db);
      }
      for (const k of dbs) add(sources, k);
      if (!g.row) continue;
      const e = checks(r, g.row);
      if (e.ms2.verified) add(evidence, "Verified MS²");
      if (e.ms2query?.points > 0) add(evidence, "MS2Query support");
      if (e.mist?.points > 0) add(evidence, "MIST support");
      if (e.retention.authentic && e.retention.status === "support")
        add(evidence, "Authentic RT");
      if (e.sirius.status === "support") add(evidence, "SIRIUS support");
      if (Object.values(e).some((v) => v.status === "conflict"))
        add(evidence, "Conflicting checks");
      if (g.row.isotopeChild) add(evidence, "Possible isotope");
    }
    const percent = (x) => (n ? (100 * x) / n : 0);
    const bar = (label, x, action = false) => {
      const tag = action ? "button" : "div";
      return `<${tag} class="am-stat" ${action ? 'data-am-filter="' + esc(label) + '"' : ""}>
      <span>${esc(label)}</span><i><i style="width:${percent(x)}%"></i></i>
      <b>${count(x)}</b><small>${n ? percent(x).toFixed(1) + "%" : "—"}</small></${tag}>`;
    };
    const stats = (keys) =>
      keys.map((k) => bar(k, totals.get(k), true)).join("");
    const list = (map) =>
      [...map.entries()]
        .sort((a, b) => b[1] - a[1])
        .map(([k, v]) => bar(k, v))
        .join("") || '<p class="small">No records in this run.</p>';
    const card = (title, body, note = "") =>
      `<article><h3>${title}</h3>${body}<p class="small">${esc(note)}</p></article>`;
    const metric = (label, value, detail, filter) =>
      `<button data-am-filter="${filter}"><span>${label}</span><strong>${value}</strong><small>${detail}</small></button>`;
    return `<div class="am-metrics">
      ${metric("Matched ions", n ? percent(r.matched).toFixed(1) + "%" : "—", count(r.matched) + " of " + count(n) + " scanned", "Matched")}
      ${metric("Pins", count(totals.get("Pinned")), count(totals.get("Manually pinned")) + " manual", "Pinned")}
      ${metric("Needs review", count(totals.get("Needs review")), "Open unpinned ions", "Needs review")}
      ${metric("Near significance", test ? count(totals.get("Near significance")) : "—", test ? "Outside cutoff" : "No feature test", "Near significance")}</div>
      ${outsideNear ? `<p class="am-near">${count(outsideNear)} near significance outside this run. Choose Review all to inspect them.</p>` : ""}
      <p class="small">${count(r.ranking?.evaluated ?? r.rows.length)} candidate ion forms · ${count(r.ranking?.distinct ?? distinct.size)} distinct full keys · Percentages use all ${count(n)} scanned features. Select a count to review those ions.</p>
      <div class="am-breakdown">
      ${card("Identity confidence", stats(["Good", "Average", "Poor"]), "Pinned candidate when present in the run, otherwise the leader. Poor includes unmatched ions.")}
      ${card("Current decisions", stats(["Auto-pinned", "Shared MS² pin", "Ambiguous review", "Manually pinned", "Unpinned · locked", "Provisional"]), `Shared names leave ${r.settings.workflow === "odds" ? "stereoisomers or tautomers open" : "the stereochemistry unresolved"}. Ambiguous review labels are unpinned. Grades stay unchanged.`)}
      ${card("Feature tests", test ? stats(["Significant", "Near significance", "Above window", "No feature q"]) : "", test ? [test.label, test.method, threshold(test)].join(" · ") : threshold(null))}
      ${card("Search coverage", stats(["Multiple candidates", "Unmatched"]) + list(r.ranking?.sourceCounts ? new Map(Object.entries(r.ranking.sourceCounts)) : sources), "An ion can match more than one database. Coverage includes alternatives.")}
      ${card("Evidence for selected candidates", list(evidence), "Checks can overlap. A database record alone does not establish identity.")}
      ${r.models?.ms2query?.stats || r.models?.mist?.stats ? card("Spectral models", stats(["MS2Query neighbors", "MS2Query support", "MIST support", "Verified MS²"]), "Includes all ranks. Neighbors include analogs. Support requires credited points.") : ""}
      ${r.sources?.msdial_pos || r.sources?.msdial_neg ? card("Lipid evidence", stats(["MS-DIAL lipid leads", "MS-DIAL screen passed"]), "The lipid screen uses predicted spectra. Its leads do not establish an exact identity.") : ""}
      ${card("Reading the flags", r.settings.workflow === "odds" ? `<p><b>Good</b> has a stated confidence of at least ${Number((r.settings.minConfidence * 100).toPrecision(4))}%, one single structure, a plausible formula, a supporting fragment and no conflict in isotope, adduct, quality or retention evidence. Confidence refers to connectivity.</p><p><b>Average</b> has at least 50% without such a conflict or an isotope warning. A leader above the threshold stays Average while stereoisomers or tautomers are open. It can receive a shared name. <b>Poor</b> covers the rest.</p>` : `<p><b>Good</b> passes all identity gates at ≥ ${esc(r.settings.minScore)} points with a lead of ≥ ${esc(r.settings.margin)} when there is a ${r.claims?"same-tier ":""}runner-up. ${r.claims ? "Evidence tiers requires corroborated experimental MS² with sufficient explained intensity and separation from rival spectra." : r.settings.workflow==="classic" ? "Classic requires a locally verified MS² match plus corroboration." : r.methods ? "It requires a corroborated library match or authentic retention time. See Methods &amp; validation for the exact rule." : ""}</p><p><b>Average</b> has ≥ 45 points and supporting spectra, retention, SIRIUS or ion evidence without conflicts or an isotope warning. <b>Poor</b> covers the rest.</p>`, "Near significance is a review prompt. It does not count as a discovery.")}
      </div>`;
  }
  return {
    checks,
    confidence,
    badge,
    isPin,
    decision,
    comparisons,
    windowFor,
    significance,
    threshold,
    summary,
    filters,
    accepts,
    advice,
    description,
    overview,
  };
})();
