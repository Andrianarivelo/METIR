# METIR Studio field guide

Work from a measured ion to a hypothesis you can check. The examples below use **simulated data**. You can try the complete workflow without opening a private study.

**New here?** Follow [your first session](#your-first-session). For a specific task, jump to [injections](#process-injections), [aligned tables](#import-an-alignment), [metadata](#edit-metadata), [QC](#check-data-quality), [ASCA+](#fit-asca), [Auto-match](#auto-match-molecules), [RPOS + RNEG](#combine-rpos-and-rneg), [pathways](#compare-pathways-and-learned-groups), [molecular blocks](#compare-molecular-blocks), [spectra](#inspect-spectra), [plot styling](#style-a-plot) or [multi-panel figures](#assemble-a-figure).

> Open **Guide → Illustrated manual** for offline help. [METIR Studio v0.7.0](../README.md#start-here) adds Auto-match with Open-world odds, a study manager and Doctor.

## Your first session

1. Install the desktop app for your computer and launch **METIR Studio**. To install from source instead, download the source, extract the folder and open a terminal beside `install.py`. With Conda installed, run `python install.py --conda`. With 64-bit Python 3.12 instead, run `python install.py` on Windows or `python3 install.py` on macOS and Linux. The installer checks the environment and opens the app.
2. If you installed from source, on subsequent launches use **Start METIR.cmd** or **Start METIR.command** for the local environment, or run `conda activate metir` followed by `python run_metir.py`. In VS Code select the installed interpreter and run `run_metir.py`.
3. Look for the **Synthetic demo** badge. Click the project name and choose **Example** to return to the demonstration. Export your work first. **Tour** walks through the current workflow. Use the arrow keys to advance and Esc to return. **Guide** lets you start any chapter.
4. Choose **Explore**, **POS**, and type `1042` in the feature search box. Check the peak area dots on the right. Try **Evidence** inside the feature panel to inspect the proposed structure.
5. Choose **Search → Scan offline**. Find `1042`. Look for L-tryptophan and compare the other candidates before deciding what evidence is missing.
6. In **Insights**, adjust for Sex, then choose **Run insights**. Click a feature to inspect the individual observations. Use **Style** below a chart and choose **All + CSV.zip** to keep a copy.

**Check your result.** The demo has 158 positive-mode features and 32 samples. Filtering a view changes the displayed rows. It leaves the original fitted analysis intact.

## Choose a starting point

| What you have | Where to start | What you will get |
| --- | --- | --- |
| New acquisitions with scan times | Pipeline → Process injections | New aligned IDs and measured peak areas |
| An MZmine table, OpenMS XML or mzTab-M | Import → MZmine, OpenMS or mzTab-M features | Existing feature IDs |
| An XCMS or MS-DIAL export or custom matrix | Import → Map columns | Explicitly mapped IDs, times, masses and samples |
| Peak lists, fragment spectra or a reference library | MZmine → Browse spectra | A single or mirrored spectrum, independent of the study |
| A fitted ASCA+ workbook | Evidence → Import results | Saved contrasts and available sensitivity results |
| A saved analysis notebook or email | Import → Jupyter notebook or Gmail .eml | Figures, available summaries and proposed selections |
| A project from another computer | Project name → Open .metir | A portable study snapshot |

**Three rules protect your study.** Keep positive and negative modes separate. Use the same aligned IDs across all imports for a mode. Match sample IDs to filenames using the acquisition record. Starting a new alignment assigns new IDs even when the underlying raw files are unchanged.

If you have vendor files from Agilent, SCIEX, Bruker or Waters, use a compatible vendor exporter or ProteoWizard MSConvert to produce mzML files with the polarity recorded for each scan. Keep the native files, export settings and a record of the conversion. Check the resulting scan count, polarity, RT and a known standard. A vendor directory renamed to `.raw` will not work.

## Process injections

![Processing two simulated runs and inspecting the resulting fragments](../metir/static/guide-raw.gif)

1. In the demo, choose **MZmine → Try two simulated runs**. Look for two injections and three aligned rows. For real data start a new study, choose the correct polarity, then select **Pipeline → Process injections**.
2. Choose one uniquely named file per injection. For Thermo RAW the app may offer to install the separate ThermoRawFileParser converter. Review its terms, or convert to mzML independently.
3. Set **noise** just above the background measured in blanks. Set **minimum apex height** for a credible peak. Check the number of consecutive scans and search duration against the width of a representative peak.
4. Use the instrument calibration to set ppm and the absolute mass floor in Da. The larger tolerance applies. Use the retention-time shift between corresponding QC peaks to choose the alignment window in minutes.
5. Set **Presence** to the minimum percentage of injections with a peak. A high setting can exclude a feature found only in one group. Try zero for a diagnostic run and examine how many rows the filter would remove.
6. Select **MS¹ + DDA MS²** for narrow-window data-dependent spectra. Use **MS¹ areas only** if fragment assignment would be ambiguous. For limited memory choose one injection at a time. Click **Process**. Cancel a batch from its progress window.
7. Compare scan counts, total ion current (TIC), peak presence and detected rows across injections. Select a feature to inspect its chromatographic trace and representative fragment spectrum. The TIC is a reduced overview. Its CSV contains the plotted points.
8. Save **Areas CSV**, **QC CSV**, the parameters and, where available, **All MS² · MGF**. Continue to **Metadata**. Validate areas against standards or an established pipeline before replacing an existing method.

### Scan formats

| Input | Requirements |
| --- | --- |
| Thermo `.raw` | Supported Finnigan RAW files through the separate converter. Select vendor centroids or the recorded data. |
| `.mzML` and indexed mzML | Centroid or profile scans with polarity recorded. IEEE 32/64-bit arrays with optional zlib. Resolve mobility first. Convert Numpress to IEEE arrays. |
| `.mzXML` | Scans with polarity, ISO duration times, centroid flags, interleaved m/z and intensity pairs, 32/64-bit, optional zlib. Nested precursor scans are supported. |
| `.mzData` | PSI polarity and time fields, discrete or continuous spectrum type, paired uncompressed 32/64-bit binary arrays. |
| ANDI-MS `.cdf` or `.nc` | Classic NetCDF-3, one MS¹ channel, up to 256 MiB expanded. Confirm the selected polarity and centroid or profile type for the batch. Requires scan_acquisition_time, scan_index, point_count, mass_values and intensity_values. Times default to seconds. |
| `.csv` or `.tsv` in Process injections | One MS¹ centroid per line. Use the exact headers below and repeat the time for all peaks in the same scan. |

Open scan formats also accept a `.gz` suffix. The per-injection upload limit is 8 GiB. Keep scan times increasing and sort m/z values within each scan. A short illustration of the centroid layout follows. Use `rt_min` instead of `rt_sec` for minutes.

```csv
rt_sec,polarity,mz,intensity
61.1,POS,118.064,1305
61.1,POS,205.097,4901
61.3,POS,118.064,1520
61.3,POS,205.097,5300
```

These two scans illustrate the schema only. Peak processing requires a series long enough to show peak shape. See the [embedded engine and acquisition notes](MZMINE.md).

## Import an alignment

![Mapping XCMS-style columns and selecting samples](../metir/static/guide-mapping.gif)

**MZmine.** Use **Pipeline → Import MZmine table** with [areas.csv](../examples/areas.csv). Each row needs an ID, a positive m/z and retention time in minutes. Sample columns such as `S01 Peak area` supply abundances. A feature list without areas is useful for annotation but cannot fit sample-level models.

**OpenMS.** Use the same button for `.featureXML` or `.consensusXML`. A featureXML file supplies one sample. A consensusXML file supplies the maps named in its map list. METIR reads centroid times in seconds and converts them to minutes. Missing map observations remain missing. Check whether the intensity represents integrated area or another measure before comparing to other exports.

**mzTab-M.** Select `.mztab` or `.mztabm` with an SFH header and SMF features. Required columns are `SMF_ID`, `exp_mass_to_charge` and `retention_time_in_seconds`. Columns such as `abundance_assay[1]` become assay samples. Keep the assay-to-filename key and split opposite charges before import. Protein and peptide mzTab sections are outside this workflow.

### Map a custom table

1. Open **Import → Map columns**. Try [xcms.csv](../examples/xcms.csv). Use one feature per row, one sample per intensity column and a stable identifier for every feature. In XCMS, export row names into a column if necessary.
2. Check the proposed ID, m/z and retention time. The example uses `feature`, `mzmed` and `rtmed`. Choose **s** because these times are seconds. For MS-DIAL, check **Alignment ID**, **Average Mz** and **Average Rt(min)**. For tab exports the reader recognizes an Alignment ID header within the first twelve lines.
3. Filter columns to `S0`, then click **Select visible**. Clear and reselect if the count is wrong. Exclude summaries and p values. The values beside the column names are from the first feature.
4. Select **Import mapped table**. Verify that eight samples appear. Feature 101 should have m/z 205.09715 and RT 6.18 minutes. If the time is off by a factor of sixty, start a clean study with the correct unit.

Standard tables can use CSV, TSV, text, XLSX, ODS, JSON objects in an array or one JSON object per line. Use flat, unique headers. Save calculated spreadsheets with cached values. Mapped tables use the first worksheet and support up to 50,000 rows, 1,024 columns and one million cells. Keep table and notebook uploads under 85 MiB each.

## Edit metadata

![Adding preset fields, filling a block and previewing an alternating pattern](../metir/static/guide-metadata.gif)

1. In **Metadata**, check that each row is one injection. Choose **Metadata** to load the biological table. With the example areas, use [samples.csv](../examples/samples.csv). Choose the correct worksheet, key and source fields. Inspect the proposed matches before applying them.
2. Choose **Injection order** and join the acquisition sequence by ID or filename. Check duplicate and unmatched IDs, including excluded files or blanks. The first injection has order 1. Keep gaps and do not infer order from how the grid is sorted.
3. Use **Presets** to add common fields or **Columns** to create or rename a custom field. Click a cell and type, or choose a suggested value. Shift-click the opposite corner to select a rectangle.
4. Copy and paste rectangular blocks with Ctrl+C and Ctrl+V. Use Ctrl+D to fill down from the first row and Ctrl+R to fill right from the first column. Use **Fill visible** only after checking the active filter. **Undo** and **Redo** help recover a mistaken edit.
5. For repeating groups, choose **Pattern**, the target field, a block length and the labels. Preview the first and last rows. For a table with headers in a different order use **Paste table** and join by ID.
6. Set sample type, QC dilution, subject or replicate IDs and group labels. Choose **Factors** to define the design. Keep numeric measures for the Insights score view. Review **Errors** and **Missing order**. Fix conflicts before fitting.
7. Choose **Sequence plot** once order is available. Look for long blocks containing only one group. Such a pattern can make instrumental drift indistinguishable from a group effect. Export the plot and the metadata CSV.

## Check data quality

![Processing the demo, checking the audit and inspecting study PCA](../metir/static/guide-quality.gif)

1. Open **Processing**. If an internal standard was added to every injection, check its identity, RT and signal. Enter the exact **Standard row ID**. Otherwise leave it empty. Use **Theo · RPPOS** only when its proposed standard matches this alignment.
2. Enable **QC screening** only for a study with appropriate controls. Confirm the QC sample type, reference dilution and minimum number of reference detections. If there are no pooled QCs, leave these controls off.
3. With enough reference QCs spread across injection order, consider **QC-RLSC** to correct smooth drift. Expand **Drift, precision and dilution thresholds** to set LOWESS span, robust iterations, correction bounds and feature filters. Smaller spans follow shorter changes and can overfit.
4. Choose **Process + PCA**. METIR processes the original areas, then fits Study PCA on retained features using the current PCA settings. In **Overview**, check the counts and fit status. **Standard** shows the standard signal. **Drift** compares a selected feature before and after correction. Inspect coverage warnings at the ends of the run.
5. Check RSD and robust RSD* for precision across reference QCs. A dilution correlation asks whether the raw signal rises with concentration. An undefined correlation means the evidence is missing. Decide explicitly whether to exclude it.
6. In **Feature audit**, inspect rejected features and reasons. In **Export**, save the settings, audit and matrices. If Study PCA is skipped, check the reason above the audit. Processing results remain available. Rerun downstream work after changing the sample sheet or processing choices.

See [preprocessing details](PREPROCESSING.md) for formulas, supported designs and limits.

## Read Study PCA

1. Open **Study PCA**. Start with all biological samples. Choose optional grouping columns to fit subsets separately. Set the number of components. Expand the settings to choose transformation, scaling, missing-value handling, order and subject ID.
2. Use **Run PCA** to refit after adjusting settings or to explore an aligned table before processing. Check how many features entered each model. Look at pooled QC dispersion where QC data are available. Tight QCs support repeatability. They cannot rule out every source of bias.
3. Switch components, color and shape to inspect a group, batch or sample type. Click a point to check its identity. Check the variance explained by each component. A visible separation on a low-variance component needs supporting evidence.
4. Compare scores with injection order. A large absolute Spearman correlation and small adjusted q can flag a systematic trend. Look for confounded group order before interpreting it biologically.
5. Export the QC, score and test tables or use a plot’s **CSV** for the displayed coordinates. Subset fits have independent axes and arbitrary signs. Avoid connecting scores across separate fits.

**Permute order within** restricts the order test to the chosen groups. If acquisition order was randomized within each batch, select the batch column. The table keeps the pooled correlation and shows a second correlation using ranks centered within each block. Only the latter receives a permutation test. When the injection sequence follows treatment, neither correlation can identify the cause of the pattern.

See [Study PCA](STUDY_PCA.md) for subset, scaling and permutation details.

## Explore a feature

1. Open **Explore** and check the polarity and effect at the top. Switch between retention time versus m/z and loading versus m/z. Each dot is an ion feature. Multiple ions may come from the same compound.
2. Click a dot or row. Use the search box for an ID, mass or name. Filter to retained, assigned, selected or pinned features. Click table headings to sort. Use the row range menu for large lists.
3. In **Overview**, inspect the individual samples, mean and spread. Where available, switch between processed and original areas. A large contrast driven by one unusual point deserves a closer look.
4. In **Evidence**, inspect the selected candidate, alternatives, family, formula and library hits. In **Review**, enter a decision and explain what you checked. Mark **Select for MS²** to include the feature in the SIRIUS handoff.
5. In **Classes**, check the classification coverage. Select a family to filter the feature list. Unassigned features can change your interpretation of the apparent distribution.

## Fit ASCA+

![Choosing factors, inspecting the effect model and reviewing loadings](../metir/static/guide-model.gif)

ASCA+ separates effects in a multivariate experiment. In a diet-by-sex study, the diet term asks about average differences between diets. The interaction asks whether the diet difference changes with sex.

1. Choose **ASCA+ → Fit model**. Select one to five factors and choose main effects, pairwise interactions or all interactions. Add numeric covariates to adjust for linear trends. Use independent biological replicates with complete non-negative areas.
2. Select the number of permutations. A short run is useful for checking the setup. Use enough permutations for the resolution you need. **Unit variance** gives varying features a similar scale. **Center only** gives high-variance features more influence.
3. Run the analysis. Read the selected term’s partial sum of squares relative to the total, then the permutation p value. The first describes effect size. The second asks how unusual the effect would be under the permutation scheme.
4. Inspect the score spread for each group. Check how much of this specific effect PC1 captures before focusing on a single component.
5. Follow the leading feature contributions into **Explore**. Check their areas in each group and the QC history. Component signs can reverse. Use the observed group values or a defined contrast to state which group is higher.

**Design check** updates as you edit. Inspect sample counts, rank, residual degrees of freedom, missing combinations and warnings. For example, selecting treatment, sex and phase with all interactions includes the three-way interaction. Adding injection order adjusts for a linear trend. Strong overlap between predictors makes the adjusted effects uncertain. A blocked acquisition can remain confounded even after correction.

Each term lists its levels with the number of biological samples, for example CPPE 4 and nCPPE 8. The highest interaction lists every combination. A combination with one sample is outlined in amber and named in the warnings.

**Missing areas** decides what happens to peaks that were not detected in some samples. **Replace missing** (default) keeps features missing in at most the chosen share of samples (50%) and fills each gap with a fraction (0.5) of that feature's smallest measured area. **Complete only** keeps only features measured in every sample. The line below the fields counts the features kept and the cells filled before you run. Filling uses no group labels, so the permutation test stays valid. A feature absent from a whole group then shows a large effect produced by the fill value. Check that conclusions hold under **Complete only**, and prefer gap filling in MZmine, which recovers real areas. The chosen policy appears in the design summary and in the ASCA+ CSV, and **Match significant** reuses it.

Expand **Samples by injection order** to see a tick for each biological injection by factor combination. Separated groups can indicate that time and treatment are difficult to distinguish. Without a usable sequence, **Sample counts by combination** shows counts instead. For large designs the preview displays up to 48 combinations, including up to eight empty cells and the smallest groups. Every eligible sample enters the model.

**Permute within** keeps residuals within each combination of selected fields. Choose these fields from the actual randomization scheme. If labels were randomized within sex and phase, selecting both can test a treatment difference within those combinations. Sex and phase themselves have no variation there. METIR marks unsupported effects as descriptive, leaves their p and q values blank and excludes them from multiple-testing correction. Open **Experimental design and all effects** to download the table.

A term-level test concerns the whole profile. Individual loadings receive no separate test. Permutation blocks alone cannot account for repeated measurements or serial dependence.

## Auto-match molecules

**Search → Settings → Identification workflow** offers **Combined evidence** (default), **Classic database workflow**, **Evidence tiers** and **Open-world odds**. Save the choice separately for each polarity. Classic starts with accurate mass and requires local fragment agreement for every Good assignment. It uses MS2Query, positive-ion MIST and same-method standards. SIRIUS ranks stay outside that decision. An imported hit table or a matching standard alone cannot pass Classic.

**Evidence tiers** ranks paired standards first, then experimental MS² matches and then other candidates. Points order candidates within each tier. Default checks require at least half the measured product intensity to match, a positive spectral cosine lead of at least 0.05 over verified rivals, and corroboration from authentic retention, isotopes, adducts, separated MIST or compatible MS2Query. The default median sample / blank minimum is 5, pooled QC detection must exceed 75% when labelled, and the QC RSD limit is 30%. Tune these using controls. Missing checks earn no credit.

Choose **Evidence steps and tolerances → LC method**. In the standards table supply `method`, `standard_id`, `authentic=yes` and `rt_min` with a structure key. Pair this to a reference MSP containing the same full key, Method and StandardID, the precursor ion and experimental SpectrumType. Link a separate measured feature spectrum. A standard-supported assignment still needs experimental review for isomer selectivity.

Filter the run by **Standard supported**, **Putative structure**, **Putative class**, **Unresolved** or **Unknown**. **Features CSV** and **Evidence CSV** join by `feature_key`. Review the QC, leading candidate, competitors and formula separately from any CANOPUS prediction. The neutral group links reciprocal adducts with the same accepted structure in this polarity. Pinning a candidate manually preserves the recorded run level.

**Open-world odds** states one confidence per ion and always keeps "none of these" as a possible answer. It also judges compounds without a reference spectrum. [Follow the steps](#ask-for-one-confidence-per-ion).

The desktop can download LIPID MAPS structures (about 4 MB) and the MS-DIAL VS69 lipid library (about 25 MB POS or 40 MB NEG) when spectra are linked. METLIN requires an authorized local export. HMDB experimental MS/MS XML is a separate import. A study MSP needs an explicit experimental or measured SpectrumType for Classic. Inspect the active indexes in **Methods & validation**.

In **Evidence steps and tolerances**, Classic and lipid screening start at cosine 0.80, three shared fragments, reference coverage 0.30 and combined similarity 0.70. Combined similarity is (3 × weighted cosine + 2 × reverse cosine + coverage) / 6. The **MS-DIAL screen passed** filter and **Lipid CSV** show predicted lipid leads. A headgroup or chain fragment can support a lipid family while the exact structure remains unresolved. Atlas hits never auto-pin a structure.

Use **Search → Auto-match** for the active polarity or **ASCA+ → Match significant** for one effect. The latter runs feature-wise partial F tests using the model design, seed, permutation budget and restrictions. It applies BH across the features of this effect. For imported tables, supply feature_q. Whole-profile q values and contribution ranks cannot select individual features. When no feature passes, no assignments change.

1. Open **Settings**. Select your species, specimen and plausible adducts. Adjust the pin threshold, lead over the runner-up and human or rodent evidence sliders. **Strict**, **Balanced** and **Exploratory** change the mass, score, lead, feature q, cosine and matched-fragment thresholds.
2. The first real desktop run downloads missing enabled GNPS and HMDB libraries unless disabled. This can take several minutes. Install your own reference MGF or HMDB All Metabolites ZIP in Settings. HMDB 5.0, Wishart et al., is licensed CC BY-NC 4.0. Commercial users need permission. SIRIUS and spectral hits import by aligned feature ID. Add measured MGF, MSP or same-method standards under **Study evidence**.
3. Use **Review matches** to compare candidates, structures and points. **Evidence CSV** includes retained alternatives and original ranks. Look up an exact feature with # followed by its ID. Missing checks add zero. Human records contribute context across species. Rat serum, rat plasma and mouse plasma have separate provenance.
4. By default **Good** requires 75 points, a 10-point lead when alternatives exist and a corroborated MS² reference or authentic retention time. The score is a ranking heuristic. **?** flags a provisional name. A tie or unresolved stereochemistry stays in review. Manual pins and explicit unpins are protected on reruns. Check an authentic standard before claiming an identification.
5. In **ASCA+**, switch between **All**, **Significant** and **Named**. These filters preserve the fitted model and effect percentages. Live plots and tables follow your pins. Raw IDs remain in the project and exported tables.

### Ask for one confidence per ion

![Choosing Open-world odds and comparing a pinned name, a name with an open isomer and an ion that stays unpinned](../metir/static/guide-odds.gif)

1. Link your MS² spectra on the **SIRIUS** page with **Link RAW or mzML** or **Attach MGF**. Runs processed on the **MZmine** page already include them. The built-in demo has no MS² spectra, so its ions stay **Not judged**.
2. Open **Search → Settings** and choose **Open-world odds** under **Identification workflow**. **Min confidence** starts at 0.85. **Strict** sets 0.95 and narrows the mass window to 3 ppm. **Exploratory** sets 0.75 and widens it to 10 ppm. If your instrument is less exact, change **Min confidence** alone.
3. Under **Reference libraries**, choose **Download GNPS2 collections** for many more matches. The download is 2.3 GB, once. The library then works offline.
4. Save the settings and run **Auto-match**. A name is pinned when its confidence reaches the minimum, at least one fragment supports it and no other check conflicts.
5. Select an ion and read **What the odds rest on**. It shows the chance that none of the candidates is correct, the closest reference spectrum and the fragments that the computed pieces explain.

| You see | It means |
| --- | --- |
| 96% confidence | In our test about 96 of 100 names at this level were right. Your samples can differ. |
| (isomer not resolved) | The atoms are connected this way, but the stereoisomer is open. The pin has no exact structure key. |
| (tautomer not resolved) | The structures differ only in the position of hydrogens. |
| Not judged | The ion has no usable spectrum. The reason states what is missing. |

A name without one of these marks can still be the wrong stereoisomer, because MS² doesn't measure stereochemistry.

**Don't trust the percentage blindly.** With the extended library it was about 3 points too high in our test. It was much too high for compounds that only one laboratory has measured. Mixed spectra and very weak signals can add errors. Confirm important names with an authentic standard. The [full test](ANNOTATION_VALIDATION.md#open-world-odds) lists results and limits.

### Review every feature

![Reviewing synthetic matches, comparing candidate families and pinning an alternative](../metir/static/guide-matching.gif)

1. Select **ASCA+ → Review all** for one effect or **Search → Review all** to include all features of this polarity. This preserves current assignments. **Overview** counts each scanned ion once. Select a grade, status or q flag to open its rows.
2. **Good** meets all the automatic identity checks. **Average** has at least 45 points and supporting spectral, retention, SIRIUS or ion evidence without conflicts or an isotope warning. **Poor** covers the remaining hypotheses and unmatched ions. A grade describes the evidence for a name.
3. **Near significance** flags feature q values just outside the cutoff. With **Near q** at 20%, ASCA+ flags 0.05 < q ≤ 0.06 at the default cutoff. Statistics uses q < 0.05, so its window includes 0.05. Near misses remain non-significant. Choose a comparison when several are available.
4. Use **Review** at the right of any scanned row. Search by family or name, choose a rank and enlarge the structure. Read the database roles, score breakdown and suggested next check. A family or role can be missing from the reference.
5. **Pin manually** or **Replace pin** changes the assignment. **Keep manually** protects an automatic choice. A lower-ranked alternative keeps its own confidence. Check the original ID, full key, grade, pin and q flag together in **Evidence CSV**.

### Check a Good call

**Strong only** shows just the qualifying leaders, including unpinned ones. **Strong CSV** exports those leaders. Large searches run in batches. Each feature keeps the leading ranks, its pinned candidate when found and key alternatives. The displayed number of scored candidates includes every competitor used for grading. **Evidence CSV** covers the saved review rows.

**All Average** shows every feature with an Average rank 1 candidate. Tick individual rows or choose **Select all** for every filtered page. Narrowing your search drops hidden selections. Choose **Clear** to start over. **Pin selected leads** saves rank 1 as a manual pin, even when you are inspecting another structure. This skips assigned, locked, held, excluded and unmatched features. Average remains Average.

In **Combined evidence**, the library route for measured positive spectra requires a verified reference hit (default cosine ≥ 0.80 and ≥ 3 matched fragments) and MIST fingerprint support (cosine ≥ 0.80 and ≥ 3 assigned fragments). The proposed connectivity must beat the best other scored connectivity for that formula and adduct by ≥ 0.05. Without a competing score or a measured positive spectrum, check for isotope, ion partner, leading full-key SIRIUS or compatible MS2Query support. An unscored positive spectrum cannot pass the library route. An authentic RT can qualify with verified MS², separated MIST support, a leading full-key SIRIUS result, an isotope or an ion partner.

Open **Methods & validation** to download the settings and rule for the completed run. On desktop use **Validate on blinded standards** with a separate CSV or TSV containing `feature_key` and `inchikey`. Choose one feature per distinct connectivity before reviewing results. Keep failures and unmatched ions. Exclude tuning samples and self-matches. This compares the automatic Good calls with known identities, reports coverage and precision with 95% intervals, and preserves every pin. Treat Good as a putative annotation. Feature q values test a different question.

## Compare two groups

![PCA, volcano and heatmap with adjustable heatmap limits](../metir/static/guide-statistics.gif)

1. Open **Statistics → Analysis settings**. Choose Welch for an unadjusted comparison or **Adjusted linear model · HC3** for an additive contrast. Select the grouping factor, **Reference** and **Comparison**. Check their sample counts. The adjusted analysis uses the selected pair only, including for filtering, normalization and PCA.
2. Choose normalization, missing-value handling and scaling. Start with **Complete only**. A recorded zero is different from a missing area. Compare against **Half minimum** only if a detection-limit explanation is plausible. Avoid a second normalization without a reason.
3. Click **Run analysis**. Use **PCA** to inspect dominant variation. Color separation can also reflect technical variation.
4. In **Volcano**, the x axis is comparison minus reference on the log₂(1 + area) scale. A positive estimate means a larger comparison mean. The y axis is −log₁₀ of the BH-adjusted q value. Check the effect size as well as the q value.
5. In **Heatmap**, each row is standardized separately. The colors compare samples within the same feature. The display selects up to 25 features by raw p value. Pattern strength in this selected subset is not independent validation.
6. With the adjusted model, inspect the difference at equal values of the adjustment variables. Review each estimate with its 95% confidence interval. High leverage and poorly overlapping covariates demand caution. PCA and heatmaps show the observed data. Download **Results CSV** for all tests, settings and intervals.

## Investigate a difference

![Exploring ChEBI hits, effect intervals, score associations and neural views](../metir/static/guide-insights.gif)

In **Insights**, choose a factor and the reference and comparison levels. If justified, select a second factor to adjust for, include injection order and choose a numeric score. Enable neural views if you want to explore sample patterns. Click **Run insights**. After editing settings choose **Rerun**.

| View | What to do | What to check |
| --- | --- | --- |
| Effects | Select a feature and compare the interval with zero. | Compare the raw and adjusted estimates and the individual samples. |
| MA plot | Find features far from zero across the intensity range. | A cluster of large differences at low abundance can reflect detection limits. |
| Detection | Compare the two observed fractions. | A difference in detection can occur even if measured areas are similar. |
| Co-variation | Pick an anchor ion and inspect a linked point and paired observations. | Shared adducts, sample preparation and group structure can produce correlation. |
| Scores | Select a numeric field and inspect the rank association and sample scatter. | Check missing scores, influential points and the chosen covariates. |
| Families | Open an enriched family to see its contributing features. | Compare with tested classified features and look for multiple ions from one compound. |
| Neural map | Select a high-error sample and open its largest residual features. | Review unusual injections against their QC and metadata. The map is exploratory. |
| Prediction | Inspect balanced accuracy, the confusion matrix and shuffled-label distribution. | Check the weaker class and the spread of shuffled results. Independent validation is still required. |

The small models train locally. They may be unavailable when too few independent samples or varying features remain. The app explains the reason. Use **View CSV** for all results on a tab. Use the chart’s **CSV** for the displayed subset. See [Insights methods and limitations](DISCOVERY.md).

## Combine RPOS and RNEG

![Selecting a two-mode comparison, checking candidate agreement and reading common panel coverage](../metir/static/guide-dual.gif)

**Try the example.** Open **Combine** in the synthetic demo. Keep **Exact sample name**, **Diet**, **Control**, **Enriched** and **Welch**. Click **Combine modes**. Cholic acid links POS/1338 to NEG/1042. Hypoxanthine has matching structure proposals but inconsistent sample profiles. Find its red point, read the reason, then click its ion ID. An identical row number in two modes has no special meaning.

**Try simulated ion families and shared pathways** opens a second synthetic example from a fresh demo. It adds isotope and sodium peaks to POS/1042 and simulates six more negative measurements of the same specimens. Look for three grouped ions, then open Pathways to compare score estimates. Choose Example in the project menu to restore the usual demo.

### Prepare a study

1. Import the original aligned table in POS, then the matching table in NEG. Import SIRIUS candidates and ASCA+ results separately for each mode. You can also process a new batch for each polarity. Keep new alignments separate from results based on old row IDs.
2. With two separate projects, open the first, choose **Combine**, then **Add … from .metir to a new copy**. Select the second file. Only the missing polarity is copied. The originals stay intact. Check that the samples, chromatography and group definitions are comparable. Save the new project.
3. In **Metadata**, give each biological draw an identical, unique ID across modes. If one animal has several draws, keep a separate subject field for paired tests. Blank, QC and excluded samples are omitted. Select the specimen field in **Combine**. Exact sample names also work. Duplicate specimen labels are ignored in both-mode correlations.
4. Choose **Coverage only** to start without group labels. For tests, choose a shared biological factor, reference and comparison. **Welch** assumes independent samples within each mode. **Paired** requires a unique subject in each group and the same subjects across groups. Group tests use all eligible samples per mode. Specimen matching affects the correlation check. Conflicting group labels on a matched specimen must be resolved first.
5. Under **Match tolerances**, choose ppm and retention time in minutes. Enter a known RNEG minus RPOS offset for comparable LC gradients. For example, enter 0.15 if negative standards consistently elute 9 seconds later. Leave it at zero if no shift is established. Use **Proton only** to limit guesses about unannotated ions. Optionally paste a KEGG GMT library as described under Pathways.
6. Click **Combine modes**. The report is rebuilt locally on every run. Changing study data clears the comparison. Changing settings requires another run. Save the CSVs and report before editing.

### Read the evidence

- **Shared candidates** lists possible pairs of ion families. Complete, identical InChIKeys take precedence. An annotation is a hypothesis, even if both modes agree. Check the original MS² spectra and a reference standard. Consistent keys with missing mass or time checks carry a warning. Different keys, incompatible times, out-of-tolerance masses and low correlation are flagged. Competing matches remain ambiguous. Pinned mass-search hits alone cannot establish identity.
- **Mass + RT** requires a unique reciprocal neutral-mass and time match. The name may come from just one side. The signed ppm error is one million times (RNEG neutral mass minus RPOS neutral mass) divided by RPOS neutral mass. Δ min subtracts the chosen offset. Hover over the chart for IDs. The shaded box shows the thresholds. Missing coordinates stay in the table.
- **Ion families** keeps every original feature. Sort or search the exported table by root to see related peaks. **Grouping audit** exposes each proposal. METIR screens singly charged protonated or deprotonated ions against Na, NH₄ and K in POS, or Cl, formate and acetate in NEG. It also checks carbon-13 spacing of 1.003354835 Da and twice that spacing. M+2 requires M+1. Isotopes of an adduct must also agree with the root time. Without a protonated or deprotonated anchor some adducts will remain separate. Verify isotope ratios and peak shape manually.
- **ρ** uses positive paired observations only. At least six varying pairs are needed. The default 0.5 minimum applies when calculable. A missing coefficient gives no extra support. Use −1 to disable correlation rejection. Correlations can reflect shared treatment or batch effects.
- **Changes** appears when matched compounds have comparable measurements. The default shows the change in mean log₂(1 + area) for the active matrices. If both ASCA+ exports contain the same non-descriptive source contrast, choose it above the tolerances to compare saved log₂ fold changes and BH values instead. Check the design and contrast direction in both notebooks. **Stable** requires q < 0.05 and unchanged sign before and after order adjustment within both modes. **Same direction** compares the initial signs across modes.
- **Pathways** counts distinct candidate KEGG compounds against the selected catalog. Click a panel name to see its biological context, candidate ions, KEGG codes and which compounds contributed to its scores. Bars can differ even when no test is possible. Only reciprocal full-key pairs with a unique ChEBI-to-KEGG mapping can enter a common score. Both modes must retain the same set of at least two complete, varying compound profiles. Duplicate ion profiles collapse to their median log area. For each sample the score averages within-mode standardized profiles. Δ is comparison minus reference. Each interval is a 95% confidence interval. BH correction runs separately for each mode and test family. The modes can share biological specimens, so concordance is exploratory. Avoid multiplying p values, pooling raw areas or inferring pathway flux.
- **ASCA+** and **Contrasts** show saved summaries when available. They work even with just two notebooks. Counts from overlapping contrasts cannot establish how many molecules are common.
- **French report · HTML** saves an offline illustrated interpretation. If a notebook figure has one confirmed feature marked for MS², you can include up to eight such images and their review notes. These are off by default. Check their contents before sharing. Open it in your browser and choose **Print → Save as PDF**. Use **All rows · CSV** on each tab for a complete audit. Chart buttons export SVG, PDF, PNG and the data shown. Charts and the report show a selection when there are many rows.


## Compare pathways and learned groups

![Comparing pathway panels, inspecting scores and grouping ions by profile](../metir/static/guide-pathways.gif)

### Try the example

1. Open **Pathways** in the synthetic demo. Start with **POS**, **Pathway panels**, **Welch**, **Diet**, **Control** as reference and **Enriched** as the comparison. Click **Compare sets**. For a real project, first load an alignment and complete the group field in Metadata. Check blanks, order and batch. Only the current polarity is analyzed.
2. Check the four counters. The demo has 158 aligned ions, 11 uniquely mapped candidate IDs and 5 panels with at least two measured members. Two set scores meet the default BH q cutoff. The other 19 panels lack coverage. Missing evidence is different from evidence of no difference.
3. Choose **Aromatic amino acids**. The first chart shows a positive difference with a 95% confidence interval. The right chart shows one point per biological sample and a white mean marker. Read the omission range. A direction that can reverse when one member is removed needs a closer look.
4. Scroll to **Member evidence**. The simulated tryptophan and tyrosine areas rise while phenylalanine falls. An average hides that opposition. Click an ion ID to examine its areas and evidence in Explore. Review identities, MS², sample handling and diet before suggesting a mechanism.
5. Switch **Effects** to **Group means** for a heatmap. The numbers are mean scores. Color shows deviation from the unweighted mean across group means. Blank cells have insufficient coverage. Use **Enrichment** to ask whether a set contains more individual hits than expected from the tested background.
6. Use **Edit as block** to copy the currently matched features into the block editor. Review existing assignments, choose a name and click **Apply**. The source set can overlap other sets. Each ion has one custom block. After an edit, run **Compare sets** again to refresh the snapshot.
7. Save a `.metir` copy. **Mapping CSV** gives a reason for each retained or original input ion. **Sets CSV** includes matched and absent IDs, estimates, coverage, sensitivity and adjusted tests. **Scores CSV** includes each scored set and sample. **Members CSV** covers the selected set. Choose **Style** on the figures to export vector graphics with their plotted data.

### Choose groups of molecules

| Group features | Meaning and limitations |
| --- | --- |
| Pathway panels | 24 small, manually composed panels. They cover selected metabolites related to amino acids, lipids, energy, purines, redox and other processes. KEGG links provide related reference maps. The panels are incomplete, cross-species hypotheses. |
| My blocks | Your assignments take precedence over chemical families. Unclassified ions stay in the background. Include only groups you can justify independently of the comparison. |
| Spearman clusters | Average-linkage clustering of ion profiles using 1 minus their Spearman correlation. Choose 2–24 groups. Up to 3,500 complete varying features. |
| Neural map | A small one-dimensional self-organizing map learns neighborhoods of similar standardized profiles. Choose 2–24 neurons. Only occupied neurons appear. Numbers identify nearby prototypes along the map. Validate these exploratory groups on new samples. |
| KEGG GMT | Load or paste your own sets of KEGG compound IDs such as `C00078`. Use an organism-appropriate library. |
| Feature GMT | Use your own aligned IDs even without a structure. Multiple ions may represent the same molecule. |

For a custom library, choose **Use demo sets** to see a working template. In a spreadsheet put a unique set name in the first column, a description in the second and one member per remaining column. Paste the selected cells without a header, or load a UTF-8 tab-delimited GMT file. Keep at least two distinct members per row. Use one ID type throughout. Up to 250 sets and 300,000 characters are supported.

Compound mapping uses a full InChIKey from the selected candidate and a unique KEGG compound cross-reference in the bundled ChEBI subset. Ambiguous keys, flagged conflicts and unchosen tied leaders are omitted. Under **Score & thresholds**, include pinned ChEBI hypotheses only if you accept their uncertainty. Check results with pins off. An ion mass or name alone cannot identify a compound. If several ions point to one ID, the sample median of their log areas counts once. Inspect discordant ions before combining them.

### Choose the comparison

- **Welch** compares two independent groups, with at least three observations per group. The effect is comparison minus reference. Samples in other groups are omitted.
- **Paired** compares two measurements on each subject. Choose the subject field under **Pair ID**. Supply at least three complete pairs, one observation per subject per condition. Incomplete pairs, conflicting rat IDs and duplicates are rejected. The paired t test uses within-subject differences. Lines connect paired samples.
- **Kruskal–Wallis** tests all independent groups together, with at least five observations per group. The tie-corrected H statistic tests differences in rank distributions. It does not identify a particular pair or direction. Plan follow-up contrasts and account for their multiplicity.

The app uses retained processed areas when available and original areas otherwise. QC, blanks, excluded samples and features marked Exclude are left out. A profile must be complete and varying across the included samples. Zero remains zero. **Standardized** averages member z scores after log₂(1 + area). **Log area** averages the transformed values directly. A large raw signal in one specimen can distort a mean. Check individual observations. Neither score measures pathway flux.

The score and member tests have separate Benjamini–Hochberg corrections. Within each family a comparison with no estimable variance contributes p = 1 to correction and stays blank in the table. The intervals are individual 95% t intervals. **Enrichment** uses a one-sided hypergeometric test for member q values below the cutoff, corrected separately across eligible sets. Its universe includes every testable member, including those outside all sets. It needs both hits and non-hits, enough tested members and a nonempty background outside the set.

The omission range shows the smallest and largest two-group differences after removing one member at a time. Mean r summarizes Pearson correlations across the measured member profiles. Both checks are descriptive. Sets can share members, and co-varying ions can inflate enrichment. Group discovery uses the same samples as the tests. Treat those results as exploratory. Repeated settings and contrasts are separate analyses. For independent groups with a potential confounder, check the adjusted feature estimates in **Insights** before interpreting a set.


## Compare molecular blocks

![From the category wheel to a fitted block, original measurements and a custom review](../metir/static/guide-blocks.gif)

1. Choose **Blocks → POS** in the synthetic demo. Keep **Welch · Diet · Enriched − Control** and **BH q below** at 0.05. You should see 10 significant features out of 158 tested. In a real study, run **Statistics** or **Insights** first or import a full contrast table under **Evidence**. You can inspect detection alone before fitting a model.
2. Start with **Original families**. The chemical labels come from the same CANOPUS, NPClassifier and candidate evidence as **Classes**. Unclassified features remain visible. Choose **My blocks** to include your own groupings.
3. Read the wheel clockwise. Each sector has the same width so that small families remain visible. Read the count bars for actual block sizes. The center summarizes up to 12 blocks on the current page. The line above summarizes the entire polarity. Inside each sector the lowest q comes first. Narrow slices may combine several features. Hover to check, or export the CSV to recover the individual IDs and bin numbers.
4. Choose **Amino acids**. The demo has 5 significant features among 13. Change the ranking between absolute **Change**, **Significance** and **Detection**. A signed bar shows which group has the larger estimate. Click a feature for its measurements and candidate evidence.
5. Check the PCA using **Diet**, then **Sex**. The colors change with the field. The model uses all eligible biological samples and complete, varying features from the block, including those above the q cutoff. It uses processed, retained areas when available, log₂(1 + area) and unit scaling. A two-dimensional plot requires two independent components. Ellipses show two standard deviations of within-group spread. They are descriptive and give no measure of predictive accuracy.
6. Scroll to **Original areas**. Inspect the first six ranked features by group. The dots are original measurements on a log₂(1 + area) scale. The box spans the middle 50%, the line marks the median and whiskers stop at observations within 1.5 interquartile ranges. Zeros remain visible. Missing values are omitted. These plots cover all biological groups in the chosen field, regardless of adjustment or contrast.
7. Click **Review this block** and select **Detected + significant**. Check candidate identities, group spread, batch, blank and QC behavior. Use **Edit** beside a row or **Edit matching** to apply a review to all matching rows across pages. Check the count before applying.
8. Try **Edit blocks**. Paste `1042, 1079, 1116` and name the block `Aromatic amino acids`. Choose **Of interest**, enter `Check identity against standards` and click **Apply**. Alternatively, tick **Fatty acids** and **Glycerolipids** to combine two entire families into `Lipids`. Each feature belongs to one current block. A new assignment replaces its previous custom assignment. Use **Restore original chemical families** to remove overrides. Original annotations remain intact.
9. Return to **Overview**. Use **All features CSV** for the complete audit or **Filtered CSV** on **Review** for a subset. Each chart has its own **Style** and export controls. Save a `.metir` copy to retain assignments and reasons. Recheck the comparison and cutoffs after reopening. Display filters are temporary.

| Ring from outside in | How to interpret it |
| --- | --- |
| Detection | Blue means at least one original positive area and the chosen minimum percentage. A zero or missing area counts against detection. Exclude blanks, QC and excluded samples. Local contrasts use the two named groups. Other views use all biological samples or the imported detection fraction when a matched matrix is unavailable. |
| Change | Mint means higher, peach means lower. Local changes are comparison minus reference on log₂(1 + area). Imported log₂ fold changes follow the saved contrast direction. An effect-only F test gives no direction. |
| Significance | Gold means a valid feature-level BH q strictly below the threshold. Slate means another tested feature. Dark cells with no usable q remain untested. Selecting a family leaves the original multiple-testing correction intact. |
| Biological review | Violet means **Of interest** and pink means **Background**. Unreviewed features remain dark. Set these labels based on the study question and supporting evidence. |

**Check the evidence source.** Insights uses the fitted area model. Welch uses the two-group test. Imported contrasts can have separate order-adjusted estimates. Descriptive rows and global ASCA+ permutation tests do not establish feature significance. An imported per-feature exploratory F test is available separately. The significance ranking displays −log₁₀ q with a floor at 10⁻³⁰⁰ for plotting. The CSV keeps the original q.

**Counts refer to features.** Several adducts, fragments or isotopes may represent a single compound. Check **Evidence → Ion links** and MS² support before reporting unique molecules. For a formal overrepresentation test of original families, use **Insights → Families**. A block with many hits may simply contain many tested features.


## Inspect saved evidence

1. Choose **Import → Jupyter notebook or Gmail .eml**. METIR reads supported saved outputs without running notebook code. In **Figures**, inspect the image and the extracted labels. Zoom in before confirming an effect and its IDs. Correct overlapping or ambiguous labels from the original table.
2. For complete results open **Evidence → Import results** and choose the ASCA+ workbook with `Contrasts_all_features`, or its full contrast CSV. Set the correct mode and keep all tested rows. A prefiltered list changes the denominator.
3. In **Overview**, examine available global effects and coverage. In **Contrasts**, select the contrast and subset. Read the direction printed above the table. Saved model conventions may differ from the Statistics page.
4. On the order-sensitivity plot, compare each base estimate with its order-adjusted counterpart. Near-diagonal points have similar estimates. A sign reversal or a lost signal needs further investigation. Click a point to inspect the feature across other contrasts.
5. In **Ion links**, review coeluting adduct and isotope candidates before counting distinct molecules. In **Profiles**, inspect the available measurements and figure links. Export the filtered contrast and ion-link tables.
6. If only a table of selected ions exists, import **ASCA+ selection or loadings** with `feature_id`, `effect` and optional loading or contribution. Keep its origin separate from a freshly fitted model.

## Search and identify

1. In **Search**, use **Find a reference** for names, classes, formulas, InChIKeys, KEGG codes or ChEBI IDs. Try `C00078` or `bile acid`. The built-in library contains 33,352 neutral records from ChEBI release 258.
2. Choose a scan scope such as the current ion, retained features, the MS² selection or **Enter m/z**. Set a plausible adduct for your polarity and a tolerance based on your calibration. In the demo try POS, protonated, 5 ppm and m/z 205.09715.
3. Choose **Scan offline**. Compare signed ppm error, alternative adducts, isomers and agreement with existing candidates. For a study ion, **Pin hypothesis** keeps one lead for follow-up. Unpin it to remove the lead. **Matches CSV** saves the filtered matches.
4. In **Explore → Evidence**, compare SIRIUS rank, structure, molecular formula, spectral hit and CANOPUS class. A tied rank or conflicting connectivity needs manual review. Local chemistry checks and family suggestions are aids to review.
5. Use online lookups only when permitted. PubChem naming sends the full InChIKey. NPClassifier sends candidate SMILES. PubChem, KEGG and other external links receive your query. Local scans and locally trained models work offline.
6. Record the evidence and uncertainty in **Review**. A mass match or class prediction is a hypothesis. Confirm important assignments with appropriate reference material, comparable retention time and MS² evidence.

## Inspect spectra

![Opening an MSP pair and restricting the mass and relative intensity ranges](../metir/static/guide-spectra.gif)

1. Open **MZmine → Browse spectra** or **Import → Browse spectra → Choose file**. Use **Try example pair**, open [library.msp](../examples/library.msp) or choose **Study fragments** after processing a batch with DDA spectra.
2. Open another peak list to add records to the viewer. Choose the upper and lower spectra. Select **None** for a single spectrum. The records remain separate from aligned features.
3. Set the minimum intensity in percent of each spectrum’s strongest peak. Enter low and high m/z and choose how many prominent peaks to label. For the supplied MSP, use 25%, 100 and 200. You should see five peaks across both sides.
4. Check precursor, polarity, adduct, mass error and acquisition conditions. A mirror view helps compare fragment patterns visually. It performs no automatic library identification.
5. Use **CSV** to export original intensities and the plotted signed percentages. Negative display values indicate the lower half. Use **Style** to change the two trace colors. Export before closing the viewer.

Supported lists include Mascot Generic Format `.mgf` blocks, NIST-style `.msp` entries with Name and Num Peaks, `.ms2` S records, single-spectrum `.dta` and simple two-column CSV, TSV or space-delimited text. For these plain lists, use m/z then intensity, with an optional `mz,intensity` header. Keep files within 16 MiB, 5,000 spectra per session, 30,000 peaks per spectrum and 250,000 peaks per file. Narrow the view to at most 15,000 peaks.

## Work with SIRIUS

For an existing alignment, choose **Link RAW or mzML** or **Attach MGF**, then **Check coverage**. **Match MS² locally** uses GNPS and runs MIST automatically on compatible positive spectra. The first eligible search can install MIST locally (about 480 MB). Install MS2Query for your polarity. **Run SIRIUS + match** launches a separate analysis. Use **SIRIUS account** to sign in and review your subscription. The [spectral workflow](AUTO_MATCH.md#link-measured-spectra) explains scope, downloads, scoring and web consent.

![Checking notebook IDs, structure evidence, review decisions and the SIRIUS handoff](../metir/static/guide-review.gif)

Use the [example files](../examples) to rehearse this process. Keep POS throughout.

1. Import [selection.ipynb](../examples/selection.ipynb). In **Figures**, set the effect to `Diet contrast` and confirm IDs 101 and 102. Import [areas.csv](../examples/areas.csv) as MZmine features and [samples.csv](../examples/samples.csv) as metadata.
2. Check the selection in **SIRIUS**. To add or remove a feature, use **Explore → Select for MS²**. Export selected IDs as a checklist.
3. Choose **Subset MGF** and open [ions.mgf](../examples/ions.mgf). ID 101 is exported and 102 is reported as missing. Check `FEATURE_ID` and polarity. A scan number by itself is insufficient. For a batch processed in METIR use the selected measured spectra when available.
4. For real data, check scope, instrument, database and polarity. Use **Run SIRIUS + match** or import summary tables. Preserve the feature identifiers.
5. Rehearse the return trip by importing [structures.csv](../examples/structures.csv), [classes.tsv](../examples/classes.tsv) and [matches.tsv](../examples/matches.tsv) under **SIRIUS structures**, **CANOPUS classes** and **SIRIUS spectral matches** respectively. Check the two structure alternatives for 101.
6. Compare class, formula and spectral evidence and record your decision. The example spectra are fabricated for testing the handoff and have no biological interpretation.

## Style a plot

![Editing the palette, title, caption, axis label, size and output format](../metir/static/guide-style.gif)

1. Choose a chart and the rows, comparisons or components you want. Click **Style** directly beneath it. The preview operates on a copy. Changes affect exports during this session and leave the underlying analysis intact.
2. Write a short panel title and caption. Include the group contrast, units or sample subset if the panel will circulate separately. Select **Paper**, **Studio**, **Color safe** or **Mono**. Use the swatches to edit individual series. Check contrast and label meaning.
3. Click an existing label in the preview to edit its text. Adjust **Move X** or **Move Y** to avoid overlap. These are drawing offsets. Keep tick values, units and scientific labels faithful to the data.
4. Adjust type size, stroke width and, for point plots, marker size and opacity. Show or hide the grid. Pick paper and text colors. Choose **Transparent** to omit the background for a slide or publication.
5. For a heatmap, choose a color scale and set low and high z limits. Use matching limits on panels you want to compare. Values outside those limits saturate visually. The exported z scores retain their numerical precision.
6. Set the width in millimeters and choose PNG resolution. At 150 mm and 300 DPI the expected width is about 1,772 pixels. Check the preview for clipping. **Reset** restores the original styling. **Copy style** transfers the appearance to another panel using **Paste style**.

| Download | Best use |
| --- | --- |
| SVG | Editable vector shapes and labels for a drawing application |
| Vector PDF | A page with vector marks and embedded text for printing |
| PNG | A raster image sized for a specific slide or document |
| CSV | The numerical values represented in this chart, including displayed bins or coordinates |
| All + CSV.zip | SVG, PDF, PNG and the matching plotted values in one download |

Plot CSV and full analysis CSV serve different questions. For a filtered feature map the chart CSV follows visible rows. For a histogram it contains bin counts. For a heatmap it contains sample-by-feature z scores. For reanalysis, also save the full matrix and settings.

## Assemble a figure

![Combining a feature map and peak areas, changing columns and exporting a figure package](../metir/static/guide-board.gif)

1. In **Explore → Style**, title the feature map `A · Positive mode`. Choose **Copy style** and **Add to board**.
2. Close the board, open **Style** under the area plot on the right, and choose **Paste style**. Add the title `B · Peak areas` and choose **Add to board**. You can also include plots from other pages of this study.
3. Choose one, two or three columns. Move panels with the arrows. Use **Edit → Done** to revise an individual panel or **Remove** to drop it.
4. Return through **Export → Figure board**. Download the combined figure or select **All + CSV.zip** for all three formats and a numbered CSV per panel. Open the ZIP and check panel order against the numbers.
5. A board holds up to eight snapshots. A later model fit does not update old panels automatically. Re-add any panel whose data changed. Save the study to keep editable panels, plot styles and plotted values. Export the board for use outside METIR.

## Save and recover

1. Click **Study** to check imported sources and row counts. Use **Pipeline** for activity, processing summaries and the next analysis step.
2. On desktop check the save indicator. Choose **File > Study manager** or click the study name to search local studies and recent files. Use **Revision history** to inspect or recover an earlier saved state. Make a portable backup before restoring.
3. **File > Save** (Ctrl+S) writes a `.metir` file with the current project, review decisions, Auto-match results, pins and both modes. On the desktop the first Save asks for a location and later saves overwrite that file. **Save as** (Ctrl+Shift+S) picks a new file. **Open recent** lists recent files and local studies. **New study**, **Open**, **Study manager** and **Revision history** are also in the File menu. The desktop writes a matching `.metadata.json` with settings, counts, source names and a checksum. Open the `.metir` file to resume. **Auto-save linked studies** updates both after edits and leaves local recovery history enabled. Pickers remember the last folder. Use **File > Doctor and setup** to check installed components, choose missing downloads and verify them locally. In a browser, Save downloads a copy. **View** switches polarity, shows the help panel, hides navigation labels, zooms (Ctrl+=, Ctrl+−, Ctrl+0) and enters full screen (F11). Keep original vendor files, notebooks, spectral libraries, software versions and processing parameters separately. A project snapshot does not contain every raw scan.
4. Use **Export** for the review CSV, selected feature IDs or the HTML report for the active view. Save the plot ZIP and full analysis tables alongside this record.
5. On a hosted preview use manual saves. Only upload data to a computer approved for the study. On the local desktop, protect the revision database under `~/.metir/` and open only trusted project files.

## Troubleshooting

| Symptom | First check |
| --- | --- |
| Auto-match, Open-world odds or the File menu is missing | Install METIR Studio v0.7.0 or later. |
| Open-world odds says Not judged | Link the measured MS² spectra. Check that the spectrum has fragments below the precursor and a fitting ion form. |
| A download "could not be verified" or reports CERTIFICATE_VERIFY_FAILED | Install METIR Studio v0.7.0 or later. If it still fails, your network may inspect secure traffic. Try another network or ask your IT team. |
| You need the METIR version | Open **File → Doctor and setup** and read **Runtime**. |
| Combine is missing | Install METIR Studio v0.5.0 or later. Open both polarities in the same project or use Combine to add a second project. |
| Pathways is missing | Install METIR Studio v0.4.0 or later. |
| Blocks, Style or Browse spectra is missing | Install METIR Studio v0.3.0 or later and reopen the project. |
| An injection has no peaks | Check polarity, scan type, units, peak widths, noise and the presence threshold. Inspect an authentic known signal. |
| A table has no samples | Confirm Peak area headers or use Map columns to select the intensity fields. |
| Sample IDs do not join | Compare complete names, leading zeros and suffixes. Resolve ambiguous mappings before import. |
| PCA or a model cannot run | Check the retained feature count, finite measurements, group sizes, independence and missing factor combinations. |
| A plot looks clipped | Shorten the title or labels, reduce font size, or change panel layout. For a very large PNG reduce width or DPI. |
| The app will not open | From the installed source environment run `python run_metir.py --doctor`. For display issues try `python run_metir.py --browser`. |

For additional detail see the [methods](METHODS.md), [French tutorial](TUTORIEL-FR.md), [installation guide](../README.md#install-from-source) and [developer instructions](../README.md#for-developers).
