# METIR discovery guide

These tools answer different questions. Start by checking the sample sheet, polarity, blanks, pooled QC and injection sequence. A feature is a signal with an ID, a mass-to-charge ratio and usually a retention time. Several signals can represent the same molecule.

## Prepare the sample sheet

1. Open **Pipeline** and import a table or process injections. **Metadata** creates one row per area column. The original acquisition key stays fixed even if the display ID changes.
2. Click **Presets** to add common fields for plasma, diet or treatment studies. Existing columns stay as they are. Add or rename other fields through **Columns**. Enter each animal's true ID in `rat_id` so METIR can flag repeated measurements.
3. Select a cell, then Shift + click or Shift + arrow to extend the selection. Pick a value above the grid or type directly. Paste a single value into a range, or paste a rectangular block starting at the active cell. Ctrl+C and Ctrl+V exchange tab-separated data with a spreadsheet. Use Cmd on macOS.
4. **Fill down** or Ctrl+D copies the first row of the selection to the others. On a single cell, it copies the previous visible row. Ctrl+R works to the right. These shortcuts protect sample IDs, injection numbers and calculated groups. **Pattern** cycles through comma-separated labels in blocks of a chosen size. Check its preview against the experimental design, especially after filtering or sorting. It skips filled cells by default.
5. For a table in a different order, choose **Paste table** with its header. Select the matching ID or filename, inspect differences and approve the join. Import acquisition order separately if needed. Preserve original gaps. **Factors** determines the generated sample group.
6. Undo restores sample fields. A change to metadata clears dependent analyses for that polarity. Refit before reviewing results. Real desktop projects have local revisions. Demo work and hosted projects require manual saving.

### Accepted tables

| Data | Input | How METIR reads it |
| --- | --- | --- |
| Aligned ions, SIRIUS summaries and ASCA+ selections | CSV, TSV, text, XLSX, ODS, JSON, JSONL or NDJSON | Use the first worksheet for workbooks. Headers follow the original table schema. Preserve IDs as strings. |
| Biological metadata and acquisition sequence | The same types or a pasted table | Choose a worksheet, then select matching fields. A blank incoming cell leaves an existing value unchanged. Clear the grid cell manually when intentional. |
| Full ASCA+ results | Original XLSX workbook or contrast CSV | Keep the specialized sheet layout described in [Methods](METHODS.md). |
| Other inputs | Thermo RAW, mzML, gzipped mzML, MGF, notebook, EML and saved METIR projects | Use the corresponding processing, transfer or import command. |

Use UTF-8 or BOM-marked UTF-16 for text. Delimiters can be commas, tabs or semicolons. A JSON table is an array of flat objects. In JSONL and NDJSON, put one object on each line. Keep leading zeros by using quoted IDs. For example, the following two lines form a metadata file named `samples.jsonl`.

```jsonl
{"sample_id":"S01","rat_id":"001","sex":"Female","group":"Control","score_test":4.2}
{"sample_id":"S02","rat_id":"002","sex":"Male","group":"Treated","score_test":null}
```

The workbook and structured table readers limit input to 50,000 rows, 1,024 columns and one million cells. Expanded XLSX content is limited to 128 MiB and the ODS content file to 32 MiB. For larger alignments use the streaming CSV or TSV reader within the [application limits](../README.md#data-handling). The application reads cached cell values. Check formulas in the source workbook before exporting.

## Scan ChEBI offline

**Search → Scan offline** compares every measured ion, the retained set, the MS² selection, a current ion or an individually entered m/z. From **Explore**, **Research** opens the current ion. Start with one plausible adduct and set the tolerance from calibration. The default of 5 ppm is an example. Positive mode supports proton, sodium, ammonium and potassium addition. Negative mode supports deprotonation and chloride, formate and acetate addition.

For each singly charged hypothesis, theoretical m/z equals neutral monoisotopic mass plus the selected net mass shift. Signed ppm equals one million times (observed minus theoretical) divided by theoretical. The search uses a sorted mass index. A candidate pair is one full InChIKey and ion form per measured ion. Multiple ChEBI records with the same full key and ion form collapse to one scan result. A text lookup retains separate records.

Results sort within each ion by agreement with the displayed candidate, then absolute error. **Full key** compares the complete InChIKey. **Connectivity** compares the first 14 characters only. **Formula** compares the reported formula string. **Mass only** has no corroborating identifier. These labels describe consistency with a current annotation. They supply no independent spectral evidence. Tentative roles belong to the database entry and do not establish occurrence in the sample or species.

**Pin hypothesis** keeps one lead per ion, separately from SIRIUS rankings and chemical classes. The review CSV and HTML report include pins. **Matches CSV** includes all filtered pairs across pages. Save it before changing the scan or switching projects. A manual m/z query never creates an ion. Search also supports names, aliases, parent classes, formulas, InChIKeys, ChEBI IDs and indexed KEGG compound IDs. Up to 100 text results are displayed. Batch scans allow up to 100,000 ions or 60,000 candidate pairs.

### Source and coverage

The [ChEBI](https://www.ebi.ac.uk/chebi/) curation team and contributors at EMBL-EBI provide the ontology under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). METIR includes 33,352 selected records from release 258. These are curated three-star, neutral, single-component records with a restricted set of elements and a mass of 40–1,800 Da. The import keeps selected aliases, ontology parents and metabolite roles. RDKit checks neutral charge, exact mass, formula and full key, then generates normalized SMILES and masses. See the [attribution](../metir/data/NOTICE.txt) and [builder](../tools/build_chebi.py) for the source hash and precise selection. Rebuild with `python tools/build_chebi.py /path/to/chebi.obo.gz` using the pinned export. Later releases require deliberate review.

This subset is incomplete. Molecules outside its coverage can be present in a study. A narrow mass error cannot distinguish isomers. Review blanks, charge, adducts, co-elution, independent MS² and a retention-time reference standard before claiming an identification. External links and the separate online lookup remain optional.

## Analyze two groups

In **Insights**, choose a categorical factor, reference and comparison. Include an optional second categorical adjustment, linear injection order, a numeric score and an anchor ion. Run the analysis. It uses retained processed areas when available and original areas otherwise. Verify the source line above the results. Only the two chosen levels enter the analysis. QC, blanks and exclusions are removed. Repeated rat IDs stop the comparison. Independent biological replicates are essential even when animal IDs are missing.

| View | What to read | What to check |
| --- | --- | --- |
| Effects | Modeled difference, unadjusted estimate and individual 95% confidence interval. Click a feature for observations by group and stratum. | Is the direction still the same after adjustment? Is one observation driving the apparent shift? |
| MA plot | Mean log area against modeled difference. | Are the largest changes confined to very weak signals? |
| Detection | Fraction positive in each group. | Absent values may reflect preprocessing, peak detection or acquisition problems. |
| Co-variation | Strongest positive and negative associations with the anchor. | Are multiple adducts or fragments tracking the same parent? |
| Scores | Associations with a continuous measurement such as `score_test` or `score_rechute`. | Check missing scores, calibration and the individual scatter. |
| Families | Class enrichment among area hits. Click for member ions. | Check repeated ions and inconsistent taxonomies. |
| Neural map | Structure in profiles, reconstruction error and the largest per-ion residuals for one sample. | Inspect QC and raw traces before deciding whether a sample is unusual. |
| Prediction | Held-out predictions, confusion table, ROC AUC, balanced accuracy and shuffled labels. | Does separation follow an injection block, sex or another confounder? |

**Effects** fits ordinary least squares to log₂(1 + area). The coefficient is comparison minus reference, conditional on the additive terms. It is not a simple raw fold change. The intercept, group indicator, optional categorical indicators and optional standardized injection order must have full rank, sufficient replication and at least three residual degrees of freedom. HC3 standard errors use squared residuals divided by squared one-minus-leverage. Intervals and two-sided p values use a Student t reference with residual degrees of freedom. These are approximations, especially in small or unbalanced samples. Singular designs and leverage one stop the fit. A linear term cannot correct arbitrary drift or confounding. Use ASCA+ for global effects and interactions.

At least three independent samples per group are required. The area analysis retains complete, varying features, including observed zeros. Untestable coefficients have blank intervals and test results, with p = 1 used internally in multiplicity correction. **Detection** uses a separate two-sided Fisher exact test for each input feature including incomplete features. Missing and zero areas count as undetected. These tests are unadjusted for covariates.

**Co-variation** and **Scores** use Pearson correlation between the residuals of average ranks after removing the fitted design. Approximate two-sided t tests use n minus design rank minus one degrees of freedom. The plots alongside show observed log areas before adjustment. A blank or unavailable anchor defaults to the first complete feature by area p. Choosing such an anchor is exploratory. The score menu offers fields with at least three different numeric values. Missing scores reduce the score analysis alone. A score with no residual rank variation gives no result.

**Families** uses one-sided Fisher enrichment among tested ions with a class, counting area q below 0.05 as a hit. It excludes mass-only hypotheses. Correlated ions and uneven annotation coverage can bias enrichment. This is a feature-level overview. Do not equate it with a pathway assay.

Benjamini–Hochberg correction is applied separately for abundance, detection, associations per anchor, associations per score and class enrichment. Selecting a different score, anchor or comparison is a new exploratory analysis. No correction across those choices is implied. **View CSV** exports all results for the current tab. The screen filter only changes the visible table. A rerun replaces that polarity’s last Insights fit. Save a copy or export before changing settings.

## Neural views

Both models use NumPy and a fixed seed of 173 on the two-group complete matrix. They do not use the optional covariate adjustment. The autoencoder uses up to 128 features by log-area variance, standardized across samples. Gaussian noise is added during training. A two-unit tanh layer feeds a linear decoder trained for 180 steps. The map shows in-sample coordinates. Reconstruction error is the mean squared difference from clean standardized input. The three largest squared residuals help locate ions for review. These are descriptive diagnostics and cannot justify automatic exclusions.

The classifier uses four stratified folds. Within each training fold it ranks features by absolute group mean difference divided by training standard deviation, retains up to 24 and scales using training statistics. Six tanh units feed a logistic output with class-balanced loss and weight regularization. A sample is held out once. Balanced accuracy averages sensitivity and specificity at a score cutoff of 0.5. ROC AUC uses ranks of pooled held-out scores. The shuffle statistic is (1 + number of shuffled balanced accuracies at least as large as observed) / 40. All 39 permutations repeat fold construction, feature selection, scaling and model fitting. The smallest possible p is 0.025.

The map requires at least 12 samples and four varying features. Classification also requires at least eight independent samples per group. Neural analysis is capped at 500 samples and one million complete cells. These thresholds control computation and instability. They do not establish statistical power. The shuffle benchmark assumes exchangeable labels. Upstream processing, missingness filtering, finding the comparison and choosing covariates happen outside validation. The results are exploratory and require independent validation. The demo deliberately simulates strong separation and derives its illustrative score from feature 1042.
