# Peak area preprocessing

Use **Processing** for one analytical batch and one polarity at a time. Start with an aligned area table or generate one from injections. The original feature IDs, peak areas and sample sheet stay available. Running the step again starts from the original areas. The result keeps the applied settings, sample order, normalization denominators, fitted QC curves, per-feature measurements, exclusion reasons and corrected areas.

## Set up the sample sheet

1. In **Metadata**, match the biological table by sample ID. Verify treatment, sex, phase and subject identifiers. Use **Factors** to choose the experimental columns.
2. Join the acquisition sequence with **Injection order**. Retain the actual positions, including any gaps where the aligned list omitted blanks or other injections. Drift correction requires a distinct positive integer for every included injection.
3. Check `sample_type`. Use `Blank` or `Exclude` for injections to omit. The QC type and reference dilution label must match the sample sheet. A blank reference label matches empty dilution cells. Other sample types represent biological observations.
4. For a dilution series, set a relative concentration in `dilution_factor` and a shared `replicate` identifier for all concentrations from the same series. Examples of concentrations are `1`, `1/3` and `1/6`. If a factor is missing, the reference label implies 1 and numeric or fractional dilution labels are parsed directly.

The reference RPPOS export has 128 area columns. Its biological table matches 99 injections. There are 15 undiluted, seven one-third and seven one-sixth QCs. Seven additional sequence entries have no aligned areas. The imported order must retain those gaps.

**A new alignment creates new IDs.** Internal standard 2907 belongs to the reference CSV. For another alignment, confirm the standard from its identity, mass, retention time and peak shape before selecting it. The partial set of 14 example RAW files contains only one biological sample. It cannot reproduce the full reference study or support biological group comparisons.

## Choose the processing settings

For the original positive-mode CSV, open **Processing**, select **Theo · RPPOS** and verify that row 2907 has m/z about 267.2079 and RT about 5.65 min. Select **Run processing**. These row coordinates are checks on the supplied export and cannot confirm the identity of a new feature.

| Setting | Reference CSV | Interpretation |
|---|---:|---|
| Internal standard | 2907 | Divide every area by the same injection's standard area, then exclude the standard from analysis. Leave empty to preserve the input scale. |
| QC type and reference dilution | QC, pur | Use the pooled undiluted reference for detection, drift and stability. |
| Minimum positive reference areas | 10 | A row below this count skips drift fitting and fails the final detection screen. |
| LOWESS fraction | 0.75 | Fraction of observed positive QCs used to define each local neighborhood. |
| Robust iterations | 3 | Residual-based reweightings after the initial local linear fit. |
| Maximum robust RSD* | 30% | Require a finite value at or below the threshold. |
| Maximum classical RSD | Off | Report the diagnostic at 30% without excluding on it. |
| Minimum dilution correlation | 0 | Pearson r on raw areas must exceed this value. |
| Remove undefined correlations | Off | Keep a row when dilution response cannot be estimated, subject to all other screens. |
| Correction factor range | 0.2 to 5 | Exclude a row if any multiplicative factor falls outside this range. |

These settings reproduce one reference analysis. For a study without reference injections, disable QC processing. This leaves optional standard normalization available and applies no QC-based exclusions. If only injection order is unavailable, disable drift correction to retain the other QC screens. There is no adjustment across separate acquisition batches. Combining unrelated runs into a single sequence would make a single drift curve inappropriate.

## Read the stage results

Start in **Overview** to see how many features passed each screen. Use **Standard** to check normalization, then open **Feature audit** and choose a feature ID to inspect it in **Drift**. Under **Export**, the analysis table combines metadata with retained measurements in injection order. The original, normalized, detectable, corrected and filtered tables retain the MZmine orientation, one row per feature. Export the audit and applied settings with the analysis table to preserve every decision.

**Internal standard.** Review the signal across injection order and the mean, median, detection count and sample RSD in each sample type or QC dilution. A missing, nonfinite or nonpositive denominator stops normalization and identifies affected injections. The reference export has valid standard areas in every injection.

**Detection.** The first screen requires a positive reference QC mean. Record the count and percentage of strictly positive reference areas, using the full number of reference injections as denominator. Missing areas and measured zeros contribute no detections. Reference means and variability use available measurements, including measured zeros.

**Drift correction.** For each eligible feature, fit robust local linear regressions to the natural logarithm of its positive reference intensities against injection order. The neighborhood radius is the distance to the kth closest observed QC, with k equal to the integer part of fraction × count. The tricube kernel is zero at that radius. A span below four observations cannot support meaningful smoothing, so METIR skips that fit and reports a warning. A skipped row keeps its original normalized values and remains subject to the other screens.

Interpolate the fitted log intensities linearly at every injection and hold the nearest fitted value fixed beyond either end of the measured QC range. The corrected intensity equals the normalized area times the median positive reference intensity divided by the exponentiated fit. A zero stays zero. A missing area remains missing. Invalid correction factors cause exclusion. Poor edge coverage means no positive detection among the first three or the last three reference QCs. This is a review flag.

**Stability and dilution response.** Evaluate QC dispersion on the corrected undiluted areas. Classical RSD is 100 × sample standard deviation / mean. Robust RSD* is 100 × 1.4826 × median absolute deviation from the median / absolute median. Undefined values fail an enabled dispersion filter. Both measures can look optimistic because drift was estimated on the same QC injections.

Use original peak areas for Pearson correlation with relative concentration. Standard normalization can divide out the dilution signal. Use only replicate series containing exactly one QC at every concentration, with at least three distinct concentrations. A feature requires at least three observed levels and a nonconstant response for a finite correlation. The coefficient is a descriptive screen. It does not establish linearity or provide a hypothesis test. The retention count uses the union of exclusions because a feature can fail several rules.

**QC PCA.** Each stage has separate fits for all QCs and undiluted QCs. Within each view, fill missing values with zero for these plots only, remove constant features, center and scale each remaining feature to unit variance. Inspect outliers and structure across injection order. Each panel refits the axes, so comparing the coordinates of a single point across panels can be misleading. Continue to **Study PCA** for the biological samples and factor-specific subsets.

## Reference checks

The saved preprocessing notebook and the local implementation agree on the following counts.

| Screen | Features |
|---|---:|
| Aligned | 2,433 |
| After standard removal | 2,432 |
| Positive reference QC mean | 2,431 |
| Drift corrected | 2,392 |
| Below the minimum detection count | 39 |
| Failed robust RSD* | 815 |
| Above classical RSD limit or undefined, diagnostic only | 1,371 |
| Failed dilution response | 299 |
| Extreme correction factors | 504 |
| Additional exclusions from those factors alone | 133 |
| Retained | 1,333 |
| Retained with poor edge coverage | 1 |

The test fixtures are synthetic. With local copies of the reference export and the two workbooks, include the optional comparison by setting `METIR_REFERENCE_STUDY` to their folder before running `python -m pytest -q tests/test_preprocess.py`. The test reads the input files and never executes notebook cells. With statsmodels available, also set `METIR_CHECK_LOWESS=1` to compare each corrected area with an independent scalar LOWESS fit at relative tolerance 10⁻¹⁰.
