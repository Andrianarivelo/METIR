# Study PCA and injection order

Use **Study PCA** to check QC behavior, explore sample variation and screen for associations with run order. Use **Statistics** for a two-group contrast or **ASCA+** for modeled effects. PCA alone cannot establish a treatment effect.

## Run the workflow

1. Load a single aligned list and match the metadata to the area columns. Confirm sample types, dilution labels, subject IDs and injection order. The original acquisition positions may include gaps for blanks.
2. Run [preprocessing](PREPROCESSING.md) to use the retained, corrected features. Before preprocessing, Study PCA uses the aligned area table. Check the source above the settings.
3. Scroll to **QC across processing stages** after processing. Compare all dilutions, then switch to reference injections only. Hover or select a point to check its identity, order and replicate.
4. Pick a stratification factor and an optional second factor. For example, choosing sex and then phase fits all biological samples, each sex separately and each observed sex-by-phase combination. A separate pooled fit includes biological samples with reference QC injections when available.
5. Choose **Run PCA**. Use **PCA fit** to switch subsets. Choose color, shape and axes to compare factors without refitting. Select a row of the order diagnostic to plot that PC against acquisition order. Check whether groups were injected in separate blocks.
6. Export a figure from its chart controls. **Scores CSV**, **Diagnostics CSV** and **QC scores CSV** each cover the full set of fits, regardless of the visible subset. The diagnostics file includes skipped fits and the reasons that tests were unavailable.

Changes to fit settings require a new run. Plot controls only affect presentation. A new processing run or metadata edit clears affected downstream results. Reopen an earlier project revision to inspect a previous analysis when the local library is available.

## What is computed

**QC panels.** At the raw, normalized, corrected and filtered stages, fit separate two-component PCAs to all QCs and to reference QCs. The QC display follows the preprocessing notebook. It uses untransformed areas, fills absent values with zero for these plots only, removes constant features and scales each remaining feature to unit population variance. Each panel has its own axes. Inspect relative spread and outliers within panels. Distances between different panels are not directly comparable.

**Study fits.** Exclude samples marked Blank or Exclude. Keep QC injections out of biological subsets. A missing factor label excludes that sample only from strata that require it. Subsets with fewer than three samples or no usable variation are flagged. The application allows up to 2,000 injections and 64 fits.

Each fit independently applies the following steps.

1. Drop incomplete features by default. Alternatively, replace missing entries with a fraction of the smallest positive area for that feature in the subset. A measured zero is distinct from a missing area. Remove features with no positive observation.
2. By default, replace measured zeros with half the within-subset minimum positive area and take the base-10 logarithm. The fraction is editable. With transformation off, measured zeros stay zero.
3. Remove constant columns and center each feature. Unit variance divides by the population standard deviation. Pareto divides by its square root. Center only leaves the centered amplitudes unchanged.
4. Diagonalize the smaller of the sample and feature Gram matrices. Keep up to the requested 2 to 25 components, bounded by the numerical rank and the sample count minus one. The default is 10. Explained variance uses total centered squared variation as the denominator, including omitted axes.
5. Orient each PC so its largest absolute loading is positive. For numerical ties within a relative tolerance of 10⁻¹², the first feature in matrix order sets the sign. Other solvers can reverse signs or rotate near-tied components. Compare explained variance, relative positions and absolute correlations when checking results from another PCA implementation.

## Order diagnostics

Spearman’s rho is the correlation of average ranks of injection order and PC scores. It summarizes a monotone trend. Always inspect the scatterplot for nonlinear drift and outliers. The analysis uses biological samples only. Missing, duplicate, nonpositive or fractional order positions disable the test for the affected fit. With a subject ID column selected, missing or repeated IDs leave only descriptive correlations.

The two-sided permutation test shuffles order labels within each fit, keeping the score vectors together. It enumerates all permutations through seven samples. Larger fits use a seeded generator with seed 82 and 1,999 draws by default. For those fits the reported p is the number of draws at least as extreme in absolute rho, plus one, divided by the draw count plus one. **Diagnostics CSV** also retains the notebook’s two-sided asymptotic t approximation for comparison. The displayed q is a Benjamini-Hochberg adjustment across all testable biological PCs in the run.

**Permute order within** restricts shuffles to the levels of one chosen field. For each subset METIR ranks the scores and order across that subset, subtracts each block's mean rank for each variable, then correlates the centered ranks. Only this conditional statistic receives p and q values. The original pooled rho remains descriptive. Singleton blocks contribute no within-block variation. Small spaces up to the draw budget plus one are enumerated including identity. No asymptotic p is reported for a conditional test. Missing block values, an immovable design or zero within-block variation produce descriptive results only. The diagnostics CSV records the block field, eligible rows and conditional rho.

**Limits.** The null requires exchangeable sample rows. Independent subject IDs alone cannot verify randomization, serial independence or the absence of batch effects. The panel flags disjoint injection ranges in replicated levels of the chosen factors and common design fields. An unflagged design can still be confounded. For example, if all samples in one group preceded every sample in another, a strong association with order is compatible with both a biological difference and instrumental drift. A QC correction does not establish which caused the association. Treat p and q as exploratory for blocked designs and overlapping subsets. Formal inference requires a design and resampling scheme appropriate for the biological units and run structure.

## Validation

Run `python -m pytest -q tests/test_study_pca.py` in the project environment. Synthetic tests compare scores and variance against direct singular value decomposition for both wide and tall matrices, verify the order statistics against SciPy, check an exact permutation probability, exercise missing values and verify input immutability. No private study files are required.
