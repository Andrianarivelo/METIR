"""Retrospective, offline MIST discrimination check on GNPS and HMDB.

Run python tools/validate_mist.py after installing the two local indexes and
the MIST checkpoint. No projects, credentials or network access are needed.

This controlled task supplies the correct molecular formula, protonation and
calculated precursor. Only the fragments come from the reference spectrum.
All candidate structures come from HMDB. GNPS labels are used for replicate
control and auditing, never injected into the candidate list. A GNPS label
need not be in HMDB. Training overlap is unknown. Results describe recovery
of library annotations under these conditions, without study error estimates.
"""

import argparse
from collections import defaultdict
from contextlib import closing
import csv
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from metir import gnps, mist_tool

LIBRARIES = Path.home() / ".metir" / "match-libraries"
OUTPUT = Path(__file__).resolve().parents[1] / "outputs" / "Confidence" / "reference"
SETTINGS = dict(ppm=5, fragmentPpm=20, minPeaks=3, instrument="Unknown")
MIN_SCORE = 0.80
MIN_LEAD = 0.05
RULES = ("unique_leader", "cosine", "cosine_and_lead")
SEED = 56281
REPLICATES = 10_000


def references(db):
    """Select the first usable accession per connectivity, before inference.

    Exclude a peak list if the same peaks occur under conflicting labels.
    Sorting the pairs prevents peak order from disguising a duplicate.
    """
    spectra, labels = [], defaultdict(set)
    query = """SELECT id, substr(key,1,14), formula, precursor, peaks
               FROM spectra WHERE quality=1 AND mode='POS' AND adduct='[M+H]+'
               ORDER BY id"""
    for accession, label, formula, mz, peaks in db.execute(query):
        signature = sha256(
            b"".join(sorted(gnps.PAIR.pack(*p) for p in gnps.PAIR.iter_unpack(peaks)))
        ).digest()
        labels[signature].add(label)
        spectra.append((accession, label, formula, mz, peaks, signature))
    selected = {}
    ambiguous = 0
    for accession, label, formula, mz, peaks, signature in spectra:
        if len(labels[signature]) != 1:
            ambiguous += 1
            continue
        selected.setdefault(label, (accession, formula, mz, peaks))
    return selected, dict(
        spectra=len(spectra),
        conflictingSpectra=ambiguous,
        selectedConnectivities=len(selected),
    )


def challenge(selected, db):
    """Keep all same-formula HMDB alternatives with distinct connectivity.

    The first 14 characters of an InChIKey represent the connectivity level
    targeted by this check. Use one fixed representative per block. Provide
    only anonymous scan IDs, formula, precursor, peaks and candidate inputs.
    """
    formulas = {s[1] for s in selected.values()}
    pools = defaultdict(dict)
    for formula, key, smiles in db.execute(
        "SELECT formula,key,smiles FROM metabolites WHERE length(smiles)>0 ORDER BY id"
    ):
        if formula in formulas:
            pools[formula].setdefault(
                key[:14], dict(key=key, formula=formula, smiles=smiles)
            )
    scans, audit = {}, {}
    for label, (accession, formula, mz, peaks) in selected.items():
        pool = pools[formula]
        if len(pool) < 2:
            continue
        scan = f"POS/{len(scans) + 1}"
        scans[scan] = dict(
            mz=mz,
            adduct="[M+H]+",
            peaks=list(gnps.PAIR.iter_unpack(peaks)),
            candidates=list(pool.values()),
        )
        audit[scan] = dict(
            accession=accession,
            formula=formula,
            label=label,
            present=label in pool,
            candidates=len(pool),
        )
    if not scans:
        raise ValueError("No GNPS formulas have multiple usable HMDB connectivities.")
    return scans, audit


def grade(case, hits):
    """Require a complete comparison, enough fragments and a unique leader."""
    by_score = sorted(hits, key=lambda hit: -hit["score"])
    result = dict(
        case,
        scored=len(by_score),
        assigned=None,
        leader=None,
        top=None,
        second=None,
        lead=None,
        recovered=False,
        unique_leader=False,
        cosine=False,
        cosine_and_lead=False,
    )
    if len(hits) != case["candidates"] or len({h["key"][:14] for h in hits}) != len(
        hits
    ):
        return result
    top, second = by_score[:2]
    assigned = min(h["assigned"] for h in hits)
    lead = top["score"] - second["score"]
    unique = lead > 0 and assigned >= SETTINGS["minPeaks"]
    cosine = unique and top["score"] >= MIN_SCORE
    result.update(
        assigned=assigned,
        leader=top["key"][:14] if unique else None,
        top=top["score"],
        second=second["score"],
        lead=lead,
        recovered=unique and top["key"][:14] == case["label"],
        unique_leader=unique,
        cosine=cosine,
        cosine_and_lead=cosine and lead >= MIN_LEAD,
    )
    return result


def summarize(rows, cohort):
    """Pair all rule comparisons by resampling whole molecular formulas.

    Report proportions per connectivity. Sampling clusters preserves all
    within-formula dependence. Percentile intervals are descriptive, assume
    independent formula groups and are suppressed for boundary rates. Use
    the same draws for the paired difference from the cosine-only screen.
    """
    if not rows:
        return
    groups, index = np.unique([r["formula"] for r in rows], return_inverse=True)
    rng = np.random.default_rng(SEED)
    weights = rng.multinomial(
        len(groups), np.full(len(groups), 1 / len(groups)), size=REPLICATES
    )
    total = weights @ np.bincount(index)
    baseline = None
    for rule in RULES:
        passed = np.array([r[rule] for r in rows])
        agreed = passed & np.array([r["recovered"] for r in rows])
        n, k = int(passed.sum()), int(agreed.sum())
        accepted = weights @ np.bincount(index[passed], minlength=len(groups))
        hits = weights @ np.bincount(index[agreed], minlength=len(groups))
        record = dict(
            cohort=cohort,
            rule=rule,
            formulas=len(groups),
            queries=len(rows),
            accepted=n,
            agree=k,
            disagree=n - k,
        )
        # In a label-absent pool every acceptance is a disagreement by design.
        rates = {"acceptance": (n / len(rows), accepted / total)}
        if cohort != "absent":
            valid = accepted > 0
            rates["agreement_among_accepted"] = (
                k / n if n else None,
                np.divide(hits, accepted, out=np.full(REPLICATES, np.nan), where=valid),
            )
        if rule == "cosine":
            baseline = rates
        for metric, (rate, draws) in rates.items():
            record[metric] = rate
            if rate is not None and 0 < rate < 1:
                record[metric + "_lo95"], record[metric + "_hi95"] = np.nanquantile(
                    draws, [0.025, 0.975]
                )
            if rule == "cosine_and_lead" and rate is not None:
                before, paired = baseline[metric]
                key = "change_" + metric
                record[key] = rate - before
                delta = draws - paired
                if np.nanstd(delta) > 0:
                    record[key + "_lo95"], record[key + "_hi95"] = np.nanquantile(
                        delta, [0.025, 0.975]
                    )
        yield record


def write_csv(path, rows):
    """Keep missing values blank, including unestimable intervals."""
    columns = dict.fromkeys(k for r in rows for k in r)
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(columns))
        writer.writeheader()
        writer.writerows(rows)


def main():
    """Run a fixed challenge, retaining source digests and every abstention."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--libraries", type=Path, default=LIBRARIES)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    info = dict(
        mist=mist_tool.VERSION,
        checkpoint=mist_tool.FILES[mist_tool.MODEL][2],
        settings=SETTINGS,
        minCosine=MIN_SCORE,
        minLead=MIN_LEAD,
        bootstrapSeed=SEED,
        replicates=REPLICATES,
        design=__doc__,
        sampling=(
            "GNPS quality code 1, positive [M+H]+. Exclude identical fragment lists "
            "with conflicting labels. Keep the first accession per connectivity "
            "in lexicographic order, and require at least two HMDB connectivities "
            "sharing the formula. HMDB representative selected by accession order."
        ),
        interpretation=(
            "Every rule requires scores for all candidates, a unique leader "
            "and sufficient fragments. Agreement uses the first 14 InChIKey "
            "characters. Present and absent subsets can share formulas. "
            "Intervals use formula-cluster percentile resampling paired across "
            "rules, with changes versus cosine alone. They assume independent "
            "formula groups. Boundary rate intervals are suppressed."
        ),
    )
    for source in ("gnps", "hmdb"):
        path = (args.libraries / (source + ".sqlite3")).resolve()
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            manifest = db.execute("SELECT manifest FROM metir_source").fetchone()[0]
            info[source] = json.loads(manifest)["sha256"]
            if source == "gnps":
                selected, info["selection"] = references(db)
            else:
                scans, audit = challenge(selected, db)
    result = mist_tool.search(scans, "POS", SETTINGS)
    info.update(stats=result["stats"], warnings=result["warnings"])
    rows = [grade(case, result["hits"].get(k, [])) for k, case in audit.items()]
    metrics = list(summarize(rows, "all"))
    for name, present in (("present", True), ("absent", False)):
        metrics.extend(summarize([r for r in rows if r["present"] == present], name))
    args.output.mkdir(parents=True, exist_ok=True)
    write_csv(args.output / "mist_queries.csv", rows)
    write_csv(args.output / "mist_summary.csv", metrics)
    (args.output / "mist_protocol.json").write_text(
        json.dumps(info, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    for row in metrics:
        print(
            f"{row['cohort']:7} {row['rule']:16} "
            f"{row['accepted']}/{row['queries']} accepted, "
            f"{row['agree']} matching GNPS labels"
        )


if __name__ == "__main__":
    main()
