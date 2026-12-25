# Methods and scope · METIR Studio

## Before importing

Start from an existing alignment or [process injections](MZMINE.md). Inspect extraction and integration, solvent blanks, carryover, pooled QC variation, missingness and technical replicates. The optional [preprocessing workflow](PREPROCESSING.md) corrects within-batch drift and filters features. [Study PCA](STUDY_PCA.md) compares QC behavior and tests associations with injection order. Review group order and confirm biological independence before interpreting any model. Separate acquisition blocks can make drift indistinguishable from biological effects. Multi-batch harmonization and repeated-measures inference require separate analyses.

Feature keys are the pair of polarity and original aligned row ID. Keep leading zeros consistent. Review unmatched IDs in Study. Never merge by rounded m/z, RT alone, SIRIUS internal ID, scan number or a plotting index. Validate the first few joins manually. The app keeps one aligned row per key. A changed alignment requires a new study.

## Pathways and learned groups

See the [comparison tutorial](MANUAL.md#compare-pathways-and-learned-groups) and the [panel definitions](../metir/data/panels.tsv). Each record gives the panel name, a related KEGG map number, a hand-selected list of compound IDs and an interpretation prompt. These are small teaching and screening sets. Their coverage denominator is the defined list, and their members may appear in multiple sets. The bundled ChEBI cross-reference is limited to the curated offline subset. A selected structure is still a hypothesis.

For a scored set with k members, each sample contributes one mean of k transformed intensities. Standardization uses each member’s sample standard deviation over the selected observations. The mean correlation is computed as (k × variance of the mean standardized profile − 1) / (k − 1). The sensitivity range recomputes the signed difference with each member in turn omitted, keeping the other transformations fixed. These checks are descriptive. No pathway activation, causality or predictive accuracy follows from the set test.

The batch Kohonen network uses at most 2,048 randomly selected profiles with seed 42. Each of 24 passes assigns standardized profiles to the closest unit by dot product, then updates unit vectors by Gaussian neighborhood smoothing, shrinking the radius to 0.42. All eligible profiles are assigned in a final pass. Compare the learned profiles with batches and QC. Learning and testing groups in one dataset calls for validation on independent samples.

## ASCA+ and imported selections

An imported selection requires `feature_id`, with optional `effect`, `loading`, `contribution` in percent and `section`. Use one row per feature and effect. A saved notebook can contain multiple occurrences of a feature. Confirm each figure with an informative effect name. Separate comparisons need distinct names. Numeric labels from saved tables are suggestions. Neither sign nor magnitude is imputed from images.

A local fit uses the **active matrix** for the selected polarity. Before processing this contains the aligned features. After processing it contains the retained, corrected features. Both ASCA+ and Statistics exclude labeled QCs, blanks and excluded injections. Check the sample sheet first. The feature explorer's display filters do not change the matrix.

ASCA+ requires complete, non-negative areas. The app computes log₂(1 + area), centers the columns and optionally scales each varying feature by its sample standard deviation. Constant features receive zero weight. The model accepts one to five sum-coded categorical factors with main effects, all pairwise interactions or the full factorial expansion. Up to eight centered and standardized continuous covariates enter as additive nuisance terms. METIR checks rank, replication, empty cells, numerical conditioning, variance inflation and separated injection ranges, including those within another factor combination. Rank deficiency or fewer than two residual degrees of freedom stop the fit. An empty combination may still permit a simpler additive model.

- Let X be the design matrix and Y the processed matrix. For term j, the fitted effect is Xⱼ Bⱼ using coefficients from the full least-squares model. The first right singular vector is the PC1 loading. Its largest absolute entry is oriented positive. Samples show the effect plus full-model residual projected onto this loading.
- Each contribution is the feature’s squared column norm within that fitted effect, divided by total fitted effect energy. PC1 variance uses the first squared singular value divided by the same denominator. A single binary factor generally gives rank one. A 100% effect PC1 can therefore coexist with little total explained variation.
- Partial SS / total uses the increase in residual sum of squares when that term’s columns are removed from the full design, divided by total centered SS. Other columns remain, including the interaction. This tests a sum-coded average effect conditional on those columns. For unbalanced designs, partial shares can overlap and need not sum to 100%.
- Pseudo-F divides the incremental SS per removed column by residual SS per residual degree of freedom. [Freedman and Lane residual permutations](https://pmc.ncbi.nlm.nih.gov/articles/PMC4010955/) preserve the reduced fit and move entire residual rows. The seed defaults to 82. The Monte Carlo p value is (1 + exceedances) / (1 + draws). For a permutation space no larger than the requested draws plus one, enumeration includes the identity exactly once and p is exceedances divided by the full count. Enumeration removes simulation error. Inference with nuisance terms can still be approximate.
- With **Permute within**, only rows sharing every chosen block value can exchange. Singletons stay fixed. Blocks constrain shuffling without adding a fitted block effect. After removing block means from the design, each tested coefficient must be estimable from the remaining variation. Unsupported joint terms receive no p or q. BH covers only testable terms in a fit. The fit stops if no test is possible. Exchangeable errors and independent subjects are still required. Acquisition order adjustment cannot resolve arbitrary drift or prove that a permutation scheme is justified.
- Feature ranking is descriptive. Component signs can reverse. To understand direction inspect the group distributions or prespecified contrasts. A signal can represent an adduct, isotope, fragment or contaminant.

## Exploratory statistics

The Statistics tab applies its own transformations to the active matrix without changing ASCA+. Complete-only removes columns containing missing values and retains zero. Half-minimum treats zeros as missing, removes features above 20% missingness, and fills remaining missing values with half the minimum observed value per feature. This assumption can bias results. Repeat with alternative choices.

Optional total-area normalization rescales each retained sample to the median total area. It assumes total signal is a reasonable scale factor. Check sensitivity to dominant ions. All subsequent statistics use log₂(1 + area).

- PCA centers columns and optionally divides by sample standard deviation. Scores come from a thin SVD or the equivalent sample Gram matrix. Labels only color the samples.
- **Adjusted linear model** first restricts all steps to the selected pair. The comparison indicator is coded 1 against reference 0. Sum-coded categorical adjustments and standardized numeric covariates share a common additive slope across groups. The coefficient is the adjusted difference on the transformed scale. For each feature METIR uses [HC3 standard errors](https://www.statsmodels.org/dev/generated/statsmodels.regression.linear_model.OLSResults.HC3_se.html), dividing each residual by one minus its leverage before the sandwich calculation. Two-sided tests and per-feature 95% intervals use a residual-df t approximation. The model requires independent observations, a full-rank design and leverage below one. It flags high leverage, nonoverlap and collinearity. The intervals are marginal, while BH adjustment applies to the p values. The heatmap uses the same tests and displays observed transformed areas.
- The volcano x-axis is comparison minus reference mean on the log scale. It corresponds to a ratio of geometric means with a pseudocount. Independent two-sided Welch tests use the chosen two groups only, without adjustment for other factors. BH covers all retained varying features in that comparison and polarity. Untestable constant pairs count as p = 1 for adjustment and have empty p and q cells in the CSV.
- The heatmap uses up to 25 features with the lowest raw p values. Rows use sample z scores and average-linkage Euclidean clustering. Columns are grouped by metadata. This is a selected view of the same observations and cannot validate the contrast independently.

## Molecular review

For MGF the join field is `FEATURE_ID`. Missing tags are skipped and counted. All matching blocks are retained. The tool checks explicit contradictory charges, but a missing charge requires manual verification. The handoff checklist suggests Orbitrap, 15 ppm **MS²** tolerance, all available databases and spectral matching. Confirm the adduct lists and polarity with the acquisition method. Halide adducts conventionally add chloride or bromide in negative mode. Verify ambiguous signs and water losses with the operator.

Use `mappingFeatureId` in SIRIUS exports and check for generated fallback IDs. A top structure can correspond to a different formula from the first formula hit. A reported structure rank takes precedence. Without rank, comparable CSI:FingerID scores are sorted highest first. Ties and incomplete orders require review. The first displayed candidate in these cases is a preview. The CSV exports the current choice. The project keeps alternatives.

Chemical groups use compatible CANOPUS results first, then available NPClassifier classes that pass basic checks, then an imported or locally matched family. CANOPUS predictions are imported from SIRIUS. NPClassifier is a published model for natural products. METIR queries its GNPS service on explicit request. Structural checks flag two obvious class conflicts and cannot validate predictions. Some model names differ across ontologies. Per-feature counts may overcount molecules and combine taxonomies. Use the CSV for source-specific analysis.

The local context panel contains 18 examples with review prompts. The separate [offline ChEBI scan](DISCOVERY.md#scan-chebi-offline) includes 33,352 curated neutral records. It is not a classifier or a validated rat plasma reference database. A full key match can support the name of a proposed structure. A connectivity block alone cannot resolve stereochemistry. A library analog is weaker evidence than an exact spectral hit. Require independent retention time and MS² agreement with a reference standard before claiming a confirmed identification. Check diet, exposure, anticoagulants, blanks and species-specific evidence before interpreting a biological role.

## Study insights

See the [discovery guide](DISCOVERY.md#analyze-two-groups) for the HC3 group model, detection tests, partial rank associations, family enrichment, training folds and shuffle benchmark. The score analyses and neural views are exploratory. They do not reconstruct the saved ASCA+ model.

## References

- [SIRIUS 6 file formats and summary semantics](https://v6.docs.sirius-ms.io/io/)
- [Dührkop et al. · CANOPUS, Nature Biotechnology](https://doi.org/10.1038/s41587-020-0740-8)
- [Kim et al. · NPClassifier, Journal of Natural Products](https://doi.org/10.1021/acs.jnatprod.1c00399)
- [Djoumbou Feunang et al. · ClassyFire](https://doi.org/10.1186/s13321-016-0174-y)
- [Thiel et al. · ASCA+ for unbalanced designs](https://doi.org/10.1002/cem.2895)
- [Winkler et al. · Permutation inference for the general linear model](https://doi.org/10.1016/j.neuroimage.2014.01.060)
- [Sumner et al. · Minimum reporting standards for chemical analysis](https://doi.org/10.1007/s11306-007-0082-2)
- [PubChem PUG REST](https://pubchem.ncbi.nlm.nih.gov/docs/pug-rest) · [KEGG REST](https://www.kegg.jp/kegg/rest/keggapi.html) · [GNPS NPClassifier](https://npclassifier.gnps2.org/)


### Open-world odds

[How the workflow decides](AUTO_MATCH.md#open-world-odds) and [how it was tested](ANNOTATION_VALIDATION.md#open-world-odds). The design builds on published ideas.

- Spectral entropy similarity compares spectra. [Li et al. · Nature Methods](https://doi.org/10.1038/s41592-021-01331-z)
- Breaking the bonds of a candidate explains fragments without a reference. [Ruttkies et al. · MetFrag, Journal of Cheminformatics](https://doi.org/10.1186/s13321-016-0115-9)
- A trained score separates correct from incorrect best hits. [Hoffmann et al. · COSMIC, Nature Biotechnology](https://doi.org/10.1038/s41587-021-01045-9)
- Error rates of spectral matches need their own estimate. [Scheubert et al. · Passatutto, Nature Communications](https://doi.org/10.1038/s41467-017-01318-5)
- Wrong answers planted on purpose test whether a stated error rate is true. [Wen et al. · Nature Methods](https://doi.org/10.1038/s41592-025-02719-x)

METIR's networks and decision trees were trained from scratch. [Origin of the training spectra](../metir/data/OPEN_WORLD_NOTICE.txt).

## Saved ASCA+ evidence

The Evidence view reads saved notebook effect tables, including permutation BH and injection-order sensitivity, without running code. A full export uses `Contrasts_all_features`, optional `Effects_summary`, `E1_*` etc., `Heatmap_feature_selection` and `Interaction_profile_candidates`. A full contrast CSV can supply comparison estimates alone. Choose one full export per polarity. Use matching files. The schema follows the export code and was tested with synthetic workbooks.

Rows keyed by source contrast and feature ID are counted once. Conflicting duplicates stop the import. Stable rows require BH below 0.05 in both fits and the same nonzero direction. Descriptive contrasts and unavailable sensitivity estimates receive separate labels. BH values are supplied per contrast. No additional study-wide correction is implied. Figure IDs exports workbook selections and reconstructs top loadings, effect sums of squares, partial R², volcano and concordance labels from the available columns. Ties, rounded exports and changed plotting settings can change these lists. Verify against original plots. The interactive ASCA+ refit supports a simpler design. Use the saved model for nested or more complex designs.

Ion links use candidate mass differences within 5 ppm of the predicted singly charged target and 0.08 min per pair. Shared positive areas give descriptive Spearman correlations with at least six pairs. Series of three or more ions may be connected by one or two ethylene oxide steps. Retention and m/z alone cannot distinguish contamination, homologues, biological origin or false matches.
