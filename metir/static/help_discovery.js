"use strict";

// These tools redraw some tabs in place. Read the visible controls each time
// so the guide follows the current view without editing a study or running a fit.
const discoveryGuides = (() => {
  const loadAreas = [
    "Start with an area table",
    "Import aligned areas. Each row tracks a signal across samples. Its area measures how much signal the instrument recorded.",
    '.empty [data-act="import"]',
  ];
  const sampleGroups = [
    "Label your samples",
    "In Metadata, fill in a group column such as treatment for every biological sample. Mark blanks and quality controls separately.",
    '.empty [data-act="go-metadata"]',
  ];

  // The first five Insights views link one chart, a sample plot and a table.
  // Keep the advice specific to what a click or a color means on each chart.
  const insightViews = {
    Effects: {
      goal: "See how much each signal differs between two groups and how uncertain that difference is.",
      steps: [
        [
          "Check the comparison",
          "The first group in the heading is compared with the second. The counts tell you how many samples were included.",
          ".ins-result-head",
        ],
        [
          "Read the dots",
          "Right of zero means higher signal in the first group. Filled dots show the model’s estimates. Hollow circles show the differences before adjustment.",
          "#ins-plot",
        ],
        [
          "Check the line",
          "Each line is a 95% confidence interval. A wide line means less precision. If it crosses zero, no difference is also plausible.",
          "#ins-plot",
        ],
        [
          "Inspect a feature",
          "Click a row. Each point in its profile is a sample. White bars show group averages before adjustment. Look for a single extreme point.",
          "#ins-profile",
        ],
        [
          "Check BH q",
          "Testing many signals creates chances for false alarms. BH q accounts for those multiple tests. Smaller values give stronger evidence.",
          "#ins-table",
        ],
      ],
      takeaway:
        "Consider the size of the change as well as q. A tiny difference can be statistically clear yet biologically unimportant.",
    },
    "MA plot": {
      goal: "Check whether the biggest differences occur mainly among weak signals.",
      steps: [
        [
          "Read across",
          "Each dot is one feature. Weak average signals appear on the left. The log scale compresses large values so weak and strong signals fit together.",
          "#ins-plot",
        ],
        [
          "Read up and down",
          "Above zero, the first group in the heading has the higher estimated signal. Below zero, the second group has the higher estimate.",
          "#ins-plot",
        ],
        [
          "Check the highlighted ion",
          "Colored dots meet the cutoff of q below 0.05 after accounting for multiple tests. The selected dot turns white. Check its exact q below.",
          "#ins-table",
        ],
        [
          "Look at the samples",
          "Click a dot. The profile shows individual measurements and group averages before adjustment. Check how much the groups overlap.",
          "#ins-profile",
        ],
      ],
      takeaway:
        "A large change among very weak signals can reflect the instrument’s detection limit. Check Detection before following it up.",
    },
    Detection: {
      goal: "Compare how often the instrument recorded a signal in each group.",
      steps: [
        [
          "Compare the bars",
          "Each row is a feature. Each color is a group. Longer bars mean a larger percentage of samples had a positive area.",
          "#ins-plot",
        ],
        [
          "Count the detections",
          "The table gives detected samples over total samples. Zero and missing areas both count as undetected. A change from 20% to 50% is 30 percentage points.",
          "#ins-table",
        ],
        [
          "Check the evidence",
          "Fisher’s test compares the two detection rates without adjustments. BH q accounts for testing many features.",
          "#ins-table",
        ],
        [
          "Look at recorded areas",
          "Select a feature to see how strong its signals were. Missing measurements are omitted from this plot.",
          "#ins-profile",
        ],
      ],
      takeaway:
        "An undetected signal could be too weak to measure. The molecule may still be present.",
    },
    "Co-variation": {
      goal: "Find signals that tend to rise or fall together across samples.",
      steps: [
        [
          "Choose an anchor",
          "The middle circle is the feature used for comparison. Enter a different feature ID above and rerun to change it.",
          "#ins-anchor",
        ],
        [
          "Follow a line",
          "Each outer circle is another signal. Thicker lines mean stronger links. Positive means the signals tend to rise together. Negative means opposite trends.",
          "#ins-plot",
        ],
        [
          "Check the sample plot",
          "Click a neighbor. Each dot compares the anchor horizontally and the neighbor vertically in one sample, before adjustment.",
          "#ins-profile",
        ],
        [
          "Read partial ρ",
          "This compares ranks after accounting for group and selected adjustments. Values near +1 or −1 show strong patterns. BH q covers this anchor’s comparisons.",
          "#ins-table",
        ],
      ],
      takeaway:
        "Two peaks can come from the same molecule or drift together during a run. A link alone cannot establish a biological interaction.",
    },
    Scores: {
      goal: "See which signals tend to be higher or lower in samples with a higher numeric score.",
      steps: [
        [
          "Find the score",
          "The chart title names the measurement taken from Metadata. Samples without a measured score are left out of this comparison.",
          "#ins-plot",
        ],
        [
          "Read the bars",
          "A bar pointing right means higher scores tend to go with stronger signals. Longer bars show stronger rank associations after accounting for group and adjustments.",
          "#ins-plot",
        ],
        [
          "Inspect the dots",
          "Click a bar. Each dot shows a sample’s score across and signal strength upward, before adjustment. Look for isolated samples.",
          "#ins-profile",
        ],
        [
          "Check BH q",
          "The q values account for the many signals tested against this one score. Testing extra scores creates additional chances for false alarms.",
          "#ins-table",
        ],
      ],
      takeaway:
        "An association does not establish that the molecule changes the score or that the score changes the molecule.",
    },
    Families: {
      goal: "See whether a chemical family has an unusually large share of signals that differ between groups.",
      steps: [
        [
          "Read each bar",
          "A hit is a feature with area q below 0.05. Bar length shows the fraction of tested features in that family that were hits.",
          "#ins-body .ins-plot",
        ],
        [
          "Compare the dashed line",
          "It marks the hit rate among all tested features with a known family. A longer bar suggests more hits than that baseline.",
          "#ins-body .ins-plot",
        ],
        [
          "Check family evidence",
          "Fisher’s test asks whether the excess is unusual. Family BH q accounts for testing multiple families. Mint marks family q below 0.05.",
          "#ins-body table",
        ],
        [
          "Inspect the members",
          "Click a family row, then a feature ID to inspect it in Explore. Look for several signals from the same molecule.",
          "#ins-body table",
        ],
      ],
      takeaway:
        "A family can contain both increases and decreases. Its hit rate alone cannot tell you the direction of change.",
    },
    "Neural map": {
      goal: "Spot samples with unusual combinations of signals and find which features deserve a closer look.",
      steps: [
        [
          "Read the map",
          "Each dot is a sample. The model learned two coordinates from the signals without using group labels. Colors show the groups afterward.",
          "#ins-latent",
        ],
        [
          "Check reconstruction error",
          "The model tries to recreate each sample from its two coordinates. A larger error means it missed more of that sample’s pattern.",
          "#ins-body table",
        ],
        [
          "Inspect a sample",
          "Select a point or row. The largest residuals are features whose measured values differed most from the model’s estimates. Open them in Explore.",
          "#ins-drivers",
        ],
      ],
      takeaway:
        "Check unusual samples against quality controls and sample records. A high error alone is insufficient reason to remove a sample.",
    },
    Prediction: {
      goal: "Check whether a model can predict the group of samples held out during training.",
      steps: [
        [
          "Check balanced accuracy",
          "This averages the percentage correct in each group, giving both groups equal weight. For two groups, chance performance averages 50%.",
          "#ins-body .ins-scores",
        ],
        [
          "Compare with shuffles",
          "Bars count results after mixing up group labels. The mint line shows actual performance. A small shuffle p means few shuffles did as well.",
          "#ins-body .ins-plot",
        ],
        [
          "Read ROC AUC",
          "This measures how well the scores rank the two groups. A value of 0.5 suggests chance ranking, while 1 means perfect separation here.",
          "#ins-body .ins-scores",
        ],
        [
          "Count mistakes",
          "Rows show actual groups and columns show predicted groups. Diagonal counts are correct predictions. Each sample was tested using a model trained on other samples.",
          "#ins-body .ins-grid table",
        ],
      ],
      takeaway:
        "The model could learn run order or batch differences. Check the study design and test performance on independent samples before relying on it.",
    },
  };

  // If a fit lacks data for a particular tab, give a recovery step before
  // describing any plot. The app supplies the exact reason in the empty view.
  function insights() {
    const goal =
      "Compare two groups of independent samples from several angles, starting with signal strength and detection.";
    if (!$("#ins-run"))
      return {
        goal,
        steps: [
          loadAreas,
          sampleGroups,
          [
            "Check group sizes",
            "Choose two groups with at least three independent biological samples each. Count repeated injections of the same sample only once.",
          ],
        ],
        takeaway:
          "Use Pathways with Paired for sets measured twice in the same subjects.",
      };
    const tab = $("[data-ins-tab].active")?.dataset.insTab;
    if (!tab)
      return {
        goal,
        steps: [
          [
            "Pick two groups",
            "Factor is the column that defines the groups. Reference is your starting point. Compare is the group whose change you want to measure.",
            "#ins-factor",
          ],
          [
            "Check the counts",
            "The two counts after n are the biological samples in each group. You need at least three independent samples per group.",
            "#ins-count",
          ],
          [
            "Consider other differences",
            "Use Adjust for to include a second factor, such as batch. Injection order accounts for a steady trend as the instrument runs.",
            "#ins-block",
            "Check that both groups occur within batches. If the instrument measured a different group in each batch, the model may be unable to distinguish a treatment difference from a batch difference.",
          ],
          [
            "Choose optional views",
            "Numeric score links a measurement to each sample. Co-variation anchor picks a feature to compare with others. Neural views explore patterns and prediction.",
            ".ins-setup",
          ],
          [
            "Run insights",
            "Start with Effects for differences in signal strength, then check Detection for differences in how often each signal appeared.",
            "#ins-run",
          ],
        ],
        takeaway:
          "Check the injection sequence in Metadata. If groups ran in separate batches, adjustment may be unable to distinguish biology from instrument changes.",
      };
    if ($("#ins-body > .empty")) {
      const needs = {
        Scores: [
          "Choose a score",
          "Select a numeric column from Metadata with at least three measured scores per group. Leave missing scores blank and rerun.",
          "#ins-score",
        ],
        "Co-variation": [
          "Choose a different anchor",
          "Use an ID whose signal varies within groups. You also need another feature measured in all selected samples.",
          "#ins-anchor",
        ],
        Families: [
          "Label the features",
          "Add chemical classes using Classes or import CANOPUS predictions. Rerun Insights so the comparison includes the new labels.",
          "#ins-body .empty",
        ],
        "Neural map": [
          "Check neural inputs",
          "Enable Neural views. The map needs at least 12 samples and four varying features measured in every sample.",
          "#ins-net",
        ],
        Prediction: [
          "Check neural inputs",
          "Enable Neural views. Prediction needs at least eight independent samples per group and four varying features measured in every sample.",
          "#ins-net",
        ],
      };
      return {
        goal: insightViews[tab].goal,
        steps: [
          [
            "Read the message",
            "This view needs more information. Check the reason below the tabs before you change the settings.",
            "#ins-body .empty",
          ],
          needs[tab] || [
            "Check missing values",
            "Open Detection to see which signals were measured. Area comparisons need features that vary and have values in all selected samples.",
            '[data-ins-tab="Detection"]',
          ],
          [
            "Update the results",
            "After correcting the data or settings, rerun Insights. Return to this tab to check the new result.",
            "#ins-run",
          ],
        ],
        takeaway:
          "An unavailable result leaves this question open. It does not show that the groups are alike.",
      };
    }
    return insightViews[tab];
  }

  // The set definition and test are independent choices. Describe each one
  // during setup, then explain the displayed results from the last run.
  const setKinds = {
    panels:
      "Pathway panels group candidate molecules using structure identifiers. If you have only peak areas, try Spearman clusters or Neural map instead.",
    blocks:
      "My blocks uses your custom groups or the original chemical families. Each feature contributes once, even if several come from the same molecule.",
    tree: "Spearman clusters group signals that rise and fall together across samples. Use Groups to choose how many clusters to request.",
    som: "The neural map learns groups of signals with similar profiles without using sample labels. Some of the requested groups may stay empty.",
    gmt: "Paste or upload a list of sets. Each line needs a name, a description and KEGG compound IDs, separated by tabs.",
    ids: "Use one line per set with its name, description and original feature IDs separated by tabs. Use IDs from the active polarity.",
  };
  const setTests = {
    Welch:
      "Use Welch for two independent groups with at least three samples each. Select a group column, then your reference and comparison groups.",
    Paired:
      "Choose Pair ID to link the same subject across both groups. Each subject must appear once in each group. Use at least three pairs.",
    "Kruskal–Wallis":
      "This test compares ranks across all independent groups. Choose a group column with at least five samples per group.",
  };
  function pathways() {
    const goal =
      "Check whether a set of related signals differs across sample groups.";
    if (!$("#pw-form"))
      return {
        goal,
        steps: [
          loadAreas,
          sampleGroups,
          [
            "Choose a set",
            "Use pathway panels for candidate molecules, or group signals by similar patterns if their identities are unknown.",
          ],
        ],
        takeaway:
          "A measured feature is a signal. Several signals may come from the same molecule.",
      };
    const tab = $("#pw-tab")?.value;
    if (!tab)
      return {
        goal,
        steps: [
          ["Group features", setKinds[$("#pw-kind").value], "#pw-kind"],
          [
            "Choose a comparison",
            setTests[$("#pw-method").value],
            "#pw-method",
          ],
          [
            "Understand the score",
            "Each sample gets an average across the measured members of a set. Standardized puts their signals on comparable scales before averaging.",
            "#pw-tune",
            "If two members move in opposite directions, their changes can cancel in the average. Review the individual profiles, the number of usable members and any candidates that share one identity.",
          ],
          [
            "Compare sets",
            "Check the minimum member count, then run the comparison. A set with too few measured members will have no score.",
            "#pw-run",
          ],
        ],
        takeaway:
          "Decide which sets to examine before inspecting the results. Groups learned from these samples need checking in an independent study.",
      };
    // Use the fitted method here. The user can change the form while the old
    // comparison is still visible and awaiting another run.
    const method = p.pathways[mode].method;
    const views = {
      Effects:
        method === "Kruskal–Wallis"
          ? [
              "Compare ranks",
              "A larger H means stronger separation across groups. Check BH q for evidence after testing many sets. Use Group means to see the pattern.",
              "#pw-main",
            ]
          : [
              "Read the estimates",
              "Each dot shows the average score difference. Right of zero means higher in Compare. Lines show 95% confidence intervals. BH q accounts for multiple sets.",
              "#pw-main",
            ],
      "Group means": [
        "Read across a row",
        "Each row is a set. Numbers are group averages. Mint means above the row average and apricot below. Stronger color means farther from that average.",
        "#pw-main",
      ],
      Enrichment: [
        "Check for extra hits",
        "Hits pass the q cutoff individually. ORA asks if a set contains unusually many hits. ORA q adjusts for testing many sets, ignoring direction.",
        "#pw-main",
      ],
    };
    return {
      goal:
        tab === "Enrichment"
          ? "Find sets that contain more individually changing members than expected among all tested members."
          : goal,
      steps: [
        [
          "Check coverage",
          "The counts show how many signals the analysis could use and how many sets had enough measured members. Check the last run’s settings above them.",
          ".pw-metrics",
        ],
        views[tab],
        [
          "Select a set",
          "Click a row or choose a set in Inspect. Look at how many members matched before interpreting a difference.",
          "#pw-set",
        ],
        $("#pw-strip")
          ? [
              "Inspect the samples",
              "Each dot is one sample. Farther right means a higher set score. White ticks show group averages." +
                (method === "Paired" ? " Lines connect pairs." : ""),
              "#pw-strip",
            ]
          : [
              "Check unmatched IDs",
              "Too few members matched to calculate a score. Review the missing IDs and the mapping file to see what was left out.",
              ".pw-reading",
            ],
        [
          "Find the drivers",
          "Member evidence shows the signals behind the set. Click an ion ID to examine it. Check whether a single member dominates the result.",
          ".pw-board > div:first-child > section:nth-child(2)",
        ],
      ],
      takeaway:
        "A difference in measured signals cannot show how fast a pathway is running. Check coverage and whether several members tell a consistent story.",
    };
  }

  // Combine compares the two acquisition modes. The summary and the records
  // are always present after a run, while some tabs have no chart at all.
  const dualViews = {
    links: {
      goal: "Check which positive and negative signals might come from the same molecule.",
      steps: [
        [
          "Read the counts",
          "A shared key means both modes point to the same proposed structure. Mass + RT means the estimated mass and arrival time agree.",
          ".du-summary",
        ],
        [
          "Read the agreement plot",
          "Each dot compares a possible pair. Horizontal distance from zero shows mass disagreement in parts per million. Vertical distance shows the time mismatch in minutes.",
          "#du-tabs + section",
        ],
        [
          "Check the shaded box",
          "The box marks the selected tolerances. Amber marks competing explanations. Pink marks a conflict. Hover over a point for the two IDs.",
          "#du-tabs + section",
        ],
        [
          "Inspect a pair",
          "Read the reason column, then click an ion ID to inspect it. Positive ρ means the signals tend to rise together across matched specimens.",
          "#du-table",
        ],
      ],
      takeaway:
        "A matching name or mass is a clue. Check the fragment patterns and compare with a known standard before confirming an identity.",
    },
    changes: {
      goal: "See whether linked candidates change in the same direction in both modes.",
      steps: [
        [
          "Check the source",
          "Read the comparison below the chart. The estimates come from the current measurements or a saved group comparison.",
          ".du-records > p",
        ],
        [
          "Compare the marks",
          "Each row represents a linked candidate. Mint shows positive mode and purple negative mode. Right of zero means an increase, left a decrease.",
          "#du-tabs + section",
        ],
        [
          "Read both q values",
          "The bothBH column flags candidates with q below 0.05 in each mode after multiple testing. Check pattern separately to see whether signs agree.",
          "#du-table",
        ],
      ],
      takeaway:
        "Opposite signs deserve a check of the match, sample labels and run order. Both modes can share the same sources of bias.",
    },
    ions: {
      goal: "Find different signals that may represent a single molecule within one mode.",
      steps: [
        [
          "Follow the root ID",
          "Each row is an original feature. Rows with the same root form a proposed family. Click an ID to inspect its measurements.",
          "#du-table",
        ],
        [
          "Read the role",
          "Parent is the main signal. An adduct is a charged form, for example a molecule carrying sodium. A ¹³C signal contains heavier carbon.",
          "#du-table",
        ],
        [
          "Check the explanation",
          "Look at the reason column and open Grouping audit to see which proposed links were accepted or rejected.",
          '[data-du-tab="edges"]',
        ],
      ],
      takeaway:
        "Counting all family members as separate molecules can exaggerate the evidence. Grouping keeps the original measurements available for review.",
    },
    edges: {
      goal: "Understand why METIR grouped some peaks and kept others separate.",
      steps: [
        [
          "Read each proposal",
          "Parent and child are two signals that could be related. Role gives the proposed explanation. Grouped means the link was accepted.",
          "#du-table",
        ],
        [
          "Check mass and time",
          "The ppm value measures how far the mass falls from its prediction in parts per million. Δ min compares the two arrival times.",
          "#du-table",
        ],
        [
          "Check shared samples",
          "Pairs counts samples where both signals were positive. A ρ near +1 means similar rankings. Fewer than six pairs or constant ranks leave ρ unavailable.",
          "#du-table",
        ],
        [
          "Review uncertain links",
          "Ambiguous means several links fit. Missing M+1 means the first heavier carbon peak needed to support a second one was missing.",
          "#du-search",
        ],
      ],
      takeaway:
        "A blank correlation means the evidence was unavailable. Check peak shapes and spectra before accepting a proposed family.",
    },
    panels: {
      goal: "Compare how much of each pathway panel the two modes cover and whether their scores agree.",
      steps: [
        [
          "Check coverage",
          "Mint shows positive mode and purple negative mode. The bars count candidate compounds found out of those listed for each panel.",
          "#du-tabs + section",
        ],
        [
          "Read the differences",
          "Where shown, dots compare average scores and lines show 95% confidence intervals. Right of zero means a higher score in the comparison group.",
          "#du-tabs + section",
        ],
        [
          "Open a panel",
          "Click a panel name. Shared candidates link across modes. Scored candidates have usable measurements in both. At least two are needed for a score.",
          "#du-table",
        ],
        [
          "Compare both q values",
          "Each mode accounts for multiple tests separately. Check whether the differences point in the same direction and how uncertain each estimate is.",
          "#du-table",
        ],
      ],
      takeaway:
        "Coverage alone describes which candidates were found. Even matching score differences cannot establish a change in pathway activity.",
    },
    effects: {
      goal: "See how much a saved ASCA+ result changes when the analysis accounts for injection order.",
      steps: [
        [
          "Read across a row",
          "Each row is an effect, such as a treatment or interaction. Adjusted SS estimates the percentage of overall variation associated with it in each mode.",
          "#du-tabs + section",
        ],
        [
          "Compare the circles",
          "The hollow circle shows the initial estimate. The filled one includes injection order. A long connecting line means this adjustment mattered.",
          "#du-tabs + section",
        ],
        [
          "Check the rankings",
          "Rank ρ near +1 means features kept a similar order of importance. A dash means the saved result lacks that measure.",
          "#du-table",
        ],
      ],
      takeaway:
        "Large shifts suggest the result is sensitive to acquisition order. Check when each group was measured before drawing a biological conclusion.",
    },
    contrasts: {
      goal: "Compare saved summaries of group differences across the two modes.",
      steps: [
        [
          "Start with one row",
          "A contrast is a specific comparison between groups. Columns starting with POS and NEG give the saved results for the two modes.",
          "#du-table",
        ],
        [
          "Compare the totals",
          "N features counts signals in the comparison. BH below alpha counts signals that met the chosen cutoff after accounting for multiple tests.",
          "#du-table",
        ],
        [
          "Check robustness",
          "Where available, N robust counts signals that still met the cutoff and kept their direction after accounting for injection order.",
          "#du-table",
        ],
      ],
      takeaway:
        "The same feature can appear in several contrasts. Adding the counts across rows would count some signals more than once.",
    },
  };

  function dual() {
    const goal =
      "Compare positive (RPOS) and negative (RNEG) measurements of the same study while keeping their signal strengths separate.";
    if ($("#du-start"))
      return {
        goal,
        steps: [
          [
            "Check the two modes",
            "The instrument can detect positively or negatively charged forms of a molecule. Either mode may pick up signals the other misses.",
            "#du-start",
          ],
          [
            "Add the missing data",
            "Use Import to add each run to the correct mode. Match the laboratory method used to separate molecules before mass measurement.",
            '#du-start [data-act="import"]',
          ],
          $("#du-merge")
            ? [
                "Combine two projects",
                "If the missing mode is in another .metir project, add it to a new copy. Both source projects stay intact.",
                "#du-merge",
              ]
            : [
                "Match specimens",
                "Use the same unique specimen identifiers in both runs. For repeated visits, each specimen needs its own ID.",
              ],
        ],
        takeaway:
          "A feature ID belongs to one mode. Matching ID numbers across modes do not establish that the peaks came from the same molecule.",
      };
    const tab = $("#du-out:not([hidden]) [data-du-tab].soft")?.dataset.duTab;
    if (!tab)
      return {
        goal,
        steps: [
          [
            "Match specimens",
            "Choose a column that identifies each specimen once in each mode. Duplicate labels are skipped. A subject sampled twice needs two specimen IDs.",
            "#du-specimen",
            "For example, one animal might contribute a specimen before treatment and another after. Give the two specimens different IDs, then use each specimen ID in both polarities. Keep the shared animal ID for paired comparisons.",
          ],
          [
            "Choose the question",
            "Coverage only looks for shared candidates. To compare pathway scores, select a group column shared by both runs.",
            "#du-factor",
          ],
          $("#du-method").disabled
            ? [
                "Check the group labels",
                "To enable group tests, both modes need the same group column and at least two matching group labels in Metadata.",
                "#du-form",
              ]
            : [
                "Choose a test",
                $("#du-method").value === "Paired"
                  ? "Subject ID must link one sample per subject in each group. This ID pairs observations across groups, while specimen IDs link the two modes."
                  : "Welch compares two independent groups. Choose Paired instead if the same subjects appear in both groups. Compare minus Reference sets the direction.",
                "#du-method",
              ],
          [
            "Check matching limits",
            "The mass and retention time limits control how close a match must be. Widening them can admit unrelated signals. Use a measured time offset.",
            "#du-tune",
          ],
          [
            "Combine modes",
            "Run the comparison. Check the matched specimen count and any warnings before interpreting the links. Rerun after changing settings.",
            "#du-run",
          ],
        ],
        takeaway:
          "One molecule can produce several signals in either mode. Avoid adding raw areas across the two runs.",
      };
    const view = dualViews[tab];
    // A results chart, if present, sits between the tabs and the records.
    const hasChart = $("#du-tabs + section:not(.du-records)");
    if (tab === "links" && !hasChart)
      return {
        goal: view.goal,
        steps: [
          view.steps[0],
          [
            "Check the inputs",
            "The agreement plot needs a pair with both mass and time measurements. Check the coverage counts for each mode and any warnings.",
            ".du-meta",
          ],
          [
            "Review the records",
            "Check for shared keys without full measurements. If no pair qualifies, verify the run methods and ion forms before changing matching limits.",
            "#du-table",
          ],
        ],
        takeaway: view.takeaway,
      };
    if (tab === "panels" && !hasChart)
      return {
        goal: view.goal,
        steps: [
          [
            "Check for mapped compounds",
            "A panel needs structure candidates that map to its compound IDs. A match based on mass and time alone cannot establish this.",
            ".du-summary",
          ],
          [
            "Inspect a panel",
            "Click the panel name to see which candidates were mapped. Check whether the expected compounds belong to this panel.",
            "#du-table",
          ],
          [
            "Review annotations",
            "Check the candidate structures for both runs in Explore before combining again. You can also supply your own panel under matching settings.",
            "#du-tune",
          ],
        ],
        takeaway:
          "No mapped compounds means coverage is missing. It leaves the biological question open.",
      };
    return view;
  }

  // Blocks displays existing evidence. Changing the view, ranking or cutoff
  // does not recalculate a statistical test or resolve a molecule's identity.
  function blocks() {
    const tab = $("[data-blktab].on")?.dataset.blktab;
    const goal = "Review related signals together in groups called blocks.";
    if (!tab)
      return {
        goal,
        steps: [
          loadAreas,
          [
            "Assign families",
            "Import candidate structures or CANOPUS chemical classes, or use Edit blocks after importing features to make groups of your own.",
          ],
          [
            "Add a comparison",
            "Run Statistics or Insights to see which signals changed. Without a comparison you can still review detection and record your priorities.",
          ],
        ],
        takeaway:
          "A block is a way to organize features. Its members may come from different molecules.",
      };
    if (tab === "Review")
      return {
        goal: "Keep track of signals worth following up and record why they matter to your study.",
        steps: [
          [
            "Select features",
            "Check Only to focus on one block. Filter by detection, statistical evidence or your review. Use the search box for an ID, name or reason.",
            "#blocks .blk-choose",
          ],
          [
            "Read the measurements",
            "Detection shows how often a signal was present. For a comparison of A minus B, positive Δ log₂ means a higher signal in A.",
            "#blocks table",
          ],
          [
            "Check the result",
            "BH q accounts for testing many features. Significant means q passed the selected cutoff. Untested means no usable q was available.",
            "#blocks table",
          ],
          [
            "Record a decision",
            "Click Edit beside a feature to mark your interest and add a reason. Edit matching applies to all filtered results, including other pages.",
            "#blk-edit-set",
          ],
          [
            "Save the shortlist",
            "Filtered CSV exports just the matches. All features CSV includes the entire mode. Save the project to keep your assignments.",
            "#blk-rows",
          ],
        ],
        takeaway:
          "Biological interest is your judgment. Marking a feature as interesting leaves the measurements and statistical results unchanged.",
      };
    if (tab === "Inside a block") {
      const readRank = {
        Change:
          "Longer bars mean a larger difference. Right means higher and left means lower in the first group of the comparison. Click a feature for details.",
        Detection:
          "A longer bar means more samples had a positive signal. A feature seen often can still have a weak signal.",
        Significance:
          "Longer bars mean smaller q values after accounting for multiple tests. Use Change to check the direction and size of each difference.",
      };
      return {
        goal: "Inspect the signals in one block and compare individual samples.",
        steps: [
          [
            "Choose a block",
            "Read the total, significant and detected counts beside its name. The same signal may count as both detected and significant.",
            "#blk-focus",
          ],
          $("#blk-rank")
            ? [
                "Read the ranking",
                readRank[$("#blk-metric").value],
                "#blk-rank",
              ]
            : [
                "Choose another measure",
                "The current measure has no usable values here. Try Detection or select a comparison with results for individual features.",
                "#blk-metric",
              ],
          [
            "Read the sample PCA",
            "Each dot represents a sample. The two axes summarize the largest patterns in this block. Nearby dots have similar profiles on those axes.",
            "#blk-pca",
          ],
          $("#blk-boxes")
            ? [
                "Check original areas",
                "Each dot is an observation. The box spans the middle half of the values and the center line marks the median. Compare the spread across groups.",
                "#blk-boxes",
              ]
            : [
                "Inspect the members",
                "Use Review this block to see the individual features. Import aligned areas to compare the original observations across samples.",
                "#blk-members",
              ],
        ],
        takeaway:
          "The sample map is descriptive. Separation can reflect measurement conditions as well as biology. Check the original measurements and study design.",
      };
    }
    return {
      goal,
      steps: [
        [
          "Choose groups",
          "Choose Original families for predicted chemistry or My blocks for your custom assignments. Use Edit blocks to group selected IDs or whole families.",
          "#blk-group",
        ],
        [
          "Pick the evidence",
          "Choose a group comparison or Detection only. BH q accounts for testing many signals. Min. detected sets how often a signal must appear.",
          ".blk-controls",
        ],
        [
          "Read the wheel",
          "Each sector is a block. Read inward from detection to direction of change, statistical evidence and your review. Dark gaps mean information is missing.",
          "#blk-wheel",
          "Open a sector and compare the number of significant members with the number tested. A block with 10 hits out of 100 tested has a smaller fraction of hits than one with 5 out of 10.",
        ],
        [
          "Compare the counts",
          "Bar length shows the number of features. Gold counts those below the q cutoff. Compare hits with the number tested, especially for large blocks.",
          "#blk-summary",
        ],
        [
          "Inspect a block",
          "Click a sector or a bar to see individual signals and sample patterns. Open Review to save observations about specific features.",
          "#blk-wheel",
        ],
      ],
      takeaway:
        "Several signals can come from one molecule. A block with many hits may contain only a few distinct compounds.",
    };
  }

  return { insights, pathways, dual, blocks };
})();
