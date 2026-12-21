"use strict";
// Guided tour of the analysis steps.
//
// The tour is strictly read-only. It changes only the visible page, then
// returns to the page the user started from. It never edits the project,
// records a revision, starts a job or sends anything to the server.
//
// Layout: a fixed layer above the app holds a "spotlight" box (a transparent
// window cut into a dark veil with a large box-shadow) and an explanation
// card. Anchors are looked up again after every render, because render()
// rebuilds #main and the header from scratch.
Object.assign(sym, {
  compass:
    "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M15.6 8.4l-2.1 5.1-5.1 2.1 2.1-5.1z",
});

const tour = (() => {
  // ------------------------------------------------------------------
  // Small helpers for the live "your study" line on each card.
  // Every helper is defensive: a missing field returns an empty string.
  // ------------------------------------------------------------------
  const n = (x) => Number(x || 0).toLocaleString();
  const safe = (fn) => {
    try {
      return fn() || "";
    } catch {
      return "";
    }
  };
  const live = (text) =>
    p.demo
      ? '<p class="tour-live demo">You are looking at the synthetic demo. Once you import a study, this line shows your own counts.</p>'
      : text
        ? `<p class="tour-live">${icon("check", 13)}<span><b>Your study · ${esc(mode)}</b> ${esc(text)}</span></p>`
        : "";
  const sheetCounts = () => {
    const rows = sampleRows();
    if (!rows.length) return "";
    const qc = rows.filter(
      (r) =>
        String(r.sample_type || "").toLowerCase() ===
        (activeData()?.settings.qcLabel || "QC").toLowerCase(),
    ).length;
    const ordered = rows.filter((r) => +r.injection_order > 0).length;
    return `${rows.length} injections · ${rows.filter(isBiological).length} biological · ${qc} QC · ${ordered} with an injection order`;
  };
  const processingCounts = () => {
    const s = activeData()?.summary;
    if (!s)
      return aligned().length
        ? `${n(aligned().length)} aligned rows. Processing has not been run yet.`
        : "";
    return `${n(s.input ?? aligned().length)} aligned → ${n(s.normalized)} after standard → ${n(s.detected)} detectable → ${n(s.corrected)} drift corrected → ${n(s.retained)} retained`;
  };
  const filterCounts = () => {
    const s = activeData()?.summary;
    if (!s) return "";
    return `RSD* failures ${n(s.failRsdStar)} · dilution failures ${n(s.failDilution)} · extreme correction ${n(s.extreme)} · too few QCs ${n(s.failDetection)} · retained ${n(s.retained)}`;
  };
  const driftSettings = () => {
    const r = activeData();
    if (!r) return "";
    const s = r.settings;
    return s.correct === false
      ? "Drift correction was switched off in the last run."
      : `Last run: LOWESS fraction ${s.fraction}, ${s.iterations} robust iterations, at least ${s.minQC} positive reference QCs, ${n(r.summary.corrected)} features corrected`;
  };
  const pcaCounts = () => {
    const st = p.pca?.[mode];
    if (!st) return "";
    const fits = st.models.filter((m) => m.used);
    const flagged = st.models.filter((m) => m.tests?.[0]?.q != null && m.tests[0].q <= 0.05).length;
    return `${fits.length} PCA fits on ${st.source} areas · ${flagged} with PC1 associated with injection order at q ≤ 0.05`;
  };
  const statsCounts = () => {
    const parts = [];
    if (p.models?.[mode]?.length)
      parts.push(`${p.models[mode].length} ASCA+ effects fitted`);
    if (p.statistics?.[mode]) parts.push("two-group contrast fitted");
    return parts.join(" · ");
  };
  const reviewCounts = () => {
    const rows = all();
    const named = rows.filter((f) => compound(f)).length;
    const picked = rows.filter((f) => f.target).length;
    return rows.length
      ? `${n(rows.length)} features · ${n(named)} with a candidate structure · ${n(picked)} selected for MS²`
      : "";
  };

  // A compact horizontal flow: completed parts are dimmed, the current part
  // is highlighted. Used for the sub-steps of the area table and Processing.
  const flowStrip = (items, current = []) =>
    `<ol class="tour-flow">${items
      .map(
        (t, i) =>
          `<li class="${current.includes(i) ? "on" : current.length && i < Math.min(...current) ? "done" : ""}"><b>${i + 1}</b>${esc(t)}</li>`,
      )
      .join("")}</ol>`;
  const stageFlow = (current) =>
    flowStrip(
      stages.map(([, name]) => name),
      current,
    );
  const processingFlow = [
    "Standard",
    "Detection",
    "Drift",
    "Quality filters",
    "Retained",
  ];
  const tableFlow = [
    "Mass detection",
    "Chromatograms",
    "Peaks",
    "Alignment",
    "Presence",
  ];

  // ------------------------------------------------------------------
  // Tour content. One entry per card.
  //   page     page shown behind the card
  //   chapter  index in `chapters` (the rail at the top of the card)
  //   stage    "Step k of 6" label, when the card is one of the 6 stages
  //   anchors  CSS selectors tried in order. The first visible one is lit.
  //   sections [heading, html] pairs shown in order
  //   live     optional function returning the "your study" text
  // ------------------------------------------------------------------
  const chapters = [
    "Overview",
    "Area table",
    "Metadata",
    "Processing",
    "Study PCA",
    "Statistics",
    "Insights",
    "Review",
    "Search",
    "Save",
  ];
  // One-line summary of each chapter, shown on the Guide page index.
  const blurbs = [
    "How the six steps fit together",
    "Raw signal to one row per ion",
    "Factors, QC labels and injection order",
    "Standard, drift correction and quality filters",
    "QC behaviour, outliers and order effects",
    "ASCA+ effects and two-group contrasts",
    "Intervals, scores and neural views",
    "Features, saved evidence and MS² names",
    "Scan offline and pin a hypothesis",
    "Revisions, portable files and exports",
  ];
  const steps = [
    {
      page: "pipeline",
      chapter: 0,
      anchors: [".roadmap", "#main .columns"],
      title: "From injections to findings in six steps",
      lead: "Each step uses the output of the one before. Work through them in order. Changing an earlier step clears the results that depend on it. Your original peak areas are never modified.",
      flow: () => stageFlow([]),
      sections: [
        [
          "The idea in one line",
          "Turn raw LC-MS signal into a table of ions, describe every injection, remove technical noise, check the data, test the biology, then put names on the interesting ions.",
        ],
        [
          "Polarity",
          "Positive (POS) and negative (NEG) ionisation are separate datasets. The <b>+ POS / − NEG</b> switch at the top right of each page chooses which one you work on.",
        ],
      ],
      live: () => stepInfo().filter(Boolean).join(" · "),
    },
    {
      page: "pipeline",
      chapter: 0,
      anchors: [".entry-options", ".start-panel"],
      title: "Two ways to start",
      lead: "Choose the entry point that matches what you already have.",
      sections: [
        [
          "Import MZmine table",
          "You already aligned the study in MZmine. METIR keeps its <b>row IDs</b>, so older notebooks, figures and ID lists still point at the same ions.",
        ],
        [
          "Process injections",
          "METIR runs the embedded mzmine steps on Thermo RAW or mzML files of one polarity. This creates a <b>new</b> alignment with new row IDs.",
        ],
        [
          "Watch out",
          "A feature is identified by polarity plus row ID. Two alignments of the same files give different IDs, so never mix them in one study. Start a new study instead.",
        ],
      ],
    },
    {
      page: "mzmine",
      chapter: 1,
      stage: 1,
      anchors: [".raw-method", ".raw-form", "#main section"],
      title: "Area table: from raw signal to features",
      lead: "The goal is a table with one row per ion (feature) and one peak area per injection.",
      flow: () => flowStrip(tableFlow, [0, 1, 2, 3, 4]),
      sections: [
        [
          "What happens",
          "<ol><li><b>Mass detection</b> keeps spectrum points above the noise level.</li><li><b>Chromatograms</b> follow each m/z through successive scans.</li><li><b>Peaks</b> are separated and integrated into an area.</li><li><b>Alignment</b> matches the same peak across injections by m/z and retention time.</li><li><b>Presence</b> keeps rows seen in enough injections (desktop default 50%).</li></ol>",
        ],
        [
          "Check before moving on",
          "Total ion current looks similar across injections, a known standard appears once at its expected m/z and RT, and blanks show few peaks. The default thresholds only illustrate operation: tune them on blanks and pooled QCs. Rare or group-specific ions can fall below a 50% presence threshold.",
        ],
      ],
      live: () => aligned().length && `${n(aligned().length)} aligned rows`,
    },
    {
      page: "metadata",
      chapter: 2,
      stage: 2,
      anchors: [".sheet-tools", ".sheet-work", "#main .empty"],
      title: "Metadata: describe every injection",
      lead: "One row per injection, matched to the area columns by sample ID. Statistics can only be as good as this sheet.",
      sections: [
        [
          "What to fill in",
          "<ul><li><b>Factors</b>: the experimental design (treatment, sex, phase…).</li><li><b>sample_type</b>: biological, QC, <i>Blank</i> or <i>Exclude</i>. Blanks and excluded rows are left out of every model.</li><li><b>Injection order</b>: the real acquisition position of each injection.</li><li><b>dilution_factor</b> and <b>replicate</b> for pooled QC dilution series (for example 1, 1/3, 1/6).</li></ul>",
        ],
        [
          "Why it matters",
          "Drift correction needs the true order of every injection. Statistics need the factors. A wrong label moves a sample into the wrong group.",
        ],
        [
          "Check before moving on",
          "Take the order from the instrument sequence, not file dates, and keep gaps for injections without areas. Open the <b>Sequence plot</b>: if groups were injected in separate blocks, drift and biology cannot be told apart.",
        ],
      ],
      live: sheetCounts,
    },
    {
      page: "metadata",
      chapter: 2,
      anchors: [".sheet-search", ".sheet-scroll", "#main .empty"],
      title: "Fill a sample sheet quickly",
      lead: "Try a short range first. The row identity stays linked to the original area column.",
      sections: [
        ["Pick values", "Choose <b>Presets</b> for plasma, diet or treatment fields. Click a cell and Shift + click the last cell in a column. Choose a value above the grid or type your own."],
        ["Duplicate or repeat", "Copy and paste a rectangle with Ctrl+C and Ctrl+V. Ctrl+D copies the first row down, Ctrl+R copies the first column right. Use <b>Pattern</b> to preview repeating groups in the current visible order."],
        ["Match by ID", "After importing areas, use <b>Paste table</b> with headers, or load XLSX, ODS, CSV, TSV, JSON or JSONL through <b>Metadata</b>. Verify unmatched samples and conflicts. Undo restores cells. Rerun dependent analyses after edits."],
      ],
    },
    {
      page: "processing",
      chapter: 3,
      stage: 3,
      anchors: ["#proc-form", "#processing", "#main .empty"],
      title: "Processing 1/3: internal standard and detection",
      lead: "Processing cleans the area table in a fixed order. Every run restarts from the original areas.",
      flow: () => flowStrip(processingFlow, [0, 1]),
      sections: [
        [
          "Internal standard (optional)",
          "Each area is divided by the standard's area in the <b>same injection</b>, then the standard row is removed. This cancels differences in injected volume and ionisation. Leave it empty to keep the original scale.",
        ],
        [
          "Detection",
          "A feature must have a positive mean in the pooled <b>reference QC</b> (the QC type and reference dilution, for example <i>QC</i> and <i>pur</i>). A signal absent from the pooled sample is unlikely to be measurable.",
        ],
        [
          "Check",
          "The standard's row ID changes with every alignment. Confirm it by m/z, retention time and peak shape in <b>Standard</b>. A missing or zero standard area stops normalization and names the injection.",
        ],
      ],
      live: processingCounts,
    },
    {
      page: "processing",
      chapter: 3,
      stage: 3,
      anchors: ["#proc-form", "#processing", "#main .empty"],
      title: "Processing 2/3: correct the instrument drift",
      lead: "Sensitivity slowly changes during a long run. The pooled QCs, injected at regular intervals, measure that change.",
      flow: () => flowStrip(processingFlow, [2]),
      sections: [
        [
          "What happens",
          "For each feature, a robust <b>LOWESS</b> curve is fitted to the log intensity of the reference QCs against injection order. Every injection is divided by the curve and rescaled to the QC median.",
        ],
        [
          "Settings",
          "<ul><li><b>LOWESS fraction</b> (default 0.75): share of QCs in each local window. Smaller values follow faster changes but can chase noise.</li><li><b>Robust iterations</b> (default 3): down-weight outlying QCs.</li><li><b>Minimum positive reference areas</b> (default 10): below that, the feature is not corrected and fails detection.</li></ul>",
        ],
        [
          "Check",
          "In <b>Drift</b>, compare <i>Before</i> and <i>After</i> for a few features: corrected QCs should lie flat. Use one curve per batch, never one curve for separate acquisition batches.",
        ],
      ],
      live: driftSettings,
    },
    {
      page: "processing",
      chapter: 3,
      stage: 3,
      anchors: ["#proc-form", "#processing", "#main .empty"],
      title: "Processing 3/3: keep only reliable features",
      lead: "A feature that varies in identical QC samples cannot reveal biology. Each rule below records a reason in <b>Feature audit</b>, and a feature can fail several.",
      flow: () => flowStrip(processingFlow, [3, 4]),
      sections: [
        [
          "Quality filters",
          "<ul><li><b>Robust RSD*</b> ≤ 30% (default): spread of the corrected reference QCs, based on the median absolute deviation.</li><li><b>Dilution response</b>: correlation between QC concentration and raw area must exceed the minimum (default 0). Real ions scale with dilution, noise does not.</li><li><b>Correction factor</b> between 0.2 and 5: a stronger correction is not credible.</li><li><b>Classical RSD</b> is reported as a diagnostic and is not a filter by default.</li></ul>",
        ],
        [
          "Read the result",
          "<b>Process + PCA</b> filters original areas and fits Study PCA on the retained features. <b>Overview</b> shows the counts and fit status. RSD can look optimistic because it uses the controls used for correction.",
        ],
      ],
      live: filterCounts,
    },
    {
      page: "pca",
      chapter: 4,
      stage: 4,
      anchors: ["#pca-form", ".pca-config", "#study-pca", "#main .empty"],
      title: "Study PCA: look at the data before testing",
      lead: "PCA summarises thousands of features into a few axes of largest variation. It shows structure, outliers and drift. It does not test a treatment.",
      sections: [
        [
          "What you see",
          "<ul><li><b>QC across processing stages</b>: pooled QCs should cluster, and more tightly after correction.</li><li><b>Study fits</b>: biological samples overall and per subset, for example each sex or each sex × phase.</li><li><b>Order diagnostic</b>: Spearman correlation between each component and injection order, with a permutation p and a Benjamini-Hochberg q.</li></ul>",
        ],
        [
          "Why it matters",
          "A trend with injection order can reflect biology, instrument drift or both. When groups run in separate blocks, PCA alone cannot distinguish the causes.",
        ],
        [
          "Check",
          "Colour, shape and axes only change the display. Changing fit settings needs a new <b>Run PCA</b>. With blocked injection order, treat p and q as exploratory.",
        ],
      ],
      live: pcaCounts,
    },
    {
      page: "fit",
      chapter: 5,
      stage: 5,
      anchors: ["#main .chart", "#main .empty", "#main section"],
      title: "Statistics: test the biological effects",
      lead: "Two complementary tools run on the active matrix: the retained, corrected features after processing, otherwise the aligned areas. QCs, blanks and excluded injections are left out.",
      sections: [
        [
          "ASCA+ (nav · ASCA+ · Fit model)",
          "Model up to five categorical factors, interactions and numeric covariates. Check rank and replication. Restrict permutations to exchangeable samples. Unsupported effects are descriptive only.",
        ],
        [
          "Two-group contrast (Analysis settings)",
          "Compare two groups with Welch tests or adjust for measured factors and numeric covariates with a linear model. Review the confidence intervals and Benjamini-Hochberg q values.",
        ],
        [
          "Watch out",
          "Both assume independent samples. Repeated measures on the same animal need a dedicated model outside this version. A high contribution points to a signal worth checking, not a proven difference.",
        ],
      ],
      live: statsCounts,
    },
    {
      page: "insights",
      chapter: 6,
      anchors: [".ins-setup","#main .empty"],
      title: "How large is a group difference?",
      lead: "Select two groups. In the example, compare Enriched with Control and adjust for Sex. Choose Run insights after leaving the tour.",
      sections: [
        ["Effects and MA plot", "Read the modeled change in log₂(1 + area) and its 95% interval. Hollow circles mark unadjusted estimates. Select a row to compare each animal across strata."],
        ["Detection", "If a peak is often missing, check how often it was detected. Fisher tests compare positive versus missing or zero areas. They use the full two groups without covariates."],
        ["Check the design", "Check injection blocks before using order adjustment. A linear term cannot rescue a study with no overlap. Use independent biological replicates."],
      ],
      live: () => p.insights?.[mode] ? p.insights[mode].rows.length + " varying, complete features in the last fit" : "",
    },
    {
      page: "insights",
      chapter: 6,
      anchors: ["#ins-results .tabs", "#ins-score", ".ins-welcome", "#main .empty"],
      title: "Which other measurements track this ion?",
      lead: "Look for patterns that remain after accounting for group and selected adjustments.",
      sections: [
        ["Co-variation", "Enter an anchor ID such as <b>1042</b>. In the network, line width encodes absolute partial rank correlation. Select a neighbor to inspect the paired observations."],
        ["Scores", "Choose a numeric field such as <b>score_test</b> and rerun. Missing scores are omitted only from this view. The scatter shows observed values, while ρ uses adjusted ranks."],
        ["Families", "Are particular classes overrepresented among area hits? The background includes tested, classified ions. Review members for multiple signals from the same compound."],
      ],
    },
    {
      page: "insights",
      chapter: 6,
      anchors: ["#ins-net", ".ins-setup", "#main .empty"],
      title: "What do the neural views tell us?",
      lead: "Both networks train locally on the active two-group matrix. Treat their results as exploratory.",
      sections: [
        ["Neural map", "An encoder compresses profiles without seeing the group labels. Choose a point or row to see which ions the network reconstructed poorly. Check sample handling and acquisition before excluding anything."],
        ["Prediction", "Four-fold testing holds out each sample once. Read the confusion table and compare balanced accuracy against the 39 shuffled-label runs. This needs at least eight independent replicates per group."],
        ["Limits", "Both networks use the measured profiles without covariate adjustment. Confounding can give excellent scores. The synthetic study contains a deliberately strong signal. Validate findings in an independent cohort."],
      ],
    },
    {
      page: "pathways",
      chapter: 7,
      anchors: ["#pw-form", "#main .empty"],
      title: "Which molecules change together?",
      lead: "Compare small pathway panels, custom sets, blocks or groups learned from similar abundance profiles.",
      sections: [
        ["Choose the design", "Use Welch for independent groups, Paired for matched subjects or Kruskal–Wallis for all groups."],
        ["Check membership", "The mapping CSV traces full structure keys and duplicate ions. Check the original spectra before trusting an identity."],
        ["Interpret the pattern", "Inspect sample scores, opposing members and the effect of removing one member. Validate data-derived groups in another cohort."],
      ],
    },
    {
      page: "dual",
      chapter: 7,
      anchors: ["#du-form", "#du-start"],
      title: "Which molecules occur in both polarities?",
      lead: "Combine compares two modes of the same study. Each feature keeps its original ID, measurements and annotation.",
      sections: [
        ["Choose a comparison", "Check the specimen field and RT offset. A specimen ID must identify a single draw in each mode. Choose a shared factor to test panels."],
        ["Review matches", "Open the ion links to inspect adducts and carbon isotopes. Mass and time alone are tentative. Only unique full-key pairs can enter shared panel tests."],
        ["Report", "Save the illustrated French report locally. Print it to PDF from a browser. Use the complete CSV tables to audit every decision."],
      ],
    },
    {
      page: "blocks",
      chapter: 7,
      anchors: ["#blk-wheel", "#main .empty"],
      title: "Which families deserve a closer look?",
      lead: "Open Blocks after Statistics, Insights or a saved contrast. Each sector groups features by chemical family or your own assignment.",
      sections: [
        ["Read the rings", "From outside in, check detection, direction, BH significance and your biological review. Untested features have no usable q value. The numbers count ions, so check for redundant adducts."],
        ["Focus a block", "Select a sector for ranked changes, individual measurements and descriptive PCA. The score plot uses the complete block regardless of q."],
        ["Make your own", "Use Edit blocks to combine families or paste IDs. Mark features of interest or background and record why. Save the project to keep your choices."],
      ],
    },
    {
      page: "explore",
      chapter: 7,
      anchors: [".mapcard", "#cloud", "#main .split"],
      title: "Explore: inspect one feature at a time",
      lead: "Every dot is a feature placed by retention time and m/z. Select a dot or a table row to open it.",
      sections: [
        [
          "What to look at",
          "The spread of each group, possible outliers, the trend with injection order and candidate structures. Filter to <b>Retained</b> features or choose an ASCA+ effect at the top. Arrow keys move through the list.",
        ],
        [
          "Keep in mind",
          "One molecule can produce several features (adducts, isotopes, in-source fragments). The sign of a loading can flip if an axis is inverted, so read direction from the group values.",
        ],
      ],
      live: reviewCounts,
    },
    {
      page: "results",
      chapter: 7,
      anchors: [".evidence-tabs", "#main .page"],
      title: "Evidence: read saved model results",
      lead: "Evidence gathers results imported from earlier notebooks and workbooks, without running their code.",
      sections: [
        [
          "Tabs",
          "Global effect tests, per-feature contrasts with Benjamini-Hochberg q and sensitivity to injection order, possible ion links (related masses) and interaction profiles.",
        ],
        [
          "Keep in mind",
          "A feature is labelled stable only when q < 0.05 in both fits with the same direction. Ion links are hypotheses: check charge, blanks, co-elution and fragmentation.",
        ],
      ],
    },
    {
      page: "transfer",
      chapter: 7,
      stage: 6,
      anchors: ["#main .columns > div", "#main section"],
      title: "MS² review: put names on ions",
      lead: "Identification happens in SIRIUS, outside METIR. METIR prepares the input and reads the answers back.",
      sections: [
        [
          "How",
          "<ol><li>Select features in Explore.</li><li>Export their MS² spectra as an MGF subset that keeps <b>FEATURE_ID</b>.</li><li>Run SIRIUS, then import structures, CANOPUS classes and spectral matches.</li><li>Review candidates, alternatives and notes per feature.</li></ol>",
        ],
        [
          "Keep in mind",
          "The SIRIUS rank takes precedence. A name stays a hypothesis until retention time and MS² match a reference standard.",
        ],
      ],
      live: reviewCounts,
    },
    {
      page: "search",
      chapter: 8,
      anchors: [".ref-controls","#ref-results"],
      title: "Scan the bundled ChEBI library",
      lead: "Start with the correct polarity, one plausible adduct and a tolerance based on your calibration. The offline scan includes 33,352 curated neutral records.",
      sections: [
        ["Try it", "In the demo, choose <b>Scan offline</b> and filter to 1042. Compare the signed ppm error, alternative structures and agreement with the current candidate. Search by name, class, formula or identifier as well."],
        ["Keep a lead", "Choose <b>Pin hypothesis</b> to keep one lead in Explore, the review CSV and the project. Export <b>Matches CSV</b> to keep the full filtered list. A pin leaves the SIRIUS ranking intact."],
        ["Before reporting", "Many isomers share a mass. Confirm with MS² and a retention-time standard. Only explicit online queries or external links contact other services."],
      ],
      live: () => n(all().filter(f=>f.reference).length) + " pinned hypotheses",
    },
    {
      page: "here",
      chapter: 9,
      anchors: ['#head [data-act="export"]', "#head"],
      title: "Save and export a traceable record",
      lead: "Every decision should be reproducible from the saved project.",
      sections: [
        [
          "Saving",
          "The desktop saves each change in a local revision history (<b>Projects</b>). <b>Save</b> writes a portable <i>.metir</i> file with both polarities, settings, candidates and notes.",
        ],
        [
          "Exporting",
          "<b>Export</b> produces an HTML report, review CSV or ID lists. Use <b>Style</b> below a chart to personalize the plot. Combine panels in the <b>Figure board</b> and download a vector PDF, SVG, PNG or a ZIP with plotted CSV data.",
        ],
        [
          "Good practice",
          "Keep raw files and original workbooks separately. METIR reads them and never changes them. Open <b>Guide</b> in the left bar to restart this tour at any step.",
        ],
      ],
    },
  ];

  // ------------------------------------------------------------------
  // State and DOM.
  // ------------------------------------------------------------------
  let state = null; // { index, origin, layer, spot, card, ticket }
  const nextFrame = () => new Promise((r) => requestAnimationFrame(r));
  const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));

  // First step whose page matches the page the user is on, else the start.
  const stepFor = (pg) => Math.max(0, steps.findIndex((s) => s.page === pg));

  function card(i) {
    const s = steps[i];
    const kicker = s.stage
      ? `Step ${s.stage} of ${stages.length} · ${stages[s.stage - 1][1]}`
      : chapters[s.chapter];
    const rail = chapters
      .map((name, c) => {
        const first = steps.findIndex((t) => t.chapter === c);
        const cls =
          c === s.chapter ? "on" : c < s.chapter ? "done" : "";
        return `<button data-tour="go-${first}" class="${cls}" title="${esc(name)}">${esc(name)}</button>`;
      })
      .join("");
    const sections = s.sections
      .map(
        ([h, body]) =>
          `<div class="tour-sec"><h4>${esc(h)}</h4><div>${body}</div></div>`,
      )
      .join("");
    const last = i === steps.length - 1;
    // Plain divs only: the app styles every <nav> and <section> globally.
    // Header and footer stay fixed, the middle scrolls on short screens.
    return `<div class="tour-top"><span class="tour-kicker">${icon("compass", 15)}${esc(kicker)}</span><b class="space"></b><span class="tour-count">${i + 1} / ${steps.length}</span><button data-tour="close" class="ghost tour-x" title="Close the tour (Esc)" aria-label="Close the tour">${icon("close", 15)}</button></div>
      <div class="tour-rail" role="navigation" aria-label="Tour chapters">${rail}</div>
      <div class="tour-scroll">
        <h2 id="tour-title">${esc(s.title)}</h2>
        <p class="tour-lead">${s.lead}</p>
        ${s.flow ? s.flow() : ""}
        <div class="tour-body">${sections}</div>
        ${s.live ? live(safe(s.live)) : ""}
      </div>
      <div class="tour-foot">
        <button data-tour="stay" class="ghost" title="Close the tour and stay on this page">Stay on this page</button>
        <b class="space"></b>
        <button data-tour="back" ${i ? "" : "disabled"}>${icon("left", 15)}Back</button>
        <button data-tour="${last ? "finish" : "next"}" class="accent">${last ? "Finish" : "Next"}${last ? "" : icon("right", 15)}</button>
      </div>`;
  }

  // The first visible anchor of the step, or the page's nav button.
  function anchor(s) {
    for (const q of [...s.anchors, `nav [data-act="go-${s.page}"]`]) {
      const el = document.querySelector(q);
      if (!el || !el.getClientRects().length) continue;
      const r = el.getBoundingClientRect();
      if (r.width > 4 && r.height > 4) return el;
    }
    return null;
  }

  // Put the spotlight around the anchor and the card beside it, keeping
  // both inside the viewport. Preference: right, left, below, above.
  function place() {
    if (!state) return;
    const { spot, card: box, layer } = state;
    const m = 12,
      gap = 14,
      vw = innerWidth,
      vh = innerHeight;
    const el = anchor(steps[state.index]);
    let x = vw / 2,
      y = vh / 2,
      x2 = vw / 2,
      y2 = vh / 2;
    if (el) {
      const r = el.getBoundingClientRect();
      x = clamp(r.left - 6, m / 2, vw - m);
      y = clamp(r.top - 6, m / 2, vh - m);
      x2 = clamp(r.right + 6, x + 8, vw - m / 2);
      y2 = clamp(r.bottom + 6, y + 8, vh - m / 2);
      Object.assign(spot.style, {
        left: x + "px",
        top: y + "px",
        width: x2 - x + "px",
        height: y2 - y + "px",
      });
    }
    spot.hidden = !el;
    layer.classList.toggle("veil", !el);
    const w = box.offsetWidth,
      h = box.offsetHeight;
    let left, top;
    if (!el) {
      left = (vw - w) / 2;
      top = (vh - h) / 2;
    } else if (x2 + gap + w <= vw - m) {
      left = x2 + gap;
      top = clamp(y, m, vh - h - m);
    } else if (x - gap - w >= m) {
      left = x - gap - w;
      top = clamp(y, m, vh - h - m);
    } else if (y2 + gap + h <= vh - m) {
      top = y2 + gap;
      left = clamp(x, m, vw - w - m);
    } else if (y - gap - h >= m) {
      top = y - gap - h;
      left = clamp(x, m, vw - w - m);
    } else {
      // The anchor fills the screen: dock the card at the bottom right.
      left = vw - w - m;
      top = vh - h - m;
    }
    box.style.left = Math.max(m, left) + "px";
    box.style.top = Math.max(m, top) + "px";
  }

  async function show(i) {
    if (!state) return;
    i = clamp(i, 0, steps.length - 1);
    const ticket = (state.ticket = (state.ticket || 0) + 1);
    state.index = i;
    const s = steps[i];
    const target = s.page === "here" ? page : s.page;
    if (page !== target) {
      page = target;
      try {
        await render();
      } catch (err) {
        fail(err);
      }
    }
    // A faster click may have moved on while the page was rendering.
    if (!state || state.ticket !== ticket) return;
    state.card.innerHTML = card(i);
    state.card.querySelector(".tour-scroll").scrollTop = 0;
    anchor(s)?.scrollIntoView({ block: "nearest", inline: "nearest" });
    await nextFrame();
    if (!state || state.ticket !== ticket) return;
    place();
    state.card.querySelector('[data-tour="next"],[data-tour="finish"]')?.focus({
      preventScroll: true,
    });
  }

  // Close the tour. By default return to the page the user came from.
  async function stop(stay = false) {
    if (!state) return;
    const { origin, layer } = state;
    state = null;
    layer.remove();
    removeEventListener("keydown", onKey, true);
    removeEventListener("resize", place);
    removeEventListener("scroll", place, true);
    if (!stay && page !== origin) {
      page = origin;
      await render();
    }
    document.querySelector('#head [data-act="tour"]')?.focus({ preventScroll: true });
  }

  // Keys: Esc closes, Left/Right move. Other app shortcuts are paused, so
  // the tour cannot change the selection or start a save behind the card.
  function onKey(e) {
    if (!state) return;
    const k = e.key;
    if (k === "Escape") {
      e.preventDefault();
      stop().catch(fail);
    } else if (k === "ArrowRight" && state.index < steps.length - 1) {
      e.preventDefault();
      show(state.index + 1);
    } else if (k === "ArrowLeft") {
      e.preventDefault();
      show(state.index - 1);
    } else if (k === "Tab") {
      // Keep keyboard focus inside the card.
      const items = [...state.card.querySelectorAll("button:not(:disabled)")];
      const at = items.indexOf(document.activeElement);
      if (at === -1 || (e.shiftKey ? at === 0 : at === items.length - 1)) {
        e.preventDefault();
        items.at(e.shiftKey ? -1 : 0)?.focus();
      }
      return;
    } else if (k === "Enter" || k === " ") {
      return; // Let the focused card button activate normally.
    }
    e.stopImmediatePropagation();
  }

  function onClick(e) {
    // Never let a click reach the app's global [data-act] handler.
    e.stopPropagation();
    const b = e.target.closest("[data-tour]");
    if (!b || !state) return;
    const a = b.dataset.tour;
    if (a === "next") show(state.index + 1);
    else if (a === "back") show(state.index - 1);
    else if (a === "close" || a === "finish") stop().catch(fail);
    else if (a === "stay") stop(true).catch(fail);
    else if (a.startsWith("go-")) show(Number(a.slice(3)));
  }

  // Start at a given card, or at the card that explains the current page.
  async function start(at) {
    if (state) return show(at ?? state.index);
    if ($("#modal").open)
      return notify("Close the open dialog before starting the tour.");
    const layer = document.createElement("div");
    layer.className = "tour-layer";
    layer.innerHTML = `<div class="tour-spot" hidden></div><div class="tour-card" role="dialog" aria-modal="true" aria-labelledby="tour-title"></div>`;
    document.body.append(layer);
    state = {
      index: 0,
      origin: page,
      layer,
      spot: layer.firstElementChild,
      card: layer.lastElementChild,
    };
    layer.addEventListener("click", onClick);
    // Stop wheel scrolling of the page behind the veil, which would move the
    // anchor away from the spotlight. The card itself can still scroll.
    layer.addEventListener(
      "wheel",
      (e) => {
        if (!state?.card.contains(e.target)) e.preventDefault();
      },
      { passive: false },
    );
    addEventListener("keydown", onKey, true);
    addEventListener("resize", place);
    addEventListener("scroll", place, true);
    await show(Number.isInteger(at) ? at : stepFor(page));
  }

  // Index of the first card of each chapter, for the Guide page.
  const chapterStarts = () =>
    chapters.map((name, c) => ({
      name,
      index: steps.findIndex((s) => s.chapter === c),
      title: blurbs[c],
    }));

  return {
    start,
    stop,
    steps,
    chapterStarts,
    get active() {
      return !!state;
    },
    get index() {
      return state?.index ?? -1;
    },
  };
})();
