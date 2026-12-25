# Auto-match in METIR

Use **Search → Auto-match** for the measured ions in the active polarity. For a fitted study use **ASCA+ → Match significant** to search only the discoveries for the selected effect. The app preserves row IDs, measurements, imported rankings and fitted models. Each run replaces the current review table for that polarity. Desktop project history keeps earlier revisions. A portable project holds the latest review table and the per-feature assignments.

## Pinning options

Open **Search → Settings → Pinning options**, enable automatic pins and choose a policy. Save settings, then run **Auto-match** or **ASCA+ → Match significant**. Each polarity remembers its own choice. **Open-world odds** keeps a separate policy, which starts at **MS² supported**. **Review all** preserves existing assignments. Manual pins, explicit unpins and imported choices stay protected on reruns.

| Policy | What appears in live plots |
|---|---|
| **Strong only** (default) | Pin the leading candidate only if it earns Good and passes every check in the selected workflow. Existing projects keep this behavior. |
| **MS² supported** | Also pin a shared name such as phenylalanine when stereochemistry is the only unresolved issue. The pin carries no exact structure key or database accession. |
| **Ambiguous review** | Keep both types of pins and display competing alternatives as **? A / B**. These alternatives remain unpinned. A count in parentheses indicates more names. |

Both additions require verified local experimental MS² for the leader, adequate score, corroboration and passing quality checks. A shared pin also requires a database record without specified stereochemistry, identical molecular graphs after removing stereochemistry, the same formula and adduct, and adequate separation from rivals. A failed margin can lead to a review label only. Select **Shared MS² pin** or **Ambiguous review** in the results filter to inspect them. **Pin selected leads** manually assigns the listed rank 1 structures.

The policy leaves scores, confidence grades and evidence levels unchanged. A shared name cannot establish an exact identity for pathway or cross-polarity analysis. **Show ? provisional single leads** controls separate single-candidate previews where the workflow permits them. The run report counts qualifying labels before protected decisions are applied. The results overview shows current assignments.

## Evidence tiers

Select **Search → Settings → Identification workflow → Evidence tiers**. Save settings, then choose **Auto-match**, **Review all** to preserve existing assignments or **ASCA+ → Match significant**. The app remembers the workflow for each polarity. Use this method when you want to distinguish what the measurements establish about a feature from the relative ranking of database candidates.

The design draws on [Heisel et al.](https://pmc.ncbi.nlm.nih.gov/articles/PMC10761411/) for local standards, fragment spectra and ion relationships, [Ivanisevic et al.](https://pmc.ncbi.nlm.nih.gov/articles/PMC4931850/) for retention and fragment comparisons and [Krupska et al.](https://pmc.ncbi.nlm.nih.gov/articles/PMC7932963/) for pooled QC detection and reference measurements. The ranking rules and adjustable thresholds below are METIR choices. Validate them with independent standards for your LC method and matrix. They do not estimate identification FDR.

### How the decision works

1. **Check the measured ion.** Search the same local mass indexes as Combined. By default flag median biological area / median procedural blank area below 5, pooled QC RSD above 30% or positive detections in 75% or fewer of the labelled pooled reference QCs. Missing QC injections count as undetected. A zero median blank leaves the ratio unavailable. A failed check blocks automatic assignment. Choose **Require both blank and QC data** to block an unavailable ratio or RSD too. The ratio and detection settings are specific to Evidence tiers.
2. **Compare experimental spectra.** Use the compatible measured scan and an experimental reference for the ion form. Pair products one-to-one within ±0.02 Da by default. Require cosine ≥ 0.80, at least three paired products and ≥ 50% explained query intensity. This last quantity is the sum of the paired query intensities divided by all usable product intensity after excluding the precursor, including intensity omitted from peak pairing by the 256-peak limit. Classic's coverage and combined thresholds still apply to the separate predicted lipid screen. Imported summary scores never replace measured peak pairs.
3. **Order the candidates.** Conflict-free paired standards have first priority, followed by conflict-free experimental matches and then other candidates. Within each tier sort by points, absolute ppm error, full key and ion form. Database occurrence and model evidence still contribute to points. A higher total cannot displace a higher experimental tier. Compare the score margin only against a runner-up in the same tier. Across all verified spectra require a positive cosine lead of at least 0.05 over the strongest competitor, excluding an alternative contradicted by authentic RT. A tie always blocks. A single reference offers no demonstrated separation. Evaluate every candidate before shortening the review list.
4. **Corroborate.** A Good leader needs a local experimental match plus authentic same-method RT, isotope support, a coeluting adduct, separated MIST or compatible full-key MS2Query support. Evidence tiers allows the ion or RT route when a positive MIST comparison is unavailable or weak. A MIST score alone cannot identify a molecule. MIST, MS2Query and SIRIUS can share the same query spectrum and are dependent. The shared spectral budget remains 44 points. The existing score floor (75), within-tier margin (10), conflicts, formula check, isotope-child exclusion and same-connectivity ambiguity rule remain active. Single-candidate previews are off in this workflow. **Ambiguous review** can show competing names together.

### How to pair a standard

Set **LC method** under **Evidence steps and tolerances**. Under **Study evidence** attach the measured feature spectra or link raw scans. Use **Standards CSV template** with a full InChIKey or resolvable neutral structure, `rt_min`, `authentic=yes`, `method` and `standard_id`. Supply a reference MSP for the same key with the expected precursor and ion form, `SpectrumType: experimental` or `SpectrumType: measured`, `Method` and `StandardID`. The method must match the setting. The standard identifier must agree exactly with the corresponding RT record. The measured RT must pass the tolerance, initially ±0.2 min. An unlabelled method cannot supply authentic RT evidence here. Check the original chromatograms, co-isolation, collision conditions and separation of relevant isomers before reporting confirmation.

### What to report

| Run level | Interpretation |
|---|---|
| Standard supported | A qualifying leader matches paired RT and experimental MS² for the same standard. Confirm isomer selectivity in the laboratory. |
| Putative structure | A qualifying experimental leader has corroboration without a qualifying paired standard. |
| Unresolved | The leader has verified MS² or authentic RT but falls short of a structure decision. Review rival spectra and quality flags. |
| Putative class | A passing predicted lipid hit has diagnostic marker evidence for a single reported class, without an accepted structure or unresolved experimental lead. Truncated sets of passing hits cannot establish this level. |
| Unknown | Evidence remains insufficient or unsuitable for these claims. The candidate list, supported formula and predictions remain available where present. |

Use the count buttons to filter levels. **Features CSV** covers all searched ions. Join it to **Evidence CSV** on `feature_key` for retained candidates, spectral rivals and RT deviations. `neutral_group` joins reciprocal, coeluting adduct partners with the same eligible full key within a polarity. All other ions keep separate keys. This conservative grouping does not remove all duplicates. Count distinct molecules separately when assessing pathways. A supported formula requires a unique composition among candidates with plausible formula, isotope and adduct support. CANOPUS predictions stay separate. Grade, feature q, automatic level and editable pin answer different questions.

For a reproducible offline comparison on the example POS study, run `tools/Benchmark evidence tiers.cmd`. It uses the project and installed model releases, reuses validated results and writes under `outputs/Brain/benchmark`. With the original injections available the repeat check fixes the GNPS accession and tests the common cosine and fragment criteria on a separate injection. This measures spectral repeatability. Assess accuracy separately via **Methods & validation → Validate on blinded standards**.

## Open-world odds

Select **Search → Settings → Identification workflow → Open-world odds**. Save the settings, then choose **Auto-match**. Every ion needs a linked MS² spectrum. The workflow runs offline and doesn't use MIST, MS2Query or SIRIUS.

![Choose Open-world odds, run Auto-match and compare a pinned name, a name with an open isomer and an ion that stays unpinned](../metir/static/guide-odds.gif)

The other workflows add points. This one answers a single question. **How likely is it that the first candidate is right?** "None of these" is always a possible answer, because the true compound may be missing from every database.

1. **Compare with measured references.** The spectrum is compared with every reference spectrum of each candidate, including blends of several collision energies. Fragments match within 0.01 Da or 15 ppm.
2. **Cut with virtual scissors.** METIR removes one or two atoms from each candidate and keeps the pieces. A piece counts when its formula explains a measured fragment. Two small neural networks score how plausible the cuts are. This also works for a compound that nobody has measured yet. Structures above 64 heavy atoms aren't cut.
3. **Judge the evidence.** Decision trees combine both clues with the HMDB status, the mass error and the number of untested look-alikes. A second set of trees states the confidence in the leader.
4. **Share 100%.** The leader keeps its confidence. The rivals and "none of these" share the rest.

A leader is pinned when its confidence reaches **Min confidence**, at least one fragment supports its structure, the formula is plausible and no isotope, adduct, quality or retention check conflicts.

| Preset | Min confidence | Mass tolerance | ASCA+ feature q | Use |
|---|---:|---:|---:|---|
| Strict | 95% | 3 ppm | 0.01 | Few pins with very few errors |
| Balanced (default) | 85% | 5 ppm | 0.05 | Everyday annotation |
| Exploratory | 75% | 10 ppm | 0.10 | More leads for manual review |

**What a pin means.** The odds describe how the atoms are connected. They can't separate stereoisomers or tautomers that differ only in hydrogens on heteroatoms. When several remain, METIR pins a shared name marked "(isomer not resolved)" or "(tautomer not resolved)" and gives no exact structure key. When the databases hold a single stereoisomer, its stereochemistry comes from the database and wasn't measured. A pin remains a putative annotation, level 2 or 3 of the [Metabolomics Standards Initiative](https://doi.org/10.1007/s11306-007-0082-2). Confirm important results with an authentic standard.

**When the confidence is too high.** It was calibrated on public spectra of pure compounds. Two thirds of the training lists lacked the true structure. Mixed spectra, very low signals and samples with many unknown compounds can give more errors than stated. Raise the minimum confidence for such studies. The calibration is also an average over laboratories and ion forms. With whole laboratories left out of the training, the share of correct leaders ranged from 10 points below to 5 points above the stated confidence. Ammonium adducts and rare compounds were right less often than stated. In the [final test](ANNOTATION_VALIDATION.md#is-the-stated-confidence-true), pins with the extended library stated 93% and 90% were right.

### Extended MS² library

Open **Search → Settings → Reference libraries** and choose **Download GNPS2 collections**. METIR downloads 22 public collections (about 2.3 GB, once), checks every record and keeps about 570,000 spectra of 42,000 structures in 280 MB. This took six minutes on a fast connection. In the [validation](ANNOTATION_VALIDATION.md#open-world-odds) the library doubled the correct pins (687 instead of 336) at the same precision. Only Open-world odds reads it. Each collection keeps its own licence. Check it before commercial use.

If a collection can't be reached, METIR indexes the others and names the missing ones. Download again later to complete the library. An update that would lose an installed collection is refused, and the installed library stays. Spectra recorded at unit mass resolution are skipped. To work without internet access, index your own MGF with the same button row.

### Columns in the evidence export

**Features CSV** adds `pin_score_type`, because a pin from this workflow stores a percentage and the others store points. **Evidence CSV** adds `min_confidence`, `odds_chance`, `odds_none_of_these`, `odds_reference_similarity`, `odds_reference_fragments`, `odds_reference_spectrum`, `odds_fragments_explained_by_pieces` and `odds_untested_similar_candidates`. **Not judged** marks an ion without a usable spectrum. Its reason states what is missing.

## Classic database workflow

Select **Search → Settings → Identification workflow → Classic database workflow**, save, then run **Auto-match** or **ASCA+ → Match significant**. Use **Review all** to leave existing pins intact. Settings apply to the active polarity. **Combined evidence** remains the default. Run details record the actual indexes and controls, including when a source was unavailable.

The design combines the precursor, fragment and standard comparison described by [Zhao et al. (2019), Methods](https://pmc.ncbi.nlm.nih.gov/articles/PMC6527582/) with ideas from [MS-DIAL lipid annotation](https://doi.org/10.1038/s41587-020-0531-2) and its [scoring implementation](https://github.com/systemsomicslab/MsdialWorkbench/blob/master/src/Common/CommonStandard/Algorithm/Scoring/MsScanMatching.cs#L676-L683). METIR uses its own preprocessing, peak pairing, thresholds and confidence policy. The 20 to 45 V ramp in Zhao was an acquisition setting. METIR reads existing scans and cannot reproduce an acquisition. The [original mouse database](https://catalog.integbio.jp/dbcatalog/record/nbdc01546) is listed as suspended. The published rodent studies below are separate sources.

1. **Retrieve hypotheses.** Search enabled local structure sources within the selected adduct-specific ppm window. Merge only the same full InChIKey and ion form. Keep each contributing accession. A mass-only table gives a review list. Link measured fragments by feature ID or through the raw-file alignment for a decision.
2. **Compare fragments.** Select the highest total intensity compatible query scan. Remove precursor and higher masses, combine unresolved lines and retain up to 256 intense peaks per spectrum. Match product ions one-to-one within ±0.02 Da by default, preferring the largest intensity products. The ordinary cosine uses square-root intensity. Weighted cosine W uses √(intensity × m/z). Reverse cosine R omits unmatched query peaks. Coverage C is the fraction of prepared reference peaks matched.
3. **Apply the screen.** Default thresholds are cosine ≥ 0.80, at least three fragments, C ≥ 0.30 and (3W + 2R + C) / 6 ≥ 0.70. Adjust these in **Evidence steps and tolerances**. A passing local match earns up to 40 points times the combined similarity. Only the best qualifying reference counts across replicate spectra and libraries. Imported hit tables, predicted spectra and SIRIUS ranks cannot satisfy this check. Classic also suppresses provisional names without a passing match.
4. **Corroborate.** A verified local MS² match is mandatory. Compare the candidate with a same-method authentic RT standard where available. Without that support, apply the MIST and ion evidence requirements below. Classic enables MS2Query and MIST. For a measured positive ion, a missing or inadequate MIST comparison blocks the route without an authentic RT match. When MIST has no rival, or for negative ions, require an isotope, ion partner or compatible full-key MS2Query hit. Analogs earn no identity points. SIRIUS is excluded in Classic. Shared spectral credit stays capped at 44, and the score, conflict, quality, stereochemistry and lead rules still apply.
5. **Report uncertainty.** **Evidence CSV** lists the workflow, candidate grade, evidence basis, source IDs, numerical similarities, competitor margin and decision. The separate **Lipid CSV** reports up to five MS-DIAL leads per ion and the number passing across all compatible atlas entries. **MS-DIAL screen passed** selects features with at least one passing lipid lead, including features with no exact structure candidate. **Strong only** selects Good structure leaders. Neither grade nor similarity estimates an identification probability. Check thresholds against known controls before analyzing study outcomes.

### Additional reference files

| Library | Setup and interpretation |
| --- | --- |
| [LIPID MAPS Structure Database](https://lipidmaps.org/databases/lmsd/download) | The desktop retrieves the verified LMSD index (about 4 MB), falls back to the publisher ZIP, or accepts a local SDF or ZIP selected in Settings. METIR validates neutral SMILES, full key, formula and mass. Classifications and synonyms help review. Multiple database listings cannot resolve stereochemistry. The pinned release produced 48,373 records. Credit LIPID MAPS, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). |
| [Hiroshi Tsugawa, Lipidblast files](https://doi.org/10.5281/zenodo.10953284) | The MS-DIAL VS69 MSP files are indexed by precursor and ion form, with 553,939 POS and 792,757 NEG spectra accepted. The download targets the polarity being searched when scan data are supplied. Predicted spectra use the combined screen in either workflow. Implemented class markers include protonated phosphocholine products, phosphoethanolamine loss and selected negative PI, PS and PG ions. The marker must be present where a rule exists. Selected acyl ions or neutral losses flag possible chains. The library names may specify unobserved positions. Neither chain order nor exact structure is established, and atlas hits never earn pin points. This is a limited set of METIR checks. MS-DIAL has additional class and positional rules. [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). |
| [METLIN](https://metlin-nl.scripps.edu/content.php?pgcontent=mainPage) | Import an authorized local UTF-8 table with `METLIN_ID,Name,SMILES` or an MSP/MGF export with identifiers, structure, precursor, adduct and peak pairs. Only explicitly measured or experimental spectra qualify. Mark the reference with `SpectrumType: experimental` in MSP or `SpectrumType=experimental` in MGF when its provenance supports it. Predicted or unspecified references remain available for review. A new import replaces the previous METLIN index. No credentials, query uploads or bundled METLIN data are involved. |
| [HMDB experimental tandem MS](https://hmdb.ca/downloads) | Add the **experimental MS/MS XML ZIP** separately from the All Metabolites archive and enable HMDB. A direct structure accession links spectra. A polarity-only spectrum without adduct or usable precursor stays in review. Predicted XML records are excluded. |

Use experimental references for the separate **Study evidence → MSP** field. Classic requires an explicit `SpectrumType: experimental` or `SpectrumType: measured` header on those records too. Do not mark a predicted spectrum as measured. Automatic downloads verify publisher bytes and preserve existing indexes on failure. If a publisher changes its release, install the new file manually from Settings.

## Review a molecule

1. Choose **ASCA+ → Review all** for a fitted or imported effect. To start without a model, use **Search → Review all**. Either action searches the active polarity, including held features and rows with missing m/z, while keeping existing pins, provisional labels and explicit unpins. A missing m/z has no mass candidates. **Match significant** still searches only the passing set. Its **Review all** button shows how many additional features are near the cutoff.
2. Open **Overview**. The denominator is all features scanned in this run. A feature with 20 isomers counts once in the grade chart. Each database that supplied a candidate gets one count for that feature, so source percentages can overlap. A distinct full key describes a candidate structure. The number of keys cannot tell you how many molecules are present.
3. Click a grade or decision to open that list. You can also search by family, alias, formula, database ID, full key or an exact row such as `#42`. **Review** opens the selected feature from **Molecules** or a scanned row in **Explore**. **Unmatched** includes missing precursors and empty mass windows.
4. Choose **Ranked candidates** to inspect any rank. The comparison list also shows the leading four. Select **Enlarge structure** to inspect the drawing, SMILES and full key. Families and roles come from available library records. A curated METIR note requires an exact full key. A CANOPUS prediction describes the ion. If there is no family record, the panel says so. For saved runs from older versions, rerun **Review all** to populate these descriptions.
5. Check **Why it falls short** and **Next check**. Advice follows the recorded evidence. For instance, investigate a possible isotope parent before naming a second compound. Compare standards if two candidates share connectivity. Use **?** beside any check to see its scoring rule.
6. **Pin manually** or **Replace pin** records your chosen hypothesis even at low confidence. **Keep manually** protects an auto-pin. **Remove pin** locks the feature against automatic assignment until **Allow auto-pin**. The list and overview use the pinned candidate’s grade if it occurs in this run, otherwise the leader’s grade. A pin outside this result is labelled separately. The underlying score, ranking and q values stay unchanged.
7. **Strong only** and **Strong CSV** show and export just Good leaders, regardless of pin status. Normal searches open this view when there are qualifying leaders. **Review all** opens the full feature list. Save **Evidence CSV** for every retained candidate, including its original rank, candidate counts, comparison, flag, grade, evidence and pin status. Unmatched ions get one row. An ion outside the selected ASCA+ screen has no candidate grade.
8. **All Average** filters by rank 1, even when a different candidate is pinned. Tick individual rows or choose **Select all** across all filtered pages. Narrowing the search removes hidden selections. **Clear** deselects every page. **Pin selected leads** saves rank 1 for each selected feature as a manual pin in one revision, even if you are inspecting an alternative. Assigned, locked, held, excluded and unmatched features stay untouched. Confidence grades and q values remain unchanged.

Large searches continue in batches. Every hypothesis participates in the competition before alternative rows are trimmed. The project keeps between 2 and 2,000 leading ranks per feature (24,000 divided by the number of scanned features, rounded down and bounded by those limits). It also keeps the existing pin if found, a structure sharing the leader’s connectivity when present, and the highest-ranked HMDB, verified MS², MS2Query and MIST hits needed by the filters. Rank numbers may skip. The overview and exported denominators reflect every candidate scored. Search **Current ion** to retain more alternatives.

![Reviewing a synthetic caffeine match and an unresolved tryptophan candidate](../metir/static/guide-matching.gif)

### How to read the flags

| Flag | Interpretation |
| --- | --- |
| **Good** | A separated, putative leader passes the [experimental evidence rule](#what-qualifies-as-good). Review-only runs assign grades without changing pins. |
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

METIR installs enabled LIPID MAPS, MS-DIAL, HMDB and GNPS indexes once under `~/.metir/match-libraries`. First use checks the sizes and SHA-256 digests of the compressed and expanded [reference copies](https://drive.google.com/drive/folders/1LockRNohtcdm29wR68Au63QKfKiqYLEo), then verifies SQLite integrity. A missing or damaged bundled table can be restored from a separate 2.6 MB archive in the same folder. Recovery writes to `~/.metir/reference` and leaves the application files intact. If an index is unavailable, the original files together total about 1.3 GB and may take several minutes to process.

**Run details** shows the actual sources, counts, checksums and settings used for the last run. If downloads fail, a warning names unavailable sources and matching continues with available evidence. Automatic setup preserves custom indexes. Manual replacement changes future runs for all local studies. Cancelling preserves the previous version. For manual import use a GNPS reference MGF or HMDB XML, a ZIP containing one XML, or a CSV/TSV with accession, name, formula, monoisotopic_mass, inchikey, and optional neutral smiles, status and biospecimen_locations. A full key or a verifiable neutral structure is required.

## Link measured spectra

The desktop **SIRIUS** page handles both embedded MZmine results and existing alignments. Use **Link RAW or mzML** to attach observed fragments to the original rows of a CSV. With the default settings a scan needs compatible polarity, charge and isolation, a unique precursor within 10 ppm and 0.1 min, and positive peak area in its injection when area columns exist. The most intense usable product spectrum represents the row. The original measurements stay unchanged. Known ambiguous assignments are excluded. The scan time, injection, precursor error and acquisition digest stay in the local project. No raw file is sent to a remote server.

Alternatively, **Attach MGF** joins measured spectra by `FEATURE_ID`, polarity and `PEPMASS`. A CSV containing areas cannot supply fragments by itself. Use **Check coverage** to count compatible rows. A scan can have no exact-key GNPS reference even with adequate measured fragments. Inspect the MS² explanation for the selected candidate.

## Run spectral models locally

On the desktop, Auto-match runs MIST automatically when the search includes a compatible measured positive spectrum and a candidate structure. With automatic downloads enabled, first use installs the pinned public artifacts under `~/.metir/tools`. You can also install ahead of time in **SIRIUS & MS²**. Disabling downloads keeps local scoring active. There is no MIST installation during RAW processing. MS2Query still needs one installation per polarity. Neither model needs a SIRIUS account. Recent results are cached in memory by spectrum, polarity, release and model inputs. Changing a score threshold can reuse those results.

* [MS2Query 1.5.4](https://github.com/iomega/ms2query) uses the official [positive](https://zenodo.org/records/13348638) or [negative](https://zenodo.org/records/13348683) model files. Allow about 3.12 GB for POS or 1.29 GB for NEG, plus the shared Python environment. Enabled by default when installed, it retrieves three distinct neighbors per measured spectrum. Choose 1 to 10 in **Settings → Evidence steps and tolerances**. Check **MS2Query neighbors** in Search and download **Neighbors CSV** to examine even those outside the precursor window. Only compatible structures contribute to ranking.
* [Coley group MIST](https://github.com/coleygroup/MIST) uses a [pretrained CANOPUS checkpoint](https://doi.org/10.5281/zenodo.24964821) locally on CPU. The installer targets x86-64 Windows and Linux source installations with Python 3.11 to 3.13. Allow about 480 MB of downloads. For singly charged positive ions METIR checks neutral structures, assigns fragment formulas under each supported ion hypothesis, predicts fingerprint probabilities and measures cosine against a 4,096-bit radius-2 Morgan fingerprint without chirality. The default 20 ppm fragment window and three assigned product formulas can be changed along with the instrument profile. Missing structures, unsupported forms, precursor mismatches or too few assigned fragments leave no score. The comparison cannot establish stereochemistry. See [Goldman and colleagues](https://doi.org/10.1038/s42256-023-00708-3) for the original approach.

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

Choose thresholds before examining biological differences. Presets change only the six values above. With Open-world odds they set the minimum confidence, mass tolerance and feature q instead. **Save settings** stores them by polarity. Run again to apply changes. Settings include the blank and QC limits, minimum ion correlation, coelution window, fragment mass tolerance, LC method, standard RT tolerance and independent weights for human and rodent evidence.

1. **Import** SIRIUS candidates and CANOPUS or compatible spectral results by feature ID. For GNPS results map the alignment ID to `feature_id` or `mappingFeatureId` explicitly. Include full InChIKey or neutral SMILES, adduct, cosine or MQScore, matchedPeaks or sharedPeaks, SpectrumID and analogHit when applicable. A scan number can refer to an acquisition rather than the aligned feature.
2. **Study evidence** accepts measured MGF with FEATURE_ID and PEPMASS, an annotated MSP library, and standards or matrix records in CSV/TSV. A standard needs a full InChIKey, chebi_id or neutral SMILES, rt_min, and authentic=yes for authentic credit. Add method to distinguish gradients. Use database, matrix and evidence for documented detections. Save these files with the project only if appropriate. Limits are 4 MiB for standards and 16 MiB per spectra attachment.
3. **Run** and filter by name, formula, database accession, full InChIKey or exact `#ID`. Select an alternative to inspect the structure, ion form and per-criterion points. **Evidence CSV** includes all candidates, decisions, original IDs, feature tests and unmatched rows. The desktop uses an overall 128 MiB JSON request budget. Use a smaller scope for very large studies.
4. **Pin manually**, replace a pin or remove it. Manual decisions survive reruns. After removing a pin, **Allow auto-pin** releases the lock for subsequent runs. Review-only mode preserves existing assignments. Review flags Hold and Exclude block automatic assignment. Changing processing or metadata clears affected automatic results. Matching one scope leaves assignments outside it alone.

## How to read confidence

In the three point-based workflows, scores are review heuristics. They have no calibrated probability or false identification rate. Open-world odds states a [calibrated confidence](#open-world-odds) instead. Different structures can share mass, formula, retention time and fragments. Use standards before reporting an identification. See the [Metabolomics Standards Initiative recommendations](https://pmc.ncbi.nlm.nih.gov/articles/PMC3772505/).

| Evidence | Maximum points | Interpretation |
| --- | ---: | --- |
| Mass | 22 | Within the allowed window, credit decreases linearly from 22 at zero error to 13.2 at its boundary. |
| Formula | 6 | Check neutral monoisotopic mass, unsaturation and broad elemental ratios. **Predict formula** is a limited CHNOPS search, independent of naming. |
| Isotopes and ion partners | 10 + 8 | Compare correlated M+1/M+2 signals with a theoretical envelope. Look for coeluting adducts using peak shape or area profiles. A suspected isotope child blocks auto-pinning. |
| Sample quality | 4 | Two points per available passing criterion. Default mean sample/blank ≥ 3 and reference QC RSD ≤ 30%. Missing values earn zero. You can require both checks. |
| SIRIUS and MS² | 14 + 40 | Use compatible reported ranks and identity agreement. A SIRIUS formula alone can add 1.68 points. Exact spectral credit requires sufficient cosine and matched fragments. Local scoring uses square-root intensities, one-to-one fragment matching and excludes the precursor. |
| MS2Query | 24 by default | Multiply the configured weight by the similarity for a compatible full structure key and ion form at or above 0.70. Check the measured and theoretical precursors. Below-threshold and analog hits receive zero. |
| MIST | 24 by default | Multiply the configured weight by fingerprint cosine at or above 0.80 with sufficient assigned fragments. Check separation from same-formula alternatives separately. |
| Retention | 25 | Same-method authentic standards get the strongest credit. Unverified RT and a validated local logP trend get at most one quarter of this weight. |
| Human and rodent references | 4 + 6 by default | A ChEBI-to-HMDB link receives half the HMDB weight, a matching HMDB key three quarters, and an entry with specimen information the full weight. A rodent record receives half across species, three quarters within species, or full weight in the same species and specimen. Indirect rodent links earn half of that amount. Each database family contributes at most once. |
| Study matrix record | 2 | Requires a documented detection and matching matrix. HMDB credit is counted once. A human record cannot establish a rat measurement. |

Missing or disabled evidence contributes zero. Conflicting formulas, isotope patterns, quality failures and authentic RT conflicts subtract 18, 12, 12 and 18 points respectively and block auto-pinning. The total is clipped to 0–100. METIR compares distinct full-key and ion-form candidates.

Library, MS2Query, SIRIUS and MIST evidence can reuse one scan. Let S be the sum of their positive contributions. If S exceeds 44, multiply each positive contribution by 44/S, distributing residual hundredths by largest remainder. Penalties stay unchanged. These weights are explicit ranking choices. The cap limits double counting but does not model the correlations. [MS2Query](https://www.nature.com/articles/s41467-023-37446-4) and [MIST](https://www.nature.com/articles/s42256-023-00708-3) supply similarity and retrieval evidence. Treating them as independent votes would overstate support.

## What qualifies as Good

Auto-match 2.3 evaluates the rank-one hypothesis in each feature. The default minimum score is 75/100 with a lead of ≥ 10 points over the next comparable candidate when one exists. Evidence tiers compares points within the same tier. A plausible formula is required. Conflicts, a held or excluded feature, a possible isotope child and multiple full keys sharing the leader’s connectivity block the grade. Available blank and pooled QC checks must pass. **Require both blank and QC data** also rejects missing values. The two routes below apply to **Combined evidence**. See [Evidence tiers](#evidence-tiers) and [Classic](#classic-database-workflow) for their specific rules.

1. **Authentic standard.** Recorded authentic retention time within ±0.20 min on the same method, corroborated by a verified MS² match, a separated MIST result, isotope or adduct support, or the leading full-key SIRIUS result. Users must verify method equivalence when method labels are missing.
2. **Spectral library.** A verified exact-key reference match needs cosine ≥ 0.80 and ≥ 3 matched fragments. For measured positive spectra MIST must also support the structure (cosine ≥ 0.80 with ≥ 3 assigned fragments). When a competing connectivity was scored for that formula and adduct, the proposed connectivity must beat the strongest such rival by ≥ 0.05, even if the rival falls below 0.80. With no scored rival, an additional isotope, adduct, leading full-key SIRIUS or compatible MS2Query match is required. The same extra support is required for negative ions and imported hits without a usable positive scan, where MIST does not apply. If a positive scan exists but MIST cannot score the candidate, this route fails.

For example, fingerprint cosines 0.88 and 0.85 yield a lead of 0.03. Even with a library hit this fails the default separation criterion. A measured positive singleton at 0.88 still needs a library hit and extra corroboration to pass the library route. A different stereochemical label sharing the first 14 InChIKey characters cannot serve as a competing connectivity. The MIST lead compares structures conditional on the same formula and adduct. The point lead compares all ranked alternatives. Neither quantity measures evidence for a biological effect.

Old saved reports retain their original decisions. The next search ignores the former MIST switch, upgrades legacy weights of 0 or 8 to 24 and preserves other custom weights. The library route can now withhold a previously eligible automatic assignment. Choose **Review all** to compare without changing existing labels.

### Methods wording for the default positive-ion rule

Copy the version from **Methods TXT** of your own run.

> We ranked structure and ion-form candidates within ±5 ppm using METIR Auto-match 2.3 (Combined evidence). Spectral scores shared a proportional 44-point cap. Good denoted a putative, conflict-free leader scoring ≥75/100 with a ≥10-point lead when alternatives existed. We required either a corroborated authentic retention time or a verified MS² library match (cosine ≥0.80, ≥3 shared fragments). For measured positive spectra the library route also required MIST cosine ≥0.80 with ≥3 assigned fragments and a ≥0.05 lead over the best other scored connectivity for that formula and adduct. Without a competing score, additional ion or structure evidence was required. Feature-test q values did not enter the identity rule.

Use **Methods & validation → Methods TXT** for the actual thresholds, additional checks, versions and coverage. Keep the **Evidence CSV** and full run details with the analysis. Scores and thresholds are decision rules. They do not imply a calibrated probability, confirmed identity, an MSI level or a 5% false discovery rate. Error estimation for spectral identifications needs its own validation. See [Scheubert and colleagues](https://www.nature.com/articles/s41467-017-01318-5).

### Validate the frozen decisions

Choose a representative blinded panel and lock the version, settings, candidate databases and feature list before unblinding. Use one prespecified feature per unique connectivity. Keep missed and ambiguous features. Remove self-matches and avoid reusing tuning standards or training records. In a separate validation dataset, avoid conditioning inclusion on a prior biological significance screen. In **Methods & validation → Validate on blinded standards**, load a CSV or TSV with exactly `feature_key` (for example `POS/74`) and `inchikey` (full 27-character reference key). Truth is used only after scoring and is never merged into the project. Download the audit CSV and JSON.

Coverage is the proportion of supplied standards receiving Good. Full-key precision is the proportion of those Good calls agreeing with the reference key. The 14-character connectivity analysis is secondary. Precision is undefined when there are no Good calls. The [two-sided 95% Clopper-Pearson intervals](https://nvlpubs.nist.gov/nistpubs/TechnicalNotes/NIST.TN.2119.pdf#page=23) require independent, representative binomial trials. Shared batches and chemical families can invalidate that model. For related observations use an appropriate grouped validation design. This audit cannot verify blinding, independence or completeness of a supplied panel.

The same checks run offline from a terminal.

```sh
python tools/validate_annotations.py study.metir truth.csv --mode POS --out outputs/audit
python tools/validate_mist.py
python tools/validate_library.py
```

The [retrospective reference checks](ANNOTATION_VALIDATION.md) document coverage, label agreement and limitations. They do not calibrate a new study.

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
