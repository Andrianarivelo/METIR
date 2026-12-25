# 0.7.0

- Add **Open-world odds**, a fourth Auto-match workflow. It states one confidence per ion, keeps "none of these" as a possible answer and scores compounds without a reference spectrum by cutting their structure on the computer. It works offline. See [how it decides](docs/AUTO_MATCH.md#open-world-odds) and [how it was tested](docs/ANNOTATION_VALIDATION.md#open-world-odds).
- Add an optional **Extended MS²** library for this workflow. METIR downloads 22 public GNPS2 collections and indexes about 570,000 measured spectra.
- In a separate test 90% of the pins of Open-world odds were right. The stated confidence was 91% with GNPS and 93% with the extended library.
- Mark shared names as "(isomer not resolved)" or "(tautomer not resolved)" when Open-world odds can't separate the structures.
- Include trusted certificates in the app. Database downloads failed on Macs without Python and on some Linux systems.
- Show the METIR version in Doctor. Keep accents and non-Latin letters in the suggested file name.

# 0.6.0

Source version without installers. Its changes are part of the 0.7.0 downloads.

- Manage local studies and recent files in one window. Save metadata JSON alongside desktop studies, enable linked auto-save and resume completed comparisons, figure boards and reference searches.
- Reuse local model outputs for identical inputs and skip empty database queries. Doctor checks and installs missing supported resources, including verified LIPID MAPS and MS-DIAL indexes.
- Follow two animated walkthroughs and step-by-step Auto-match help. Choose strict pins, shared MS² names or unpinned alternatives.

- Add **File** and **View** menus: new study, open, open recent, projects library, revision history, save, save as, save a copy, rename, import, export; polarity, help panel, compact navigation, zoom and full screen. On the desktop, Open and Save as use native dialogs and Save overwrites the chosen file. Ctrl+S now also works while a field or checkbox has focus. The saved file contains Auto-match results and pins; `tools/check_save_menus.py` verifies this after an Auto-match run and bulk pinning.
- Fit ASCA+ on matrices with undetected peaks: replace gaps with a fraction of each feature's smallest area up to a chosen missing share, or keep complete features only. The dialog counts kept features and filled cells before the run, and Match significant reuses the saved policy. The design check names every factor level and combination with its sample count.
- Review every ion with confidence grades, feature q flags, chemical families, enlarged structures and evidence-specific advice. Compare the full run in Overview and export manual choices and alternatives.

- Link RAW, mzML or MGF spectra to an existing alignment on the SIRIUS page.
- Add one-click [Auto-match](docs/AUTO_MATCH.md) and ASCA+ feature screening, local GNPS and HMDB indexes, rodent study references, editable confidence thresholds, structure review and traceable names across plots and exports.
- Allow injection order to fill missing positions after a biological metadata import. Keep earlier assignments protected during incremental metadata joins.

- Show the samples per factor combination and their injection positions in the ASCA+ design preview and standalone report. Use an opaque backdrop while linking a workbook to avoid painting the grid behind it.
- Check model rank, cell counts and acquisition order before fitting up to five ASCA+ factors with numeric covariates. Restrict residual permutations by design and export the testable and descriptive terms.
- Add adjusted two-group estimates with HC3 intervals and optional within-block PCA order diagnostics.
- Keep the desktop header still while idle, prepare metadata matches before showing the dialog, reuse saved history blocks for unchanged checks and offer a deliberate display restart after a renderer failure.

- The sample metadata dialog states what it matches: it lists the study's injection names, shows how many injections each column names, and preselects the column that matches. When nothing matches, it compares both lists and says what to do next, including a study that holds only QC runs or the wrong polarity. `tools/check_metadata_link.py` covers these cases in a browser.
- Explain every LC-MS processing setting with a **?** bubble: what it does, what raising or lowering it changes and how to choose a starting value. A side panel describes the processing in seven steps and highlights the steps a setting affects. **Reset to defaults** restores every setting and keeps the chosen files. `tools/check_params.py` checks each explanation, the reset and a simulated run in a browser.

# METIR 0.5.0

- Combine RPOS and RNEG studies, compare candidate structures and inspect tentative adduct and carbon-13 isotope families without losing the original measurements.
- Compare ASCA+ contrasts and matched pathway panels, inspect coverage and confidence intervals, and export an illustrated French report with optional selected notebook figures.
- Accelerate embedded mzmine peak detection, alignment and ion review. Correct stable retention time drift using reciprocal mass landmarks and inspect the applied offsets.
- Try the paired synthetic example and follow the 21-step tour and 14 animated tutorials.

# METIR 0.4.0

- Compare 24 offline metabolite panels, custom KEGG or feature GMT lists, molecular blocks, Spearman clusters and profiles learned with a small self-organizing map.
- Choose Welch, matched-pair or Kruskal–Wallis tests. Inspect independent member and set corrections, overrepresentation, signed effects, sample distributions, group means and leave-one-member-out sensitivity.
- Trace structure mappings and unmapped IDs, save groups to Blocks, export the comparison and reopen a project snapshot. Follow the new animated tutorial.
- Speed up wide-matrix ASCA+ and PCA, show progress during processing and export, and animate the METIR mark with a reduced-motion option.

# METIR 0.3.0

- Explore molecular families or custom blocks. Compare detection, signed effects, BH significance and independent review decisions with a circular plot, ranked bars, PCA, group distributions and traceable CSV exports.

- Prepare individual plots and multi-panel figures with a shared style editor, custom heatmap ranges, plotted data in CSV, true vector PDF, SVG, PNG and ZIP downloads.
- Process mzXML, mzData, classic ANDI-MS NetCDF and MS¹ tables. Import OpenMS features and mzTab-M. Map custom sample columns with explicit retention-time units.
- Inspect individual and mirrored spectra. Follow the [illustrated manual](docs/MANUAL.md) on GitHub or open its searchable offline edition under Guide.

# METIR 0.2.0

Native installers for Windows, Apple silicon and Intel Macs, and Ubuntu include the offline library and embedded Java runtime. The release workflow checks each installed copy with Doctor and a synthetic study that exercises Search and Insights. A portable Linux archive is also available.

This version adds a [local ChEBI scan and eight Insights views](docs/DISCOVERY.md), metadata presets and range editing, ODS and JSON table support, a recorded walkthrough and an expanded guided tour. The Conda installer creates or updates the `metir` environment. Doctor checks the offline index. The demonstration now includes synthetic scores and the reference structure for cholic acid uses the stereochemistry of ChEBI 16359.

The new study pipeline starts from Thermo RAW, mzML or an aligned table. It includes a spreadsheet for biological metadata and injection order, local autosave with revision recovery, configurable internal standard normalization, pooled QC drift correction, feature screening, stratified PCA, order diagnostics and exports. ASCA+ and contrasts use the retained biological matrix after processing. An optional local Thermo converter is available separately. See the [walkthrough](README.md#run-a-study).

A guided tour explains each analysis step on its own page: area table, metadata, the three parts of preprocessing (standard and detection, drift correction, quality filters), Study PCA, statistics, review and saving. Each card says what happens, why it matters and what to check, and shows the counts of the open study. Start it from **Tour** in the header, **Explain the steps** in Pipeline or a chapter in **Guide**. The tour only changes the visible page and returns to it on Esc. `tools/check_tour.py` walks every card in a browser and verifies that the project is unchanged.

Embedded Java mass detection and local minimum resolution from mzmine 4.11.15, adapted ADAP building, multi-injection alignment, DDA spectra, exports and synthetic mzML walkthrough. Added saved ASCA+ evidence, workbook parsing, order sensitivity and ion links. Notebook import accepts percent-style headings and long dividers.

# METIR 0.1.0

First research preview. Includes the native Qt desktop, synthetic study, notebook and MZmine import, SIRIUS handoff, ASCA+, exploratory statistics, evidence review, PubChem, KEGG and NPClassifier clients, a French guide and the recorded interface tour.

Verified on Linux x86-64 with Python 3.12. The synthetic and fixture studies exercise the software. They do not establish clinical or biological validity. No unpublished study files are included.

## Reproducibility

Use the project file to preserve imported values, effect summaries, chosen candidates, review decisions and displays. Save original MZmine, SIRIUS, sample metadata and ASCA+ outputs separately. External database results can change. Independent samples are required. The supplied release workflow for other operating systems requires a GitHub repository with Actions enabled.
