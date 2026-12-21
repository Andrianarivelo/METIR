"""Paired, offline METIR benchmark. All project inputs are read only.

Run with the METIR Python environment and installed indexes and models.
The optional second-injection check is for embedded Thermo RAW projects.
Use --figures-only in a plotting environment to redraw completed results.
"""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import csv
from datetime import datetime, timezone
import gc
import hashlib
import json
from pathlib import Path
import os
import sys
import threading
import time

# Analysis settings. The project supplies all thresholds and ion forms.
ROOT = Path(__file__).resolve().parents[1]
INPUT = (
    Path(os.environ.get("METIR_REFERENCE_STUDY", ROOT.parents[1] / "METIR_dataset"))
    / "male_plasma_test.metir"
)
OUTPUT = ROOT / "outputs" / "MalePlasma"
LIBRARIES = Path.home() / ".metir"
MODE = "POS"
WORKFLOWS = ("combined", "classic")
WORKERS = 3
VERSION = 1
LINK_RT = 0.10
# Rendering settings. Changing these does not require another model run.
COLORS = ("#16578C", "#BD4F20")
INK = "#162C40"
MUTED = "#496175"
FORMATS = ("png", "pdf", "svg")
DPI = 320
FIGSIZE = (11.4, 7.4)
sys.path.insert(0, str(ROOT))


def digest(obj):
    """Fingerprint nested model inputs consistently across Python processes."""
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()
    ).hexdigest()


def file_hash(path):
    """Read large inputs incrementally."""
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def store(path, value):
    """Publish only a complete cache file, even if a run is interrupted."""
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as file:
        json.dump(
            value, file, allow_nan=False, ensure_ascii=False, separators=(",", ":")
        )
    tmp.replace(path)


def read(path):
    """Read an immutable project or a locally generated numeric bundle."""
    return json.loads(path.read_bytes())


def table(path, rows):
    """Keep row names stable and preserve the original feature key."""
    if not rows:
        raise ValueError(f"No records to write to {path.name}")
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def injections(project, folder):
    """Resolve only exact RAW filenames in the selected directory."""
    runs = project["raw"][MODE]["runs"]
    names = [run["name"] for run in runs]
    if set(names) != set(project["samples"][MODE]) or len(set(names)) != len(names):
        raise ValueError("Check the recorded run names against project samples.")
    files = []
    for name in names:
        path = (folder / name).resolve(strict=True)
        if path.parent != folder.resolve() or path.suffix.casefold() != ".raw":
            raise ValueError("Expected local RAW injections in one directory.")
        files.append(path)
    return files


def second_scans(project, files, ppm):
    """Blind to library matches, select one other injection for each ion.

    Search against ALL aligned features to reject ambiguous assignments. Require
    a positive measured area, unique precursor and RT, and an injection distinct
    from the scan saved in the project. Preserve the strongest product signal.
    """
    from metir import fragment_link as link

    fs = project["features"]
    names = [path.name for path in files]
    rows = link._features(list(fs.values()), MODE, names)
    job = dict(
        names=names,
        rows=rows,
        masses=[r[0] for r in rows],
        ppm=ppm,
        rtWindow=LINK_RT,
        mode=MODE,
        cancel=threading.Event(),
        lock=threading.Lock(),
        children={},
    )
    runs = project["raw"][MODE]["runs"]

    def collect(slot):
        """Read a private copy through the installed, offline Thermo parser."""
        with (
            files[slot].open("rb") as raw,
            link._xml(raw, names[slot], job, slot) as stream,
        ):
            matches, stats = link._read(stream, job, slot)
        # _read counts every MS2 scan, whereas the study engine reports
        # only the selected polarity. Verify complete saved peak lists below.
        stats["project_ms2"] = runs[slot]["ms2"]
        print(
            names[slot],
            stats["scans"],
            stats["project_ms2"],
            stats["matched"],
            flush=True,
        )
        return matches, stats

    best, stats = {}, []
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        for matches, run in pool.map(collect, range(len(names))):
            overlap = 0
            for key, (rank, scan) in matches.items():
                source = fs[key].get("fragment")
                if not source or not source.get("sample"):
                    continue
                if source["sample"] == scan["sample"]:
                    if (
                        abs(source["precursor"] - scan["precursor"]) < 1e-6
                        and abs(source["rt"] - scan["rt"]) < 1e-5
                        and source["peaks"] == scan["peaks"]
                    ):
                        overlap += 1
                    continue
                if source["peaks"] != scan["peaks"] and (
                    key not in best or rank > best[key][0]
                ):
                    best[key] = rank, scan
            if overlap == 0:
                raise ValueError(f"No project scan reproduced in {run['name']}")
            stats.append(dict(run, original_scan_overlaps=overlap))
    return dict(runs=stats, scans={k: v[1] for k, v in best.items()})


def replicate_data(project, files, folder, project_hash, ppm, recompute=False):
    """Reuse only the exact injection set, link tolerances and parser."""
    from metir import raw, fragment_link

    if not raw._executable():
        raise ValueError(
            "The second-injection check requires the installed Thermo RAW parser."
        )
    stamp = dict(
        project=project_hash,
        version=VERSION,
        rt=LINK_RT,
        ppm=ppm,
        linker=file_hash(Path(fragment_link.__file__)),
        parser=file_hash(raw._executable()),
        files={f.name: file_hash(f) for f in files},
    )
    path = folder / "replicates.json"
    if path.exists() and not recompute:
        saved = read(path)
        if saved["stamp"] == stamp:
            return saved
    out = dict(stamp=stamp, **second_scans(project, files, ppm))
    store(path, out)
    return out


def project_options(project):
    """Use METIR's current migration of legacy options, including the MIST weight."""
    from metir import automatch

    settings = dict(
        project["matchSettings"][MODE],
        autoDownload=False,
        runModels=True,
        autoPin=False,
        preview=False,
        term="",
        reviewAll=True,
    )
    for name, value in project.get("matchFiles", {}).get(MODE, {}).items():
        settings[name] = value["text"]
    settings.pop("combinedToggles", None)
    settings.pop("workflow", None)
    opts = automatch._options(settings)
    if not (opts["ms2"] and opts["ms2query"] and opts["gnps"]):
        raise ValueError("This benchmark requires MS², MS2Query and GNPS enabled.")
    return opts


def prepare_query(scans, options, folder, project_hash, recompute):
    """Compute a shared neighborhood once, accepting only exact input matches.

    Seed METIR's existing result cache by scan, model release and top K. An
    assertion downstream checks both policies actually used these entries.
    """
    from metir import model_evidence, ms2query_tool

    info = ms2query_tool.status(MODE)
    if not (info["installed"] and info["available"]):
        raise RuntimeError("The offline MS2Query model is required.")
    path = folder / "ms2query.json"
    top = options["ms2queryTopK"]
    stamps = dict(input_sha256=project_hash, scans=digest(scans), k=top)
    current = read(path) if path.exists() and not recompute else {}
    output = current.get("result", {})
    if not all(current.get(k) == v for k, v in stamps.items()) or any(
        output.get("stats", {}).get(k) != info[k] for k in ("version", "record")
    ):
        output = ms2query_tool.search(
            scans, MODE, options, lambda n, s: print(s, flush=True)
        )
        store(path, dict(stamps, result=output))
    stats = output["stats"]
    if stats["requested"] != len(scans) or not set(output["hits"]).issubset(scans):
        raise ValueError("MS2Query result does not cover this project.")
    header = ["ms2query", MODE, info["version"], info["record"], dict(ms2queryTopK=top)]
    for key, scan in scans.items():
        token = bytes.fromhex(digest([header, scan]))
        model_evidence._CACHE[token] = output["hits"].get(key, [])
    return dict(stats=stats, warnings=output["warnings"])


def extract(report):
    """Count features once. Keep the highest ranked passing reference per feature.

    Leader grade, spectral pass at any rank, and predicted lipid leads have
    different meanings. The compact shortlist preserves a witness to any
    positive MS² or model vote, even outside the first few ranks.
    """
    result = {}
    for row in report["rows"]:
        key = row["key"]
        ev = (
            row["evidence"]
            if "evidence" in row
            else report["rows"][row["evidenceOf"]]["evidence"]
        )
        ms = ev["ms2"]
        if row["rank"] == 1:
            result[key] = dict(
                name=report["refs"][row["ref"]]["name"],
                key=row["ref"],
                adduct=row["adduct"],
                count=row["count"],
                grade=row["confidence"],
                good=row["eligible"],
                score=row["score"],
                gap=row["gap"],
                basis=row["annotationBasis"],
                reason=row["reason"],
                tied=row["gap"] == 0,
                verified_leader=bool(ms.get("verified")),
                level=report.get("claims", {}).get(key, {}).get("level"),
                explained=ms.get("explained"),
                leader_cosine=ms.get("cosine"),
                leader_coverage=ms.get("coverage"),
                leader_integrated=ms.get("integrated"),
                leader_matched=ms.get("matchedPeaks"),
                mist_lead=ev["mist"].get("gap"),
                mist_cosine=ev["mist"].get("score"),
                query_score=ev["ms2query"].get("score"),
                source_ids=row["sources"],
                spectrum=None,
                mist=False,
                ms2query=False,
            )
        item = result[key]
        for tool in ("mist", "ms2query"):
            item[tool] |= ev[tool]["points"] > 0
        if ms.get("verified") and ms.get("local") and not item["spectrum"]:
            item["spectrum"] = dict(
                key=row["ref"],
                adduct=row["adduct"],
                rank=row["rank"],
                name=report["refs"][row["ref"]]["name"],
                db=ms["database"],
                accession=ms["accession"],
                matched=ms["matchedPeaks"],
                cosine=ms["cosine"],
                coverage=ms.get("coverage"),
                integrated=ms.get("integrated"),
            )
    assert len(result) == report["matched"]
    assert sum(r["good"] for r in result.values()) == report["ranking"]["strong"]
    return result


def code_stamp():
    """Track engine and benchmark computations independently of figure styles."""
    files = sorted((ROOT / "metir").glob("*.py"))
    files.extend(sorted((ROOT / "metir" / "data").glob("*.gz")))
    return {f.name: file_hash(f) for f in files}


def run_workflows(
    project, opts, folder, project_hash, recompute=False, workflows=WORKFLOWS
):
    """Run the specified app decision paths over the same unmodified project."""
    from metir import automatch, catalogs, mist_tool, ms2query_tool
    from metir.match_library import MatchLibrary

    catalog = catalogs.Catalog(LIBRARIES)
    stamp = dict(
        project=project_hash,
        settings=digest(opts),
        code=code_stamp(),
        version=VERSION,
        catalog=catalog.status(),
        releases=[m.status(MODE)["version"] for m in (mist_tool, ms2query_tool)],
    )
    matched = {}
    scans = MatchLibrary(project, MODE, opts).query_spectra()
    signature = digest(project)
    queries = prepare_query(scans, opts, folder, project_hash, recompute)
    for workflow in workflows:
        output = folder / (workflow + ".json")
        if output.exists() and not recompute:
            cached = read(output)
            if cached["stamp"] == stamp:
                print(workflow, "using saved results", flush=True)
                matched[workflow] = cached
                continue
        prev = -1

        def progress(percent, msg):
            """Keep progress readable even with a large scan list."""
            nonlocal prev
            if int(percent) > prev:
                print(workflow, round(percent), msg, flush=True)
                prev = int(percent)

        start = time.perf_counter()
        report = automatch.match(
            project, MODE, dict(opts, workflow=workflow), progress, catalog=catalog
        )
        elapsed = time.perf_counter() - start
        if digest(project) != signature:
            raise RuntimeError("Matching altered the project.")
        models = {k: v.get("stats", {}) for k, v in report["models"].items()}
        if models["ms2query"].get("cached") != len(scans) or not models["mist"].get(
            "matched"
        ):
            raise RuntimeError(f"Check local model availability. {report['warnings']}")
        info = {
            key: report[key]
            for key in (
                "version",
                "settings",
                "ranking",
                "matched",
                "scanned",
                "warnings",
                "methods",
                "sources",
            )
        }
        records = extract(report)
        info.update(
            stamp=stamp,
            levels=report.get("levels", {}),
            models=models,
            queries=queries,
            elapsed=elapsed,
            records=records,
            lipid_keys=sorted(
                key for key, d in report["lipids"].items() if d["passed"]
            ),
            lipid_pairs=sum(d["tested"] for d in report["lipids"].values()),
        )
        print(workflow, info["ranking"], "in", round(elapsed, 2), "s", flush=True)
        store(output, info)
        matched[workflow] = info
        del report
        gc.collect()
    a = matched[workflows[0]]
    for b in matched.values():
        assert a["sources"] == b["sources"] and a["scanned"] == b["scanned"] == len(
            project["features"]
        )
        assert a["lipid_keys"] == b["lipid_keys"]
        for engine in ("mist", "ms2query"):
            for field in ("version", "matched", "requested", "hits"):
                assert a["models"][engine][field] == b["models"][engine][field]
    return matched, scans


def reference_check(query, ref, precursor, opts):
    """Apply both spectral screens to one fixed accession and a fresh scan."""
    from metir.match_library import _peaks
    from metir.msdial import compare

    tol = opts["fragmentDa"]
    obs = _peaks(query["peaks"], query.get("precursor") or query["mz"], tol)
    lib = _peaks(ref, precursor, tol)
    metric = compare(obs, lib, tol)
    if not metric:
        m = dict(matched=0, cosine=0.0, coverage=0.0, score=0.0)
    else:
        m = metric[0]
    basic = m["matched"] >= opts["minFragments"] and m["cosine"] >= opts["minCosine"]
    matched_masses = set(metric[1]) if metric else set()
    explained = min(1.0, sum(a * a for mz, a in obs if mz in matched_masses))
    return dict(
        cosine=m["cosine"],
        explained=explained,
        tiers=basic and explained + 1e-12 >= opts.get("minExplained", 0.5),
        peaks=m["matched"],
        coverage=m["coverage"],
        similarity=m["score"],
        basic=basic,
        strict=basic
        and m["coverage"] >= opts["minLipidCoverage"]
        and m["score"] >= opts["minLipidScore"],
    )


def repeat_audit(matched, scans, replicates, opts, workflow):
    """Test the same reference on a different injection, without reranking.

    For each workflow freeze its highest-ranked passing GNPS accession
    before inspecting the other injection. The shared set is defined by
    features. Two policies can select different reference acquisitions.
    """
    from metir import catalogs, gnps

    both = matched["combined"]["records"]
    strict = matched["classic"]["records"]
    checks = []
    with catalogs.Catalog(LIBRARIES).open(opts) as dbs:
        for key, row in matched[workflow]["records"].items():
            ref = row["spectrum"]
            if not ref:
                continue
            if ref["db"] != "GNPS" or key not in scans:
                raise ValueError(
                    "This repeat protocol requires GNPS as the measured library."
                )
            records = gnps.spectra(dbs["gnps"][0], ref["key"], MODE, ref["adduct"])
            _, precursor, peaks = next(r for r in records if r[0] == ref["accession"])
            original = reference_check(scans[key], peaks, precursor, opts)
            if (
                not original[
                    {"classic": "strict", "combined": "basic", "tiers": "tiers"}[
                        workflow
                    ]
                ]
                or abs(original["cosine"] - ref["cosine"]) > 1e-8
            ):
                raise RuntimeError(f"Original spectral match not reproduced for {key}")
            other = strict.get(key, {}).get("spectrum")
            scan = replicates.get("scans", {}).get(key)
            repeat = reference_check(scan, peaks, precursor, opts) if scan else {}
            checks.append(
                dict(
                    feature=key,
                    workflow=workflow,
                    name=ref["name"],
                    inchikey=ref["key"],
                    adduct=ref["adduct"],
                    accession=ref["accession"],
                    rank=ref["rank"],
                    classic_any_hit=bool(other),
                    same_reference=bool(
                        other
                        and other["accession"] == both[key]["spectrum"]["accession"]
                    ),
                    group="Evidence tiers"
                    if workflow == "tiers"
                    else "Shared"
                    if other
                    else "Combined only",
                    **{"initial_" + k: v for k, v in original.items()},
                    other_injection=scan.get("sample") if scan else None,
                    other_scan=scan.get("scan") if scan else None,
                    **{"repeat_" + k: repeat.get(k) for k in original},
                )
            )
    return checks


def per_feature(project, matched, scans):
    """Produce paired review data without copying raw intensities into the CSV."""
    lipid = set(matched["combined"]["lipid_keys"])
    rows = []
    for key, feature in project["features"].items():
        row = dict(
            feature=key,
            mz=feature["mz"],
            rt_min=feature["rt"],
            linked=bool(feature.get("fragment")),
            compatible=key in scans,
            lipid_pass=key in lipid,
        )
        for workflow in WORKFLOWS:
            entry = matched[workflow]["records"].get(key, {})
            for field in (
                "name",
                "key",
                "adduct",
                "count",
                "grade",
                "score",
                "gap",
                "good",
                "basis",
                "reason",
                "tied",
                "verified_leader",
                "leader_cosine",
                "leader_coverage",
                "leader_integrated",
                "leader_matched",
                "mist",
                "ms2query",
                "mist_cosine",
                "mist_lead",
                "query_score",
            ):
                row[workflow + "_" + field] = entry.get(field)
            row[workflow + "_reference"] = (entry.get("spectrum") or {}).get(
                "accession"
            )
        rows.append(row)
    return rows


def metrics(data, scans):
    """Count aligned features rather than distinct compounds or replicates."""
    records = list(data["records"].values())
    return dict(
        features=data["scanned"],
        compatible_ms2=len(scans),
        candidates=data["matched"],
        with_scan_and_candidate=sum(k in scans for k in data["records"]),
        mist_support=sum(r["mist"] for r in records),
        ms2query_support=sum(r["ms2query"] for r in records),
        lipid_pass=len(data["lipid_keys"]),
        local_hit=sum(r["spectrum"] is not None for r in records),
        local_leader=sum(r["verified_leader"] for r in records),
        average=sum(r["grade"] == "Average" for r in records),
        good=sum(r["good"] for r in records),
        poor_with_candidate=sum(r["grade"] == "Poor" for r in records),
        unmatched=data["scanned"] - data["matched"],
        tied=sum(r["tied"] for r in records),
        candidate_pairs=data["ranking"]["evaluated"],
    )


def compare_decisions(results):
    """Report differences on the same features. Ties are not reliable IDs."""
    a, b = [results[wf]["records"] for wf in WORKFLOWS]
    if set(a) != set(b):
        raise ValueError("This project requires an audit of unequal candidate pools.")

    def same(k):
        return (a[k]["key"], a[k]["adduct"]) == (b[k]["key"], b[k]["adduct"])

    verified = {k for k in a if a[k]["spectrum"]}
    strict = {k for k in b if b[k]["spectrum"]}
    if not strict <= verified:
        raise ValueError("A Classic reference escaped the common cosine gate.")
    return dict(
        both_candidates=len(a),
        leader_changes=sum(not same(k) for k in a),
        reference_intersection=len(strict),
        combined_only=len(verified - strict),
        classic_only=len(strict - verified),
        shared_good=sum(a[k]["good"] and b[k]["good"] for k in a),
        grade_changes=sum(a[k]["grade"] != b[k]["grade"] for k in a),
        untied_leader_changes=sum(
            not same(k) and not a[k]["tied"] and not b[k]["tied"] for k in a
        ),
    )


def recurrence(checks, samples):
    """Describe recurrence without treating ions or reused samples as independent.

    Each sensitivity run drops all pairs involving a specified injection,
    whether it supplied the original or the repeat spectrum. Bounds summarize
    influence of individual runs and have no probability interpretation.
    """
    import numpy as np

    stats = []
    sensitivity = []
    for group in ("Shared", "Combined only", "Combined", "Classic"):
        # The two disjoint cohorts fix Combined's accession for a like-for-like
        # check. Workflow totals additionally use each method's own accession.
        selected = [
            x
            for x in checks
            if x["workflow"] == group.lower()
            or (x["group"] == group and x["workflow"] == "combined")
        ]
        pairs = [x for x in selected if x["repeat_cosine"] is not None]
        for rule in ("basic", "strict"):
            field = "repeat_" + rule
            estimates = []
            for sample in samples:
                remaining = [
                    x
                    for x in pairs
                    if sample not in {x["original_injection"], x["other_injection"]}
                ]
                hits = sum(x[field] for x in remaining)
                rate = hits / len(remaining) if remaining else None
                if rate is not None:
                    estimates.append(rate)
                sensitivity.append(
                    dict(
                        group=group,
                        criterion=rule,
                        omitted_sample=sample,
                        n=len(remaining),
                        hits=hits,
                        rate=rate,
                    )
                )
            values = [x["repeat_cosine"] for x in pairs]
            q1, med, q3 = (
                np.percentile(values, [25, 50, 75]).tolist()
                if pairs
                else (None, None, None)
            )
            count = sum(x[field] for x in pairs)
            stats.append(
                dict(
                    group=group,
                    criterion=rule,
                    features=len(selected),
                    evaluated=len(pairs),
                    no_other_scan=len(selected) - len(pairs),
                    hits=count,
                    rate=count / len(pairs) if pairs else None,
                    unique_connectivities=len({x["inchikey"][:14] for x in pairs}),
                    repeat_cosine_q1=q1,
                    repeat_cosine_median=med,
                    repeat_cosine_q3=q3,
                    drop_one_low=min(estimates, default=None),
                    drop_one_high=max(estimates, default=None),
                )
            )
    return stats, sensitivity


def analyze(src, folder, raw_folder=None, recompute=False):
    """Build the paired benchmark, store numeric data and freeze the analysis."""
    sha = file_hash(src)
    project = read(src)
    if {r["mode"] for r in project["features"].values()} != {MODE}:
        raise ValueError("This benchmark requires a single positive-ion project.")
    opts = project_options(project)
    cache = folder / "intermediate"
    cache.mkdir(parents=True, exist_ok=True)
    data, scans = run_workflows(project, opts, cache, sha, recompute)
    samples = project["samples"][MODE]
    counts = {wf: metrics(item, scans) for wf, item in data.items()}
    paired = compare_decisions(data)
    for wf, d in counts.items():
        assert d["candidates"] == d["good"] + d["average"] + d["poor_with_candidate"]
        assert d["local_hit"] <= len(scans)
        print(wf, d)
    print("Paired", paired)
    feature_rows = per_feature(project, data, scans)
    table(cache / "paired-features.csv", feature_rows)
    strong = [row for row in feature_rows if any(row[k + "_good"] for k in WORKFLOWS)]
    with (folder / "good-leaders.csv").open(
        "w", encoding="utf-8-sig", newline=""
    ) as out:
        writer = csv.DictWriter(out, fieldnames=feature_rows[0].keys())
        writer.writeheader()
        writer.writerows(strong)
    summary = []
    for key in counts["combined"]:
        a, b = [counts[wf][key] for wf in WORKFLOWS]
        unit = (
            "structure and adduct pairs"
            if key == "candidate_pairs"
            else "aligned features"
        )
        denom = (
            None
            if key == "candidate_pairs"
            else len(scans)
            if key
            in (
                "local_hit",
                "local_leader",
                "lipid_pass",
                "ms2query_support",
                "mist_support",
                "with_scan_and_candidate",
            )
            else len(feature_rows)
        )
        summary.append(
            dict(
                metric=key,
                unit=unit,
                combined=a,
                classic=b,
                classic_minus_combined=b - a,
                denominator=denom,
                difference_pp=100 * (b - a) / denom if denom else None,
                analysis="paired census",
                p_value="not applicable",
                adjustment="none",
                reason="Shared scans, related ions, no independent identity labels",
                source_sha256=sha,
            )
        )
    table(folder / "comparison.csv", summary)
    second = (
        replicate_data(
            project, injections(project, raw_folder), cache, sha, opts["ppm"], recompute
        )
        if raw_folder
        else {}
    )
    checks = [
        row for wf in WORKFLOWS for row in repeat_audit(data, scans, second, opts, wf)
    ]
    for x in checks:
        x["original_injection"] = project["features"][x["feature"]]["fragment"][
            "sample"
        ]
        x["passes_coverage"] = x["initial_coverage"] >= opts["minLipidCoverage"]
        x["passes_similarity"] = x["initial_similarity"] >= opts["minLipidScore"]
        assert x["original_injection"] != x["other_injection"]
    # Freeze the reference before attributing loss to a threshold. Do not
    # rerank the original hypotheses based on a repeat measurement.
    lost = [x for x in checks if x["group"] == "Combined only"]
    assert len(lost) == paired["combined_only"]
    paired["lost_coverage_only"] = sum(
        not x["passes_coverage"] and x["passes_similarity"] for x in lost
    )
    paired["lost_similarity_only"] = sum(
        x["passes_coverage"] and not x["passes_similarity"] for x in lost
    )
    paired["lost_both"] = sum(
        not x["passes_coverage"] and not x["passes_similarity"] for x in lost
    )
    assert sum(v for k, v in paired.items() if k.startswith("lost_")) == len(lost)
    if checks:
        table(folder / "spectral-audit.csv", checks)
    repeat_stats = []
    if second:
        table(cache / "injection-checks.csv", second["runs"])
        repeat_stats, influence = recurrence(checks, samples)
        table(folder / "recurrence.csv", repeat_stats)
        table(cache / "leave-one-injection-out.csv", influence)
        print(
            "Repeat evaluation",
            [
                (s["group"], s["criterion"], s["hits"], s["evaluated"])
                for s in repeat_stats
            ],
        )
    assert sha == file_hash(src)
    info = {
        wf: {
            k: r[k]
            for k in (
                "settings",
                "version",
                "sources",
                "models",
                "queries",
                "ranking",
                "elapsed",
                "methods",
                "warnings",
                "lipid_pairs",
            )
        }
        for wf, r in data.items()
    }
    result = dict(
        source=src.name,
        sha256=sha,
        stamp=data["combined"]["stamp"],
        workflows=info,
        version=VERSION,
        created=datetime.now(timezone.utc).isoformat(),
        injections=len(samples),
        roles=dict(Counter(x["sample_type"] for x in samples.values())),
        linked=sum(row["linked"] for row in feature_rows),
        metrics=counts,
        paired=paired,
        eligible_repeats=len(set(scans).intersection(second.get("scans", {}))),
        repeat_stamp=second.get("stamp"),
        recurrence=repeat_stats,
        alternate_reference=sum(
            x["workflow"] == "combined"
            and x["classic_any_hit"]
            and not x["same_reference"]
            for x in checks
        ),
        audit_hash=file_hash(folder / "spectral-audit.csv") if checks else None,
    )
    store(cache / "benchmark.json", result)
    return result


def load_bundle(folder, src):
    """Validate a completed local bundle before drawing without model dependencies."""
    bundle = read(folder / "intermediate" / "benchmark.json")
    if (
        bundle["sha256"] != file_hash(src)
        or bundle["version"] != VERSION
        or bundle["stamp"]["code"] != code_stamp()
    ):
        raise ValueError("The study or engine changed. Recompute before plotting.")
    refs = []
    if bundle["audit_hash"]:
        if bundle["audit_hash"] != file_hash(folder / "spectral-audit.csv"):
            raise ValueError(
                "Spectral results changed. Rebuild the audit before plotting."
            )
        with (folder / "spectral-audit.csv").open(
            encoding="utf-8-sig", newline=""
        ) as stream:
            refs = [
                row for row in csv.DictReader(stream) if row["workflow"] == "combined"
            ]
    if len(refs) != bundle["metrics"]["combined"]["local_hit"]:
        raise ValueError("The reference audit is incomplete.")
    return bundle, refs


def render(folder, src):
    """Draw matched features and an orthogonal cross-injection check."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.lines import Line2D
    import numpy as np

    bundle, audit = load_bundle(folder, src)
    m = bundle["metrics"]
    a, b = m["combined"], m["classic"]
    opts = bundle["workflows"]["classic"]["settings"]
    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "font.size": 10,
            "text.color": INK,
            "xtick.color": MUTED,
            "ytick.color": INK,
            "axes.labelcolor": MUTED,
            "svg.fonttype": "none",
            "pdf.fonttype": 42,
        }
    )
    fig = plt.figure(figsize=FIGSIZE, facecolor="white")

    def label(x, y, text, size=10, color=INK, bold=False, **kw):
        """Use consistent figure coordinates for headings and annotations."""
        fig.text(
            x,
            y,
            text,
            fontsize=size,
            color=color,
            weight="bold" if bold else "normal",
            **kw,
        )

    def line(x0, y0, x1, y1):
        """Separate the two independent denominators."""
        fig.add_artist(
            Line2D(
                [x0, x1], [y0, y1], transform=fig.transFigure, lw=0.8, color="#CBD7DF"
            )
        )

    title = src.stem.replace("_", " ").title()
    label(
        0.045,
        0.941,
        "METIR    /    POSITIVE IONS     •     PAIRED WORKFLOW BENCHMARK",
        9,
        MUTED,
        True,
    )
    label(0.045, 0.870, title + "   |   Combined evidence vs Classic", 20, INK, True)
    label(
        0.045,
        0.819,
        f"{bundle['injections']} injections     ·     ±{opts['ppm']:g} ppm precursor     ·     ±{opts['fragmentDa']:g} Da fragments     ·     {a['candidate_pairs']:,} candidate and adduct pairs per workflow",
        10,
        MUTED,
    )
    line(0.045, 0.786, 0.952, 0.786)
    for x, (value, caption) in zip(
        [0.045, 0.279, 0.513, 0.747],
        [
            (a["features"], "Aligned features"),
            (a["candidates"], "With candidates"),
            (a["compatible_ms2"], "Usable MS² spectra"),
            (a["lipid_pass"], "MS-DIAL lipid leads"),
        ],
    ):
        label(x, 0.718, f"{value:,}", 19, INK, True)
        label(x, 0.680, caption, 10, MUTED)
    line(0.045, 0.643, 0.952, 0.643)
    line(0.493, 0.621, 0.493, 0.182)
    label(0.045, 0.585, "A    Spectral support and final decisions", 12, INK, True)
    label(0.045, 0.545, "Number of features, counted once per workflow", 9.5, MUTED)
    ax = fig.add_axes([0.194, 0.229, 0.264, 0.251])
    keys = ["local_hit", "local_leader", "good"]
    top = max(a["local_hit"], b["local_hit"], 1)
    for i, (wf, color) in enumerate(zip(WORKFLOWS, COLORS)):
        values = [m[wf][k] for k in keys]
        y = np.array([2, 1, 0]) + (0.133 if i == 0 else -0.133)
        ax.barh(y, values, height=0.175, color=color)
        for yi, v in zip(y, values):
            ax.text(
                v + 0.029 * top,
                yi,
                f"{v:,}",
                ha="left",
                va="center",
                color=color,
                weight="bold",
            )
    ax.set_xlim(0, top * 1.22)
    ax.set_ylim(-0.45, 2.52)
    ax.set_xticks([])
    ax.set_yticks([2, 1, 0], ["Any rank", "Top candidate", "Good grade"])
    ax.tick_params(length=0, pad=10)
    ax.spines[:].set_visible(False)
    ax.axvline(0, color="#C7D3DD", lw=1)
    for x, name, color in zip(
        [0.045, 0.256], ["Combined evidence", "Classic database"], COLORS
    ):
        label(x, 0.501, "■  " + name, 9.5, color, True)
    label(
        0.045,
        0.193,
        "Good requires the full decision rule, including separation.",
        9,
        MUTED,
    )
    if bundle["recurrence"]:
        label(0.520, 0.585, "B    Does the reference match recur?", 12, INK, True)
        omitted = next(
            s["no_other_scan"]
            for s in bundle["recurrence"]
            if s["group"] == "Combined" and s["criterion"] == "basic"
        )
        label(
            0.520,
            0.545,
            f"Another injection, same GNPS record   ·   {omitted} unavailable",
            9.5,
            MUTED,
        )
        # Position by observed similarity. The small vertical offsets are
        # deterministic and only separate dots with similar horizontal values.
        ax2 = fig.add_axes([0.528, 0.256, 0.396, 0.251])
        lower = (
            0.5
            if all(
                float(r["repeat_cosine"]) >= 0.5 for r in audit if r["repeat_cosine"]
            )
            and opts["minCosine"] >= 0.5
            else 0
        )
        for j, (group, color) in enumerate(
            zip(("Shared", "Combined only"), ("#127065", COLORS[0]))
        ):
            values = sorted(
                float(r["repeat_cosine"])
                for r in audit
                if r["group"] == group and r["repeat_cosine"]
            )
            summary = next(
                s
                for s in bundle["recurrence"]
                if s["group"] == group and s["criterion"] == "basic"
            )
            y = 1 - j
            caption = "Both workflows" if not j else "Combined only"
            ax2.text(lower, y + 0.34, caption, fontsize=9.5, color=color, weight="bold")
            ax2.text(
                1,
                y + 0.34,
                f"{summary['hits']}/{summary['evaluated']} repeated",
                ha="right",
                color=color,
                weight="bold",
                fontsize=9.5,
            )
            ax2.hlines(y, lower, 1, color="#D6DEE5", linewidth=0.9, zorder=0)
            if not values:
                ax2.text(
                    lower + 0.02,
                    y,
                    "No second spectrum",
                    va="center",
                    color=MUTED,
                    fontsize=9,
                )
                continue
            shift = (np.arange(len(values)) * 0.61803398875 % 1 - 0.5) * 0.24
            ax2.scatter(
                values,
                y + shift,
                color=color,
                alpha=0.72,
                s=27,
                edgecolors="white",
                linewidth=0.45,
                zorder=3,
            )
            med = np.median(values)
            ax2.plot([med, med], [y - 0.21, y + 0.21], color=INK, lw=2.2, zorder=4)
        ax2.set_xlim(lower - 0.012, 1.012)
        ax2.set_ylim(-0.39, 1.63)
        ax2.set_xticks(np.linspace(lower, 1, 6))
        ax2.tick_params(axis="x", labelsize=9, length=3, color="#B6C7D1")
        ax2.spines[:].set_visible(False)
        ax2.spines["bottom"].set_visible(True)
        ax2.spines["bottom"].set_color("#BDCED8")
        ax2.set_yticks([])
        for y in (0, 1):
            ax2.vlines(
                opts["minCosine"],
                y - 0.28,
                y + 0.24,
                color="#6D7F8F",
                lw=1,
                linestyles="--",
            )
        label(
            0.520,
            0.193,
            "Repeat cosine     ·     Solid median     ·     Dashed cutoff",
            9,
            MUTED,
        )
    else:
        label(0.520, 0.585, "B    Agreement between workflows", 12, INK, True)
        label(
            0.520,
            0.462,
            f"{bundle['paired']['leader_changes']:,} top candidates changed.",
            12,
        )
        label(
            0.520,
            0.387,
            f"{bundle['paired']['grade_changes']:,} top grades changed.",
            12,
        )
        label(
            0.520, 0.256, "Cross-injection repeat measurements were omitted.", 10, MUTED
        )
    line(0.045, 0.164, 0.952, 0.164)
    label(
        0.045,
        0.117,
        f"Combined requires cosine ≥ {opts['minCosine']:.2f} and ≥ {opts['minFragments']} shared fragments. Classic also requires ≥ {opts['minLipidCoverage']:.0%} coverage and similarity ≥ {opts['minLipidScore']:.2f}.",
        9.5,
        INK,
    )
    if bundle["recurrence"]:
        label(
            0.045,
            0.079,
            "Panel B groups features by the initial screen. Both groups use the Combined reference, frozen before repeat testing, and the same cosine and count rule.",
            8.7,
            MUTED,
        )
    label(
        0.045,
        0.041,
        "Counts describe aligned features. There are no independent identity labels in this project. A repeated spectrum cannot confirm a structure.",
        9,
        MUTED,
    )
    for suffix in FORMATS:
        fig.savefig(folder / ("workflow-comparison." + suffix), dpi=DPI)
    plt.close(fig)


def main():
    """Default to the full paired analysis and rendering, with separate replay."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, default=INPUT)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument(
        "--raw-folder",
        type=Path,
        help="Directory containing the original positive-mode injections",
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--recompute", action="store_true", help="Ignore analysis and model caches"
    )
    group.add_argument(
        "--figures-only", action="store_true", help="Render a completed numeric bundle"
    )
    parser.add_argument(
        "--no-figures",
        action="store_true",
        help="Save numeric results without Matplotlib",
    )
    args = parser.parse_args()
    if args.figures_only and args.no_figures:
        parser.error("Choose either --figures-only or --no-figures.")
    if not args.figures_only:
        analyze(args.project, args.output, args.raw_folder, args.recompute)
    if not args.no_figures:
        render(args.output, args.project)
    print("Saved to", args.output)


if __name__ == "__main__":
    main()
