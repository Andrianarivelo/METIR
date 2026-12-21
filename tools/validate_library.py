"""Stress-test Auto-match on withheld GNPS library acquisitions, offline.

Run python tools/validate_library.py with both libraries and MIST installed.
This is a technical replicate challenge within one library. It supplies the
correct protonation and calculated precursor. The fragments are GNPS records.
Candidate retrieval can use other acquisitions, including close replicates.
Unknown training overlap, shared batches and selection for well-represented
compounds limit generalization. The intervals describe this panel only.
"""

import argparse
from collections import Counter, defaultdict
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from metir import automatch, catalogs, gnps, io, match_library, match_validation
from tools.validate_mist import LIBRARIES, write_csv

OUTPUT = Path(__file__).resolve().parents[1] / "outputs" / "Confidence" / "library"
# Preserve the app's numerical defaults. There is no SIRIUS analysis. The
# pretrained MS2Query index may contain the query itself and cannot be pruned.
SETTINGS = dict(
    autoDownload=False,
    ms2query=False,
    sirius=False,
    runModels=True,
    requireModel="mist",
)
ADDUCT = "[M+H]+"


def signature(peaks):
    """Treat the same m/z and intensity pairs in any order as one acquisition."""
    digest = sha256()
    for pair in sorted(peaks):
        digest.update(gnps.PAIR.pack(*pair))
    return digest.digest()


def blind_panel(db, last=False):
    """Withhold one unambiguous acquisition per replicated connectivity.

    The primary split takes the first distinct list in accession order. The
    sensitivity check uses the last new list encountered in that same order.
    """
    query = """SELECT id, key, precursor, peaks FROM spectra
               WHERE mode='POS' AND quality=1 AND adduct=? ORDER BY id"""
    records, labels = [], defaultdict(set)
    for accession, key, mz, data in db.execute(query, (ADDUCT,)):
        digest = signature(gnps.PAIR.iter_unpack(data))
        labels[digest].add(key[:14])
        records.append((accession, key, mz, data, digest))

    groups = defaultdict(dict)
    for accession, key, mz, data, digest in records:
        if len(labels[digest]) == 1:
            groups[key[:14]].setdefault(digest, (accession, key, mz, data))

    project = io.project("Anonymous library queries")
    truth = {}
    for replicates in groups.values():
        if len(replicates) < 2:
            continue
        lists = replicates.values()
        accession, key, mz, data = next(reversed(lists) if last else iter(lists))
        feature = io.feature(project, "POS", f"query{len(truth) + 1}")
        feature.update(
            mz=mz,
            fragment=dict(
                precursor=mz,
                adduct=ADDUCT,
                charge=1,
                peaks=list(gnps.PAIR.iter_unpack(data)),
            ),
        )
        truth[feature["key"]] = dict(accession=accession, inchikey=key)
    if not truth:
        raise ValueError("No replicated positive GNPS quality-code 1 structures.")
    return project, truth


def normalized(peaks, precursor):
    """Also detect exact matches after METIR's intensity and peak preparation."""
    tolerance = match_library.DEFAULTS["fragmentDa"][0]
    prepared = match_library._peaks(peaks, precursor, tolerance)
    return signature(prepared) if prepared else None


def withhold(db, project):
    """Delete every query and duplicate from a disposable SQLite backup only.

    Match globally across labels, qualities and ion types. Also exclude rows
    that reduce to the same scaled m/z and intensity values during scoring.
    """
    originals, prepared = set(), set()
    for f in project["features"].values():
        peaks = f["fragment"]["peaks"]
        originals.add(signature(peaks))
        prepared.add(normalized(peaks, f["mz"]))
    prepared.discard(None)

    excluded = {}
    for accession, mz, data in db.execute("SELECT id, precursor, peaks FROM spectra"):
        peaks = list(gnps.PAIR.iter_unpack(data))
        if signature(peaks) in originals:
            excluded[accession] = "raw"
        elif normalized(peaks, mz) in prepared:
            excluded[accession] = "normalized"
    with db:
        db.executemany("DELETE FROM spectra WHERE id=?", ((k,) for k in excluded))
    remaining = {row[0] for row in db.execute("SELECT id FROM spectra")}
    if remaining.intersection(excluded):
        raise RuntimeError("The reduced library still contains query spectra.")
    return excluded, len(remaining)


def run_panel(libraries, output, last=False):
    """Search temporary snapshots with neither label metadata nor self-matches."""
    with tempfile.TemporaryDirectory(dir=output) as temp:
        catalog = catalogs.Catalog(temp)
        catalog.root.mkdir()
        for name in ("hmdb.sqlite3", "gnps.sqlite3"):
            uri = (libraries / name).resolve().as_uri() + "?mode=ro"
            with (
                closing(sqlite3.connect(uri, uri=True)) as source,
                closing(sqlite3.connect(catalog.root / name)) as target,
            ):
                source.backup(target)
                if name == "gnps.sqlite3":
                    project, truth = blind_panel(target, last)
                    excluded, remaining = withhold(target, project)
        if any(case["accession"] not in excluded for case in truth.values()):
            raise RuntimeError("A query accession escaped exclusion.")
        report = automatch.match(project, "POS", SETTINGS, catalog=catalog)
    if not {"gnps", "chebi", "hmdb", "rodents"} <= report["sources"].keys():
        raise ValueError(
            "Install the complete local reference libraries before running."
        )
    if not report["models"].get("mist", {}).get("stats", {}).get("matched"):
        raise ValueError("The MIST model did not score the panel.")
    return report, truth, excluded, remaining


def audit(report, truth, excluded):
    """Reveal held-out labels after search and include all abstentions and misses."""
    text = "feature_key,inchikey\n" + "".join(
        f"{key},{row['inchikey']}\n" for key, row in truth.items()
    )
    panel = match_validation.validate(report, text)
    if panel["total"] != report["scanned"]:
        raise ValueError("The panel must cover every queried feature.")
    leaders = {r["key"]: r for r in report["rows"] if r["rank"] == 1}
    for row in panel["rows"]:
        key = row["feature_key"]
        leader = leaders.get(key, {})
        evidence = leader.get("evidence", {})
        library, mist = evidence.get("ms2", {}), evidence.get("mist", {})
        if library.get("accession") in excluded:
            raise RuntimeError("A withheld GNPS spectrum was returned as evidence.")
        row.update(
            query_accession=truth[key]["accession"],
            matched_accession=library.get("accession"),
            cosine=library.get("cosine"),
            matched_peaks=library.get("matchedPeaks"),
            mist_cosine=mist.get("score"),
            mist_lead=mist.get("gap"),
            score=leader.get("score"),
            margin=leader.get("gap"),
            reason=leader.get("reason"),
        )
    return panel


def main():
    """Export the protocol, reference exclusions and separate full-key audit."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--libraries", type=Path, default=LIBRARIES)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument(
        "--last",
        action="store_true",
        help="Use the last distinct list per connectivity and save under sensitivity/.",
    )
    args = parser.parse_args()
    if args.last:
        args.output = args.output / "sensitivity"
    args.output.mkdir(parents=True, exist_ok=True)
    report, truth, excluded, remaining = run_panel(
        args.libraries, args.output, args.last
    )
    panel = audit(report, truth, excluded)
    rates = [
        dict(metric=metric, **panel[metric])
        for metric in ("coverage", "precision", "connectivityPrecision")
    ]
    write_csv(args.output / "library_summary.csv", rates)
    write_csv(args.output / "library_queries.csv", panel.pop("rows"))
    write_csv(
        args.output / "library_exclusions.csv",
        [dict(accession=k, match=v) for k, v in sorted(excluded.items())],
    )
    protocol = dict(
        design=__doc__,
        sampling=(
            "GNPS quality code 1 [M+H]+. Exclude fragment lists assigned to "
            "multiple connectivities. Sort by accession and select the "
            f"{'last' if args.last else 'first'} distinct list "
            "per connectivity with at least two distinct lists. Withhold every "
            "exact or identically preprocessed copy across the entire GNPS index."
        ),
        restrictions=(
            "MS2Query disabled because its reference index may contain the exact "
            "query. No SIRIUS, retention time, sample metadata or QC inputs. "
            "Thresholds unchanged in this benchmark. The primary panel may share "
            "acquisitions with the MIST-only check. Both splits share structures. "
            "Keep results separate. Source manifests refer to the original indexes "
            "before the GNPS exclusions."
        ),
        exclusions=dict(Counter(excluded.values())),
        gnpsRemaining=remaining,
        result=panel,
        **{
            k: report[k]
            for k in ("settings", "models", "sources", "warnings", "methods")
        },
    )
    (args.output / "library_protocol.json").write_text(
        json.dumps(protocol, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    print(f"{len(excluded)} spectra withheld. {remaining} GNPS records retained.")
    for row in rates:
        print(row)


if __name__ == "__main__":
    main()
