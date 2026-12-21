# Auto-match in METIR

Use **Search → Auto-match** for the measured ions in the active polarity. For a fitted study use **ASCA+ → Match significant** to search only the discoveries for the selected effect. The app preserves row IDs, measurements, imported rankings and fitted models. Each run replaces the current review table for that polarity. Desktop project history keeps earlier revisions. A portable project holds the latest review table and the per-feature assignments.

## Review a molecule

1. Choose **ASCA+ → Review all** for a fitted or imported effect. To start without a model, use **Search → Review all**. Either action searches the active polarity, including held features and rows with missing m/z, while keeping existing pins, provisional labels and explicit unpins. A missing m/z has no mass candidates. **Match significant** still searches only the passing set. Its **Review all** button shows how many additional features are near the cutoff.
2. Open **Overview**. The denominator is all features scanned in this run. A feature with 20 isomers counts once in the grade chart. Each database that supplied a candidate gets one count for that feature, so source percentages can overlap. A distinct full key describes a candidate structure. The number of keys cannot tell you how many molecules are present.
3. Click a grade or decision to open that list. You can also search by family, alias, formula, database ID, full key or an exact row such as `#42`. **Review** opens the selected feature from **Molecules** or a scanned row in **Explore**. **Unmatched** includes missing precursors and empty mass windows.
4. Choose **Ranked candidates** to inspect any rank. The comparison list also shows the leading four. Select **Enlarge structure** to inspect the drawing, SMILES and full key. Families and roles come from available library records. A curated METIR note requires an exact full key. A CANOPUS prediction describes the ion. If there is no family record, the panel says so. For saved runs from older versions, rerun **Review all** to populate these descriptions.
5. Check **Why it falls short** and **Next check**. Advice follows the recorded evidence. For instance, investigate a possible isotope parent before naming a second compound. Compare standards if two candidates share connectivity. Use **?** beside any check to see its scoring rule.
6. **Pin manually** or **Replace pin** records your chosen hypothesis even at low confidence. **Keep manually** protects an auto-pin. **Remove pin** locks the feature against automatic assignment until **Allow auto-pin**. The list and overview use the pinned candidate’s grade if it occurs in this run, otherwise the leader’s grade. A pin outside this result is labelled separately. The underlying score, ranking and q values stay unchanged.
7. Save **Evidence CSV** for all candidates, including the selected comparison, threshold, q flag, confidence, family, roles, review advice, decision and `is_pinned_candidate`. Unmatched ions get one row. An ion outside the selected ASCA+ screen has no candidate grade. Filtering the display leaves this export complete.

![Reviewing a synthetic caffeine match and an unresolved tryptophan candidate](../metir/static/guide-matching.gif)

### How to read the flags

| Flag | Interpretation |
| --- | --- |
| **Good** | The leader passes the existing automatic identity checks under the recorded settings. This can happen in review-only mode. Validate before reporting. |
| **Average** | At least 45 points and support from MS², MS2Query, MIST, retention, SIRIUS, isotope or adduct evidence. No conflicting check or isotope-child warning. At least one condition for Good is missing. |
| **Poor** | Remaining candidates and unmatched features. Mass and biological context alone cannot qualify a candidate for Average. |
| **Near significance** | A valid feature q just outside the significance cutoff. This separate flag can accompany any grade. It never increases the score or qualifies an ion for the significant-only search. |

In **Settings**, **Near q · % above cutoff** defaults to 20. At the ASCA+ cutoff of 0.05, q = 0.05 passes, q = 0.055 and q = 0.06 are near, and q = 0.061 is outside the window. Set 0 to disable the window and rerun. Missing or invalid tests stay unflagged. Use these prompts to check sample spread, outliers, replication and the study design. Do not count near misses as discoveries.

Outside ASCA+, the comparison selector uses available imported feature tests or the current **Statistics** contrast. The latter follows that page’s strict q < 0.05 rule, so q = 0.05 is near when the window is enabled. Switching the comparison changes the displayed flags and export only. The grades are review heuristics. They do not estimate the probability of a correct identification.

## First use

On the first run in a real desktop project, METIR downloads missing enabled libraries. Open **Settings** to turn this off before running, or select only the sources you want. The demo and hosted preview skip automatic downloads. Matching and indexing in the desktop app send no study data to database providers. Online lookups and external links are separate, explicit actions.

| Source | What METIR uses |
| --- | --- |
| [ChEBI](https://www.ebi.ac.uk/chebi/) | Bundled release 258, 33,352 curated neutral records. The [attribution](../metir/data/NOTICE.txt) covers the structure subset and 4,505 accession links to HMDB. |
| [GNPS](https://library.gnps2.org/libraries) | The search index contains 9,656 compatible spectra (25.4 MB compressed). Fallback uses the GNPS-LIBRARY MGF from the publisher or a verified backup. METIR scores a spectrum when the measured ion is explicitly linked and the precursor and ion form are compatible. |
| [HMDB 5.0](https://hmdb.ca/downloads) | The search index contains 206,021 metabolites (14.7 MB compressed). Fallback uses the verified All Metabolites ZIP from Drive or the publisher. Commercial use requires permission under [HMDB terms](https://hmdb.ca/about). Credit Wishart et al., [HMDB 5.0](https://doi.org/10.1093/nar/gkab1062), [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/). The local index retains selected fields and checks structure consistency. |
| [Rat serum](https://www.ebi.ac.uk/metabolights/MTBLS13869) and [rat plasma](https://www.ebi.ac.uk/metabolights/MTBLS12949) | 371 serum annotations with a reported full structure key. The 88 plasma links are indirect, using a unique ChEBI cross-reference, compatible ion mass and stereochemistry filter. |
| [Mouse plasma](https://doi.org/10.3390/metabo9050101) | 505 annotations with a reported full key from Metabolomics Workbench ST001154. The three rodent datasets together cover 899 distinct keys. See [methods and attribution](../metir/data/RODENT_NOTICE.txt) for exclusions and reproduction. |

METIR installs enabled HMDB and GNPS indexes once under `~/.metir/match-libraries`. First use checks the sizes and SHA-256 digests of the compressed and expanded [reference copies](https://drive.google.com/drive/folders/1LockRNohtcdm29wR68Au63QKfKiqYLEo), then verifies SQLite integrity. A missing or damaged bundled table can be restored from a separate 2.6 MB archive in the same folder. Recovery writes to `~/.metir/reference` and leaves the application files intact. If an index is unavailable, the original files together total about 1.3 GB and may take several minutes to process.

**Run details** shows the actual sources, counts, checksums and settings used for the last run. If downloads fail, a warning names unavailable sources and matching continues with available evidence. Automatic setup preserves custom indexes. Manual replacement changes future runs for all local studies. Cancelling preserves the previous version. For manual import use a GNPS reference MGF or HMDB XML, a ZIP containing one XML, or a CSV/TSV with accession, name, formula, monoisotopic_mass, inchikey, and optional neutral smiles, status and biospecimen_locations. A full key or a verifiable neutral structure is required.

## Link measured spectra

The desktop **SIRIUS** page handles both embedded MZmine results and existing alignments. Use **Link RAW or mzML** to attach observed fragments to the original rows of a CSV. With the default settings a scan needs compatible polarity, charge and isolation, a unique precursor within 10 ppm and 0.1 min, and positive peak area in its injection when area columns exist. The most intense usable product spectrum represents the row. The original measurements stay unchanged. Known ambiguous assignments are excluded. The scan time, injection, precursor error and acquisition digest stay in the local project. No raw file is sent to a remote server.

Alternatively, **Attach MGF** joins measured spectra by `FEATURE_ID`, polarity and `PEPMASS`. A CSV containing areas cannot supply fragments by itself. Use **Check coverage** to count compatible rows. A scan can have no exact-key GNPS reference even with adequate measured fragments. Inspect the MS² explanation for the selected candidate.

## Run spectral models locally

On the desktop choose a polarity, then install each desired model in **SIRIUS**. Installation downloads pinned public artifacts under `~/.metir/tools`. Large model downloads require a separate action. The database download setting concerns GNPS and HMDB. Once installed, models use local inputs and do not require a SIRIUS account. The application caches recent scores in memory by spectrum, polarity, release and model inputs. A change to an evidence cutoff can reuse those scores.

* [MS2Query 1.5.4](https://github.com/iomega/ms2query) uses the official [positive](https://zenodo.org/records/13348638) or [negative](https://zenodo.org/records/13348683) model files. Allow about 3.12 GB for POS or 1.29 GB for NEG, plus the shared Python environment. Enabled by default when installed, it retrieves three distinct neighbors per measured spectrum. Choose 1 to 10 in **Settings → Evidence steps and tolerances**. Check **MS2Query neighbors** in Search and download **Neighbors CSV** to examine even those outside the precursor window. Only compatible structures contribute to ranking.
* [Coley group MIST](https://github.com/coleygroup/MIST) is optional and off by default. Its [pretrained CANOPUS checkpoint](https://doi.org/10.5281/zenodo.24964821) runs locally on CPU. The installer targets x86-64 Windows and Linux source installations with Python 3.11 to 3.13. Allow about 480 MB of downloads. Enable **MIST** in POS for positive singly charged precursors. METIR checks neutral structures, assigns fragment formulas under each supported ion hypothesis, predicts fingerprint probabilities and measures cosine against a 4,096-bit radius-2 Morgan fingerprint without chirality. The default 20 ppm fragment window and three assigned product formulas can be changed along with the instrument profile. Missing structures, unsupported forms, precursor mismatches or too few assigned fragments leave no score. The comparison cannot establish stereochemistry. See [Goldman and colleagues](https://doi.org/10.1038/s42256-023-00708-3) for the original approach.

Choose **Match MS² locally** or **Search → Auto-match**. For a smaller scope, **ASCA+ → Match significant** runs the enabled models on the selected effect's feature-wise discoveries. **MS2Query support** and **MIST support** show the first candidate with credited points per feature and its actual rank. Switch to **All ions** for the overall leaders. **Run details** lists model versions, coverage, skips and settings. The score columns in **Evidence CSV** distinguish raw similarity from awarded points.

## Launch SIRIUS

Use the desktop installer for SIRIUS 6, or point `METIR_SIRIUS` to a locally installed CLI executable. Use **SIRIUS account** for sign-in and **Check login** for status. Check the [account and license](https://v6.docs.sirius-ms.io/account-and-license/) and applicable terms. A subscription shown on a website does not sign in the local client.

Choose the instrument and analysis. **Run SIRIUS + match** starts the [CLI](https://v6.docs.sirius-ms.io/cli/) with selected measured spectra and private numeric IDs, then reads the summary tables back into the study and reranks candidates. The temporary workspace is discarded. Results retain the input digest, version, settings, counts and mapping to original IDs. Formulas can help rank compositions. For structure or class prediction, each online run needs explicit permission to share the selected spectra with SIRIUS services. No sample names, peak-area matrix or study identifiers are included in the exported MGF. The vendor client can perform account and license checks even for formulas. Use local matching without SIRIUS when working offline.

## Review human database candidates

The HMDB mass search runs for **every species** when enabled. No ChEBI or rodent record is required. Set **HMDB bonus** to zero to keep the candidates without adding points. Uncheck HMDB to exclude its candidates and bonus. The species setting changes how rodent evidence is weighted.

In Search, select **HMDB** above the results. The count covers distinct features with at least one candidate from the installed HMDB index. ChEBI cross-references alone do not count. The filter opens the highest-ranked HMDB candidate for each feature while keeping all alternatives in **Ranked candidates**. Check the score breakdown and the right panel before pinning. An entry in a human database cannot establish that the compound was measured in this animal.

## Set up the experiment

Choose **Settings**, the study species and specimen, for example **Rat** and **plasma**. Select the adducts you expect, then adjust the thresholds or use a preset.

| Preset | Pin score | Minimum lead | Feature BH q | ppm | MS² cosine | Fragments |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Strict | 90 | 15 | 0.01 | 3 | 0.90 | 6 |
| Balanced (default) | 75 | 10 | 0.05 | 5 | 0.80 | 3 |
| Exploratory | 65 | 5 | 0.10 | 10 | 0.70 | 3 |

Choose thresholds before examining biological differences. Presets change only the six values above. **Save settings** stores them by polarity. Run again to apply changes. Settings include the blank and QC limits, minimum ion correlation, coelution window, fragment mass tolerance, LC method, standard RT tolerance and independent weights for human and rodent evidence.

1. **Import** SIRIUS candidates and CANOPUS or compatible spectral results by feature ID. For GNPS results map the alignment ID to `feature_id` or `mappingFeatureId` explicitly. Include full InChIKey or neutral SMILES, adduct, cosine or MQScore, matchedPeaks or sharedPeaks, SpectrumID and analogHit when applicable. A scan number can refer to an acquisition rather than the aligned feature.
2. **Study evidence** accepts measured MGF with FEATURE_ID and PEPMASS, an annotated MSP library, and standards or matrix records in CSV/TSV. A standard needs a full InChIKey, chebi_id or neutral SMILES, rt_min, and authentic=yes for authentic credit. Add method to distinguish gradients. Use database, matrix and evidence for documented detections. Save these files with the project only if appropriate. Limits are 4 MiB for standards and 16 MiB per spectra attachment.
3. **Run** and filter by name, formula, database accession, full InChIKey or exact `#ID`. Select an alternative to inspect the structure, ion form and per-criterion points. **Evidence CSV** includes all candidates, decisions, original IDs, feature tests and unmatched rows. The desktop uses an overall 128 MiB JSON request budget. Use a smaller scope for very large studies.
4. **Pin manually**, replace a pin or remove it. Manual decisions survive reruns. After removing a pin, **Allow auto-pin** releases the lock for subsequent runs. Review-only mode preserves existing assignments. Review flags Hold and Exclude block automatic assignment. Changing processing or metadata clears affected automatic results. Matching one scope leaves assignments outside it alone.

## How to read confidence

Scores are review heuristics. They have no calibrated probability or false identification rate. Different structures can share mass, formula, retention time and fragments. Use standards before reporting an identification. See the [Metabolomics Standards Initiative recommendations](https://pmc.ncbi.nlm.nih.gov/articles/PMC3772505/).

| Evidence | Maximum points | Interpretation |
| --- | ---: | --- |
| Mass | 22 | Within the allowed window, credit decreases linearly from 22 at zero error to 13.2 at its boundary. |
| Formula | 6 | Check neutral monoisotopic mass, unsaturation and broad elemental ratios. **Predict formula** is a limited CHNOPS search, independent of naming. |
| Isotopes and ion partners | 10 + 8 | Compare correlated M+1/M+2 signals with a theoretical envelope. Look for coeluting adducts using peak shape or area profiles. A suspected isotope child blocks auto-pinning. |
| Sample quality | 4 | Two points per available passing criterion. Default mean sample/blank ≥ 3 and reference QC RSD ≤ 30%. Missing values earn zero. You can require both checks. |
| SIRIUS and MS² | 14 + 40 | Use compatible reported ranks and identity agreement. A SIRIUS formula alone can add 1.68 points. Exact spectral credit requires sufficient cosine and matched fragments. Local scoring uses square-root intensities, one-to-one fragment matching and excludes the precursor. |
| MS2Query | 24 by default | Multiply the configured weight by the similarity for a compatible full structure key and ion form at or above 0.70. Check the measured and theoretical precursors. Below-threshold and analog hits receive zero. |
| MIST | 8 by default when enabled | Multiply the configured weight by fingerprint cosine at or above 0.80. This threshold is an adjustable review heuristic. |
| Retention | 25 | Same-method authentic standards get the strongest credit. Unverified RT and a validated local logP trend get at most one quarter of this weight. |
| Human and rodent references | 4 + 6 by default | A ChEBI-to-HMDB link receives half the HMDB weight, a matching HMDB key three quarters, and an entry with specimen information the full weight. A rodent record receives half across species, three quarters within species, or full weight in the same species and specimen. Indirect rodent links earn half of that amount. Each database family contributes at most once. |
| Study matrix record | 2 | Requires a documented detection and matching matrix. HMDB credit is counted once. A human record cannot establish a rat measurement. |

Missing or disabled evidence contributes zero. Conflicting formulas, isotope patterns, quality failures and authentic RT conflicts subtract 18, 12, 12 and 18 points respectively and block auto-pinning. The total is clipped to 0–100. METIR compares distinct full-key and ion-form candidates. Automatic assignment requires the score and lead thresholds, plausible formula, no blocking conflicts and either an eligible MS² match or an authentic RT match corroborated by ions, isotopes or a leading full-key SIRIUS result. Unresolved stereoisomers remain in review.

All four spectral methods may draw from one scan. Positive points share a maximum of 44, allocated to verified MS² first, then MS2Query, SIRIUS and MIST. Their raw scores are preserved even when the remaining budget is zero. Neither model by itself meets the independent evidence requirement for automatic pinning.

A **?** before a molecule means a provisional leading hypothesis. You can turn these labels off. They never establish a pathway identity. Pins take precedence over imported candidate names, followed by provisional labels and then the original ID. Existing figures captured from notebooks or saved to a figure board are snapshots.

## ASCA+ selection

The whole-profile q value and the contribution bars answer different questions from the feature test. **Match significant** computes a separate partial F for each retained response using the fitted design, covariates, permutation blocks, request count and seed. Reduced-model residuals are permuted using Freedman-Lane. Features with no estimable residual variance are never selected and enter multiplicity correction as p = 1. Benjamini-Hochberg adjustment is within the selected effect. Testing multiple effects adds multiplicity beyond this screen. Permutation tests require exchangeability under the permitted shuffles. Verify the randomization and fit more permutations if p-value resolution is limiting.

For imported results, use explicitly feature-wise `feature_q`, `feature_bh_q`, `feature_qvalue` or a workbook exploratory feature BH column. Verify the source model, scope and correction first. No eligible rows means no database search. The **All**, **Significant** and **Named** filters change the visible contributors without refitting. Feature names update in live views and exports while the identifiers and measurements remain intact.

## Reproduce the checks

```powershell
python -m pytest tests -q
python tools/check_automatch.py
python tools/check_match_review.py
python tools/check_sirius.py
python tools/check_sirius.py --models  # requires installed MS2Query POS and MIST
python tools/check_feature_labels.py
python tools/benchmark_matching.py --project path/to/your.metir --factors group sex --term group
python tools/benchmark_matching.py --plot-only
```

The timing script uses local indexes, never downloads sources and reads a copy of the input. The plot step needs Matplotlib. The previous ChEBI-only mass scan provides a retrieval baseline. Its workload differs from ranking all structures or screening an effect.
