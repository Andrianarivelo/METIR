"use strict";

// Read the current dialog only. The design preview already knows which
// comparisons are possible. Help never performs a second fit or a lookup.
const analysisGuide = (root) => {
  const find = (selector) => root.querySelector(selector);
  const title = find(":scope > .row h2")?.textContent;

  // The figure editor is a separate dialog. Identify it by stable controls
  // because its heading can be any plot title, including one supplied by a user.
  if (root.id === "figure-editor") {
    if (find("#fl-columns")) {
      const empty = !find(".fl-card");
      return {
        title: "Figure board",
        terms: "figures",
        goal: "Arrange up to eight chart snapshots from this study and save their plotted values together.",
        steps: [
          empty
            ? [
                "Add the first chart",
                "Close the board. Open Style under the desired plot, check the preview and choose Add to board. Repeat for the next chart.",
                "#fl-close",
              ]
            : [
                "Check the snapshots",
                "Compare each panel title and polarity with the intended analysis. Use Edit to adjust a panel. Remove takes it off this board only.",
                ".fl-card",
              ],
          [
            "Arrange the panels",
            "Choose one to three columns. With multiple panels, use the arrows to change the reading order. Group charts with comparable axes and units.",
            "#fl-columns",
          ],
          [
            "Check the final size",
            "Width sets the size of the whole composition in millimeters. More columns leave less room per chart. Check the smallest labels and the legend.",
            "#fl-width",
          ],
          [
            "Keep the source values",
            "With panels on the board, All + CSV.zip saves SVG, PDF, PNG and a CSV for each panel. Use CSVs.zip for the data alone.",
            empty ? undefined : "#fl-ZIP",
          ],
        ],
        takeaway:
          "The board stays in this window until you switch studies. Re-add changed plots after a new analysis or a name change. Export before leaving.",
      };
    }
    if (find("#fl-caption"))
      return {
        title: "Chart style",
        terms: "figures",
        goal: "Make the chart readable at its final size and document what the plotted marks represent.",
        steps: [
          [
            "Label the comparison",
            "Use Panel title for the question and Caption for groups, units and conditions. Check the polarity and plotted row count below the preview.",
            "#fl-caption",
          ],
          [
            "Choose colors and contrast",
            "Use Palette to set the theme, then check whether the groups remain distinguishable. Use the same color for a given group across panels.",
            "#fl-theme",
            "Copy style transfers visual settings to another chart via Paste style. Each chart keeps its own title, caption and individual label edits.",
          ],
          ...(find("#fl-scale")
            ? [
                [
                  "Check the heatmap scale",
                  "Choose a color scale and set Low z below High z. Use matching limits across comparable heatmaps so that colors mean the same thing.",
                  "#fl-scale",
                ],
              ]
            : []),
          [
            "Check labels and marks",
            "Select text in the preview to edit or reposition it. Check for overlap after changing Type size, Stroke width or the chart width.",
            "#fl-preview",
          ],
          [
            "Set the output size",
            "Enter the intended width in millimeters. For PNG, choose DPI and verify the resulting pixel dimensions. SVG and PDF keep scalable lines and labels.",
            "#fl-width",
          ],
          [
            "Save or combine",
            find("#fl-add").textContent === "Done"
              ? "Done returns to the board. Use the export buttons here for this panel alone, or on the board for the full composition."
              : "Use the export buttons below for this chart. Add to board keeps a snapshot for a multi-panel figure in this window.",
            "#fl-add",
          ],
        ],
        takeaway:
          "Label edits change the figure only. Keep an export of the plotted values and verify the labels against the original analysis.",
      };
    return;
  }

  if (title === "Sample sheet needed")
    return {
      terms: "metadata",
      goal: "Give METIR a way to group the biological samples before fitting a model.",
      steps: [
        [
          "Open Metadata",
          "Check the active polarity. Link each injection to the correct sample and mark blanks, controls and excluded runs.",
          '[data-act="go-metadata"]',
        ],
        [
          "Find a grouping column",
          "Use a label such as treatment. Fill every biological row with one of 2 to 24 group labels. Check spelling and spaces.",
        ],
        [
          "Check replication",
          "Count independent subjects in each group. A unique ID for every row cannot group samples. Return to the analysis once the labels are complete.",
        ],
      ],
      takeaway:
        "Two injections from one animal still represent one animal. Repeated observations need a model that accounts for their dependence.",
    };

  // Match the controls and messages in modeling.setup(). A design can pass
  // the algebraic checks while still having serious experimental limitations.
  if (find("#model-options")) {
    const asca = !!find("#depth");
    const adjusted = find("#contrast-method")?.value === "adjusted";
    const blocked = !!find('[name="block"]:checked');
    const unit = find("#scaling").value === "Unit variance";
    const status = find("#design-state").textContent;
    const check = [
      "Read the design check",
      status === "Check settings"
        ? "Run is disabled. Read the first warning, check the relevant metadata or simplify the model, then wait for the new preview."
        : status === "Review warnings"
          ? "Review each warning before running. If groups ran at separate times, instrument drift could explain the difference. Treat the comparison as exploratory."
          : asca || adjusted
            ? "Rank should equal the number of model columns. Residual df measures how much independent information remains to estimate error."
            : "Verify the two counts and the direction of subtraction. Check in Metadata that the groups contain independent samples and overlap in run order.",
      ".model-check",
      asca || adjusted
        ? "If two columns encode the same separation, the model cannot distinguish their effects. A large condition number or variance inflation factor (VIF) warns that small data changes may shift estimates substantially."
        : "Two samples per group is the minimum here. With small groups a single observation can move the mean substantially. Inspect the individual measurements in Explore.",
    ];
    const scale = [
      asca ? "Set the feature weights" : "Choose the PCA scale",
      unit
        ? "Unit variance divides each varying feature by its standard deviation after centering. This balances their spread but can amplify noisy signals."
        : "Center only subtracts each feature’s average. Features with a larger spread on the log scale can dominate the result.",
      "#scaling",
      asca
        ? "Both options start from log₂(1 + area). This choice changes the combined profile being tested and the contribution of each feature."
        : "This setting changes the PCA display. Feature tests use log₂(1 + area) after the selected missing value and normalization steps.",
    ];
    if (asca)
      return {
        terms: "asca",
        goal: "Ask which experimental factors explain differences in the combined signal profile. Start with one independent observation per subject.",
        steps: [
          [
            "Choose the first factor",
            "Select the grouping you want to test, such as treatment. Check the sample and feature counts above it. QC, blank and excluded injections are left out.",
            "#factor",
            "If processing results exist, the model uses retained features. Otherwise it uses the aligned area table. Check input quality and resolve missing or negative areas before fitting.",
          ],
          [
            "Add relevant factors",
            "Choose a second factor, such as sex, to include both in the model. Select None for a single factor. Keep unrelated IDs out of the model.",
            "#second",
            "With more fields available, Additional factors lets you include up to five factors in total. Using a combined group label alongside its component factors can duplicate information.",
          ],
          [
            "Decide on interactions",
            find("#depth").disabled
              ? "An interaction needs at least two factors. Add a second factor if you want to ask whether treatment effects vary between groups."
              : "Main effects only assumes additive differences. Two-way interactions can test whether the treatment effect differs by sex.",
            "#depth",
            "All interactions also includes higher orders when you have three or more factors. Each term consumes degrees of freedom. Check that enough subjects represent the combinations of interest.",
          ],
          [
            "Account for measured trends",
            "Use Numeric covariates for continuous variables such as age. Include injection order only when a linear trend makes sense.",
            ".model-options > label:has(#depth) + .model-line",
            "The model adjusts each feature for a common linear slope per covariate. Check for missing values, constant columns and groups measured in separate parts of the run.",
          ],
          [
            "Respect randomization",
            blocked
              ? "Shuffles stay within each combination of checked labels. Verify that treatment actually varied within these blocks and check the number of movable samples."
              : "With no boxes checked, residuals can move between any samples. If treatment was randomized within batches, restrict shuffles to the corresponding batches.",
            ".model-options > .model-line + .model-line",
            "METIR fits a model without the term under test and shuffles the residuals, the differences between observations and predictions. These must be interchangeable within the allowed groups under the null hypothesis. Blocking on treatment itself can remove the treatment comparison. Repeated subjects require a separate model.",
          ],
          [
            "Set draws and seed",
            "More random draws allow finer p values and take longer. Keep the seed and settings fixed to repeat the same calculation.",
            ".model-pair:has(#perms)",
            "With 999 random draws the smallest possible p is 0.001. If the design permits only a small number of shuffles, METIR can enumerate all of them. More draws cannot create new arrangements.",
          ],
          [
            "Handle missing areas",
            "Replace missing fills each gap with a fraction of that feature's smallest measured area. Complete only drops every feature with a gap. The line below shows how many features each choice keeps.",
            ".model-pair:has(#missing-policy)",
            "A gap is a peak that was not detected, usually because it was near the detection limit, so a small value is a reasonable stand-in. Filling uses no group labels, so the permutation test stays valid. Features missing in a whole group then show a large effect that comes from the fill value, not a measured difference. Keep the share low (20 to 50%) and check that conclusions hold under Complete only. Gap filling in MZmine (peak finder) recovers real areas and is better than any stand-in.",
          ],
          scale,
          [
            "Inspect each combination",
            "Check how many samples represent each combination. An empty cell has none. A singleton has just one, so you cannot judge variation within it.",
            find(".cell-view") ? ".cell-view summary" : ".model-check",
            "Expand the sample chart if available. Ticks show positions in the injection sequence. If order is unavailable, the bars show counts only. Look for groups confined to different parts of the sequence.",
          ],
          check,
          [
            "Check which effects are testable",
            "Run analysis when the design supports your question. A descriptive term has no permutation test. In the results, select the effect and read its profile q.",
            '[data-act="run"]',
            "Testable means the design supports a calculation. The program cannot verify how subjects were randomized. BH adjusts across tested effects. Match significant applies a separate correction across features for the chosen effect.",
          ],
        ],
        takeaway:
          "A large contribution tells you which signals shape the pattern. Use feature tests to assess individual changes and chemical evidence to assess identity.",
      };

    return {
      terms: "fit",
      goal: "Estimate the difference between two independent groups for each measured feature. Choose the comparison before looking at the results.",
      steps: [
        [
          "Choose the test",
          adjusted
            ? "The adjusted model compares the two groups at equal values of the other predictors. HC3 allows the spread of errors to differ across samples."
            : "Welch compares two group means and allows unequal variances. It leaves other variables out. Choose the adjusted model to account for measured differences such as age.",
          "#contrast-method",
          adjusted
            ? "Only the selected pair enters filtering, normalization and PCA. The adjusted analysis assumes independent samples and a common additive group effect."
            : "Welch tests the selected pair. Other biological groups still contribute to filtering, normalization and PCA. Repeated measurements from the same subject require a different analysis.",
        ],
        [
          "Choose a grouping field",
          "Select a factor such as treatment. Check the available group labels against Metadata before picking the pair.",
          "#factor",
        ],
        [
          "Set the direction",
          "Choose the baseline as Reference. METIR subtracts Reference from Comparison. A positive estimate means a higher signal in Comparison on the log scale.",
          ".model-pair:has(#base)",
          adjusted
            ? "For example, set control as Reference and treated as Comparison. With age as a covariate, the estimate compares treated and control subjects of the same age under the model."
            : "For example, set control as Reference and treated as Comparison. A difference of +1 means the geometric mean of area plus one is twice as high in the treated group.",
        ],
        ...(adjusted
          ? [
              [
                "Choose adjustments",
                "Use categorical factors for labels and numeric covariates for linear trends. Check that both groups cover comparable ranges.",
                "#adjustments",
                "If only one group occurs in a category, the estimate depends more on the additive model. High leverage means a sample has unusual predictor values and could strongly influence the estimate.",
              ],
            ]
          : []),
        [
          "Choose the area scale",
          find("#norm").value === "Total area"
            ? "Total area rescales each sample to the median total after filtering. A large change in one abundant peak can shift other features on this scale."
            : "None leaves the input scale in place. Check whether Processing already normalized areas before adding another normalization.",
          "#norm",
        ],
        [
          "Interpret zeros and gaps",
          find("#missing").value === "Half minimum"
            ? "Half minimum treats zeros as missing. It drops features with more than 20% gaps and fills the rest with half the smallest positive value for that feature."
            : "Complete only drops features with missing entries and retains recorded zeros. Verify how the instrument software exported missing peaks.",
          "#missing",
          "If most gaps occur in one group, replacing them with small values can create an apparent difference. Check detection rates and document the rule you choose.",
        ],
        scale,
        check,
        [
          "Run and inspect estimates",
          adjusted
            ? "Read the adjusted difference, 95% HC3 interval and BH q together. The PCA and heatmap still show the observed transformed measurements."
            : "Compare the direction and size of each difference with BH q, which accounts for the number of feature tests. Open interesting features in Explore.",
          '[data-act="runstats"]',
        ],
      ],
      takeaway:
        "A feature can differ between groups for biological or technical reasons. Check control measurements, unusual samples and run order before interpreting it.",
    };
  }

  if (title === "Projects") {
    const local = !!find(".bookhead");
    return {
      terms: "files",
      goal: "Start a study, resume a saved version or keep an independent copy before trying different settings.",
      steps: [
        [
          "Name the study",
          "Enter a recognizable project name, then choose New study to start with an empty workspace. Open .metir loads a portable project.",
          "#newtitle",
        ],
        local
          ? [
              "Find a local study",
              "Under On this computer, compare the version and date before opening a study. A fresh installation can have an empty list.",
              ".bookhead",
            ]
          : [
              "Save before switching",
              "This preview has no local autosave. Choose Save .metir before opening another project or returning to the example.",
              '[data-act="save"]',
            ],
        find('[data-act="fork"]')
          ? [
              "Keep alternatives separate",
              "Rename changes the current title. Save a copy starts a separate study with the current results. Give the copy a descriptive name.",
              '[data-act="fork"]',
            ]
          : [
              "Try the example",
              "Example opens simulated measurements for practice. Start a new study for your own injections.",
              '[data-act="demo"]',
            ],
        ...(local
          ? [
              [
                "Create a portable backup",
                "Save .metir downloads the current study. Use Revision history, when available, to revisit an earlier state on this computer.",
                '[data-act="save"]',
              ],
            ]
          : []),
      ],
      takeaway:
        "Keep original instrument files, sample sheets and a portable project together so you can trace the results back to the inputs.",
    };
  }

  if (title === "Study revisions")
    return {
      terms: "files",
      goal: "Return to a previous analysis while keeping the original study and its later edits.",
      steps: [
        [
          "Find the change",
          "Read the action, version and time together. To inspect the state before an edit, choose the revision immediately before it.",
          ".books",
        ],
        [
          "Open a revision",
          "Select the row to restore it as a new study. Check the version in the title, then review the active polarity and processing settings.",
          "[data-book]",
        ],
        [
          "Return to the project list",
          "All projects takes you back without opening a revision. After restoring, the study menu lets you rename the copy or reopen the original.",
          '[data-act="project"]',
        ],
      ],
      takeaway:
        "The restored copy has its own history. Save a portable .metir copy of the version you use for reporting.",
    };

  if (find(".blk-form"))
    return {
      terms: "blocks",
      goal: "Organize features and record your biological judgment while preserving the original annotations and statistics.",
      steps: [
        find("#blk-ids")
          ? [
              "Choose the features",
              "Check families, paste feature IDs or do both. The selection includes every member of each checked family in this polarity.",
              "#blk-ids",
              "Separate IDs with commas, spaces or new lines. Duplicates count once. Check any unknown ID against the original alignment and mode.",
            ]
          : [
              "Verify the selection",
              "Check the count above the form. Edit matching includes every row passing the filters, including those on other pages.",
              ".blk-form > p",
            ],
        [
          "Set the block",
          find("#blk-clear").checked
            ? "Restore original chemical families removes custom block assignments from all selected features. The chemical annotations stay intact."
            : "Enter a shared name or choose an existing block. A new name replaces previous block assignments. Leave the field empty to keep them.",
          find("#blk-clear").checked ? "#blk-clear" : "#blk-name",
        ],
        [
          "Record a review",
          "Mark Of interest, Background or Unreviewed. Keep current review preserves each feature’s previous decision.",
          "#blk-role",
        ],
        [
          "Document the reason",
          find("#blk-erase").checked
            ? "Clear existing reasons will remove the notes in this block review from every matched feature. Uncheck it to keep them."
            : "Explain what guided the decision, such as a matching signal in blanks. One entered reason replaces the previous reason on every matched row.",
          find("#blk-erase").checked ? "#blk-erase" : "#blk-reason",
        ],
        [
          "Confirm the count",
          "Check the matched total beside Apply. If it is unexpected, adjust the selection or cancel and review the filters.",
          "#blk-apply",
        ],
      ],
      takeaway:
        "Your review records a judgment. Several features in a block can come from the same molecule.",
    };

  // External services receive an identifier only after the user confirms.
  if (title === "Classify structures")
    return {
      terms: "classes",
      goal: "Request natural product categories from GNPS NPClassifier for structures in the current polarity.",
      steps: [
        [
          "Check the pending count",
          "METIR groups identical SMILES strings for this request. A structure shared by several candidates can count once.",
          ":scope > p",
        ],
        find('[data-act="send-batch"]')
          ? [
              "Decide whether to send",
              "Classify up to 25 sends one structure string per request. Proceed only if you can share those structures. Close to stop after the current request.",
              '[data-act="send-batch"]',
            ]
          : [
              "Check for missing structures",
              "There are no pending candidates with a SMILES string. In Explore, check whether candidates already have predictions or lack the structure needed for one.",
            ],
        [
          "Inspect predictions",
          "In Explore, open Evidence for a feature. Compare the predicted class with the molecular structure and any warnings. Reopen this dialog for more pending entries.",
        ],
      ],
      takeaway:
        "A predicted chemical family can suggest related structures. The identity of the measured ion still needs experimental support.",
    };

  if (
    title === "Classify this structure" ||
    title === "Resolve the IUPAC name"
  ) {
    const classify = title === "Classify this structure";
    return {
      terms: "search",
      goal: classify
        ? "Predict the chemical family of the candidate selected in Explore."
        : "Find the systematic chemical name for the candidate selected in Explore.",
      steps: [
        [
          "Verify the candidate",
          classify
            ? "The SMILES string describes a structure. Check the selected candidate before sending it, especially if several candidates share the same score."
            : "Check the full InChIKey against the intended structure. A partial key can be shared by different candidates.",
          ":scope > pre",
        ],
        [
          "Confirm the external lookup",
          classify
            ? "Continue sends the displayed SMILES to GNPS NPClassifier. Close the dialog instead if the structure must remain private."
            : "Continue sends this full key to PubChem. Close the dialog if the key must stay private.",
          classify ? '[data-act="send-classify"]' : '[data-act="send-iupac"]',
        ],
        [
          "Read Evidence in Explore",
          classify
            ? "Compare the pathway, superclass and class predictions with the structure and any warnings. Check whether CANOPUS agrees."
            : "An exact key match with an available IUPAC name adds the name and PubChem ID. If none is found, check the key and the original source.",
        ],
      ],
      takeaway:
        "This information describes the proposed structure. Check fragments and a same-method standard to evaluate the assignment to your measured feature.",
    };
  }

  if (find('[data-act="report"]'))
    return {
      terms: "files",
      goal: "Choose an export for the question you need to revisit. Confirm the polarity in the title first.",
      steps: [
        [
          "Keep the whole project",
          "Save project stores a portable .metir file with both polarities and candidate alternatives. Use it to resume analysis.",
          '[data-act="save"]',
        ],
        [
          "Audit the review",
          "Review CSV includes all features in this polarity. A feature can repeat for different effects. Use polarity and feature ID together to count distinct signals.",
          '[data-act="csv"]',
        ],
        [
          "Summarize an effect",
          "HTML report uses the active effect for the review table. Check the effect, notes and file names in the downloaded report before sharing.",
          '[data-act="report"]',
        ],
        [
          "Take IDs to MS² review",
          "Selected IDs lists the ions marked Select for MS² in Explore. Use the same alignment and polarity when matching them to spectra.",
          '[data-act="idcsv"]',
        ],
        [
          "Prepare figures",
          "Open Figure board to arrange chart snapshots. Use Style under each chart to add panels, then export a ZIP to keep figures with their plotted values.",
          '[data-act="board"]',
        ],
      ],
      takeaway:
        "A chart or table captures part of a study. Keep a project copy and the relevant settings with your exported results.",
    };

  if (title === "Download charts")
    return {
      terms: "figures",
      goal: "Save a chart from the current view with the format and data you need.",
      steps: [
        [
          "Find the chart",
          "Read each title and any feature ID. If the wrong plot is listed, close this dialog and select the intended view.",
          ":scope > .row:has([data-plot])",
        ],
        [
          "Choose a format",
          "Use SVG or PDF for scalable lines and labels. PNG saves a pixel image. Style opens a preview where you can adjust the appearance.",
          '[data-format="Style"]',
        ],
        [
          "Keep the plotted values",
          "Select CSV on the same row to save the chart data. Use the analysis page for the full results if the chart shows a subset.",
          '[data-format="CSV"]',
        ],
      ],
      takeaway:
        "Open the saved image at its intended size and check labels, units and group colors against the chart data.",
    };
};
