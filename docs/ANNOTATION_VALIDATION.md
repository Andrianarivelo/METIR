# Checking the Good annotation rule

METIR 2.0 uses an experimental evidence rule with adjustable screening thresholds. The two retrospective checks below evaluate different parts of that rule. The unit is a compound connectivity, with one query per unit per analysis. No study data were used for this reference comparison. These analyses do not supply a study-wide false discovery rate or establish that a Good call is a confirmed identification.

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
| 1.2 with MIST enabled | 21 | 7.5% (4.7 to 11.2%) | 21/21 (83.9 to 100%) |
| 2.0 | 22 | 7.8% (5.0 to 11.6%) | 22/22 (84.6 to 100%) |

The earlier comparison used the scoring and model-evidence modules at revision `6519f70` with MIST enabled on the same anonymized panel. Twenty Good calls overlapped. There was one earlier-only call and two new-only calls. These results do not demonstrate an improvement in precision. The exact two-sided binomial intervals assume independent trials. Families, shared library conditions and possible model training overlap limit interpretation.

Run `python tools/validate_library.py --last` to substitute a different acquisition for each query. The same 281 connectivities yielded 22 Good calls, with 22 full-key agreements. Only 17 connectivities qualified in both runs. Five changed each way. The splits share compounds and must remain separate. The primary analysis also shared 222 query accessions with the MIST-only check. Neither check is an independent replication of the other.

## Reproduction and limits

Both scripts write per-query CSVs, summary CSVs and a protocol JSON under `outputs/Confidence`. The protocols record source digests and settings. The MIST revision used was `1.0.0-16611b06-canopus-noaug` with the Unknown instrument profile. The public reference checks supplied calculated precursor masses and used selected library acquisitions. Real matrices can contain interference, missing candidates and different instruments. Assess the frozen full pipeline separately on a blinded, representative local panel using [Methods & validation](AUTO_MATCH.md#validate-the-frozen-decisions).
