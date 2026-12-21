"""Offline, polarity-specific candidate search against a pinned ChEBI subset."""

import gzip
import json
import math
import re
from bisect import bisect_left, bisect_right
from functools import lru_cache

from . import bundled

# Net mass changes for singly charged ions. The reference mass is neutral.
ADDUCTS = {
    "POS": {
        "[M+H]+": 1.007276467,
        "[M+Na]+": 22.989218,
        "[M+NH4]+": 18.033823,
        "[M+K]+": 38.963158,
    },
    "NEG": {
        "[M-H]-": -1.007276467,
        "[M+Cl]-": 34.969402,
        "[M+HCOO]-": 44.998201,
        "[M+CH3COO]-": 59.013851,
    },
}


def _index():
    """Keep other candidate sources usable if ChEBI has yet to be restored."""
    try:
        return _read_index()
    except OSError:
        return [], [], [], "Unavailable"


@lru_cache(maxsize=1)
def _read_index():
    """Only decode once. The sorted mass axis makes batch lookup logarithmic."""
    with gzip.open(bundled.resolve("chebi.json.gz"), "rt", encoding="utf-8") as file:
        data = json.load(file)
    records = data["records"]
    terms = [
        tuple(
            v.casefold()
            for v in [
                row["name"],
                *row["aliases"],
                row["formula"],
                row["key"],
                "CHEBI:" + row["id"],
                row["kegg"],
                *row["parents"],
            ]
            if v
        )
        for row in records
    ]
    return records, [row["mass"] for row in records], terms, data["release"]


def lookup(query):
    """Match identifiers exactly before names, aliases and parent-class text."""
    records, _, terms, version = _index()
    q = " ".join(query.split()).casefold()
    if not 2 <= len(q) <= 200:
        raise ValueError(
            "Type 2–200 characters, for example tryptophan or CHEBI:16828."
        )
    if q.isdecimal():
        q = "chebi:" + q
    matches = []
    for row, text in zip(records, terms):
        if q in text:
            rank = 0 if q == text[0] else 1
        elif any(q in s for s in text):
            rank = 2 if q in text[0] else 3
        else:
            continue
        matches.append((rank, len(row["name"]), row["name"], row))
    matches.sort(key=lambda t: t[:3])
    return dict(
        records=[item[3] for item in matches[:100]],
        total=len(matches),
        size=len(records),
        release=version,
    )


def scan(project, mode, settings, progress=None):
    """One result per full InChIKey and ion form. Never change study annotations."""
    records, masses, _, version = _index()
    ppm = float(settings.get("ppm", 5))
    adducts = list(dict.fromkeys(settings.get("adducts", [])))
    if not 0.1 <= ppm <= 50 or not adducts or not set(adducts) <= ADDUCTS[mode].keys():
        raise ValueError(
            "Use 0.1–50 ppm and choose at least one adduct for this polarity."
        )
    ions = project["ions"]
    if not 0 < len(ions) <= 100000:
        raise ValueError("Choose 1–100,000 features with a measured m/z.")
    results = []
    used = {}
    tol = ppm * 1e-6
    for i, ion in enumerate(ions):
        if progress and i % 200 == 0:
            progress(
                5 + 94 * i / len(ions), f"Scanning {i + 1:,} of {len(ions):,} ions"
            )
        mz = float(ion["mz"])
        if not math.isfinite(mz) or mz <= 0 or ion["mode"] != mode:
            raise ValueError("Check polarity and measured m/z.")
        key = ion.get("inchikey", "").upper()
        formula = ion.get("formula", "")
        hits = []
        for adduct in adducts:
            shift = ADDUCTS[mode][adduct]
            # Error is relative to the theoretical ion, including the adduct.
            lo = bisect_left(masses, mz / (1 + tol) - shift)
            hi = bisect_right(masses, mz / (1 - tol) - shift)
            seen = set()
            for item in records[lo:hi]:
                if item["key"] in seen:
                    continue
                seen.add(item["key"])
                theory = item["mass"] + shift
                err = 1e6 * (mz - theory) / theory
                basis = "Mass only"
                if key == item["key"]:
                    basis = "Full key"
                elif (
                    re.fullmatch("[A-Z]{14}", key[:14]) and key[:14] == item["key"][:14]
                ):
                    basis = "Connectivity"
                elif formula and formula == item["formula"]:
                    basis = "Formula"
                hits.append(
                    dict(
                        ref=item["id"],
                        adduct=adduct,
                        ppm=err,
                        theory=theory,
                        basis=basis,
                    )
                )
        # Prefer concordance with the current structure. Never resolve a tie
        # between candidate isomers based on a vanishing mass difference.
        rank = {"Full key": 0, "Connectivity": 1, "Formula": 2, "Mass only": 3}
        hits.sort(key=lambda h: (rank[h["basis"]], abs(h["ppm"]), h["ref"]))
        if len(results) + len(hits) > 60000:
            raise ValueError(
                "Over 60,000 candidate pairs. Narrow ppm, adducts or feature scope."
            )
        for hit in hits:
            results.append(dict(**hit, key=ion["key"], mz=mz, count=len(hits)))
            used[hit["ref"]] = True
    refs = {row["id"]: row for row in records if row["id"] in used}
    return dict(
        rows=results,
        refs=refs,
        scanned=len(ions),
        matched=len({r["key"] for r in results}),
        release=version,
        size=len(records),
        ppm=ppm,
        adducts=adducts,
        mode=mode,
    )
