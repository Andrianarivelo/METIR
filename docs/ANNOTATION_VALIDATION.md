# Checking the Good annotation rule

The point-based Auto-match workflows use an experimental evidence rule with adjustable screening thresholds. The first two retrospective checks below evaluate different parts of version 2.0 of that rule. [Open-world odds](#open-world-odds) uses another rule and has its own test. The unit is a compound connectivity, with one query per unit per analysis. No study data were used for this reference comparison. These analyses do not supply a study-wide false discovery rate or establish that a Good call is a confirmed identification.

## Can MIST discriminate among isomers?

Run `python tools/validate_mist.py` on a desktop with GNPS, HMDB and MIST installed. The script selects a GNPS quality-code 1 positive [M+H]+ acquisition per connectivity, excludes conflicting identical fragment lists, supplies the reference formula and calculated precursor, and compares all distinct same-formula HMDB connectivities. Each pool contains at least two. The GNPS identity is never inserted as an extra candidate. The rule requires complete scoring, a unique winner and three assigned fragments. Agreement uses the first 14 InChIKey characters.

| Screen | Passing / 507 | Agreement among passes | 95% interval |
| --- | ---: | ---: | ---: |
| Cosine ≥ 0.80 | 241 | 143/241 (59.3%) | 53.0 to 65.8% |
| Also require lead ≥ 0.05 | 206 | 135/206 (65.5%) | 58.7 to 72.5% |

Paired percentile bootstrap resampling of 412 whole formula groups (10,000 draws, seed 56281) gave an agreement difference of +6.2 percentage points (95% interval +3.2 to +9.5) and coverage difference of −6.9 points (−9.4 to −4.6). These are descriptive estimates under independent formula sampling. The comparison conditions on different sets of accepted predictions. Of 132 queries whose reference connectivity was absent, 13 still passed both cutoffs. This is a reason to require experimental support. The MIST lead alone is insufficient.

## Does the automatic library route agree with withheld labels?

Run `python tools/validate_library.py`. The panel includes 281 GNPS positive connectivities with at least two distinct quality-code 1 fragment lists. Before matching, remove every test spectrum and its exact duplicates, including duplicates after peak preparation, from a disposable copy of the entire library. The primary split withheld 308 library records and retained 9,348. Search with the default numerical thresholds, ChEBI, HMDB, rodent references, the reduced GNPS reference and MIST. MS2Query is excluded because its pretrained index may contain the query itself. SIRIUS, standards, QC and biological effect tests are absent. Unblind only after ranking. The primary endpoint is full-key agreement among Good calls. Report coverage on all queries, including failures.

| Policy | Good / 281 | Coverage, 95% interval | Full-key agreement, 95% interval |
| --- | ---: | ---: | ---: |
| Auto-match 1.2 with MIST enabled | 21 | 7.5% (4.7 to 11.2%) | 21/21 (83.9 to 100%) |
| Auto-match 2.0 | 22 | 7.8% (5.0 to 11.6%) | 22/22 (84.6 to 100%) |

The earlier comparison used the scoring and model-evidence modules at revision `6519f70` with MIST enabled on the same anonymized panel. Twenty Good calls overlapped. There was one earlier-only call and two new-only calls. These results do not demonstrate an improvement in precision. The exact two-sided binomial intervals assume independent trials. Families, shared library conditions and possible model training overlap limit interpretation.

Run `python tools/validate_library.py --last` to substitute a different acquisition for each query. The same 281 connectivities yielded 22 Good calls, with 22 full-key agreements. Only 17 connectivities qualified in both runs. Five changed each way. The splits share compounds and must remain separate. The primary analysis also shared 222 query accessions with the MIST-only check. Neither check is an independent replication of the other.

## Open-world odds

This section tests the [Open-world odds](AUTO_MATCH.md#open-world-odds) workflow on public spectra of pure compounds. It compares connectivity, not stereochemistry. No biological study was available for testing, so these figures don't state an error rate for your study.

### How the test works

Every spectrum is asked with the normal candidate list. If the databases listed its true structure, it is asked again with that structure removed from every database. A pin in the second round is always false. This shows whether a workflow notices that the answer is missing.

- **Right** is a pin with the correct connectivity. **Wrong** is a pin with another one.
- **False** is a pin after the listed answer was removed.
- **Precision** is right / (right + wrong + false).
- Shared names count as pins for every workflow.

Only high-resolution spectra with at least three fragments were used, one per molecule, laboratory and polarity. The precursor mass was calculated from the true structure with a simulated error (standard deviation 1.5 ppm, at most 4 ppm). Isotope signals of the true formula were simulated for every ion. All workflows received the same inputs.

All copies of a test spectrum were removed from the reference libraries. The extended library also lost every collection that comes from a test laboratory or mixes several laboratories (78,000 spectra). The GNPS library may still hold other spectra from the test laboratories. No test molecule was used for training. The code, the settings and the scoring script were fixed before the test was opened, and it was run once.

### Result

The test holds 4,476 spectra of 2,309 molecules from 19 laboratories (2,723 positive, 1,753 negative). The databases listed the true structure for 2,731 of them. Together with the second round this gives 7,207 questions, and 38% of them had a correct candidate.

| Workflow | Right pins | Wrong | False | Precision, 95% interval |
| --- | ---: | ---: | ---: | ---: |
| *GNPS library, 9,577 spectra* | | | | |
| Classic | 44 | 3 | 5 | 84.6% (69.5 to 96.3) |
| Combined evidence | 84 | 6 | 15 | 80.0% (67.4 to 90.4) |
| Evidence tiers | 148 | 13 | 21 | 81.3% (71.4 to 90.4) |
| **Open-world odds** | **336** | 9 | 27 | **90.3%** (84.8 to 94.9) |
| *Extended library, about 490,000 spectra* | | | | |
| Classic | 274 | 13 | 30 | 86.4% (80.8 to 91.5) |
| Combined evidence | 270 | 14 | 36 | 84.4% (78.3 to 90.0) |
| Evidence tiers | 406 | 21 | 55 | 84.2% (79.3 to 89.0) |
| **Open-world odds** | **687** | 13 | 62 | **90.2%** (86.7 to 93.2) |

With the same spectra, the odds gave 2.3 times (1.9 to 2.9) as many right pins as Evidence tiers with GNPS and 1.7 times (1.5 to 1.9) with the extended library. The older workflows received the extended spectra only for this comparison. In METIR they don't read that library. They ran with default thresholds and without MS2Query and SIRIUS, which could add matches. Intervals resample molecules (2,000 draws). Resampling whole laboratories gives 88.1 to 92.1% and 86.5 to 93.0% for the odds.

The odds put the right structure first for 1,957 of 2,731 listed answers with GNPS (72%) and 2,096 of 2,790 with the extended library (75%). Evidence tiers reached 56% and 64%.

### Where the gain comes from

These checks were added after the test was opened. They changed no setting.

- **Naming.** The odds name a compound when only stereoisomers stay open. Evidence tiers often leave such a case as an unpinned review label. Counting every review label as a pin, Evidence tiers reach 188 right and 46 errors with GNPS, and 617 right and 152 errors with the extended library. The odds have 336 and 36, and 687 and 75. So with the extended library much of the gain in number comes from naming, and the odds make half the errors.
- **Exact keys.** Pins with a full structure key were right 161 times against 75 with GNPS, and 322 times against 265 with the extended library.
- **No reference spectrum.** With GNPS, 133 pins had no reference spectrum of their structure. The virtual scissors carried them, and 116 were right (87%).

### Is the stated confidence true?

| Confidence | GNPS, stated | GNPS, right | Extended, stated | Extended, right |
| --- | ---: | ---: | ---: | ---: |
| 50 to 70% | 60.6% | 64.2% | 59.9% | 61.4% |
| 70 to 85% | 77.5% | 73.2% | 77.6% | 73.9% |
| 85 to 90% | 87.7% | 84.4% | 87.5% | 79.9% |
| 90 to 95% | 92.1% | 93.1% | 92.6% | 89.8% |
| 95 to 100% | 96.4% | 96.2% | 96.5% | 96.2% |
| All pins | 91.4% | 90.3% | 93.1% | 90.2% |

**With the extended library the confidence was about 3 points too high** (interval 0 to 6). The weakest band is 85 to 90%, where 80% were right. Use a minimum confidence of 0.90 (93% right in this test) or 0.95 (96%) when errors are costly. The test used ±5 ppm. **Strict** also narrows the mass window to 3 ppm. The weights weren't adjusted afterwards, because a test used for tuning no longer tests anything.

**Rare compounds get too much confidence.** This check was added after the test was opened. Of the pins for compounds that only one laboratory in the public data has measured, 9 of 16 were right with the extended library, where 90% was stated. Cross-validation shows the same (40% of 82 pins, stated 91%). For compounds known from three or more laboratories, 91 to 92% were right and 93% was stated.

Laboratories differ. With the extended library, 95% of the pins were right for the largest group and 72% for the weakest one with at least 20 pins (ReSpect, 21 of 29).

### Earlier results

- **First weights.** An earlier test on laboratories that were absent from training gave 648 right and 14 wrong pins, but 60 false ones. The confidence was too high. Those weights were replaced. The test above uses other spectra from other laboratories. 595 of its 2,309 molecules also occur in the earlier test, and these are mostly common compounds. Without them, 67 pins were right with GNPS (84% precision, 90% stated) and 189 with the extended library (86% precision, 95% interval 80 to 92, 93% stated). Evidence tiers reached 19 (56%) and 99 (76%).
- **Cross-validation of the current weights.** Pins with GNPS stated 91.0% and 92.1% were right. With the extended library both values were 93.0%. With whole laboratories left out, the values were 90.7% and 89.9% with GNPS, and 93.4% and 92.8% with the extended library.

### Virtual scissors on a public benchmark

[MassSpecGym](https://arxiv.org/abs/2410.23326) asks a method to find the right structure among up to 256 isomers. A version of the scissors was trained only on its training part and fixed before the test (17,556 spectra).

| Method | First | In the first 5 | In the first 20 |
| --- | ---: | ---: | ---: |
| Random order | 3.2% | 11.4% | 27.7% |
| MIST | 9.6% | 22.1% | 41.1% |
| JESTR | 11.9% | 33.0% | 61.5% |
| FLARE | 22.7% | 50.0% | 75.2% |
| FraGNNet | 31.9% | 63.2% | 82.7% |
| **Virtual scissors of METIR** | **32.8%** | **57.2%** | **76.5%** |
| MARASON | 34.0% | 64.0% | 85.4% |
| ICEBERG 2.0 | 44.4% | 73.6% | 89.5% |
| GLACIER | 49.9% | 78.1% | 90.8% |

The other values come from the [FLARE](https://doi.org/10.64898/2026.01.27.702086) and [GLACIER](https://pmc.ncbi.nlm.nih.gov/articles/PMC13692681/) papers. Their protocols can differ in detail. **ICEBERG 2.0 and GLACIER rank structures clearly better.** The scissors are small and run on an ordinary processor within METIR. The interval of their first value is 29.8 to 36.0%.

### Limits

- Public spectra come from pure compounds. Mixed spectra, weak signals and other instruments can give more errors.
- Masses and isotope signals were simulated. With larger mass errors expect fewer correct pins.
- The test molecules were new, but their laboratories also supplied training spectra.
- 13 of 5,745 substances reserved for tests occur in the training data under another tautomeric drawing.
- Ammonium adducts were right less often than stated in cross-validation (77% against 92%, 65 pins).
- Half of the reserved molecules remain unopened for a later version.
- The scripts and spectra of this comparison aren't part of METIR.

The workflow took about 30 to 60 ms per ion on one processor core.

## Reproduction and limits

Both scripts of the first two checks write per-query CSVs, summary CSVs and a protocol JSON under `outputs/Confidence`. The protocols record source digests and settings. The MIST revision used was `1.0.0-16611b06-canopus-noaug` with the Unknown instrument profile. The public reference checks supplied calculated precursor masses and used selected library acquisitions. Real matrices can contain interference, missing candidates and different instruments. Assess the frozen full pipeline separately on a blinded, representative local panel using [Methods & validation](AUTO_MATCH.md#validate-the-frozen-decisions).
