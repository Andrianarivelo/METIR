"use strict";

// Dialog lessons use the visible controls and their state only. The reader
// never needs a copy of the user's rows, filenames, clipboard or peak lists.
const importGuide = (root) => {
  // A chart title may match an import dialog title by coincidence.
  if (root.id === "figure-editor") return;
  const find = (selector) => root.querySelector(selector);
  const title = find(":scope > .row h2")?.textContent;
  const metadata = (goal, steps, takeaway) => ({
    terms: "metadata",
    goal,
    steps,
    takeaway,
  });

  // The Import menu routes measurements, sample descriptions, saved results
  // and temporary spectra to different tools. Give each a concrete next step.
  function intake(kind) {
    const choose = '[data-act="choose"]';
    const polarity = [
      "Check the polarity",
      "Use POS for positive ions or NEG for negative ions. Use the same mode as the original feature table.",
      "#importmode",
      "Feature 42 in the positive run can describe a different signal from feature 42 in the negative run. Split mixed tables by mode before importing.",
    ];
    const target = [
      "Verify the alignment",
      "Check a few feature IDs against the table used to generate these results. A fresh alignment can reuse the same numbers for different ions.",
      "#hint",
    ];
    if (kind === "mzmine" || kind === "mapped") {
      const custom = kind === "mapped";
      return {
        terms: "mzmine",
        goal: "Bring in a table with one feature per row and one measurement column per injection.",
        steps: [
          [
            custom ? "Check the table layout" : "Choose the feature table",
            custom
              ? "Use Map columns for XCMS, MS-DIAL or your own headers. Check that the table contains IDs, m/z, retention times and individual sample values."
              : "Use an aligned MZmine export, OpenMS features or mzTab-M. For custom headers or times in seconds, choose Map columns.",
            "#kind",
            "For individual instrument files, close Import and choose Process injections in Pipeline. To return to a saved project, use Reopen .metir.",
          ],
          polarity,
          [
            custom ? "Preview the columns" : "Check the measurements",
            custom
              ? "Choose file to open the mapping preview. Confirm the time unit and select only the injection columns before importing."
              : "For an MZmine spreadsheet, put the table on the first sheet. Include row ID, row m/z, row retention time in minutes and Peak area columns for sample comparisons.",
            choose,
          ],
        ],
        takeaway:
          "Check the number of injections in Metadata, then link the sample sheet. A table without areas can support feature review but cannot compare samples.",
      };
    }
    if (kind === "samples" || kind === "injection") {
      const order = kind === "injection";
      return metadata(
        order
          ? "Restore the sequence in which the instrument measured each injection."
          : "Attach sample descriptions to the injections in the area table.",
        [
          [
            "Start with measured areas",
            find("#studytitle")
              ? "This is the demo. First import a real feature table with areas or process the injections. Then return to Metadata."
              : "Check that the project already contains the injections. Use one row per injection with a unique sample ID or acquisition filename.",
            "#kind",
          ],
          polarity,
          [
            order ? "Use the acquisition log" : "Check the labels",
            order
              ? "Choose the file with the original injection numbers, including controls. A sequence such as 1, 2, 5 can be correct if two runs were omitted."
              : "Choose a file with separate columns for subject, group and other factors. Verify the matched IDs and group labels in Metadata.",
            choose,
            "The same subject can have several injections. Use a distinct identifier for each injection and keep the shared subject ID in a separate column.",
          ],
        ],
        order
          ? "Use Sequence plot in Metadata to check whether controls and treatment groups span the run."
          : "Check QC and blank labels before processing. Add the injection order separately if your sample sheet does not contain it.",
      );
    }
    if (kind === "spectra")
      return {
        terms: "mzmine",
        goal: "Inspect one spectrum or compare two peak lists in a temporary viewer.",
        steps: [
          [
            "Check the file contents",
            "Use this option for fragment masses and intensities. Choose Spectral matches for a table of named library hits.",
            "#kind",
          ],
          [
            "Open the viewer",
            "Choose file opens the viewer first. Try the example pair or use Open peak list to select your file there.",
            choose,
          ],
          [
            "Compare corresponding peaks",
            "Select an upper and a lower spectrum. Check their precursor masses and polarity before comparing fragment positions.",
          ],
        ],
        takeaway:
          "Closing the viewer discards the lists. To score measured spectra, attach a feature-linked MGF in Auto-match settings.",
      };
    if (kind === "notebook")
      return {
        terms: "figures",
        goal: "Recover saved notebook figures and tables. METIR reads existing outputs without running the code.",
        steps: [
          [
            "Check the saved outputs",
            "Use an .ipynb notebook or an .eml with the notebook attached. Check that sections 8, 9, 9bis or 9ter contain saved results.",
            "#kind",
          ],
          [
            "Verify the source run",
            "RPPOS and RNEG in notebook names indicate the mode. Set the polarity for files without a recognizable label.",
            "#importmode",
          ],
          [
            "Review the imported results",
            "Choose file, then open Figures. Compare the suggested feature IDs and effect with the source before confirming a selection.",
            choose,
          ],
        ],
        takeaway:
          "A saved plot captures an earlier analysis. To fit a new model, load the corresponding areas and sample descriptions.",
      };
    if (kind === "results" || kind === "asca") {
      const full = kind === "results";
      return {
        terms: full ? "results" : "asca",
        goal: full
          ? "Bring in the complete comparison so Evidence can show tested features alongside the strongest results."
          : "Link a selection or loading table to the effect that produced it.",
        steps: [
          [
            full ? "Keep every tested row" : "Check each effect",
            full
              ? "Use the workbook with Contrasts_all_features or the full contrast CSV. A shortlist would hide how many features were tested."
              : "Use one row per feature_id and effect. Include loading or contribution if available. Use the full results option for a contrast workbook.",
            "#kind",
          ],
          polarity,
          target,
          [
            full ? "Inspect Evidence" : "Review ASCA+",
            full
              ? "Import one results file per mode. In Evidence, check which group was subtracted and the number of tested features."
              : "Choose file, then open ASCA+ and select the imported effect. A long contribution bar tells you how strongly a feature contributed.",
            choose,
          ],
        ],
        takeaway: full
          ? "Check the original model and adjustment before interpreting a contrast. Importing results does not refit that model."
          : "Match significant needs a feature-level BH value such as feature_q. The whole-profile q value cannot tell which individual features passed.",
      };
    }
    const evidence = {
      sirius: [
        "Compare alternative structures proposed by SIRIUS for the same ion.",
        "Use structure_identifications.tsv with mappingFeatureId. Keep rank or CSI:FingerIDScore when a feature has several candidates.",
        "Open Explore and inspect the first few structures, their formulas and scores. A high rank describes the candidates that were considered.",
      ],
      canopus: [
        "Add a predicted chemical family for each feature.",
        "Use canopus_structure_summary.tsv with mappingFeatureId and the most specific class. Keep one top class per feature.",
        "Review the family in Classes. Several different molecules can share this label, so keep the structure question open.",
      ],
      spectral: [
        "Attach GNPS or SIRIUS library hits to the measured features they describe.",
        "Use feature_id or mappingFeatureId, name, full InChIKey or SMILES, cosine or MQScore, matched peaks, ion form and SpectrumID. Flag analog hits.",
        "In Search, run Auto-match and compare shared fragments and ion forms. An analog hit may describe a related structure.",
      ],
    }[kind];
    if (!evidence) return;
    return {
      terms: kind === "canopus" ? "classes" : "search",
      goal: evidence[0],
      steps: [
        ["Check the export", evidence[1], "#kind"],
        polarity,
        target,
        [
          "Review the new evidence",
          evidence[2],
          choose,
          "A scan number identifies an acquisition. Use an explicit link to the aligned feature ID before importing any results.",
        ],
      ],
      takeaway:
        "Check unmatched IDs in Study. Rerun Auto-match to assess the new evidence alongside the other measurements.",
    };
  }

  // Changing the join key or worksheet causes an asynchronous preview.
  // Missing matches and conflicting cells require different remedies.
  function join(order) {
    const steps = [];
    if (find("#worksheet"))
      steps.push([
        "Select the worksheet",
        "Check the header and first rows. Choose the sheet with one record per injection and the columns you want to add.",
        "#worksheet",
      ]);
    steps.push(
      [
        "Match an injection",
        "Choose a column whose values match the displayed sample IDs or filenames. Check a few examples even when the matched count is high.",
        "#join-key",
        "The table may be in any order. An animal ID can recur across visits, so use a separate injection identifier when the same animal appears more than once.",
      ],
      [
        order ? "Select the order column" : "Check for run numbers",
        order && !find("#join-order").value
          ? "This import requires an injection order column. Select the original position in the acquisition sequence, using a separate column from the ID."
          : order || find("#join-order").value
            ? "Check that the run numbers are unique positive integers. Keep gaps where injections are absent from this alignment."
            : "Leave this empty if the file lacks the acquisition sequence. You can add it later with Injection order in Metadata.",
        "#join-order",
      ],
      [
        "Review column meanings",
        "Open the mapping section to direct a column to sample_type, dilution or another field. Skip unrelated columns and avoid mapping two columns to the same field.",
        ".mapping summary",
        "For example, map a column distinguishing QC, Blank and Sample to sample_type. Keep experimental groups such as control and treatment in their own column.",
      ],
    );
    const keep = find("#keep-linked");
    if (keep)
      steps.push([
        "Protect previous links",
        keep.checked
          ? "Previously linked injections are skipped entirely. To add a missing field to those same injections, clear this option and inspect the proposed changes."
          : "Previously linked injections can receive new values. Check this box if the file should only complete injections missed by earlier imports.",
        "#keep-linked",
      ]);
    if (keep?.checked && find("#err")?.textContent.includes("already linked"))
      steps.push([
        "All matches already have metadata",
        "This file only describes injections linked earlier. Keep the existing links and close the preview, or clear Keep linked injections to compare the values before applying.",
        "#keep-linked",
        "Clearing the checkbox opens a new preview. Check any conflicts and leave Replace these values off unless every listed replacement is intentional.",
      ]);
    else if (find(".join-miss"))
      steps.push([
        "Resolve zero matches",
        "Compare the two sets of example IDs. Check the suggested column, worksheet and polarity. Return to the correct study if its injection names differ.",
        ".join-miss",
      ]);
    else if (find("#replace-cells"))
      steps.push([
        "Resolve conflicting values",
        "Compare Existing and Imported for each ID. Replace these values approves all listed differences. To avoid a change, correct the mapping or skip that column.",
        "#replace-cells",
      ]);
    else
      steps.push([
        "Review the preview",
        "Wait for the counts. Extra rows have no aligned areas. Missing IDs are expected injections without a row. Check unexpected gaps and any validation message before applying.",
        "#match-count",
        "Already linked rows kept unchanged are listed separately. You can load another file for the remaining injections.",
      ]);
    steps.push([
      "Apply and verify",
      "When the links are correct, choose Apply metadata. Check the updated IDs, group labels and order in the sheet. Use Undo if the mapping was wrong.",
      "#join-sheet",
    ]);
    return metadata(
      order
        ? "Match the acquisition log to this polarity while preserving the original run positions."
        : "Join each source row to one injection using its ID or filename.",
      steps,
      order
        ? "Open Sequence plot to check whether one group ran early or late. Instrument drift can mimic a group difference."
        : "Edits affect the project copy. Rerun processing and statistical analyses when metadata change.",
    );
  }

  // The viewer starts empty. Once spectra are loaded, distinguish the
  // single-trace scale from the two independently normalized mirror traces.
  function spectra() {
    const loaded = !find("#sp-controls").hidden;
    const paired = loaded && find("#sp-b").value !== "-1";
    const steps = [
      [
        "Open a peak list",
        "Load an MGF, MSP or another supported peak list. Open a second file to compare it with the first. Each file can contain up to 16 MiB.",
        "#sp-load",
      ],
    ];
    if (!loaded)
      steps.push(
        [
          "Try a known pair",
          "Use the simulated pair to see peaks above and below the same axis. Compare which peaks line up and which occur on only one side.",
          "#sp-demo",
        ],
        [
          "Inspect measured fragments",
          "Study fragments uses the available fragmentation spectra from the active mode. An area table alone may have no fragments.",
          "#sp-study",
        ],
      );
    else
      steps.push(
        [
          "Choose the spectra",
          paired
            ? "Check the upper and lower precursor masses and polarity. Compare fragment positions along the horizontal m/z axis."
            : "Choose the upper spectrum. Select another record under Lower spectrum to see a mirror comparison.",
          "#sp-b",
        ],
        [
          "Read the stick heights",
          paired
            ? "Each side scales its strongest peak to 100%. A downward stick belongs to the lower spectrum. Its measured intensity is still positive."
            : "The tallest peak in the original spectrum sets 100%. A stick reaching 25% has one quarter of that intensity.",
          "#sp-figure",
        ],
        [
          "Inspect weak signals",
          "Set a minimum percentage and narrow the m/z window to reduce clutter. Lower the cutoff again before concluding a fragment is missing.",
          "#sp-min",
          "The plot CSV includes visible peaks, original intensities and signed display values. Change the range before exporting if you want to include more peaks.",
        ],
      );
    return {
      terms: "mzmine",
      goal: "Inspect measured fragment patterns without changing the study.",
      steps,
      takeaway:
        "Similar fragment patterns can occur in related compounds. The viewer keeps no assignments when closed.",
    };
  }

  if (find("#kind")) return intake(find("#kind").value);
  if (title === "Processing settings")
    return {
      terms: "mzmine",
      goal: "Use the recorded parameters to understand how this batch became an aligned table.",
      steps: [
        [
          "Verify the method",
          "Check the processing engine, polarity and scan selection against the acquisition. An MS¹-only run cannot supply fragment evidence.",
          ":scope > p",
        ],
        [
          "Check peak detection",
          "Noise, minimum apex height and consecutive scans determine which traces can become peaks. Compare the limits with a weak standard and a blank.",
          "table",
          "A narrow one-scan spike may be noise. An overly high threshold can instead discard a reproducible signal across injections.",
        ],
        [
          "Check alignment and retention",
          "Mass and time windows determine whether peaks join one row. The presence filter can discard signals found in only one group. Compare the final and initial row counts.",
          ":scope > p:last-of-type",
        ],
      ],
      takeaway:
        "These settings describe the completed run. Save Areas CSV and QC CSV with the study. A fresh alignment can change the row IDs.",
    };
  if (find("#join-sheet")) return join(title === "Link injection order");
  if (find("#sp-controls")) return spectra();
  if (find("#map-confirm"))
    return {
      terms: "mzmine",
      goal: "Translate the export into one row per feature and one intensity column per injection.",
      steps: [
        [
          "Identify the feature",
          "Choose a unique row identifier, then separate columns for the measured m/z and retention time. The three headers must be distinct.",
          "#map-id",
        ],
        [
          "Confirm the time unit",
          find("#map-unit").value === "s"
            ? "Seconds are selected. METIR divides these times by 60, so 90 seconds becomes 1.5 minutes."
            : "Minutes are selected. If a peak at 1.5 minutes appears as 90 in the source, switch the unit to seconds.",
          "#map-unit",
        ],
        [
          "Select injections",
          "Tick individual sample, blank and QC measurements. Leave out averages, RSD, p values and annotations. Preview values come from the first feature.",
          "#map-list",
          "Filter by a shared header fragment, then use Select visible. Selections persist across filters. Clear removes all selections.",
        ],
        [
          "Check the count",
          "Compare the selected total with your acquisition list. Import mapped table becomes available after selecting the three headers and at least one injection.",
          "#map-confirm",
        ],
      ],
      takeaway:
        "Verify the sample names in Metadata and a known m/z and retention time in Explore before importing related results.",
    };
  if (find("#sample-list"))
    return {
      terms: "mzmine",
      goal: "Review which injections will enter a new alignment. Save a copy first if you need the current feature IDs or results.",
      steps: [
        [
          "Check status by filename",
          "Ticks select rows for an action. Use Remove selected to mark injections for removal. To reverse a removal, tick the row again and choose Keep selected.",
          "#sample-list",
        ],
        [
          "Add or replace files",
          find("#sample-note .caution")
            ? "A kept injection needs its original file because its peaks are no longer in memory. Add the file under the same name before applying."
            : "Add injections includes a new filename. Choosing an existing filename replaces its measurement. Check every replacement.",
          '[data-act="samples-add"]',
        ],
        [
          "Verify the new batch",
          "Check the totals and all statuses. At least one injection must remain. Remove all clears the entire polarity, including its sample metadata.",
          "#sample-note",
        ],
        [
          "Apply the alignment",
          "Apply reuses the processing parameters and renumbers feature IDs. Review notes, figures, processing results and fitted analyses for this mode are cleared.",
          '[data-act="samples-apply"]',
        ],
      ],
      takeaway:
        "Recheck the metadata and injection order for the revised set of files. Use the new alignment for every downstream import.",
    };
  if (find('[data-act="raw-clean"]'))
    return {
      terms: "mzmine",
      goal: "This polarity already contains data. A new alignment will assign its own feature IDs.",
      steps: [
        [
          "Keep the original study",
          "Save study preserves the current measurements, IDs and linked results in a project you can reopen.",
          '[data-act="save"]',
        ],
        find('[data-act="raw-samples"]')
          ? [
              "Changing the batch?",
              "Manage samples lets you add, remove or replace injections with the same processing parameters. Applying changes also creates new feature IDs.",
              '[data-act="raw-samples"]',
            ]
          : [
              "Keeping existing results?",
              "Close this dialog and continue with the original alignment when using figure labels, rankings or assignments from that analysis.",
              '[data-act="close"]',
            ],
        [
          "Process a separate study",
          "Choose Start a new study to set up a fresh batch. Check polarity and instrument settings before processing.",
          '[data-act="raw-clean"]',
        ],
      ],
      takeaway:
        "An identical row number across two alignments can refer to unrelated peaks.",
    };

  // The remaining dialogs edit metadata in the project or audit past edits.
  if (find("#grid-template"))
    return metadata(
      "Choose columns that describe your experimental design.",
      [
        [
          "Choose a preset",
          "Select a study layout to see its suggested fields. A preset supplies headers only.",
          "[data-preset]",
        ],
        [
          "Keep relevant fields",
          "Uncheck fields you did not record. Existing columns are marked and kept. Store animal IDs separately from treatment labels.",
          "#grid-template",
        ],
        [
          "Add and populate",
          "Add checked fields creates empty cells. Enter the recorded values in Metadata or join your source table by ID.",
          "#grid-add",
        ],
      ],
      "Check the completed sheet against the study records before choosing Factors.",
    );
  if (find("#grid-text"))
    return metadata(
      "Use a table from a spreadsheet when the rows are in a different order from METIR.",
      [
        [
          "Include the header row",
          "Copy the column names and the data together. Include the injection ID or filename plus at least one field to add.",
          "#grid-text",
        ],
        [
          "Check the identifiers",
          "Use one row per injection. Keep leading zeros in identifiers and verify that a spreadsheet has not turned them into numbers or dates.",
        ],
        [
          "Preview the links",
          "Choose Preview matches. Select the ID column, review unmatched rows and inspect any conflicting values before applying.",
          "#grid-join",
        ],
      ],
      "Linking by ID allows the two tables to have different row orders. A rectangular paste directly into the grid depends on the displayed order.",
    );
  if (find("#series-field"))
    return metadata(
      "Repeat a known sequence down the visible rows in their current sort order.",
      [
        [
          "Verify the target",
          "Choose the field. Check the first and last sample IDs in the preview against the experimental record.",
          "#series-field",
        ],
        [
          "Enter the sequence",
          "Separate values with commas. For example, A, B repeats the two labels until the visible rows end.",
          "#series-values",
        ],
        [
          "Set the block length",
          "Rows per value controls how long each label lasts. With A, B and a length of 2 the sequence is A, A, B, B, A, A.",
          "#series-length",
        ],
        [
          "Check overwrites",
          find("#series-blanks").checked
            ? "Existing values are protected. They still occupy their positions in the sequence. Only proposed changes appear in the preview."
            : "Existing values can be replaced. Compare Existing and New throughout the preview before applying.",
          "#series-blanks",
        ],
      ],
      "Apply only a sequence documented in the study records. Use Paste table for randomized assignments keyed by injection ID.",
    );
  if (find("#fill-column"))
    return metadata(
      "Apply one shared value to every row in the filtered sheet.",
      [
        [
          "Verify the scope",
          "Check the row count. If it includes other groups or controls, close this dialog and refine the filter first.",
          "#fill-confirm",
        ],
        [
          "Choose a column",
          "Select the field to update. For example, a single batch label can apply to injections from the same recorded batch.",
          "#fill-column",
        ],
        [
          "Review the value",
          "Choose a suggestion or type the value exactly. Filling overwrites existing entries. An empty value clears the field for all visible rows.",
          "#fill-value",
        ],
      ],
      "After filling, clear the filter and check both changed and unchanged rows. Use Undo if the scope was wrong.",
    );
  if (find("#column-name")) {
    const steps = [
      [
        "Choose a unique name",
        "Use a meaningful heading such as treatment or dose_mg. A change in capitalization alone cannot distinguish two names.",
        "#column-name",
      ],
      [
        "Check the initial value",
        "The initial value applies to every injection, including hidden rows and controls. Leave it empty for a field that varies by sample.",
        "#initial-value",
      ],
      [
        "Add the column",
        "Complete the new cells from your study records. Use Factors if the new field should contribute to sample_group.",
        "#add-field",
      ],
    ];
    if (find("#old-column"))
      steps.push([
        "Edit an existing field",
        "Select the exact field before renaming or removing it. Removal drops its values and takes it out of the grouping factors. Undo restores the previous sheet.",
        "#old-column",
      ]);
    return metadata(
      "Maintain a separate column for each recorded variable.",
      steps,
      "Changes affect the project copy. Check grouping and rerun affected analyses after editing the sheet.",
    );
  }
  if (find("#apply-factors"))
    return metadata(
      "Build a readable sample_group label from the experimental factors.",
      [
        [
          "Choose grouping fields",
          find(".field-checks input")
            ? "Check categorical fields such as treatment and sex. Keep continuous measurements and individual identifiers separate."
            : "There are no custom fields yet. Close this dialog and import metadata or add fields with Presets or Columns.",
          ".field-checks",
        ],
        [
          "Check the combinations",
          "For a sample with treatment Control and sex Female, those two fields could give Control-Female. Missing values shorten the label, so check for gaps.",
        ],
        [
          "Update groups",
          "Check sample_group and the Sequence plot after updating. A QC row uses its dilution label. Individual factor columns remain available in the model.",
          "#apply-factors",
        ],
      ],
      "Fitting treatment and sex separately in ASCA+ lets you assess each factor and their interaction. The combined label alone describes their combinations.",
    );
  if (find("#injection-map"))
    return metadata(
      "Check whether treatment groups and controls were spread through the acquisition sequence.",
      [
        [
          "Follow the run",
          "Read injection numbers from left to right. Hover over a mark for the sample ID. Compare the positioned count with the total number of injections.",
          "#injection-map",
        ],
        [
          "Check the controls",
          "Use the Sample type legend to find pooled QCs. Long gaps with no pooled controls make drift harder to assess.",
        ],
        [
          "Compare factor rows",
          "Read each row with its own color legend. Look for groups confined to different parts of the run. Factor rows show labeled biological injections only.",
          "#injection-map",
          "This plot uses the full study sequence for the active mode, regardless of grid filters or sorting. Choose Factors to change the displayed variables.",
        ],
      ],
      "If a treatment group ran entirely before the other, instrument drift can look like a treatment effect. Flag that limitation when interpreting the model.",
    );
  if (title === "Sample joins")
    return metadata(
      "Audit each metadata import against the injections available at that time.",
      [
        [
          "Verify the source",
          "Read the filename, worksheet and linking column. Check how many source rows were linked in that import.",
          ":scope > h3",
        ],
        [
          "Inspect extra rows",
          find(".scroll.compact")
            ? "Source rows without areas are stored separately. Check whether they represent omitted controls, another polarity or unexpected IDs."
            : "No extra source rows are listed here. Check expected rows absent as well. A file can match all its own IDs yet cover only part of the study.",
          find(".scroll.compact") ? ".scroll.compact" : ":scope > p",
        ],
        [
          "Resolve missing injections",
          "Compare the missing IDs with the current sheet. A later import may already have filled them. Load a second file with Keep linked injections to fill remaining gaps.",
        ],
      ],
      "These counts describe each import when it ran. Check the current Metadata sheet to see which injections still need labels.",
    );
};
