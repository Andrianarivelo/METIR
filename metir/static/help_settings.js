"use strict";

// Only named settings can request an explanation. Keep draft values local to
// the form. Never copy a user's notes, filenames or sample labels into help.
const settingHelp = (() => {
  const matchFields = {
    workflow: "Choose Combined evidence for mixed sources and imported results, Classic for direct sample-to-library comparisons, Evidence tiers to prioritize measured spectra and standards, or Open-world odds for one stated confidence per ion with linked fragments. The steps below describe the selected rule.",
    minConfidence: "Smallest stated confidence for an automatic pin. At 0.85 a leader with 0.84 stays in review. The value was calibrated on public spectra, most of them without a correct candidate on the list. Raise it when many of your compounds may be missing from the databases.",
    minExplained: "Share of the measured product-ion signal paired to experimental peaks. At 0.50 at least half the intensity must match. A high value can reject spectra with co-isolated compounds.",
    minSpectralGap: "Compare the leader’s cosine with the strongest passing rival. A 0.92 versus 0.89 match fails a 0.05 minimum. An exact tie always stays unresolved.",
    tierBlankRatio: "Median sample area divided by the median process blank. Below 5 is flagged by default. A zero denominator is unavailable. Use Require both to block pins when controls are missing.",
    minQcDetection: "Positive pooled QC areas divided by all labelled reference QCs, including missing injections. Exactly 75% fails the default strict cutoff. Tune using your experiment.",
    minLipidScore: "Classic and the MS-DIAL screen use (3 × weighted cosine + 2 × reverse cosine + coverage) / 6. Higher values favor close agreement. This similarity is not a probability.",
    minLipidCoverage: "Fraction of the prepared reference peaks that match a measured product. Three shared peaks out of ten give 0.30. A minimum coverage prevents a few intense peaks from hiding many missing fragments.",
    lipidmaps: "Search the LIPID MAPS Structure Database by neutral mass and selected adducts. Inspect the LM accession, structure and competing isomers before accepting a name.",
    msdial: "Search the local predicted library for this polarity. Inspect the matched class marker and chain signals under MS-DIAL lipids. Names are library hypotheses. A screen pass cannot identify a precise lipid structure.",
    extended: "Measured spectra from public GNPS2 collections such as MSnLib, BMDMS-NP and MassBank. Open-world odds compares your fragments with all of them and also searches their structures. The download is about 2.3 GB, once. Each collection keeps its own licence, so check it before commercial use. The other workflows ignore this library.",
    metlin: "Use a licensed local table or spectral export. Include METLIN_ID, Name and neutral SMILES. Mark measured spectra with SpectrumType set to experimental and specify the precursor and adduct. Predicted and unmarked spectra stay in review.",
    hmdb_ms: "Install the separate experimental MS/MS XML ZIP and enable HMDB structures. METIR checks the direct accession and ion form. Polarity alone is insufficient to confirm the ion.",
    scope:
      "Current ion uses the feature selected in Explore. Retained uses the processing decisions. The ASCA+ button always uses its selected effect, regardless of this scope.",
    species:
      "Choose the organism the specimen came from. A matching species increases the weight of published rodent evidence. HMDB searches human candidates for any species. Open-world odds does not use the species for its confidence.",
    matrix:
      "Enter the actual sample type, such as plasma or serum. This helps METIR compare your sample with study records and rodent references. Leave it empty if unknown.",
    alpha:
      "The ASCA+ screen keeps features at or below this adjusted q value. At 0.05, a feature with q = 0.03 passes and one with q = 0.08 stays out. Full Auto-match uses this cutoff for imported feature labels only.",
    nearPercent:
      "An extra review window above the feature q cutoff. At 20% and a 0.05 cutoff, values through 0.06 are flagged for inspection. Use 0 to turn it off. This cannot make a result significant or improve an identity score.",
    ppm: "This sets the allowed mass error in parts per million. At m/z 200, ±5 ppm allows 199.999 to 200.001. Check a measured standard at a similar mass before widening the window.",
    minScore:
      "Raising the threshold leaves more names for manual review. At 75, a score of 74 fails. A score of 80 clears this step but still needs a plausible formula, a sufficient lead and supporting measurements.",
    margin:
      "Subtract the runner-up score from the top score. Evidence tiers compares points within the same tier and checks rival spectra separately.",
    hmdbWeight: evidenceHelp.human,
    rodentWeight: evidenceHelp.rodent,
    ms2queryWeight: "A qualifying neighbor earns this maximum times its model score. An analog receives zero identity points. Combined spectral support cannot exceed 44.",
    minQueryScore: "Choose a similarity cutoff from 0 to 1. The default 0.70 is a screening threshold. The reference must also agree with the precursor mass and ion form.",
    ms2queryTopK: "Inspect one to ten neighbors per spectrum. A larger number can surface a compatible candidate behind a highly similar analog.",
    mistWeight: "This maximum times the cosine gives the initial contribution. Four methods can use the same scan, so METIR scales their contributions proportionally when the sum exceeds 44.",
    mistMargin: "Compare the leading annotation with the best different connectivity scored for the same formula and adduct. Cosines of 0.90 and 0.84 give a lead of 0.06. A lone score has no measured lead and needs additional support.",
    mistFragmentPpm: "MIST needs a plausible formula for each fragment. Choose the mass tolerance for your fragment measurements in parts per million.",
    mistMinPeaks: "Require enough distinct assigned product formulas among the strongest peaks. Larger values reduce coverage but avoid scoring sparse scans.",
    mistInstrument: "Choose the instrument that recorded the fragments. Leave Unknown when the acquisition type is uncertain.",
    minMistScore: "MIST compares predicted structural features with each candidate. The default cosine of 0.80 is an adjustable review rule. It has no probability interpretation.",
    autoPin:
      "Enable the selected policy on the next search. Rerunning replaces previous automatic assignments in scope. Review all preserves existing pins. Manual choices and locked unpins are protected.",
    pinPolicy:
      "Strong only accepts Good leaders. MS² supported adds a name shared by stereoisomers when a verified local match passes the other checks. Ambiguous review also displays competing candidates with a question mark. It never pins an exact structure for a tie.",
    preview:
      "Show a distinct provisional lead with a question mark. This checkbox controls single names. Choose Strong only or MS² supported to hide joint review labels on the next run. Original feature IDs remain available.",
    requireQC:
      "Enable only if both blanks and pooled controls were measured and labeled. Missing either will block automatic pinning. An observed quality failure blocks it even with this option off.",
    "am-form":
      "Choose forms compatible with your mobile phase and polarity. Adding an implausible adduct increases the number of unrelated candidates. At least one form must remain checked.",
    autoDownload:
      "Desktop downloads include GNPS and HMDB indexes (40 MB), LIPID MAPS (4 MB), MS-DIAL spectra (25 MB positive or 40 MB negative) and MIST (about 480 MB) on first compatible use. Turn downloads off for offline work. No study data is sent.",
    chebi:
      "Use the bundled neutral structures to find candidates by accurate mass. A reference can also link to HMDB. Matching the mass does not resolve isomers.",
    rodents: evidenceHelp.rodent,
    gnps: "GNPS supplies known fragment patterns. To match one locally, attach your own measured scan by feature ID. A reference library cannot recreate fragments that the instrument never recorded.",
    hmdb: "Search the installed human database by mass for every species, even without a rodent hit. A ChEBI link alone can earn partial credit. Only direct HMDB hits count in the results filter.",
    ...evidenceHelp,
    rtWindow:
      "This is the permitted difference in arrival time for related ions, in minutes. Narrow it to separate unrelated peaks. A window smaller than the observed timing variation can miss real partners.",
    minCorrelation:
      "Higher values demand more similar peak shapes or area profiles for ion partners. Check that the peaks overlap and are supported by enough observations.",
    rtTolerance:
      "This is the allowed difference between the observed peak and the reference standard. For a standard at 4.2 min, ±0.2 min accepts 4.0 to 4.4 min. Use replicate standards to set this window.",
    fragmentDa:
      "This absolute window in daltons pairs fragment peaks in local spectra. A wide window can pair unrelated fragments. Set it from measured MS² mass accuracy.",
    minCosine:
      "A higher cutoff demands closer fragment intensity agreement. Evaluate the shared fragment count at the same time. A few matching peaks can produce a high cosine.",
    minFragments:
      "Raising this count reduces matches based on a few fragments. A simple molecule may yield very few fragments. Inspect the spectra before relaxing this limit.",
    minBlankRatio:
      "Divide the mean sample area by the mean blank area. For example, 600 divided by 100 gives 6. Raising the minimum rejects more signals close to the blank.",
    maxQcRsd:
      "Relative standard deviation equals 100 times the standard deviation divided by the mean of the QC readings. Lowering the maximum requires more repeatable measurements.",
    method:
      "Use the same method label as in the standards table. Retention time can shift with the column or gradient. Verify the method before granting authentic standard evidence.",
    standards:
      "Use the CSV template. Include a structure identifier, rt_min and authentic for standards. Document the database, matrix and evidence for a reported occurrence.",
    mgf: "A measured spectrum needs a FEATURE_ID that matches the aligned row and PEPMASS for the precursor. A scan number can refer to a different object.",
    msp: "Use annotated reference spectra here. Check precursor, ion form and identity. Attach the sample spectra separately as measured MGF.",
  };

  const processing = {
    standard:
      "Use the row ID of a compound added in equal amounts to all injections. Verify its m/z and retention time in this alignment. Leave blank if you have no internal standard.",
    useQC:
      "Use repeated pooled controls to check detection and precision. With screening off these tests and drift correction are skipped. A retained peak may still be unreliable.",
    qcLabel:
      "Use the sample type assigned to pooled controls in Metadata. Check the reference QC count below the form. A misspelled label can leave the model without controls.",
    referenceLabel:
      "Match the dilution label used for repeat controls, such as pur. Controls with different concentrations should not be pooled to estimate precision.",
    minQC:
      "Require a positive reading in at least this many reference controls. The minimum cannot exceed the number available. Too few observations make repeatability hard to assess.",
    correct:
      "QC-RLSC estimates drift from reference controls in acquisition order. Use it with one analytical batch and controls spread across the run. Review weak edges in the audit.",
    fraction:
      "LOWESS uses this fraction of nearby positive QC observations to fit a local trend. Larger fractions smooth more. Very small neighborhoods can follow noise or leave too few points to fit.",
    iterations:
      "Robust passes reduce the influence of controls far from the fitted trend. Inspect outliers and the correction curve instead of relying on extra passes to repair poor measurements.",
    rsdStarMax:
      "RSD* measures the spread of pooled controls using the median and median absolute deviation. Lower limits reject more variable features. Clear this field to disable this filter.",
    rsdMax:
      "RSD uses the standard deviation relative to the mean and is sensitive to extreme controls. Set a maximum percentage or leave it blank to disable the check.",
    pearsonMin:
      "A value near +1 means signal rises consistently with concentration. Higher limits reject weaker dilution responses. A missing r is handled separately.",
    removeUndefined:
      "With this enabled, a feature with no usable dilution correlation fails the filter. Check that a dilution series was acquired before enabling it.",
    factorMin:
      "Flag extreme downward corrections. Inspect the Drift curves where controls are sparse. Clearing this bound disables the lower limit.",
    factorMax:
      "Flag extreme upward corrections. Large factors can amplify weak signals. Inspect edges of the run and control spacing before relaxing this limit.",
  };

  const fields = {
    "pca-first":
      "Start with all samples to check the overall pattern. Splitting by a factor fits a separate PCA within each level, with its own axes.",
    "pca-second":
      "Add a second split only when enough samples remain in each combination. Review skipped subsets. Component directions can differ between subsets.",
    "pca-components":
      "This limits how many patterns are retained. The number of independent samples and varying features limits how many can be estimated.",
    "pca-transform":
      "Log10 compresses high areas. Zeros use a fraction of the smallest positive value for that feature. Compare the pattern with untransformed areas to judge sensitivity.",
    "pca-scaling":
      "Center only keeps the original spread. Unit variance balances feature spreads. Pareto is intermediate. Strong scaling can give noisy low signals more influence.",
    "pca-missing":
      "Complete only omits features with missing areas. Replacement retains more features by substituting a small value. Inspect whether gaps occur mostly in one group.",
    "pca-replacement":
      "For a minimum positive area of 100, a fraction of 0.5 substitutes 50. This assumption can affect weak features and apparent group separation.",
    "pca-order":
      "Choose the actual injection sequence to check whether scores track time. A trend can signal drift or a group measured early or late.",
    "pca-subject":
      "Choose the ID shared by all observations from the same subject. Repeated observations violate simple independence assumptions.",
    "pca-orderBlock":
      "Choose a block only if order labels are interchangeable within each level. The restricted check compares ranks within levels. A time trend can still violate this assumption.",
    "pca-permutations":
      "More draws give finer resolution for the order test and take longer. They cannot compensate for too few independent samples.",
    depth:
      "For treatment and sex, a two-way interaction asks whether the treatment difference depends on sex. Check that the relevant combinations contain independent samples.",
    seed: "The seed chooses the sequence of random shuffles. Keep it with the design so you can repeat a run. Avoid choosing a seed based on the smallest p value.",
    perms:
      "More random shuffles improve p-value resolution at a cost in time. When all permitted arrangements are used, increasing the requested number cannot add new ones.",
    "ins-anchor":
      "Choose a specific feature ID to compare with the other signals. An automatic anchor selected by the lowest p value is exploratory.",
    "ins-score":
      "Use a continuous measurement recorded for each sample. Inspect gaps within each group. A subject identifier encoded as a number is usually unsuitable.",
    "ins-net":
      "Neural views explore patterns and prediction. Check held-out performance and shuffled labels. An appealing map on its own cannot validate a predictor.",
    "pw-scale":
      "Standardized gives each varying member the same variance. Log area allows members with more variable log measurements to dominate the set score.",
    "pw-min":
      "A larger minimum requires better coverage. A small set can be driven by one unusual member. Check the number of distinct compounds represented.",
    "pw-alpha":
      "This cutoff determines which adjusted results are called hits. Review the number tested and effect sizes before comparing sets.",
    "du-shift":
      "Enter negative-mode time minus positive-mode time in minutes. A peak at 4.3 min in NEG and 4.1 in POS suggests +0.2 min. Verify with multiple shared standards.",
    "du-minimum":
      "A higher minimum requires closer agreement in sample ranks. At least six shared positive observations with varying ranks are needed to calculate this correlation.",
    "du-forms":
      "Limiting unknown adducts to proton forms reduces possible links. Allowing more forms can recover partners and add competing explanations.",
    "blk-alpha":
      "This changes which adjusted results count as significant in the block summary. The underlying tests remain unchanged.",
    "blk-min":
      "Set how often a signal must be present to count as detected. A rare signal may still occur consistently in just one group.",
  };

  return (el) => {
    const key = el.dataset.explain;
    if (key) {
      const { names, evidence, r, feature } = matching.reviewContext();
      const section = evidence?.[key];
      if (!section || !evidenceHelp[key]) return;
      const score = section.points;
      // Explain the recorded result first. A threshold in today's settings
      // must never be shown as the reason for an earlier decision.
      const cfg = r.settings;
      const guidance = {
        disabled: "This check was switched off for this run.",
        missing: "No usable comparison was available. Missing evidence adds no points.",
        conflict: "This check disagrees with the candidate and blocks an automatic pin.",
        support: "This check supports the candidate.",
      };
      let action = guidance[section.status] || "Review this comparison.";
      if (key === "ms2")
        action = cfg.workflow === "odds"
          ? "This point check does not change the odds." + ($("#am-odds-note") ? " See “What the odds rest on”." : "")
          : spectrumLesson(feature, section, cfg);
      if (key === "ms2query" && section.status !== "disabled" && cfg.minQueryScore != null)
        action += ` This run required an MS2Query score of at least ${cfg.minQueryScore}.`;
      if (key === "retention" && section.status === "missing")
        action += " Add an authentic standard in Study evidence and match the LC method label.";
      if (key === "quality" && section.status === "missing")
        action += " Check the blank and pooled QC labels in Metadata.";
      const explanation = key === "ms2query"
        ? "Similar molecules can fragment alike. A matching structure key, ion form and precursor mass are all required for identity credit. An analog suggests a related structure."
        : evidenceHelp[key];
      return [
        `${names[key]} · ${score > 0 ? "+" : ""}${score} pts`,
        [action, section.detail, explanation].filter(Boolean).join(" "),
      ];
    }
    const option =
      el.dataset.slider ||
      el.dataset.opt ||
      (el.name === "am-form" ? el.name : el.id.replace(/^am-(study-)?/, ""));
    const isOption = el.closest("#am-config");
    const text = isOption
      ? matchFields[option]
      : el.closest("#proc-form")
        ? processing[el.name]
        : fields[el.id];
    if (typeof text !== "string") return;
    // Use only the static caption, excluding option text and selected values.
    const caption = el.closest("label")?.firstChild;
    const tail = el.closest("label")?.lastChild;
    const label =
      el.getAttribute("aria-label")?.replace(/ slider$/, "") ||
      (caption?.nodeType === Node.TEXT_NODE && caption.textContent.trim()) ||
      (tail?.nodeType === Node.TEXT_NODE && tail.textContent.trim()) ||
      "This setting";
    if (isOption && el.type === "number" && !el.validity.valid)
      return [
        label,
        `Enter a value between ${el.min} and ${el.max}${el.step === "1" ? " in whole numbers" : ""}. ${text}`,
      ];
    if (isOption && option === "margin")
      return [label, `${text} ${leadExample(el.value)}`];
    return [label, text];
  };
})();

// Running forms remain in place. Explain the job once while its real progress
// label updates independently, avoiding a live announcement on every poll.
function jobGuide(job) {
  const task = job.dataset.task;
  const plans = {
    match: [
      "Auto-match",
      "search",
      page === "asca"
        ? "METIR checks individual feature q values for the chosen effect first. Only passing features go to the library search."
        : "METIR collects measured ions in this scope and checks the enabled libraries. A first download or index can take several minutes.",
      "Each candidate combines a structure and ion form. More than one can fit a single measured mass. Evidence is scored separately for each alternative.",
      "Check the number matched, then the number pinned. Use Review matches or Search to compare alternatives. Look for warnings about unavailable libraries.",
    ],
    "index-library": [
      "Indexing references",
      "search",
      "METIR reads the reference file and checks the records it can use for matching.",
      "The progress bar tracks the index build. Large libraries can take several minutes. Only usable records enter the local index.",
      "Check the installed and skipped counts. Save the settings and rerun matching to use the new index.",
    ],
    mzmine: [
      "Aligned features",
      "mzmine",
      "METIR reads the feature IDs, mass and retention time, then links the area columns to injections.",
      "The progress describes importing and checking the table. The number of rows counts signals, which can include several ions of one molecule.",
      "Compare the feature and injection counts with your export, then open Metadata to check sample IDs, controls and run order.",
    ],
    processing: [
      "Processing",
      "processing",
      "METIR starts from original areas and checks sample labels and the chosen internal standard.",
      "With QC screening, the run checks detection, applies enabled drift correction and evaluates precision and dilution rules.",
      "Review the retained count and failed checks. Open Feature audit to find the reason a particular row was removed.",
    ],
    pca: [
      "Study PCA",
      "pca",
      "The selected transformations and scaling are applied separately to each subset.",
      "PCA looks for the strongest patterns. If an order test is enabled, permutations compare the observed trend with permitted shuffles.",
      "Check for skipped subsets. Compare the sample scores with injection order before assigning biological meaning to separation.",
    ],
    fit: [
      "Fitting ASCA+",
      "asca",
      "The selected factors, interactions and covariates define the profile model.",
      "Permutations compare observed effects with results from permitted residual shuffles. More draws take longer.",
      "Review the design, profile q and score plot. Use Match significant for separate tests on individual features.",
    ],
    explore: [
      "Group comparison",
      "fit",
      "The chosen missing-value and normalization rules determine the analyzed measurements.",
      "METIR estimates the comparison minus the reference for each usable feature. BH adjusts across the feature tests.",
      "Verify the direction of change and effect sizes. Check the original areas and independent sample counts.",
    ],
    scan: [
      "ChEBI scan",
      "search",
      "The measured mass and each selected ion form determine the possible neutral masses.",
      "METIR looks in the local reference library for records inside the mass window.",
      "Compare competing structures. Use Auto-match to assess additional evidence before pinning.",
    ],
    formulas: [
      "Formula prediction",
      "search",
      "Each selected ion form implies a possible neutral mass.",
      "METIR checks a limited set of elemental compositions and compares isotope support where available.",
      "Review the ppm error, isotope evidence and unsaturation. A composition alone leaves multiple structures possible.",
    ],
    dual: [
      "Combining modes",
      "dual",
      "METIR aligns specimens between modes using the selected identifier.",
      "Mass, time and other evidence help link ions. Each polarity keeps its own measurements.",
      "Check the sample overlap, skipped labels and competing links before comparing changes.",
    ],
    pathways: [
      "Comparing sets",
      "pathways",
      "METIR maps measured features to your sets and checks how many usable members each contains.",
      "Member signals are combined according to the chosen scale. The selected design determines the comparison.",
      "Inspect coverage and individual drivers before interpreting the set-level differences.",
    ],
    insights: [
      "Study insights",
      "insights",
      "The comparison uses the biological samples from the selected groups.",
      "The enabled analyses examine amounts, detection and shared patterns. Neural views can take longer to compute.",
      "Start with Effects, check Detection and review sample balance before interpreting prediction results.",
    ],
  };
  const [title, terms, inputs, during, after] = plans[task] || [
    "Analysis in progress",
    page,
    "METIR is checking the selected inputs and settings.",
    "Read the progress message to see which operation is running.",
    "Check the reported counts and warnings before using the results.",
  ];
  return {
    title,
    terms,
    goal: "Follow the current run. The percentage tracks completed work. Individual stages can take different amounts of time.",
    steps: [
      ["Check the inputs", inputs, ".job p"],
      ["Follow the calculation", during, "#job-label"],
      ["Review the result", after],
    ],
    takeaway:
      "Cancel stops this job and keeps the previous results. Wait for the run to finish before changing the settings.",
  };
}
