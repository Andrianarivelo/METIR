"use strict";

// Only use saved evidence for a completed run. The controls above the result
// show the next run's settings and can legitimately contain different values.
const evidenceHelp = {
  mass: "METIR predicts m/z for the neutral molecule and each chosen ion form. A closer mass earns more of the 22 points. Isomers can have exactly the same mass.",
  formula:
    "Up to 6 points reward a plausible elemental composition, mass and degree of unsaturation. Different structures can share a formula. A conflict blocks automatic pinning.",
  isotope:
    "Heavier isotopes can give peaks close to M+1 and M+2. Compare their relative heights with the proposed formula. Agreement earns up to 10 points. Filtering can remove these peaks.",
  adduct:
    "A second ion form should arrive at about the same time and follow a similar peak shape or area pattern. Support earns up to 8 points. Two related peaks may represent one compound.",
  quality:
    "A sample signal well above the blank argues against contamination. A low pooled QC RSD suggests repeatable measurement. Each passing check earns 2 points. A failed check blocks automatic pinning.",
  sirius:
    "Link measured fragments and run SIRIUS in SIRIUS & MS², or import results from the same alignment. A matching formula gives partial credit. Full structure agreement can earn 14 points. Spectral evidence shares 44 points.",
  ms2query:
    "MS2Query finds similar library spectra. The default score cutoff is 0.70. Only a consistent full structure key, ion form and precursor within tolerance earn points. Analog hits stay visible with zero identity credit. The model score is a similarity, not a probability.",
  mist: "MIST predicts a 4,096-bit fingerprint from positive-ion fragments. Check the cosine, assigned fragment count and lead over the best other connectivity with the same formula and adduct. A single candidate cannot demonstrate separation. MIST cannot resolve stereochemistry or authorize a pin alone.",
  ms2: "MS² describes pieces of the measured ion after it breaks apart. METIR compares their masses and intensities with a reference spectrum. A cosine close to 1 means a similar pattern. Check how many fragments agree. A few shared peaks can give a high cosine.",
  retention:
    "Compare arrival time in minutes with an authentic standard measured using the same method. This can add up to 25 points. A predicted trend carries less weight. A conflicting standard blocks automatic pinning.",
  biology:
    "A study record needs documented detection in the chosen specimen to earn up to 2 points. A record already credited through HMDB cannot earn the same credit again.",
  human:
    "HMDB supplies human candidates by mass for every species. A ChEBI link earns half the bonus, a full structure key earns three quarters, and a record with specimen information earns the full bonus. A human record alone cannot confirm detection in your animal.",
  rodent:
    "METIR keeps the strongest rodent record. A different species earns half the bonus, the same species earns three quarters, and matching both species and specimen earns the full amount. Indirect links receive half of that credit.",
};

// Describe each workflow once. The form reads its draft while results use the
// saved thresholds, even if a different workflow has since been selected.
function workflowLesson(workflow) {
  switch (workflow) {
    case "tiers":
      return [
        "Evidence tiers",
        "Use this when you have measured fragments and want to separate structure, class and unresolved results.",
        "A qualifying paired standard ranks first, followed by experimental spectra, then other candidates. Points order candidates within each group. A structure needs a local fragment match plus support from a standard, an isotope pattern, another ion form, MIST separation or an exact MS2Query hit.",
      ];
    case "odds":
      return [
        "Open-world odds",
        "Use this when your ions have linked MS² fragments and you want one stated confidence per ion.",
        "Each candidate is compared with its reference spectra and is also cut into pieces on the computer. The odds of all candidates and of “none of these” add up to 100%. A leader is pinned when its confidence passes the threshold and no independent measurement disagrees. The confidence refers to connectivity and cannot separate stereoisomers.",
      ];
    case "classic":
      return [
        "Classic database workflow",
        "Use this to compare your fragments directly with a local reference library. You need a sample scan and a reference for the same ion form.",
        "Classic checks the number and intensity of matching fragments and the fraction of reference peaks found. A reported score alone cannot pass. A same-method retention standard can corroborate the match. Otherwise, a measured positive spectrum also needs MIST support. SIRIUS is excluded.",
      ];
    default:
      return [
        "Combined evidence",
        "Use this for mixed sources, including imported spectral matches, SIRIUS and retention-time standards.",
        "A verified MS² hit needs corroboration. A measured positive scan normally needs MIST too. A second route uses an authentic retention-time standard with supporting fragments, a separated MIST result, isotope or adduct evidence, or a strong SIRIUS structure match. Mass alone cannot pass.",
      ];
  }
}

// Separate what a user sees in the plots from what the data support.
function pinLesson(policy) {
  if (policy === "shared")
    return "MS² supported also allows a common name such as phenylalanine when only its spatial arrangement is uncertain. No exact structure is assigned to that shared name.";
  if (policy === "review")
    return "Ambiguous review includes shared names and can show alternatives as ? A / B. Neither alternative is pinned. Open the list to inspect both.";
  return "Strong only pins the first candidate when it earns Good. A high score alone cannot resolve a tie or override a quality failure.";
}

// Show the same pair of hypothetical scores in the settings article and
// the focused field. Only this small example changes while a slider moves.
function leadExample(value) {
  const lead = Number(value);
  return Number.isFinite(lead) && lead > 0
    ? `With scores of 82 and 77, the lead is 5. This ${lead <= 5 ? "passes" : "fails"} your ${lead}-point lead rule. Other checks still apply.`
    : "Subtract the runner-up score from the leading score to get the lead.";
}

// A measured sample scan, a compatible reference and a passing comparison
// are separate inputs. Give the user a next step for the missing part.
function spectrumLesson(f, ms, cfg) {
  if (!ms || ms.status === "disabled")
    return "The MS² check was unavailable or switched off. Check the evidence settings saved with this run.";
  if (ms.verified && ms.local)
    return "The sample fragments passed a local reference comparison. Check whether a competing molecule produces the same fragments.";
  if (ms.verified)
    return "This is a reported match. For a local comparison, attach both your measured scan and an experimental reference.";
  if (ms.status === "conflict")
    return "The fragments disagree with the candidate. Verify the selected precursor, polarity and ion form before considering the name.";
  if (ms.status === "missing" && !f.fragment?.peaks?.length)
    return "Check the sample scan first. An area table often lacks fragments. Link a measured MGF in Study evidence, then check for an experimental reference with the same ion form.";
  return `Check the reference ion and measured peaks. The run required ≥ ${cfg.minFragments} shared fragments and cosine ≥ ${cfg.minCosine}. Open MS² library for the recorded reason.`;
}

function matchGuide() {
  const {
    r,
    options: o,
    feature: f,
    row,
    evidence,
    overviewOpen,
    advice,
  } = matching.reviewContext();
  const settings = '[data-act="match-settings"]';
  const [workflow, purpose, rule] = workflowLesson((r?.settings || o).workflow);
  const review = [
    "Keep an audit trail",
    "Strong only and Strong CSV select Good leaders, even if unpinned. Evidence CSV includes saved alternatives, original ranks and total candidate counts. Large searches score every rival before trimming review rows. Open Methods & validation for the exact rule and a blinded check.",
    "#am-csv",
    "The controls at the top apply to your next search. Saving settings alone leaves these scores unchanged. Rerun the same scope before comparing the new results.",
  ];
  const lookups = [
    [
      "Check a reference separately",
      "Scan offline checks mass and ion forms against ChEBI. Search offline finds records by name, formula or identifier. Compare the full InChIKey before accepting similar names.",
      ".ref-controls",
      "For an isolated mass, choose Enter m/z. Set a tolerance based on your instrument and select plausible adducts. A wider window can add unrelated structures.",
    ],
    [
      "Look up a name online",
      "Search online sends your query to PubChem or KEGG. Check that sharing the query is appropriate. Local Auto-match keeps the study on this computer.",
      "#lookup",
    ],
  ];
  if (!r)
    return {
      goal: "What could each peak be? A match is a possible molecule. A pin puts its name on live plots and tables. The original feature ID stays in your study.",
      steps: [
        [
          "Choose which ions to search",
          `The scope is “${o.scope}” in ${mode}. Use Settings to narrow it. To search only features passing a statistical test, choose ASCA+ → Match significant for your effect.`,
          settings,
          "For a quick trial, select an ion in Explore, choose Research, then set the scope to Current ion. Retained uses the processing filters. Selected for MS² uses the follow-up list.",
        ],
        [
          `Choose a workflow · ${workflow}`,
          purpose,
          settings,
          rule,
        ],
        [
          "Set the instrument limits",
          `Check the ${o.adducts.length} selected ion forms and ±${o.ppm} ppm window against your method. An adduct changes the measured mass of a molecule.`,
          ".am-status",
          "At m/z 200, 5 ppm covers 199.999 through 200.001. Choose limits using a known standard. Widening the window increases the number of unrelated candidates.",
        ],
        [
          "Describe the samples",
          o.workflow === "odds"
            ? "Choose the species and specimen in Settings, for example Rat and plasma. Both are recorded with the run. Open-world odds does not use them for the confidence."
            : `Choose the species and specimen in Settings, for example Rat and plasma. Human HMDB evidence can add up to ${o.hmdb ? o.hmdbWeight : 0} points here. Rodent evidence can add up to ${o.rodents ? o.rodentWeight : 0}.`,
          settings,
          ...(o.workflow === "odds" ? [] : [evidenceHelp.rodent]),
        ],
        [
          "Link your measured fragments",
          "A peak table gives masses and areas. To compare fragments, link the original injections in SIRIUS & MS² or add your measured MGF in Settings → Study evidence. Import evidence accepts existing results.",
          '.am-start [data-act="import"]',
          "A spectrum needs FEATURE_ID matching the aligned row and PEPMASS for the measured precursor. A GNPS reference spectrum alone cannot establish that the sample contains the compound.",
        ],
        [
          "Run Auto-match",
          p.demo || hosted || !o.autoDownload
            ? "This run uses the available local libraries. Check Settings to see which sources are available. Missing evidence earns zero points."
            : `First-use downloads include GNPS and HMDB (40 MB), LIPID MAPS (4 MB), MS-DIAL for linked spectra (25 MB positive or 40 MB negative)${o.workflow === "odds" ? "" : " and MIST for compatible positive ions (about 480 MB)"}. Review search notes for missing sources.`,
          '[data-act="match-run"]',
          "Choose Review all to search the full polarity and preserve existing names. Auto-match can replace earlier automatic pins in the selected scope. Both keep manual decisions and explicit unpins.",
        ],
        [
          "Review the leading names",
          o.autoPin
            ? o.workflow === "odds"
              ? `A pin needs a stated confidence of at least ${Number((o.minConfidence * 100).toPrecision(4))}% and no conflicting measurement. ${pinLesson(o.pinPolicy)}`
              : `An exact pin needs ${o.minScore}/100, at least ${o.margin} points over a ${o.workflow === "tiers" ? "same-tier " : ""}runner-up and supporting measurements. ${pinLesson(o.pinPolicy)}`
            : "Review only keeps existing pins. Inspect the leading names and choose Pin manually to use a hypothesis in the live plots.",
          ".am-start",
          `A question mark marks a tentative label. ${o.workflow === "odds" ? "A shared name needs the same confidence and at least one supporting fragment. Stereoisomers or tautomers stay open. A reference spectrum is not required." : "A shared name requires a verified local MS² match, a database name without specific stereochemistry and the same underlying chemical structure."} A quality failure still blocks automatic assignment.`,
        ],
        ...lookups,
      ],
      takeaway:
        o.workflow === "odds"
          ? "The confidence was calibrated on public spectra. Your samples can differ. Check an authentic standard before reporting an identity."
          : "The score helps rank candidates. It gives no probability of a correct identification. Check an authentic standard before reporting an identity.",
    };
  if (overviewOpen)
    return {
      goal: "Count features across this run. Each ion contributes once to the confidence chart, even when it has several adducts or candidate structures.",
      steps: [
        [
          "Open a review list",
          "Select a count to see the matching ions. Matched means at least one candidate was found. Pinned counts assignments, including earlier decisions. The dashboard always uses the complete run.",
          "#am-overview",
        ],
        [
          "Read the confidence chart",
          "Good passes every exact-pin check. Average has supporting evidence but still needs review. Poor includes weak, conflicting and unmatched results. A manual pin keeps its original grade.",
          "#am-overview",
          "For each ion the chart uses the pinned candidate if it is in this run, otherwise rank 1. Strong only lists qualifying leaders even when the study has a different manual pin.",
        ],
        [
          "Compare evidence with significance",
          "Good meets all automatic evidence checks. Near significance describes a feature that missed its statistical cutoff. Selecting a structure cannot change that q value.",
          "#am-test",
        ],
        review,
      ],
      takeaway:
        "A pin records a choice. Validate the assignment independently before reporting an identity.",
    };
  if (!r.scanned || !f)
    return {
      goal: !r.scanned
        ? "No features passed the selected ASCA+ cutoff. No library search was needed."
        : "This filter has no visible ions. The last run is still available.",
      steps: [
        r.scanned
          ? [
              "Reset the filter",
              "Clear the text and choose All ions. Try an exact row number such as #42, or use Unmatched to see ions without a candidate.",
              "#am-find",
            ]
          : [
              "Check the effect",
              `The feature cutoff was q ≤ ${r.screen?.alpha}. Check the design and number of possible permutations in ASCA+. A profile result can be significant while individual features remain uncertain.`,
              "#am-info",
            ],
        [
          "Check the scope",
          "Review the polarity and last run. Changing a filter only changes the display. Start a new search to change the set of ions tested.",
          ".am-results .bar",
        ],
        review,
        ...lookups,
      ],
      takeaway:
        "An empty list cannot establish absence of a compound. Check the search scope and the available measurements.",
    };
  if (!row)
    return {
      goal: `Feature #${f.id} has no exact structure candidate in this run. Check how it was measured before changing the thresholds.`,
      steps: [
        ...(r.lipids?.[f.key] ? [[
          "Review possible lipids",
          "An atlas entry can suggest a lipid class even without a structure match. Check class markers and chain signals under MS-DIAL lipids and export the Lipid CSV.",
          "#am-lipids",
        ]] : []),
        [
          "Check the precursor",
          f.mz > 0
            ? `Compare the measured m/z ${fmt(f.mz, 5)} with the peak in Explore. Confirm polarity and ion form.`
            : "The feature lacks a usable precursor m/z. Check its alignment and original export. A row ID by itself carries no mass information.",
          "#am-detail",
        ],
        [
          "Check the search window",
          `Run details records the ±${r.settings.ppm} ppm limit and the available libraries. Verify calibration and the selected adducts before widening the window.`,
          "#am-info",
        ],
        f.mz > 0
          ? [
              "Inspect possible formulas",
              "Predict formula checks a limited set of elements. Compare the isotope pattern and mass error. A plausible formula can describe many structures.",
              "#am-formula",
            ]
          : [
              "Check the study",
              "Open the feature to verify its ID and source table. Link it to the correct measured ion before trying again.",
              "#am-detail [data-key]",
            ],
        review,
        ...lookups,
      ],
      takeaway:
        "A library can lack the compound even when the peak is real. Keep the feature ID until stronger evidence is available.",
    };

  const cfg = r.settings;
  const pinned =
    f.reference?.inchikey === row.ref && f.reference?.adduct === row.adduct;
  // Explain the current assignment independently of the rank being viewed.
  function assignmentState() {
    if (f.reference?.kind === "shared")
      return `The shared name is pinned. ${f.reference.unresolved === "Tautomer" ? "The tautomer" : "Stereochemistry"} remains unresolved and the displayed candidate is only one possible structure.`;
    if (pinned)
      return f.reference.method === "auto"
        ? "This candidate is auto-pinned."
        : "You pinned this candidate manually.";
    if (f.reference)
      return "Another candidate is pinned. Selecting a rank only changes the preview.";
    if (f.matchLocked) return "You removed the pin. Automatic assignment is locked.";
    if (f.choice != null) return "An imported choice is protected.";
    if (f.matchPreview?.kind === "review")
      return "The question mark labels competing structures. No exact structure is pinned.";
    if (f.matchPreview && row.rank === 1)
      return "The ? label marks a provisional lead.";
    return cfg.autoPin ? "This candidate is unpinned." : "Review only was enabled.";
  }
  const state = assignmentState();
  const odds = cfg.workflow === "odds",
    judged = row.odds?.leader != null,
    // Candidates with another ion form stay without odds next to a judged leader.
    ion = judged || r.rows.some((x) => x.key === row.key && x.odds?.confidence != null);
  const gap = odds
    ? !ion ? "This ion was not judged, so its candidates carry no odds." : !judged ? "This candidate was not compared, because the spectrum states another ion form or the structure can't be read." : "The odds of all candidates and of “none of these” share 100%."
    : row.gap == null
      ? cfg.workflow==="tiers" ? "No runner-up in the same tier. Check other tiers for alternatives." : "There was no runner-up to compare."
      : `The leader was ${row.gap} points ahead. The minimum lead was ${cfg.margin}.`;
  const points = (key) => evidence[key]?.points ?? 0;
  const reason = row.rank > 1
    ? "Only rank 1 can be pinned automatically. Compare this candidate with the leader before a manual choice."
    : row.eligible
      ? "The leader passed all checks for an exact pin."
      : row.reason || "The leader needs more evidence.";
  const grade = row.confidence || (row.eligible ? "Good" : "Review");
  const gradeNote = odds
    ? "Good passes the confidence threshold with one single structure, a supporting fragment and no conflict. Average has at least 50%, or an open stereoisomer or tautomer. Poor covers the rest. The confidence was calibrated on public spectra and refers to connectivity."
    : grade === "Average"
    ? "Average requires at least 45 points and supporting evidence, with no conflict or isotope flag. The candidate still needs review."
    : grade === "Poor"
      ? "A low score, missing corroboration, a conflict or a suspected isotope can leave a candidate Poor. Inspect the individual checks below."
      : "Good means this leader passed the recorded rules. The score ranks evidence and cannot tell you the probability of a correct identification.";
  return {
    goal: `#${f.id} · Rank ${row.rank} of ${row.count} · ${crop(r.refs[row.ref].name, 62)}. ${state}`,
    steps: [
      [
        `${grade} · ${odds ? (judged ? (row.score < 0.1 ? "<0.1%" : fmt(row.score, 1) + "%") : "Not judged") : fmt(row.score, 1) + "/100"}`,
        `This run used a pin threshold of ${odds ? Number((cfg.minConfidence * 100).toPrecision(4)) + "%" : cfg.minScore}. ${reason}`,
        ".am-verdict",
        odds ? gradeNote : `${gradeNote} Missing or disabled checks earn zero. Conflicts can subtract points. The total is limited to 0 through 100.`,
      ],
      [
        "What to check next",
        advice,
        "#am-detail",
        `${workflow}. ${rule}`,
      ],
      ...(r.claims?.[f.key] ? [[
        "Read the evidence level",
        `${r.claims[f.key].level} describes the run for this ion. A paired authentic standard uses the same method for RT and MS². A class or formula can remain useful when no exact structure qualifies.`,
        ".am-tier-note",
        "Use Features CSV to inspect QC and the leader. Join Evidence CSV by feature_key to see each retained alternative. Check isomers experimentally before claiming confirmation. Manual pins preserve the original level.",
      ]] : []),
      [
        "Compare alternatives",
        `${gap} Use Ranked candidates to compare structures, ion forms and full keys. Checking another rank leaves the pin unchanged.`,
        "#am-alt",
        "Two candidates can have the same chemical connections and different spatial arrangements. The measured fragments may be unable to distinguish them. METIR keeps these cases for review.",
      ],
      [
        "Check the measured evidence",
        odds ? !ion ? "The odds need a measured MS² spectrum that fits this ion. The reason above says what is missing." : !judged ? "Select a candidate with a percentage to see what its odds rest on." : "Open the box “What the odds rest on”. It lists the closest reference spectrum, the fragments explained by computed pieces and the number of similar candidates." : `${spectrumLesson(f, evidence.ms2, cfg)} MS² added ${points("ms2")} points and retention time added ${points("retention")}. Select ? beside a check for its calculation.`,
        '[data-check="ms2"]',
        odds ? "The points beside each check are kept for comparison and do not change the odds. A conflict in formula, isotope, adduct, quality or retention still blocks a pin." : cfg.workflow==="tiers" ? `At least ${fmt(cfg.minExplained*100,1)}% of measured product-ion intensity must match. Review the strongest experimental rival. A tied spectrum or cosine lead below ${cfg.minSpectralGap} blocks a pin.` : cfg.workflow==="classic" ? `Classic requires local MS² with cosine ≥ ${cfg.minCosine}, ≥ ${cfg.minFragments} fragments, combined similarity ≥ ${cfg.minLipidScore} and coverage ≥ ${cfg.minLipidCoverage}. Check MS2Query, MIST and authentic retention time for corroboration.` : r.methods ? "For a measured positive spectrum, check verified MS² and MIST agreement. An authentic RT can qualify with verified MS², separated MIST, an isotope or ion partner, or a leading full-key SIRIUS match." : "This archived decision uses the checks recorded in Run details.",
      ],
      ...(r.lipids?.[f.key] ? [[
        "Check the lipid evidence",
        "Open MS-DIAL lipids for this ion. Inspect the class marker, chain signals and alternative entries. A predicted library name cannot distinguish unobserved chain positions or stereochemistry.",
        "#am-lipids",
        "LIPID MAPS lists structures with compatible masses. MS-DIAL compares fragment patterns separately. The Lipid CSV preserves the screen results even when a structure is unresolved.",
      ]] : []),
      ...(evidence.ms2query &&
      (r.models?.ms2query?.stats || r.models?.mist?.stats)
        ? [
            [
              "Check model support",
              `MS2Query contributed ${points("ms2query")} points and MIST contributed ${points("mist")}. Filter by model support to see the highest supported rank for each feature. Analogs are listed under spectral neighbors.`,
              '[data-check="ms2query"]',
              r.methods ? `Spectral checks share 44 points proportionally. MIST needs cosine ≥ ${r.settings.minMistScore} and ≥ ${r.settings.mistMinPeaks} assigned fragments. Without an authentic standard its lead must reach ${r.settings.mistMargin} when competitors exist. With no competitor, look for compatible MS2Query or supporting ion evidence.` : "Archived results may have allocated all spectral credit before MIST ran.",
            ],
          ]
        : []),
      [
        "Check biological support",
        `${odds ? "The odds already include whether HMDB lists the structure as detected or only predicted. They ignore the tissue and the species." : `HMDB contributed ${points("human")} points and rodent references contributed ${points("rodent")}.`} ${r.sources?.hmdb ? "Choose HMDB above the results to see every feature with a human database candidate, even without rodent evidence." : "These records help prioritize candidates. Use Settings to check which libraries are available."}`,
        '[data-check="human"]',
        evidenceHelp.human,
      ],
      [
        pinned
          ? "Review or remove the pin"
          : f.matchLocked
            ? "Decide whether to unlock"
            : "Choose the displayed name",
        f.matchLocked
          ? "Allow auto-pin releases the lock for a future run. You can also pin the reviewed structure manually. The original feature ID stays in the study."
          : f.reference?.kind === "shared"
            ? "Replace pin assigns the specific structure you are viewing. Use it only if the measurements distinguish that structure. Remove existing pin locks the ion against future automatic assignment."
            : "A manual pin sets the displayed name across live plots and exports. Remove pin protects the feature from automatic reassignment until you choose Allow auto-pin.",
        f.matchLocked ? "#am-release" : "#am-pin",
        `${cfg.autoPin ? pinLesson(cfg.pinPolicy) : "This run preserved existing pins."} Open Explore to document the reason for your choice. Saved figures are snapshots. Re-add a chart to capture a name change.`,
      ],
      [
        "Pin several leads",
        "All Average shows features whose first candidate has Average confidence. Tick individual rows or use Select all across filtered pages. Pin selected leads always uses rank 1, even if you inspect another rank.",
        "#am-select-all",
        "Changing filters drops hidden selections. Assigned, locked, held, excluded and unmatched features are skipped. These manual pins change labels only. Average remains Average.",
      ],
      review,
      ...lookups,
    ],
    takeaway:
      "A high score indicates more support under the recorded settings. Use a same-method standard and the original spectra to verify the identity.",
  };
}

// ASCA+ uses either imported feature q values or tests under the fitted design.
// Never mutate a shared lesson or infer significance from the contributor list.
function explainScreen(data) {
  const { r, options: o } = matching.reviewContext();
  const screen = r?.screen?.term === term ? r.screen : null;
  const disabled = $('[data-act="match-asca"]').disabled;
  const fitted = model();
  const extra = [];
  if (screen) {
    const n = screen.keys.length;
    extra.push([
      "Read the feature screen",
      `For ${term}, ${n} of ${Object.keys(screen.tests).length.toLocaleString("en-US")} features passed q ≤ ${screen.alpha}. ${r.scanned ? `${r.matched} scanned features had at least one candidate. ${r.sources?.hmdb && r.hmdbMatched != null ? `${r.hmdbMatched} had a direct HMDB hit. ` : ""}A match can remain unpinned when evidence is weak or alternatives tie.` : "No search ran. Review sample size, design and permutation resolution before interpreting this result."}`,
      ".am-asca",
      screen.permutations
        ? `METIR used ${screen.permutations} ${screen.exact ? "exhaustive" : "sampled"} permutations. The feature test keeps the fitted covariates and allowed shuffles. Adjusting within one effect leaves additional comparisons across effects to consider.`
        : "These feature q values came from your import. Check the original comparison, multiple testing correction and set of tested features.",
    ]);
    if ($(".am-driver-filters"))
      extra.push([
        "Read the contributor list",
        `${$('.am-driver-filters [aria-pressed="true"]').textContent.split(" · ")[0]} is selected. All shows the full ranking. Significant keeps passing features. Named shows those with a label among them. A ? marks a provisional lead.`,
        ".am-driver-filters",
        "The list displays up to 20 contributors at a time. Filtering leaves the fitted model and denominator of each contribution unchanged. Use Evidence CSV under Review matches for the full selection.",
      ]);
    extra.push([
      "Review the assignments",
      "Select Review matches for the last run. Review all also searches features outside the cutoff and preserves existing assignments. A pin updates live labels while preserving the original ID.",
      '.am-asca [data-act="go-search"]',
    ]);
  } else
    extra.push([
      disabled ? "Why matching is unavailable" : "Match significant features",
      disabled
        ? fitted
          ? "This effect needs a testable model with saved design information. Review the design warnings. Check that the selected factor varies within the allowed shuffles."
          : "Only feature-level q values enable this search. Import feature_q for the chosen effect or fit a model to the area table. A contribution rank or profile q cannot select individual features."
        : `Use Review all to inspect near misses without changing pins. Match significant searches only features with BH q ≤ ${o.alpha} for ${term}. ${fitted ? "This q adjusts across individual features within the effect. The profile q above concerns the combined signals." : "This uses imported feature q values. Check the original test and correction."}`,
      ".am-asca",
      "A long bar indicates a large contribution to the chosen effect. A small feature q indicates statistical evidence. A molecular match score describes the evidence for a name. Each answers a separate question.",
    ]);
  if (screen && screen.alpha !== o.alpha)
    extra.push([
      "Apply the new cutoff",
      `The displayed results still use q ≤ ${screen.alpha}. Run Match significant again to use q ≤ ${o.alpha}.`,
      '[data-act="match-asca"]',
    ]);
  return { ...data, steps: [data.steps[0], ...extra, ...data.steps.slice(1)] };
}

// The dialog describes the editable draft, including the values set by a
// preset. The saved report remains accessible on the underlying Search page.
function matchingDialog(root) {
  if (root.querySelector("#am-config")) {
    const value = (key) => root.querySelector("#am-opt-" + key).value || "…";
    const screen = page === "asca";
    const tiered = value("workflow") === "tiers";
    const odds = value("workflow") === "odds";
    const [workflow, purpose, rule] = workflowLesson(value("workflow"));
    const policy = root.querySelector('[name="pinPolicy"]:checked')?.value;
    const autoPin = root.querySelector("#am-opt-autoPin").checked;
    const example = leadExample(value("margin"));
    return {
      terms: "search",
      title: "Auto-match settings",
      goal: "Choose the evidence to use in this polarity. Select a field to see how changing it affects the next run.",
      steps: [
        [
          `Workflow · ${workflow}`,
          purpose,
          "#am-opt-workflow",
          rule,
        ],
        ...(tiered ? [[
          "Set evidence checks",
          `Matching peaks must account for at least ${fmt(Number(value("minExplained")) * 100, 1)}% of the measured fragment signal. The spectral similarity must beat the best passing rival by at least ${value("minSpectralGap")}. A tie stays unresolved.`,
          "#am-tier-settings",
          `Flag median sample / blank below ${value("tierBlankRatio")} and positive pooled QC detections at or below ${value("minQcDetection")}%. Enable Require both if missing blanks or precision should block pins.`,
        ]] : []),
        ...(value("workflow") === "classic" ? [[
          "Check reference coverage",
          `The sample must contain at least ${fmt(Number(value("minLipidCoverage")) * 100, 1)}% of prepared reference peaks. Combined similarity must reach ${value("minLipidScore")}.`,
          "#am-opt-minLipidCoverage",
          "Three matched fragments out of ten reference peaks give 30% coverage. A high cosine can occur with only a few intense peaks. Coverage checks how much of the reference is present.",
        ]] : []),
        [
          "Choose the features",
          screen
            ? `Match significant uses the selected ASCA+ effect and q ≤ ${value("alpha")}. Search scope applies when you run Auto-match from Search.`
            : "Use Current ion to try one feature, Selected for MS² for a shortlist, or All measured ions for the full polarity. Retained appears after processing.",
          screen ? "#am-opt-alpha" : "#am-scope",
          "The feature q cutoff is separate from molecular confidence. Smaller q cutoffs select fewer features for database matching. Choose a cutoff consistent with your analysis plan.",
        ],
        [
          "Describe the samples",
          odds
            ? "Choose the study species and specimen, such as Rat and plasma. Both are recorded with the run. Open-world odds does not use them for the confidence."
            : "Choose the study species and specimen, such as Rat and plasma. Species adjusts the rodent bonus. Human HMDB candidates remain eligible for every species.",
          "#am-species",
          ...(odds ? [] : [evidenceHelp.rodent]),
        ],
        [
          "Set a decision rule",
          odds
            ? `${Number(value("minConfidence")) > 0 ? `The leader needs a stated confidence of at least ${Number((value("minConfidence") * 100).toPrecision(4))}%.` : "Enter a confidence from 0.5 to 0.99."} A higher threshold pins fewer ions with fewer errors.`
            : `The leader needs ${value("minScore")}/100 and enough separation from the ${tiered ? "same-tier " : ""}runner-up. ${example}`,
          odds ? "#am-opt-minConfidence" : "#am-opt-minScore",
          odds
            ? "Strict narrows the mass window and asks for 95%. Exploratory asks for 75%. Presets also change feature q. The thresholds of the other workflows stay as set."
            : "Strict narrows the mass window and raises the score, lead, cosine and fragment requirements. Exploratory admits more hypotheses for review. Presets also change feature q. The database bonus sliders stay as set.",
        ],
        ...(odds ? [] : [[
          "Limit database influence",
          `HMDB can add up to ${value("hmdbWeight")} points, including for a rodent study. Rodent evidence adds up to ${value("rodentWeight")}. Set the HMDB bonus to zero to keep searching it without adding points.`,
          "#am-opt-hmdbWeight",
          evidenceHelp.human,
        ]]),
        [
          "Choose how names appear",
          autoPin ? pinLesson(policy) : "Automatic pins are off. Existing pins stay in place, and you can assign a structure manually after review.",
          "#am-opt-pinPolicy",
          `${odds ? "A shared name needs the same confidence and at least one supporting fragment." : "Only verified local spectra can support extra labels. Scores and evidence levels stay unchanged."} Turn off automatic pins for manual review. Save settings and run Auto-match or Match significant to apply your choice.`,
        ],
        [
          "Match your instrument",
          "Select only the ion forms you expect. Use measured calibration errors to choose the mass tolerance. A wider window finds more possible structures and more competing matches.",
          '[name="am-form"]',
          "An adduct is the measured charged form. For example, [M+Na]⁺ and [M+H]⁺ have different masses even if the neutral molecule is the same. A dimer contains two copies.",
        ],
        [
          "Check the libraries",
          "ChEBI, LIPID MAPS and HMDB supply structures by mass. Add GNPS, HMDB experimental spectra and authorized METLIN exports for MS². MS-DIAL separately screens predicted lipid fragments.",
          "#am-opt-chebi",
          "Index provider libraries once per desktop. If an automatic download fails, index an authorized local GNPS MGF or HMDB XML, ZIP or table. Study-specific files belong under Study evidence.",
        ],
        ...(odds ? [] : [[
          "Check evidence thresholds",
          `Open Evidence steps and tolerances. The current MS² thresholds require cosine ≥ ${value("minCosine")} and at least ${value("minFragments")} shared fragments. Select each field for tuning advice.`,
          ".am-group summary",
          `MIST runs automatically on compatible positive spectra. Its current thresholds are cosine ≥ ${value("minMistScore")}, ≥ ${value("mistMinPeaks")} assigned fragments and a ${value("mistMargin")} lead for competing structures. Use standards to evaluate cutoffs before locking the analysis.`,
        ]]),
        [
          "Attach measurements",
          "Use measured MGF for sample spectra, MSP for reference spectra and CSV or TSV for local standards or occurrence records. Save only files appropriate to include in this project.",
          "#am-evidence summary",
          "Link each measured MGF spectrum by FEATURE_ID to the aligned ion and provide PEPMASS. Use the standards template for a full structure key, retention time in minutes and the same LC method.",
        ],
        [
          "Save and rerun",
          `Save settings updates the draft for ${mode}. Then choose ${screen ? "Match significant" : "Auto-match"} to calculate a new ranking. The existing scores keep their original settings until then.`,
          '#am-config [type="submit"]',
        ],
      ],
      takeaway:
        "Pick the limits using your controls and acquisition method. Verify top candidates with independent measurements before assigning a biological interpretation.",
    };
  }
  if (root.querySelector(".am-info"))
    return {
      terms: "search",
      goal: "Check how the displayed ranking was produced before comparing it with another run.",
      steps: [
        [
          "Check the scope",
          "Review the polarity and number of ions. One matched ion can have many hypotheses. Unmatched ions had no candidate in this run.",
          root.querySelector(".am-methods") ? ".am-methods > p" : ".am-group summary",
        ],
        ...(root.querySelector("#am-validation") ? [
          ["Export the rule", "Methods TXT uses the thresholds and model coverage of this completed run. Keep Evidence CSV for individual decisions.", "#am-methods"],
          ["Check a blinded panel", "Use held-out standards with one prespecified feature per connectivity. Full-key precision counts correct Good calls divided by all Good calls. Coverage divides Good calls by all standards, including misses.", "#am-validation summary",
          "The 95% intervals assume independent trials. Check shared batches and chemical families. Agreement with a validation panel cannot determine the error rate of every study annotation."],
        ] : []),
        [
          "Read the settings",
          "Check the recorded adducts, ppm, score and minimum lead. For ASCA+, look at the effect, q cutoff, test method and permitted shuffles.",
          ".am-info",
        ],
        [
          "Verify the sources",
          "Review library counts, warnings and file checksums. Missing evidence changes which candidates can be evaluated. Export Evidence CSV for the individual decisions.",
          ".am-info",
        ],
      ],
      takeaway:
        "These settings belong to the completed run. Editing the settings for the next run leaves this record unchanged.",
    };
  if (
    root
      .querySelector(":scope > .row h2")
      ?.textContent.startsWith("Possible formulas ·")
  )
    return {
      terms: "search",
      title: "Possible formulas",
      goal: "Check which combinations of carbon, hydrogen, nitrogen, oxygen, phosphorus and sulfur fit the measured ion.",
      steps: [
        [
          "Check the limits",
          "Only the element counts listed above the table were searched. A missing formula can mean the real composition falls outside those limits.",
          ":scope > p",
        ],
        [
          "Compare the ion forms",
          "Each adduct gives a different neutral mass. Smaller absolute ppm means a closer fit. DBE estimates the number of rings and multiple bonds.",
          ":scope > table",
        ],
        [
          "Inspect isotope agreement",
          "Check the isotope column and hover for the reason. Missing peaks may have been lost during filtering. A conflict calls for a closer look at the spectrum.",
          ":scope > table",
        ],
      ],
      takeaway:
        "Several structures can share a formula. Use the fragment spectrum and a retention-time standard to distinguish them.",
    };
}
