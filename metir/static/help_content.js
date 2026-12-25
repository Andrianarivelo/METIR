"use strict";

// Each lesson pairs a question with numbered explanations, optional targets
// inside #main, and one practical interpretation. Keep the copy as plain text.
// Use the active view and saved fit, never recompute results for a help panel.
const pageGuides = (() => {
  const polarity = [
    "Check the polarity",
    "The instrument measures charged particles called ions. POS shows positively charged ions and NEG shows negatively charged ones. Choose the mode used for your files.",
    ".top .seg",
  ];
  const areas = [
    "Start with peak areas",
    "In Pipeline, load a table or process the instrument files. One row follows a signal across samples. Its area measures the strength of that signal.",
    '.empty [data-act="go-pipeline"], .empty [data-act="import"]',
  ];
  const qc = [
    "Identify the controls",
    "A pooled quality control (QC) is a mixture measured repeatedly to check consistency. A blank contains no study sample and helps reveal contamination.",
    ".sheet-scroll",
  ];
  const order = [
    "Check the run order",
    "Use the actual injection sequence from the instrument. If one group ran first and the other ran last, instrument drift can look like biology.",
    "#sheet-summary",
  ];

  function pipeline() {
    const starting = $(".entry-options");
    return {
      goal: "Metabolomics compares small molecules in samples. Start by measuring signals, then check which differences are worth investigating.",
      steps: [
        starting
          ? [
              "Choose a starting point",
              "Import a table if peaks are already matched across samples. Choose Process injections if you have individual instrument files instead.",
              ".entry-options",
              "Use just one starting point for each polarity. If you have an existing ASCA+ or SIRIUS result, import the exact table that supplied its row IDs. Reprocessing the injections assigns new IDs.",
            ]
          : [
              "Read the study counts",
              "Rows count signals. Injections count runs through the instrument. One sample can be injected more than once.",
              ".run-stats",
              "Compare the number of injections with the run log, including blanks and controls. Resolve missing columns before linking the metadata. The number of independent animals may be smaller than the number of injections.",
            ],
        polarity,
        [
          "Follow the six steps",
          "Link samples in Metadata. Screen signals in Processing, check sample patterns in Study PCA, then compare groups in Statistics or ASCA+.",
          ".roadmap",
          "Use Search to rank molecular identities for measured features. For a smaller search, choose an effect in ASCA+ and run Match significant. A name with a ? still needs review. Use SIRIUS to investigate measured fragments further.",
        ],
        p.demo
          ? [
              "Try the example",
              "Explore example opens simulated measurements. Click a dot to see one signal and its values across samples.",
              '[data-act="go-explore"]',
            ]
          : [
              "Review your progress",
              "The labels beside each step show which results exist. Activity lists recent changes. Save keeps a portable copy of the study.",
              ".page .columns > div > section:first-child",
            ],
      ],
      takeaway:
        "A measured signal is called a feature. One molecule can produce several features, so the number of rows is rarely the number of molecules.",
    };
  }

  // The aligned-table path has no raw chromatograms. A processed batch may
  // show a spectrum, a missing-spectrum message, or a presence histogram.
  function mzmine() {
    const raw = rawInfo();
    if (!raw && $(".page .empty"))
      return {
        goal: "The simulated run is available in one polarity. Switch back to inspect its peaks.",
        steps: [
          polarity,
          [
            "View the example",
            "The two simulated injections show how peaks are matched. Click a feature row to inspect its signal and any fragments.",
          ],
          [
            "Start a real study",
            "Open the study menu to start fresh. Keep simulated measurements separate from your own files.",
            '.empty [data-act="project"]',
          ],
        ],
        takeaway:
          "A missing mode means these data were never loaded. It gives no evidence about the presence of a molecule.",
      };
    if (!raw)
      return {
        goal: "Turn instrument readings into a table where each row tracks the same signal across injections.",
        steps: [
          [
            "Understand LC-MS",
            "Liquid chromatography separates compounds over time. A mass spectrometer measures ions by their mass divided by charge, written m/z.",
            ".raw-method",
          ],
          [
            "Start with raw files",
            "An injection is one run through the instrument. Choose Set up processing to detect peaks and match them by m/z and arrival time.",
            ".raw-banner",
          ],
          ...($("#main [data-act=spectra]")
            ? [
                [
                  "Browse spectra",
                  "Open a spectrum to inspect its sticks. Height shows signal strength. In a mirror plot, compare the positions of sticks above and below the line.",
                  '[data-act="spectra"]',
                ],
              ]
            : []),
          [
            "Already have a table?",
            "Aligned table keeps the feature IDs from an earlier analysis. Use it when your figures or results refer to those IDs.",
            '.top [data-act="import"]',
          ],
          polarity,
        ],
        takeaway:
          "A fresh alignment assigns new IDs. Match results to their original table and polarity before comparing features.",
      };
    const presence = [
      "Read the presence bars",
      "The horizontal axis counts injections with a peak. Taller bars mean more features. Mint passed the presence filter and gold fell below it.",
      'section:has([data-raw-plot="presence"])',
    ];
    const steps = [
      [
        "Read the counts",
        "MS¹ scans are snapshots within a run. Aligned ions count matched peaks. With MS² counts peaks with fragment data.",
        ".large",
      ],
      [
        "Check the injections",
        "Each injection is one run. Check the files under Samples. Changing the list can change feature IDs.",
        ".raw-actions",
      ],
    ];
    if ($("[data-peak]")) {
      steps.push(
        [
          "Select an aligned row",
          "m/z is mass divided by charge. RT is arrival time in minutes. Detected is the share of runs containing this peak.",
          "section:has([data-peak])",
        ],
        [
          "Read the mint peak",
          "Time runs left to right. Height shows signal strength. The shaded area measures total signal in the run with the highest peak.",
          'section:has([data-raw-plot="peak"])',
          "A narrow spike in only one scan may be noise. Check the peak width against the method and look for the feature in other injections. The tall peak shown here may come from a control.",
        ],
      );
    } else {
      steps.push([
        "Check the filter",
        "No peaks are listed here. Check the selected filter, processing parameters and signal strength before concluding that a compound was absent.",
        '[data-act="raw-settings"]',
      ]);
    }
    if ($('[data-raw-plot="fragments"]')) {
      steps.push([
        "Read the purple sticks",
        "DDA means the instrument selected an ion to break apart. Each stick shows a fragment’s m/z horizontally and signal strength vertically.",
        'section:has([data-raw-plot="fragments"])',
        "Check the precursor and injection below the spectrum. Use All MS² · MGF to export the linked fragments. Compare several peaks against a reference in the same ion form.",
      ]);
    } else if ($(".raw-actions + .columns > section:nth-child(2) .empty")) {
      steps.push([
        "Why is MS² missing?",
        "The run may contain only MS¹ scans, or no fragment scan matched this peak clearly. You can still inspect its area.",
        ".raw-actions + .columns > section:nth-child(2)",
      ]);
    }
    if ($('[data-raw-plot="presence"]')) steps.push(presence);
    steps.push([
      "Check the whole run",
      "Total ion current adds the signals in each scan. Look for sudden drops. Next, label the samples in Metadata.",
      "section:has(#injection)",
    ]);
    return {
      goal: `Check each peak before comparing samples. The presence filter keeps peaks found in at least ${raw.settings.prevalence}% of injections.`,
      steps,
      takeaway:
        raw.runs.length === 1
          ? "Here, 100% detected means one detection in one injection. A single run cannot tell you whether the peak is reproducible."
          : "A strict presence cutoff can remove signals found only in one group. Check the injection counts before interpreting missing peaks.",
    };
  }

  function metadata() {
    const ready = $(".sheet-work");
    return {
      goal: "Tell METIR which sample each measurement belongs to and how the experiment was run.",
      steps: [
        ready
          ? [
              "Match the IDs",
              "Each row represents one injection. Choose Metadata to join by ID or Paste table for a copied sheet with column headers. Check unmatched rows before applying.",
              ".sheet-tools",
              "A second import can complete the remaining rows. Keep linked injections protects every value on a previously matched row. Use Injection order for a separate acquisition log.",
            ]
          : areas,
        qc,
        [
          "Choose the factors",
          "A factor is a label that divides samples into groups, such as treatment. Give each biological sample the correct value for every factor you plan to compare.",
          '[data-grid="factors"]',
          "For a rat study, keep rat_id, treatment and sex in separate columns. The subject ID links repeated observations. Select treatment and sex as separate factors if you want to test their interaction.",
        ],
        order,
        [
          "Read the sequence",
          "Each mark shows an injection at its position in the run. Look for controls spread throughout. Use Errors to find entries needing attention.",
          "#sheet-scope",
          "If treated samples all ran after controls, treatment and time can be difficult to separate. Check Sequence plot and record that limitation when interpreting any group difference.",
        ],
      ],
      takeaway:
        "Repeated injections of the same sample check the instrument. Counting them as independent subjects would exaggerate the evidence for a group difference.",
    };
  }

  const processingSetup = {
    goal: "Check which signals are measured consistently enough to compare across samples.",
    steps: [
      [
        "Check the preview",
        "Features are signals. Injections are instrument runs. Resolve any metadata issues and check the number with a known run order.",
        ".run-stats",
      ],
      [
        "Decide on a standard",
        "If the same reference compound was added to each sample, enter its row ID to divide each area by its signal. Otherwise leave this blank.",
        '[name="standard"]',
      ],
      [
        "Match the QC labels",
        "Quality controls (QCs) are repeated measurements of a common sample. Choose the reference dilution and the minimum number of positive readings needed.",
        "#proc-form .proc-fields",
        "Check the number of reference QCs reported below the form. Requiring 10 positive readings when there are only 8 reference injections would exclude every feature on detection.",
      ],
      [
        "Account for drift",
        "QC-RLSC estimates changes in instrument response over time. Use it with the true injection order and enough controls spread through one batch.",
        '[name="correct"]',
        "Open Drift, precision and dilution thresholds. A larger LOWESS fraction uses more nearby controls and follows a smoother trend. Inspect the first and last injections, where the curve has the least support.",
      ],
      [
        "Run and inspect",
        "Process + PCA starts from the original areas and automatically fits Study PCA on retained features with your current PCA settings. Review discarded signals in Feature audit.",
        "#proc-run",
      ],
    ],
    takeaway:
      "If you have no comparable quality controls, leave QC screening off. The remaining features have not passed a repeatability check.",
  };
  const processingViews = {
    Overview: {
      goal: "Find out how many signals passed each quality check and why others were lost.",
      steps: [
        [
          "Read the counts",
          "Follow the original features through the steps. Retained means a feature passed the enabled rules. Drift corrected counts features that received a correction.",
          "#proc-results .large",
        ],
        [
          "Review Study PCA",
          "The status shows how many sample maps were fitted. Open Study PCA to inspect them. If a fit was skipped, the processing audit is still available. Resolve the cause shown here before retrying.",
          "#proc-pca-status",
        ],
        [
          "Check filter decisions",
          "Longer bars mean more features failed a rule. The same feature can fail several rules, so adding the bars overcounts exclusions.",
          "#proc-panel .proc-plots > section:first-child",
        ],
        [
          "Read the distributions",
          "Taller bars mean more features in that range. Detectability counts positive control readings. Lower RSD means less relative variation. RSD* gives extreme readings less influence.",
          "#proc-panel .proc-plots > section:nth-child(3)",
        ],
        [
          "Check dilution response",
          "A correlation (r) near +1 means signal rose consistently with concentration. Look in Feature audit for weak or missing responses.",
          "#proc-panel .proc-plots > section:nth-child(5)",
        ],
      ],
      takeaway:
        "Correction was estimated using these same controls. Improved consistency is encouraging, but independent checks give stronger evidence.",
    },
    Standard: {
      goal: "Check whether the added reference compound behaved consistently enough to use for normalization.",
      steps: [
        [
          "Verify the row",
          "Use the ID for this alignment. Confirm the standard’s mass and retention time before dividing all other areas by its signal.",
          '[name="standard"]',
        ],
        [
          "Look along the run",
          "Each dot is an injection. Height is the standard’s area. Look for jumps, very low measurements or a gradual change across the run.",
          "#proc-panel .plot-pad",
        ],
        [
          "Compare groups",
          "N counts measurements. The median is the middle value. RSD is spread relative to the average, expressed as a percentage.",
          "#proc-panel .evidence-table",
        ],
      ],
      takeaway:
        "An unusually low standard can inflate every normalized value for that injection. Investigate it before interpreting a group difference.",
    },
    Drift: {
      goal: "See whether a peak changed as the instrument ran, and how correction affected it.",
      steps: [
        [
          "Choose a feature",
          "Enter its ID or choose one from Feature audit. Check the correction status and whether it passed the filters.",
          ".proc-outline",
        ],
        [
          "Before correction",
          "Read the run position across and signal up. Mint dots are reference controls. When fitted, the gold curve follows their gradual trend.",
          "#proc-panel .proc-plots > section:first-child",
        ],
        [
          "After correction",
          "Compare the same controls on the same scale. Look for a flatter trend and similar heights. RSD measures their relative spread.",
          "#proc-panel .proc-plots > section:nth-child(2)",
        ],
        [
          "Check the edges",
          "Correction is less reliable where few controls cover the start or end of the run. Look for large correction factors there.",
          "#proc-panel > p",
        ],
      ],
      takeaway:
        "Correction should reduce technical trends. It cannot reliably separate treatment from run order when every treated sample ran last.",
    },
    "Feature audit": {
      goal: "Trace the decision to keep or exclude an individual feature.",
      steps: [
        [
          "Find a signal",
          "Search by feature ID or reason. Choose Excluded to inspect failures, or Weak edges for poor control coverage near the start or end.",
          ".proc-outline",
        ],
        [
          "Compare repeatability",
          "Positive control readings count detections. RSD and RSD* measure relative spread. Lower means more consistent, and RSD* is less sensitive to extreme readings.",
          "#audit-table",
        ],
        [
          "Read the decision",
          "Pearson r measures how well signal follows dilution. Check the reported reasons together. A missing value means the measure was unavailable.",
          "#audit-table",
        ],
        [
          "Inspect the original pattern",
          "Click the ID in the first column to compare the before and after plots in Drift.",
          "#audit-table [data-drift]",
        ],
      ],
      takeaway:
        "An excluded feature failed a measurement rule. That alone cannot tell you whether a molecule was present or absent.",
    },
    Export: {
      goal: "Choose the measurements and supporting records needed to reproduce this processing run.",
      steps: [
        [
          "Compare stages",
          "Original holds the input areas. Normalized accounts for the chosen standard. Detectable and Corrected show intermediate results before final filtering.",
          '[data-matrix="raw"]',
        ],
        [
          "Choose the table layout",
          "Filtered keeps one row per retained feature. Analysis table puts injections in rows alongside their metadata, ready for sample comparisons.",
          '[data-matrix="analysis"]',
        ],
        [
          "Keep a record",
          "Save Feature audit for decisions and Settings and counts for the rules. LOWESS knots describe the fitted drift curves.",
          '[data-matrix="audit"]',
        ],
      ],
      takeaway:
        "Keep the original table with the settings, audit and filtered data. These files explain which signals were available for the next analysis.",
    },
  };

  function processing() {
    if (!$("#proc-form"))
      return { ...processingSetup, steps: [areas, qc, order] };
    const name = $(".proc-tabs .active")?.textContent;
    if (!name) return processingSetup;
    const run = activeData();
    if (name === "Overview" && !run.settings.useQC)
      return {
        goal: "Check what was retained when quality control screening was switched off.",
        steps: [
          [
            "Read the counts",
            "All features except a chosen standard were retained. No control-based test of repeatability was applied.",
            "#proc-results .large",
          ],
          [
            "Check the scale",
            "With a standard, areas were divided by its signal. Otherwise they stayed on their original scale.",
            '[name="standard"]',
          ],
          [
            "Inspect the next step",
            "Use Export to save the table or open Study PCA to look for unusual samples.",
            ".proc-tabs",
          ],
        ],
        takeaway:
          "A high retained count here follows from the settings. It gives no evidence about signal quality.",
      };
    if (name === "Drift" && (!run.settings.correct || !run.settings.useQC))
      return {
        goal: "Compare measurements across the run. Drift correction was switched off for this result.",
        steps: [
          [
            "Choose a feature",
            "Enter its row ID to inspect one signal. The label shows whether the feature was retained.",
            ".proc-outline",
          ],
          [
            "Read the axes",
            "Each dot is an injection. Height shows the measured signal. Check whether the horizontal axis uses actual run order or just the sample index.",
            "#proc-panel .proc-plots > section:first-child",
          ],
          [
            "Compare the panels",
            "Without correction the same measurements appear on both sides. A matching pair of plots here gives no information about how well a correction would work.",
            "#proc-panel .proc-plots > section:nth-child(2)",
          ],
        ],
        takeaway:
          "Use the actual injection sequence and comparable controls across the run to judge a time trend.",
      };
    if (
      name === "Drift" &&
      $("#proc-panel .proc-plots > section:nth-child(3)")
    ) {
      const drift = processingViews.Drift;
      return {
        ...drift,
        steps: [
          ...drift.steps,
          [
            "Read the dilution plot",
            "Concentration increases to the right. Height shows the original peak area. A rising pattern suggests the signal responds to the amount present.",
            "#proc-panel .proc-plots > section:nth-child(3)",
          ],
        ],
      };
    }
    if (name === "Standard" && !run.standard.length)
      return {
        ...processingSetup,
        goal: "No internal standard was used in this run. Decide whether your experiment included one.",
        steps: [
          processingSetup.steps[1],
          processingSetup.steps[2],
          processingSetup.steps[4],
        ],
        takeaway:
          "Leave the field empty unless you can verify a reference compound was added at the same amount to each sample.",
      };
    return processingViews[name];
  }

  function pca() {
    const fit = $("#pca-model");
    const steps = [
      $("#pca-form")
        ? [
            "Choose the samples",
            "Start with all samples. Use Stratify by to analyze each category separately. Choose how many patterns to keep under Components.",
            ".pca-config",
          ]
        : areas,
      [
        "Check the scale",
        "A log transform reduces the influence of very large areas. Unit variance gives features similar weight even when their usual signal strengths differ.",
        "#pca-form summary",
        "Open Transform, scaling and injection order to choose how gaps are handled. If one group contains most of the missing values, compare the plot with and without replacement before interpreting separation.",
      ],
      [
        "Run PCA",
        "Principal component analysis (PCA) summarizes many signals as a few patterns. PC1 captures the most variation. PC2 captures the next largest pattern at right angles to PC1.",
        "#pca-run",
      ],
    ];
    if (fit && !$(".pca-plots"))
      return {
        goal: "This subset could not be plotted. Check the reason shown beside the fit.",
        steps: [
          steps[0],
          [
            "Switch the fit",
            "Choose another subset with enough samples and varying measurements. Check missing values and constant features in the skipped subset.",
            "#pca-model",
          ],
          steps[1],
        ],
        takeaway:
          "A skipped subset gives no evidence about whether its groups are similar.",
      };
    if (fit) {
      steps.splice(
        0,
        3,
        [
          "Choose the PCA fit",
          "Each subset gets its own axes. Color and Shape label the dots by sample information. Changing these labels keeps the fitted patterns intact.",
          ".pca-controls",
        ],
        [
          "Read the sample map",
          "Each dot is an injection. Nearby dots have similar patterns on the displayed axes. PC1 captures the most variation. Percentages show each component’s share.",
          ".pca-plots > div:first-child",
          "If PC1 explains 30% and PC2 explains 15%, the map displays 45% of total variation. Change the axes to see whether a pattern persists. Color by a technical variable to check for batch effects.",
        ],
        $("#pca-x").value === "order"
          ? [
              "Look for a trend",
              "Time runs from earlier to later injections across the plot. A steady rise or fall means this component tracks the order of measurement.",
              "#pca-x",
            ]
          : [
              "Investigate unusual samples",
              "Click a distant dot to check its ID. Look for a sample mix-up or unusual measurement before deciding what it means.",
              "#pca-caption",
            ],
        $("[data-pca-axis]")
          ? [
              "Check injection order",
              p.pca[mode].models[fit.value]?.orderBlock
                ? "All ρ shows the overall trend with run order. Within ρ compares runs inside the same block, such as a batch. The p and q values test only that second trend."
                : "A rank correlation (ρ) near +1 or −1 means scores follow run order closely. Smaller q values indicate stronger evidence after accounting for multiple tests.",
              ".pca-plots > div:last-child",
            ]
          : [
              "Read explained variance",
              "Longer bars show which components capture more of the differences between samples. These percentages describe how much the samples vary.",
              ".pca-plots > div:last-child",
            ],
      );
    }
    if ($(".pca-qcs"))
      steps.push([
        "Compare controls",
        "Repeated quality controls at the same dilution should look similar. Each stage has its own axes, so compare patterns within each panel.",
        ".pca-qcs",
      ]);
    return {
      goal: "Use principal component analysis (PCA) to see which samples look alike and spot unusual measurements.",
      steps,
      takeaway:
        "Separated groups suggest a pattern to investigate. Run order, sample preparation or biology could each explain it. PCA alone cannot tell you which.",
    };
  }

  function explore() {
    const steps = [
      tab === "loading"
        ? [
            "Read the loading map",
            "Each dot is an ion. Its height shows mass divided by charge (m/z). Farther left or right means a stronger weight on the first component.",
            ".mapcard",
          ]
        : [
            "Read the feature map",
            "One dot is one signal. Left to right shows when it arrived (retention time, RT). Height shows its mass divided by charge (m/z).",
            ".mapcard",
          ],
      [
        "Use the colors",
        "Mint means a proposed structure, violet a chemical class only, and blue-gray an unknown. Dot size follows the selected effect’s ranking or weight.",
        "#cloud",
      ],
      [
        "Pick a signal",
        "Click a dot or row. Search by ID, name or m/z. The white ring marks your selection. Use the filter to narrow the list.",
        ".listcard",
        "An ID identifies a feature within one polarity and alignment. A ? name is an unconfirmed candidate. Use Research to see the ranking in Search. A pin changes the displayed name while preserving the original ID.",
      ],
    ];
    let takeaway =
      "One molecule can produce several dots. A structure drawing is a proposed identity until you check the supporting evidence.";
    if (!$(".inspect")) {
      steps.push([
        "No matching rows?",
        "Clear the search, switch to All rows and verify the polarity. Import an aligned table if the list is still empty.",
        "#filter",
      ]);
    } else if (reviewTab === "Evidence") {
      steps.push(
        [
          "Compare candidates",
          "Rank shows the suggested order. Similar scores or tied leaders leave alternatives open. Check the formula and structure identifiers for agreement.",
          ".inspect .tabs",
        ],
        [
          "Check spectral matches",
          "Cosine describes similarity between fragment patterns. A high score supports a match, but related molecules can give similar fragments.",
          ".inspect p:last-of-type",
        ],
      );
      takeaway =
        "An analog is a related structure. Verify the proposed compound with a reference standard measured under the same conditions.";
    } else if (reviewTab === "Review") {
      steps.push(
        [
          "Record your decision",
          "Prioritise, Hold and Exclude are review labels. Use Notes to explain your reasoning and record alternatives or sources.",
          "#decision",
          "Hold and Exclude protect this feature from automatic pinning. Note which fragments, retention times or conflicting structures led to the decision so another reviewer can reproduce it.",
        ],
        [
          "Choose follow-up spectra",
          "Select for MS² adds the ID to your SIRIUS & MS² selection. This choice is separate from the review label.",
          ".foot",
        ],
      );
      takeaway =
        "The review label records your judgment. To change the analysis itself, revisit sample or feature filtering.";
    } else {
      steps.push(
        [
          "Read the peak areas",
          "Each dot in the small plot represents a measurement. The line shows the group average and the band shows spread. Look for outliers and overlap.",
          ".inspect svg[role=img]",
        ],
        [
          "Open Evidence or Review",
          "Check fragment matches in Evidence. Use Review for notes and decisions. Select for MS² adds the ion to your follow-up list.",
          ".inspect .tabs",
        ],
      );
    }
    return {
      goal: "Follow one measured signal from the feature map to the evidence for its identity.",
      steps,
      takeaway,
    };
  }

  const evidenceOverview = {
    goal: "Read the results saved by a previous analysis and check how sensitive they are to injection order.",
    steps: [
      [
        "Check the scope",
        "Global tests cover the whole pattern of signals. Indexed IDs count features in the study. A contrast is a specific comparison between groups.",
        ".large",
      ],
      [
        "Compare the bars",
        "Adjusted SS shows the share of variation attributed to an effect. With order includes the run sequence. A change suggests the result depends on the model.",
        ".page .evidence-table",
      ],
      [
        "Read the evidence",
        "Permutation tests compare results with shuffled data. BH q accounts for testing several effects. A small q supports a pattern across the profile.",
        ".page .evidence-table",
        "A profile result uses the signals together. Check the original feature tests to identify individual changes. A feature rank or the largest bar cannot provide a feature-level q value.",
      ],
      [
        "Look for stability",
        "When an order check exists, stable features keep the same direction and remain below the adjusted cutoff in both analyses.",
        '[data-act="resulttab-1"]',
      ],
    ],
    takeaway:
      "A global finding does not identify which signals changed. Inspect individual contrasts for direction and sensitivity to run order.",
  };

  function results() {
    if (resultTab === "Contrasts")
      return {
        goal: "Compare estimates of a group difference before and after accounting for injection order.",
        steps: [
          $("#comparison")
            ? [
                "Choose the comparison",
                "Read the caption for the direction. A log₂ fold change of zero means no change. An interaction compares two differences.",
                "#comparison",
              ]
            : [
                "Load exact values",
                "Import the full results table with feature IDs and comparisons. A notebook image alone cannot supply exact estimates.",
                '.empty [data-act="import"]',
              ],
          [
            "Read each dot",
            "One dot is one feature. The horizontal axis shows the original estimate. The vertical axis adds run order. Near the diagonal, both agree.",
            ".columns > section:first-child",
          ],
          [
            "Compare the colors",
            "Mint features keep the same sign and pass the multiple-test cutoff in both models. Gold flags other initial hits.",
            ".columns .pad",
          ],
          [
            "Inspect a feature",
            "Pick a dot or table row. Across strata shows the estimates for subsets of samples. Check if the direction changes between subsets.",
            ".columns > section:last-child",
          ],
        ],
        takeaway:
          "A sign change after including run order makes a biological explanation less secure. Check the injection sequence and the study design.",
      };
    if (resultTab === "Ion links")
      return {
        goal: "Look for peaks that may come from the same compound or a related series.",
        steps: [
          [
            "Compare two features",
            "Use an aligned table with mass divided by charge (m/z) and retention time (RT). A pair must fit the displayed mass and time windows.",
            ".large",
          ],
          [
            "Read the gaps",
            "Δm/z and ΔRT are differences between signals. Ppm gives mass error in parts per million. Small errors support the proposed relationship.",
            ".page .evidence-table",
          ],
          [
            "Check the shared samples",
            "Paired n counts shared positive measurements. A Spearman correlation (ρ) near +1 means the two signals usually rise and fall together.",
            ".page .evidence-table",
          ],
          [
            "Follow a series",
            "Connected boxes show repeating mass gaps. Select an ID to review that peak and check whether it also appears in blank runs.",
            ".ion-chain",
          ],
        ],
        takeaway:
          "Similar masses, timing or intensities can occur by chance. Compare peak shapes and fragments before grouping signals or excluding them.",
      };
    if (resultTab === "Profiles")
      return {
        goal: "Trace an individual comparison back to its original figure and notes.",
        steps: [
          [
            "Find the source",
            "These examples come from saved notebook figures. If none are available, use Figures to load the notebook and check its labels.",
            ".page section:first-child",
          ],
          [
            "Read the comparison",
            "The interaction asks whether a difference changes between conditions. The comparison column names the particular groups being compared.",
            ".page .evidence-table",
          ],
          [
            "Check the plot",
            "View plot opens the source. Values from titles are rounded. BH adjusts the original p value for multiple tests within that comparison.",
            '[data-act^="showfig-"]',
          ],
        ],
        takeaway:
          "Selected examples can look unusually strong. Check the full results before generalizing to the study.",
      };
    if ($(".page .large")) return evidenceOverview;
    return {
      goal: "Bring earlier results together so that you can check what each claim is based on.",
      steps: [
        [
          "Load saved results",
          "Import an ASCA+ notebook or a results table from the same alignment. Keep its original feature IDs and polarity.",
          '.top [data-act="import"]',
        ],
        [
          "Check group differences",
          "Overview summarizes tests of the whole profile. Contrasts shows individual signals and how results change when the analysis includes run order.",
          ".evidence-tabs",
        ],
        [
          "Review possible duplicates",
          "Ion links looks for peaks that might come from one molecule. Profiles connects selected comparisons to their original figures.",
          ".evidence-tabs",
        ],
      ],
      takeaway:
        "This page reads saved evidence. Use Statistics or ASCA+ to calculate new results from your area table.",
    };
  }

  function asca() {
    if (p.saved?.[mode]?.effects && !model()) return evidenceOverview;
    if (!$(".drivers"))
      return {
        goal: "Use ASCA+ to ask whether a factor such as treatment is linked to a change in the overall pattern of signals.",
        steps: [
          [
            "Define the factors",
            "A factor divides biological samples into groups. Check the labels in Metadata, then choose Fit model.",
            '[data-act="fit"]',
          ],
          [
            "Consider interactions",
            "An interaction asks whether a difference depends on another factor. For example, does a treatment affect two age groups differently?",
          ],
          [
            "Check the design",
            "Use independent samples. Permutations shuffle data to make a reference for chance. The allowed shuffles must respect how the experiment was randomized.",
          ],
          [
            "Choose an effect",
            "After fitting, choose the factor or interaction of interest. You can also import an earlier selection.",
            "#term",
          ],
        ],
        takeaway:
          "If all treated samples ran together, a treatment effect may include instrument drift. Check injection order before drawing conclusions.",
      };
    if (!model())
      return {
        goal: "Review which signals were linked to an effect in an imported analysis.",
        steps: [
          [
            "Select an effect",
            "Choose the factor or interaction that produced the saved selection. An interaction means the effect of one factor depends on another.",
            "#term",
          ],
          [
            "Read the bars",
            "Longer bars indicate greater importance in this selection. A contribution is a share of the effect. A loading is a weight on a component.",
            ".drivers",
          ],
          [
            "Check direction",
            "Open a feature to inspect its measured areas by group. The sign of a component weight depends on how its axis is oriented.",
            ".drivers button",
          ],
        ],
        takeaway:
          "A ranked list tells you where to look. It cannot establish statistical significance. Check the original tests in Evidence.",
      };
    return {
      goal: "Check how a factor or interaction relates to the combined pattern of all measured signals.",
      steps: [
        [
          "Choose the effect",
          "A factor compares groups. An interaction (×) asks whether that difference changes across levels of another factor.",
          "#term",
        ],
        [
          "Review the design",
          "Open Experimental design and all effects. Check which factors were included and which samples could be shuffled together. A missing test means the evidence could not be assessed.",
          ".model-output summary",
        ],
        [
          "Distinguish the percentages",
          "Partial SS / total measures the effect’s share of total variation. Effect PC1 is the share of that effect captured by its strongest pattern.",
          ".large",
          "For example, if the effect accounts for 4% of total variation and PC1 describes half of that effect, this axis captures about 2% of the total. Partial shares from different effects can overlap.",
        ],
        [
          "Check the test",
          "Pseudo-F compares effect size with unexplained variation. Permutation p compares it with shuffled results. BH q accounts for the multiple effects tested.",
          ".large",
          "Check the number of available shuffles and which samples could exchange residuals. A missing p value means this test was unavailable. The displayed pattern can still be described.",
        ],
        [
          "Read the scores",
          "Each point is a sample projected onto the pattern. Lines show group averages and bands show spread. Look for overlap and isolated points.",
          ".columns section:first-child",
        ],
        [
          "Inspect contributors",
          "Longer bars indicate stronger contributors to this effect. Click one to see which group had higher measured areas.",
          ".drivers",
        ],
      ],
      takeaway:
        model().q == null
          ? "This effect is descriptive only. Check the design warnings before treating the pattern as evidence for a group difference."
          : "The test concerns the whole profile. A long bar alone cannot show that a particular molecule changed.",
    };
  }

  const multipleTests = [
    "Read the q count",
    "Testing thousands of signals creates many opportunities for false alarms. BH q adjusts for multiple tests. The count shows how many pass the 0.05 cutoff.",
    ".large",
    "Check the group sizes, the sign of the estimate and the individual measurements. A small q can accompany a tiny change. A large estimate from a few samples can still be very uncertain.",
  ];
  function fit() {
    const result = p.statistics?.[mode];
    if (!result)
      return {
        goal: "Find which signals differ between two independent groups, such as treated and untreated samples.",
        steps: [
          [
            "Set up the comparison",
            "Choose a group column from Metadata. The reference is your starting point. The comparison group is measured against it.",
            '[data-act="stats"]',
            "Choose an untreated group as the reference if you want a positive difference to mean higher signal after treatment. Reversing the groups reverses the sign of the estimate.",
          ],
          [
            "Check the samples",
            "Use separate biological samples in each group. Repeated measurements of the same subject need a method that keeps the pairing.",
          ],
          [
            "Choose how to handle gaps",
            "A missing peak can mean weak signal. Complete only leaves out features with missing areas. Replacing gaps with small numbers can change the result.",
          ],
          [
            "Run the analysis",
            "Welch’s test compares group averages directly. The adjusted model can account for other recorded differences, such as injection order.",
            '.empty [data-act="stats"]',
          ],
        ],
        takeaway:
          "Choose the groups and settings before looking for differences. Check the sequence for run order or batch effects.",
      };
    const contrast = [
      "Read the contrast",
      "The last summary names the comparison group first and the reference second. Positive estimates mean higher signal in the comparison group.",
      ".large",
    ];
    const estimates =
      result.method && $(".model-output")
        ? [
            [
              "Check the interval",
              "The adjusted difference accounts for selected factors. If the 95% confidence interval includes zero, the data are compatible with no difference for that feature.",
              ".model-output summary",
            ],
          ]
        : [];
    if (statsTab === "Volcano")
      return {
        goal: "Find signals that show both a sizeable group difference and evidence beyond random variation.",
        steps: [
          contrast,
          [
            "Read left to right",
            "Each dot is a feature. Farther from zero means a larger estimated difference on the log₂(1 + area) scale. Right means higher, left means lower.",
            ".chart",
          ],
          [
            "Read bottom to top",
            "Higher dots have smaller q values, shown as −log₁₀(q). Mint and violet mark higher and lower signals with q below 0.05.",
            ".chart",
          ],
          multipleTests,
          ...estimates,
          [
            "Check a dot",
            "Select a dot to inspect its measurements in Explore. Look for outliers, missing peaks and a difference that matters for your study.",
            ".chart",
          ],
        ],
        takeaway:
          "Height shows statistical evidence. Distance from the center shows the size of the difference. Consider both before selecting a peak.",
      };
    if (statsTab === "Heatmap")
      return {
        goal: "See whether individual samples share a consistent pattern among the most strongly ranked signals.",
        steps: [
          [
            "Find a sample",
            "Each column is a sample. The strip across the top identifies its group. Each row is a feature, with similar rows placed together.",
            ".chart",
          ],
          [
            "Read across one row",
            "Mint means higher than that feature’s average and violet means lower. Stronger color means farther from the average in standard deviation units.",
            ".chart",
          ],
          [
            "Check for exceptions",
            "Look for a pattern repeated across many columns in a group. Click a row to inspect whether one unusual sample dominates it.",
            ".chart",
          ],
          multipleTests,
          ...estimates,
        ],
        takeaway:
          "Up to 25 rows were chosen for small unadjusted p values. A striking color pattern here is expected and needs independent confirmation.",
      };
    return {
      goal: "Use the PCA sample map to see the main patterns before inspecting individual group differences.",
      steps: [
        contrast,
        [
          "Read the dots",
          "Each dot is a sample. Colors show the groups. Nearby dots have similar signal patterns on the two displayed axes.",
          ".chart",
        ],
        [
          "Read the axes",
          "Principal component analysis (PCA) finds directions of variation. PC1 captures the most, then PC2. The percentages show how much each axis captures.",
          ".chart",
        ],
        multipleTests,
        ...estimates,
        [
          "Open the other views",
          "Volcano compares change size with statistical evidence for each feature. Heatmap shows which samples share the pattern.",
          ".page .bar",
        ],
      ],
      takeaway:
        "This map shows observed samples, even if the group tests include adjustments. Separation can reflect measurement conditions as well as biology.",
    };
  }

  function classes() {
    return {
      goal: "See which chemical families are represented among the signals that have a class label.",
      steps: [
        [
          "Get class labels",
          "A chemical family groups molecules with related structures. Import CANOPUS predictions or classify proposed structures. A prediction can be uncertain.",
          '.top [data-act="import"]',
        ],
        [
          "Read the ring",
          "Each colored segment represents a family. Larger segments contain more classified features. Features without a class are counted separately.",
          ".donut",
          "Open a family and compare its row IDs, mass gaps and retention times. Isotopes and several ion forms from a single molecule can inflate the apparent number of members.",
        ],
        [
          "Open a family",
          "Click the name to see its features in Explore. Compare their masses, arrival times and proposed structures for possible duplicates.",
          "[data-family]",
        ],
        [
          "Check the context",
          "The plasma review gives background on selected candidates. Verify that the proposed compound is plausible in your own sample type.",
          ".columns > section:last-child",
        ],
      ],
      takeaway:
        "The ring counts signals. A large slice does not mean that family has the highest concentration or changed most between groups.",
    };
  }

  function figures() {
    return {
      goal: "Recover feature IDs from a saved notebook plot so you can inspect those same signals in METIR.",
      steps: [
        [
          "Load the source",
          "A notebook stores analysis code and its outputs. METIR reads the saved outputs without running the code. Match the original polarity and table.",
          '.top [data-act="import"]',
        ],
        [
          "Choose the figure",
          "Use the section, cell and output numbers to find the plot. Read the original axes, legend and caption before interpreting a label.",
          "#figure",
        ],
        [
          "Verify each ID",
          "Zoom the image if needed. Keep only labels that identify features. Axis numbers, bar heights and row positions can look like IDs.",
          "#figids",
          "Compare a few labels to the original feature table. A saved plot cannot be relabeled by pinning a molecule. Regenerate a live plot with the same data if you need current names.",
        ],
        [
          "Name the comparison",
          "Enter the factor or comparison the figure shows. Add selection records the verified IDs so you can review them in Explore.",
          "#figterm",
        ],
      ],
      takeaway:
        "A labeled point was selected for display. Check the original results table for the exact estimate and statistical evidence.",
    };
  }

function transfer() {
    return {
      goal: "Link a measured fragmentation spectrum to each ion and see which structures the evidence supports.",
      steps: [
        [
          "Connect the measurements",
          "A peak-area CSV gives intensities across samples. Use the original RAW or mzML injections, or an MGF exported from that alignment. Check coverage counts before searching.",
          "#sp-coverage",
          "METIR accepts an unambiguous precursor, polarity and retention time. The area check requires positive signal in the same injection when available. An MGF needs FEATURE_ID and compatible PEPMASS. A missing scan contributes no points.",
        ],
        [
          "Choose the scope",
          "Start with a current ion or the significant features from an ASCA+ screen. Local matching compares fragments, precursor mass and ion form against GNPS or attached references.",
          "#sp-scope",
          "A measured spectrum can still lack a reference for its structure or ion form. In Search, expand the MS² library explanation for that candidate. A low cosine and a missing comparison have different meanings.",
        ],
        [
          "Check MS2Query neighbors",
          "Install MS2Query once per polarity. It returns similar library spectra. A neighbor with a different precursor is an analog and earns no identity points.",
          "#sp-box-ms2query",
          "For support, METIR checks the reference structure, precursor, adduct, theoretical mass and model threshold. Open a candidate in Search to see each neighbor, score and reason. Model scores are similarities.",
        ],
        [
          "Compare MIST fingerprints",
          "MIST runs automatically on compatible positive spectra with candidate structures. First use can set it up locally. Check Settings for the instrument, minimum assigned fragments and cosine lead.",
          "#sp-box-mist",
          "An unsupported adduct or too few assigned fragments gives no score. The fingerprint cannot distinguish stereoisomers. MIST, MS2Query, SIRIUS and library evidence share at most 44 points because they can use the same scan.",
        ],
        [
          "Run SIRIUS when needed",
          "Sign in through the SIRIUS account window. Formulas help check composition. CSI:FingerID proposes structures and CANOPUS predicts classes. Each web analysis needs your permission.",
          "#sp-method",
          "The SIRIUS tool uses the selected scope and anonymous feature IDs. Review the method and instrument settings, then run. For an offline analysis choose Match MS² locally. Existing SIRIUS tables can also be imported by mappingFeatureId.",
        ],
        [
          "Review candidates",
          "Search shows points and missing evidence for every candidate. Check alternatives and reference spectra before accepting a name. You can export the IDs selected in Explore for independent analysis.",
          "#sp-ids",
        ],
      ],
      takeaway:"An analog, a formula and a predicted fingerprint can help prioritize structures. Confirm a final identity using an authentic standard.",
    };
  }

  function files() {
    return {
      goal: "Check what is in the current study and whether results are linked to the right measurements.",
      steps: [
        polarity,
        [
          "Read the totals",
          "Aligned counts features. Samples counts registered injections. Structures counts features with proposed identities. Selected counts the IDs chosen for MS² review.",
          ".large",
        ],
        [
          "Investigate unmatched IDs",
          "These IDs lack an aligned feature row. Check that results came from this table and mode. Compare file names, row counts and new IDs below.",
          ".page section",
        ],
        [
          "Keep a copy",
          "Switch project opens the study menu. Save in the top bar creates a portable .metir file. Export gives you tables or reports.",
          '[data-act="project"]',
          "Desktop history keeps earlier revisions. Open a revision as a new study to compare settings without overwriting the current version. A portable copy contains the latest saved matching report for each polarity.",
        ],
      ],
      takeaway: p.demo
        ? "This is a synthetic example. Its sample values and proposed matches are for practice."
        : "A matching row number alone cannot link two independently aligned tables. Check the source files before combining results.",
    };
  }

  function help() {
    return {
      goal: "Learn the workflow one task at a time, then practice with the built-in example.",
      steps: [
        [
          "Pick a chapter",
          "Start at Overview or choose the step you are working on. The tour points to the relevant controls and explains when to use them.",
          ".tour-index",
          "Use a numbered heading in this panel to find a control. More detail opens a worked example or a check. When a dialog opens, Step help explains its choices. Key terms keeps definitions close to the task.",
        ],
        [
          "Move through the tour",
          "Use the arrow keys to move between cards. Escape takes you back. Stay on this page leaves the tool open for practice.",
          '[data-act="tour-0"]',
        ],
        [
          "Practice in Explore",
          "Select an example feature, compare its sample values and check its evidence. Return to Pipeline when you are ready for your own data.",
          '.page [data-act="go-explore"]',
        ],
        $("#main [data-act=manual]")
          ? [
              "Open the manual",
              "The illustrated manual shows worked examples. For a quick reminder on any page, open the Help ribbon and select a numbered heading to locate the control.",
              '[data-act="manual"]',
            ]
          : [
              "Use Page help",
              "Select a heading with a target icon to locate that part of the screen. Hide closes this guide. The Help ribbon brings it back.",
            ],
      ],
      takeaway:
        "First check what one dot represents. It can be a sample, a signal or a group, depending on the plot.",
    };
  }

  return {
    pipeline,
    mzmine,
    metadata,
    processing,
    pca,
    explore,
    results,
    asca,
    fit,
    classes,
    figures,
    transfer,
    files,
    help,
  };
})();

// Short definitions for unfamiliar labels, selected by tool so the reader
// does not have to search through vocabulary for the entire application.
const helpTerms = (() => {
  const definitions = {
    metabolite: [
      "Metabolite",
      "A small molecule made, changed or used by an organism. Food, medicines and contaminants can also leave signals in a sample.",
    ],
    feature: [
      "Feature or aligned ion",
      "A signal tracked across runs using its mass-to-charge ratio and arrival time. A row ID identifies it within a particular alignment and polarity.",
    ],
    injection: [
      "Injection",
      "One portion of a sample run through the instrument. Injecting a sample twice produces two measurements of the same sample.",
    ],
    polarity: [
      "POS and NEG",
      "Positive and negative ion modes measure particles with opposite charges. A molecule can be easier to detect in one mode than the other.",
    ],
    ion: [
      "Ion and adduct",
      "An ion carries an electric charge. An adduct forms when a molecule combines with another particle. For example, [M+Na]⁺ means the molecule carries a sodium ion.",
    ],
    mass: [
      "m/z",
      "An ion’s mass divided by the size of its charge. A doubly charged ion appears at half its ion mass on this scale.",
    ],
    time: [
      "Retention time (RT)",
      "Time from injection until the signal reaches its peak, in minutes here. Compare times only under similar separation conditions.",
    ],
    area: [
      "Peak area and apex",
      "The apex is the highest point of a peak. Area combines signal strength and duration. Compare areas for the same feature across similar samples.",
    ],
    scans: [
      "MS¹, MS² and DDA",
      "MS¹ measures ions in a scan. In data-dependent acquisition (DDA), the instrument selects some ions to break apart. MS² measures the resulting fragments.",
    ],
    mgf: [
      "MGF file",
      "A text file containing spectra. A FEATURE_ID tag links each spectrum to a row in the aligned table.",
    ],
    areaFiles: [
      "Areas CSV and QC CSV",
      "Areas CSV gives the measured areas for each feature across runs. QC CSV summarizes each injection, including the numbers of scans and peaks.",
    ],
    ppm: [
      "Parts per million (ppm)",
      "A relative measure of mass error. At m/z 200, a tolerance of 5 ppm allows a difference of 0.001 in either direction.",
    ],
    qc: [
      "Quality control (QC)",
      "A sample measured repeatedly to check consistency. A pooled QC often contains small portions from many study samples.",
    ],
    blank: [
      "Blank",
      "A run with no study sample, used to check signals from solvents, equipment or material left over from an earlier injection.",
    ],
    factor: [
      "Factor and level",
      "A factor is a grouping label such as treatment. Its levels are the possible groups, for example control and treated.",
    ],
    order: [
      "Injection order and drift",
      "Order is the position of each run in the sequence. Drift is a gradual change in instrument response, even if the sample stays the same.",
    ],
    standard: [
      "Internal standard",
      "A known compound added in the same amount to each sample. Dividing by its signal can reduce some technical differences between samples.",
    ],
    dilution: [
      "Dilution series",
      "A set of samples made progressively less concentrated. A useful signal usually gets weaker as the sample is diluted.",
    ],
    rsd: [
      "RSD and RSD*",
      "Relative standard deviation measures spread as a percentage of the average. RSD* uses the median and is less affected by extreme values.",
    ],
    lowess: [
      "QC-RLSC and LOWESS",
      "QC-RLSC uses repeated controls to estimate and correct drift. LOWESS fits the smooth trend by giving nearby controls more weight.",
    ],
    pca: [
      "PCA and scores",
      "Principal component analysis summarizes many features with a few axes. A score locates a sample along one axis. A loading is a feature’s weight on that axis.",
    ],
    variance: [
      "Explained variance",
      "The percentage of variation captured by an axis. If PC1 shows 30%, the remaining patterns account for the other 70%.",
    ],
    rho: [
      "Spearman ρ",
      "A measure of how two rankings move together, from −1 to +1. A value near zero means little consistent upward or downward trend.",
    ],
    sd: [
      "Mean and SD",
      "The mean is the average. Standard deviation describes how spread out individual measurements are around that average.",
    ],
    contrast: [
      "Contrast",
      "A particular comparison between groups. Check the order of subtraction in the label before interpreting a positive or negative difference.",
    ],
    log: [
      "Log₂ and log₂FC",
      "A log₂ fold change of +1 means a doubling, and −1 a halving. On a log₂(1 + area) axis the doubling applies to area plus one.",
    ],
    p: [
      "p value",
      "If there were no effect and the test assumptions held, this is the chance of seeing a result at least as extreme as the one observed.",
    ],
    q: [
      "BH q value",
      "Benjamini–Hochberg adjusts for many tests. A 0.05 cutoff aims to limit the expected fraction of false discoveries among flagged results to 5% under the method’s assumptions.",
    ],
    interval: [
      "95% confidence interval",
      "A range showing the uncertainty in an estimate. With repeated comparable studies and valid assumptions, about 95% of such intervals would cover the true value.",
    ],
    hc3: [
      "OLS and HC3",
      "Ordinary least squares (OLS) fits the comparison. HC3 estimates its uncertainty while allowing the spread of measurements to differ between samples.",
    ],
    block: [
      "Permutation block",
      "A set of samples whose labels may be shuffled among themselves for a test. Choose blocks based on how the experiment was organized.",
    ],
    permute: [
      "Permutation",
      "A shuffle allowed by the study design. Repeating it shows how large a result could arise by chance under the model.",
    ],
    interaction: [
      "Interaction",
      "A difference that depends on another factor. A treatment that changes signals in one age group more than another is an example.",
    ],
    adjustment: [
      "Covariate",
      "Another measured variable, such as run order, included in a model to account for some of its influence on the comparison.",
    ],
    family: [
      "Chemical class",
      "A family of molecules with related chemical structures. A class prediction usually leaves several possible identities open.",
    ],
    isotope: [
      "Isotope",
      "A heavier or lighter form of an element. A molecule containing carbon-13 can create a second peak near the main one.",
    ],
    id: [
      "InChIKey and SMILES",
      "An InChIKey is a code for comparing chemical structures. SMILES is a text description that software can use to draw a structure.",
    ],
    candidate: [
      "Candidate",
      "A proposed identity for a feature. Different molecules can match the same measured mass, so compare fragments and retention time too.",
    ],
    match: [
      "Match score and lead",
      "The score combines available evidence on a scale from 0 to 100. A score of 80 does not mean an 80% chance of being correct. The lead is the top score minus the next highest score. Open-world odds states a confidence in percent instead. It is a calibrated estimate for the chemical connections and has no lead.",
    ],
    assignment: [
      "Pinned and provisional",
      "A pin is a recorded choice for an ion. A question mark labels a leading hypothesis awaiting review. Both labels preserve the original feature ID and measurements. A short plot label ending in (?) leaves a stereoisomer or tautomer open. Its full name is in the tooltip and the tables.",
    ],
    spectra: [
      "Cosine and matched fragments",
      "Cosine measures how similar two fragment intensity patterns are. Check how many fragment masses agree. A few large peaks can give a high cosine despite little evidence.",
    ],
    libraryHit: [
      "Library hit and analog",
      "A library hit links a measured spectrum to a reference. An analog hit suggests a related compound whose mass or structure may differ. Inspect the fragment matches and ion form before assigning a name.",
    ],
    annotation: [
      "Putative annotation",
      "An assignment such as an MSI level 2 annotation is a proposed identity supported by reference evidence. It remains uncertain without verification against an authentic standard in the study method.",
    ],
    standards: [
      "Authentic standard",
      "A known compound measured using the same method as your sample. Its retention time and fragments help distinguish candidates. An internal standard used for normalization has a different purpose.",
    ],
    libraries: [
      "ChEBI, GNPS and HMDB",
      "ChEBI and HMDB supply candidate structures by mass. GNPS also supplies reference spectra. Human HMDB records can raise a candidate’s score for any study species, including rats and mice.",
    ],
    profile: [
      "Profile q and feature q",
      "The profile test combines the signals and adjusts across tested effects. A feature test examines one response and adjusts across features in the chosen effect. Neither test identifies the molecule.",
    ],
    dbe: [
      "DBE",
      "Double bond equivalents describe the unsaturation of a formula. One ring or double bond counts as one and a triple bond as two. A formula cannot locate them within the structure.",
    ],
    pathway: [
      "Pathway",
      "A series of chemical reactions in a biological system. Here a set score summarizes measured members. It cannot tell you the speed of the reactions.",
    ],
    csv: [
      "CSV",
      "A table stored as plain text with columns separated by commas. Open it in a spreadsheet or use it for further analysis.",
    ],
  };
  const termsByPage = {
    pipeline: "metabolite feature injection polarity area qc",
    mzmine: "feature injection mass time area scans ion ppm areaFiles mgf",
    metadata: "injection factor qc blank order dilution",
    processing: "area qc standard order lowess rsd dilution csv",
    pca: "pca variance order qc rho permute block p q",
    explore: "feature mass time ion area sd pca scans candidate",
    results: "contrast log p q order rho interaction isotope ppm",
    asca: "profile factor interaction adjustment pca variance sd permute block p q assignment match",
    fit: "contrast log p q interval adjustment hc3 pca variance sd",
    insights: "feature contrast log adjustment interval rho p q permute",
    pathways: "pathway feature contrast log sd interval p q",
    dual: "polarity ion isotope time ppm id contrast q pathway",
    blocks: "feature family contrast log p q pca variance",
    classes: "family feature candidate ion isotope scans",
    figures: "feature polarity factor contrast pca p q",
    transfer: "feature scans mgf ion ppm candidate family",
    search:
      "match assignment libraries spectra libraryHit annotation standards profile q candidate ion mass ppm id isotope scans mgf time dbe blank qc rsd",
    files: "feature injection polarity scans candidate csv",
    help: "metabolite ion feature injection area qc pca scans",
  };
  return (key) => termsByPage[key].split(" ").map((name) => definitions[name]);
})();
