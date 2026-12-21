"""Non-destructive ion grouping and comparison of two reversed-phase runs.

A feature ID is local to one polarity. All joins below use signed chemistry
and/or complete structure keys. Keep the two quantitative matrices separate.
"""

import math
import re
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from itertools import product

import numpy as np
from scipy.stats import rankdata

from . import pathways
from .io import analysis_inputs
from .reference import ADDUCTS

MODES = ("POS", "NEG")
CARBON = 1.003354835
MAX_EDGES = 100000


def _ion(f):
    mode = f["mode"]
    hit = pathways._candidate(f)
    key = str(hit.get("inchikey") or "").upper().strip()
    pin = str((f.get("reference") or {}).get("inchikey") or "").upper().strip()
    note = ""
    if f.get("status") == "Exclude":
        note = "Excluded in review"
    elif (f.get("reference") or {}).get("kind") == "shared":
        key = ""
        note = "MS² shared name has no exact structure assignment"
    elif hit.get("warning") or (
        f.get("choice") is None
        and f.get("ranking") in ("Tied leaders", "Unresolved order")
    ):
        note = "Unresolved annotation"
    elif key and pin and key != pin:
        note = "Pin disagrees"
    elif key and not re.fullmatch(r"[A-Z]{14}-[A-Z]{10}-[A-Z]", key):
        note = "Incomplete structure key"
    adduct = str(hit.get("adduct") or "").replace(" ", "").replace("−", "-")
    if adduct and adduct not in ADDUCTS[mode]:
        note = note or "Unsupported adduct"
    mz, rt = f.get("mz"), f.get("rt")
    if (
        mz is not None
        and (not math.isfinite(mz) or mz <= 0)
        or rt is not None
        and (not math.isfinite(rt) or rt < 0)
    ):
        raise ValueError(f"Check m/z and RT for {f['key']}.")
    return {
        "id": f["key"],
        "mode": mode,
        **pathways._label(f),
        "key": key,
        "code": pathways._crosswalk().get(key) if key and not note else None,
        "mz": mz,
        "rt": rt,
        "adduct": adduct,
        "reason": note,
        "root": f["key"],
        "role": "Single",
        "ppm": None,
        "dt": None,
        "n": 0,
        "rho": None,
    }


def _forms(ion, wide):
    if ion["mz"] is None:
        return {}
    offsets = ADDUCTS[ion["mode"]]
    known = ion["adduct"]
    names = [known] if known else list(offsets) if wide else [next(iter(offsets))]
    return {
        name: ion["mz"] - offsets[name] for name in names if ion["mz"] > offsets[name]
    }


def _rho(a, b, pairs):
    vals = [
        (a[x], b[y]) for x, y in pairs if (a.get(x) or 0) > 0 and (b.get(y) or 0) > 0
    ]
    n = len(vals)
    if n < 6:
        return n, None
    ranks = rankdata(vals, axis=0)
    ranks -= ranks.mean(axis=0)
    x, y = ranks.T
    denom = math.sqrt((x @ x) * (y @ y))
    return n, float(np.clip((x @ y) / denom, -1, 1)) if denom else None


def _pairs(samples, field):
    # A subject recorded at several timepoints needs a separate specimen ID.
    # Dropping duplicates in both modes prevents accidental many-to-many joins.
    def unique(rows):
        result = {}
        for name, meta in rows.items():
            value = str(meta.get(field) if field else name).strip()
            if value.lower() not in ("", "na", "n/a", "none", "null", "nan"):
                result[value] = name if value not in result else None
        return {k: v for k, v in result.items() if v}

    a, b = map(unique, samples)
    return [(v, b[k]) for k, v in a.items() if k in b]


def _families(ions, areas, samples, ppm, rt, minimum, progress):
    """Link directly to monoisotopic parents. Allow isotopes on adducts."""
    ordered = sorted(
        (
            r
            for r in ions
            if not r["reason"] and r["mz"] is not None and r["rt"] is not None
        ),
        key=lambda r: (r["mz"], r["id"]),
    )
    masses = [r["mz"] for r in ordered]
    pairs = [(s, s) for s in samples]
    proposals = defaultdict(list)
    evidence = []
    for i, base in enumerate(ordered):
        if i % 500 == 0:
            progress(i / max(1, len(ordered)))
        offsets = ADDUCTS[base["mode"]]
        proton = next(iter(offsets))
        forms = [
            (CARBON, "¹³C M+1", base["adduct"]),
            (2 * CARBON, "¹³C M+2", base["adduct"]),
        ]
        if base["adduct"] in ("", proton) and base["mz"] > offsets[proton]:
            forms.extend(
                (v - offsets[proton], "Adduct", k)
                for k, v in offsets.items()
                if k != proton
            )
        for step, role, adduct in forms:
            target = base["mz"] + step
            width = target * ppm / 1e6
            for j in range(
                bisect_left(masses, target - width),
                bisect_right(masses, target + width),
            ):
                child = ordered[j]
                dt = child["rt"] - base["rt"]
                if abs(dt) > rt or j <= i:
                    continue
                if len(evidence) >= MAX_EDGES:
                    raise ValueError(
                        "Too many ion hypotheses. Tighten ppm or RT tolerance."
                    )
                status = "Possible"
                if child["key"] and base["key"] and child["key"] != base["key"]:
                    status = "Different keys"
                if adduct and child["adduct"] and child["adduct"] != adduct:
                    status = "Different adducts"
                n, rho = _rho(
                    areas.get(base["id"], {}), areas.get(child["id"], {}), pairs
                )
                if rho is not None and rho < minimum:
                    status = "Low correlation"
                edge = {
                    "parent": base["id"],
                    "child": child["id"],
                    "role": role,
                    "adduct": adduct or child["adduct"],
                    "ppm": (child["mz"] - target) / target * 1e6,
                    "dt": dt,
                    "n": n,
                    "rho": rho,
                    "status": status,
                }
                evidence.append(edge)
                if status == "Possible":
                    proposals[j].append((i, edge))
    # Process in increasing mass order. An M+1 cannot recruit another root.
    by_id = {x["id"]: x for x in ordered}
    for j in sorted(proposals):
        candidates = proposals[j]
        child = ordered[j]
        eligible = []
        for i, edge in candidates:
            parent = ordered[i]
            root = by_id[parent["root"]]
            # An isotope of an adduct can join the same family only when
            # its time agrees with the original root as well as that adduct.
            if parent["role"] in ("¹³C M+1", "¹³C M+2", "Ambiguous") or (
                parent["role"] == "Adduct" and edge["role"] == "Adduct"
            ):
                edge["status"] = "Indirect"
            elif abs(root["rt"] - child["rt"]) > rt:
                edge["status"] = "Indirect RT mismatch"
            elif (
                root.get("familyKey")
                and child["key"]
                and root["familyKey"] != child["key"]
            ):
                edge["status"] = "Different keys"
            elif (
                edge["role"] == "Adduct"
                and parent["adduct"]
                and parent["adduct"] != next(iter(ADDUCTS[parent["mode"]]))
            ):
                edge["status"] = "Different adducts"
            elif edge["role"] == "¹³C M+2" and not parent.get("m1"):
                edge["status"] = "Missing M+1"
            elif (
                parent["adduct"]
                and edge["role"] != "Adduct"
                and edge["adduct"]
                and parent["adduct"] != edge["adduct"]
            ):
                edge["status"] = "Different adducts"
            else:
                eligible.append((parent, edge))
        if len(eligible) > 1:
            child["role"] = "Ambiguous"
            for _, edge in eligible:
                edge["status"] = "Ambiguous"
        elif eligible:
            parent, edge = eligible[0]
            if edge["role"] == "Adduct":
                parent["adduct"] = next(iter(ADDUCTS[parent["mode"]]))
            elif edge["adduct"]:
                parent["adduct"] = edge["adduct"]
            if edge["role"] == "¹³C M+1":
                parent["m1"] = True
            root = by_id[parent["root"]]
            root["role"] = "Parent"
            if child["key"]:
                root["familyKey"] = child["key"]
            edge["status"] = "Grouped"
            child.update(
                root=root["id"],
                role=edge["role"],
                adduct=edge["adduct"] or parent["adduct"],
                ppm=edge["ppm"],
                dt=edge["dt"],
                n=edge["n"],
                rho=edge["rho"],
            )
    for r in ordered:
        r.pop("m1", None)
        r.pop("familyKey", None)
    return evidence


def _cross(roots, areas, pairs, ppm, rt, shift, wide, minimum, progress):
    """Search neutral masses, then require reciprocal uniqueness within a tier."""
    pos, neg = roots
    by_key = defaultdict(list)
    axis = []
    for j, r in enumerate(neg):
        if r["key"]:
            by_key[r["key"]].append(j)
        if r["rt"] is not None:
            axis.extend((mass, j, adduct) for adduct, mass in _forms(r, wide).items())
    axis.sort()
    masses = [a[0] for a in axis]
    links = []
    for i, a in enumerate(pos):
        if i % 250 == 0:
            progress(i / max(1, len(pos)))
        forms = _forms(a, wide)
        hits = set(by_key.get(a["key"], []))
        if a["rt"] is not None:
            for mass in forms.values():
                width = mass * ppm / 1e6
                for k in range(
                    bisect_left(masses, mass - width),
                    bisect_right(masses, mass + width),
                ):
                    j = axis[k][1]
                    if abs(neg[j]["rt"] - a["rt"] - shift) <= rt:
                        hits.add(j)
        for j in sorted(hits):
            if len(links) >= MAX_EDGES:
                raise ValueError(
                    "Too many cross-mode hypotheses. Reduce the tolerances."
                )
            b = neg[j]
            same = bool(a["key"]) and a["key"] == b["key"]
            different = bool(a["key"] and b["key"]) and not same
            dt = b["rt"] - a["rt"] - shift if None not in (a["rt"], b["rt"]) else None
            options = sorted(
                (abs((y - x) / x), u, v, (x + y) / 2, (y - x) / x * 1e6)
                for (u, x), (v, y) in product(forms.items(), _forms(b, wide).items())
            )
            _, u, v, mass, err = options[0] if options else (None, "", "", None, None)
            n, rho = _rho(areas.get(a["id"], {}), areas.get(b["id"], {}), pairs)
            status = "Key" if same else "Mass + RT"
            reason = ""
            if different:
                reason = "Different structure keys"
            elif dt is not None and abs(dt) > rt:
                reason = "RT mismatch"
            elif err is not None and abs(err) > ppm:
                reason = "Mass mismatch"
            elif rho is not None and rho < minimum:
                reason = "Low correlation"
            elif len(options) > 1 and options[1][0] * 1e6 <= ppm:
                reason = "Multiple adduct explanations"
            if reason:
                status = (
                    "Conflict"
                    if reason != "Multiple adduct explanations"
                    else "Ambiguous"
                )
            elif dt is None or err is None:
                reason = "Missing mass or RT check"
            links.append(
                {
                    "pos": a["id"],
                    "neg": b["id"],
                    "status": status,
                    "reason": reason,
                    "key": a["key"] if same else "",
                    "name": pathways._preferred_name((a, b)),
                    "posForm": u,
                    "negForm": v,
                    "mass": mass,
                    "ppm": err,
                    "dt": dt,
                    "n": n,
                    "rho": rho,
                }
            )
    locked = set()
    for tier in ("Key", "Mass + RT"):
        candidates = [r for r in links if r["status"] == tier]
        counts = Counter(r[k] for r in candidates for k in ("pos", "neg"))
        for r in candidates:
            ends = (r["pos"], r["neg"])
            if any(k in locked or counts[k] > 1 for k in ends):
                r.update(
                    status="Ambiguous", reason="Competing family or stronger evidence"
                )
        locked.update(counts)
    return sorted(
        links,
        key=lambda x: (
            ["Key", "Mass + RT", "Ambiguous", "Conflict"].index(x["status"]),
            abs(x["ppm"] or 0),
        ),
    )


def _panels(project, ions, links, opts, progress):
    # All mapped compounds give coverage. For inference use the identical
    # intersection of testable, structurally linked units in both modes.
    kind = "gmt" if opts["gmt"].strip() else "panels"
    catalog = pathways._catalog(kind, opts["gmt"])
    codes = {x["id"]: x["code"] for x in ions if x["code"]}
    matched = {
        r["pos"]: r["neg"] for r in links if r["status"] == "Key" and r["pos"] in codes
    }
    overlap = {codes[k] for k in matched}
    universe = [
        {x["code"] for x in ions if x["mode"] == m and x["code"]} for m in MODES
    ]
    scores = [{}, {}]
    warnings = []
    counts = []
    if opts["factor"] and overlap:
        allowed = set(matched) | set(matched.values())
        settings = {
            "kind": kind,
            "gmt": opts["gmt"],
            "factor": opts["factor"],
            "levels": opts["levels"],
            "method": opts["method"],
            "pair": opts["pair"],
            "min": 2,
        }
        clean = {"features": {}, "samples": {}}
        for mode in MODES:
            feats, samples = analysis_inputs(project, mode, paired=True)
            clean["features"].update(
                {f["key"]: f for f in feats if f["key"] in allowed}
            )
            clean["samples"][mode] = samples
        try:
            # Drop incomplete or constant compounds jointly before fitting. A
            # compound represented by several ions still gets only one vote.
            runs = []
            for i, mode in enumerate(MODES):
                progress(66 + i * 7, f"Checking eligible compounds · R{mode}")
                runs.append(pathways.run(clean, mode, settings))
            units = [{x["unit"] for x in run["members"]} for run in runs]
            shared = units[0] & units[1]
            if units[0] != units[1]:
                if not shared:
                    raise ValueError(
                        "No complete varying compounds shared across modes."
                    )
                clean["features"] = {
                    k: f for k, f in clean["features"].items() if codes[k] in shared
                }
                runs = [pathways.run(clean, m, settings) for m in MODES]
            counts = [r["counts"] for r in runs]
            for i, run in enumerate(runs):
                scores[i] = {x["name"]: x for x in run["results"]}
                by_compound = {x["unit"]: x for x in run["members"]}
                for row in links:
                    if row["status"] == "Key" and (
                        member := by_compound.get(codes.get(row["pos"]))
                    ):
                        row[MODES[i] + "log2Delta"] = member["delta"]
                        row[MODES[i] + "q"] = member["q"]
        except ValueError as exc:
            warnings.append(f"{mode} · {exc}")
    rows = []
    for name, map_id, expected, context in catalog:
        present = [sorted(set(expected) & u) for u in universe]
        common = sorted(set(expected) & overlap)
        row = {
            "name": name,
            "map": map_id,
            "context": context,
            "expected": len(expected),
            "pos": len(present[0]),
            "neg": len(present[1]),
            "posCodes": " ".join(present[0]),
            "negCodes": " ".join(present[1]),
            "shared": len(common),
            "codes": " ".join(common),
            "used": 0,
            "usedCodes": "",
        }
        for mode, score in zip(MODES, scores):
            result = score.get(name, {})
            if result.get("scores"):
                row["used"] = result["size"]
                row["usedCodes"] = " ".join(
                    sorted(set(expected) - set(result["absent"]))
                )
            for key in ("delta", "q", "low", "high"):
                row[mode + key] = result.get(key)
        state = "Coverage only"
        if row["used"] >= 2:
            state = "Untestable"
            if row["POSq"] is not None and row["NEGq"] is not None:
                d = row["POSdelta"] * row["NEGdelta"]
                state = "Same direction" if d > 0 else "Opposite" if d < 0 else "Flat"
        row["pattern"] = state
        rows.append(row)
    rows.sort(
        key=lambda r: (
            -r["used"],
            -r["shared"],
            -min(r["pos"], r["neg"]),
            -max(r["pos"], r["neg"]),
            r["name"],
        )
    )
    if opts["factor"] and not overlap:
        warnings.append(
            "No common KEGG compounds passed structure and consistency checks. Showing coverage only."
        )
    return rows, counts, warnings


def _changes(project, links, ions, opts):
    """Compare fitted changes without combining p values or recycling aliases."""
    groups = []
    source = opts["contrast"]
    if source:
        for mode in MODES:
            choices = project.get("results", {}).get(mode, {}).get("groups", [])
            group = next((x for x in choices if x["name"] == source), None)
            if not group or group.get("descriptive"):
                raise ValueError(
                    "Choose one non-descriptive source contrast available in both modes."
                )
            groups.append(group["data"])
    compounds = {x["id"]: x["code"] for x in ions}
    result = []
    for link in links:
        if link["status"] != "Key":
            continue
        row = {
            "name": link["name"],
            "pos": link["pos"],
            "neg": link["neg"],
            "code": compounds[link["pos"]],
            "key": link["key"],
        }
        for i, mode in enumerate(MODES):
            if source:
                values = groups[i].get(row[mode.lower()][4:])
                if values:
                    delta, _, q, order, orderq, _ = values
                    row.update(
                        {
                            mode + "delta": delta,
                            mode + "q": q,
                            mode + "order": order,
                            mode + "orderQ": orderq,
                        }
                    )
            else:
                row[mode + "delta"] = link.get(mode + "log2Delta")
                row[mode + "q"] = link.get(mode + "q")
        if any(row.get(m + "delta") is None for m in MODES):
            continue
        product = row["POSdelta"] * row["NEGdelta"]
        row["pattern"] = (
            "Same direction" if product > 0 else "Opposite" if product < 0 else "Flat"
        )
        row["bothBH"] = all(
            row.get(m + "q") is not None and row[m + "q"] < 0.05 for m in MODES
        )
        if source:
            row["stable"] = None
            if all(
                row.get(m + "order") is not None and row.get(m + "orderQ") is not None
                for m in MODES
            ):
                row["stable"] = row["bothBH"] and all(
                    row[m + "order"] * row[m + "delta"] > 0 and row[m + "orderQ"] < 0.05
                    for m in MODES
                )
        result.append(row)
    return sorted(result, key=lambda r: (not r["bothBH"], r["pattern"], r["name"]))


def _saved(project, table, label):
    rows = {}
    for mode in MODES:
        for record in project.get("saved", {}).get(mode, {}).get(table, []):
            if record.get(label):
                rows.setdefault(record[label], {"name": record[label]})[mode] = record
    return list(rows.values())


def run(project, options, progress=lambda *_: None):
    """Build a reproducible snapshot without editing the study or its review state."""
    opts = {
        "ppm": 5,
        "rt": 0.1,
        "shift": 0,
        "minimum": 0.5,
        "wide": True,
        "specimen": "",
        "factor": "",
        "levels": [],
        "pair": "",
        "method": "Welch",
        "gmt": "",
        "contrast": "",
        "plotFilter": "No images or notes",
    }
    opts.update({k: v for k, v in options.items() if k in opts})
    ppm, rt, shift, minimum = (
        float(opts[k]) for k in ("ppm", "rt", "shift", "minimum")
    )
    if not (0 < ppm <= 100 and 0 < rt <= 5 and abs(shift) <= 30 and -1 <= minimum <= 1):
        raise ValueError(
            "Check ppm (0–100), RT (0–5 min), offset (±30 min) and minimum ρ (−1 to 1)."
        )
    if opts["method"] not in ("Welch", "Paired") or not isinstance(opts["wide"], bool):
        raise ValueError("Choose Welch or paired analysis and a valid adduct library.")
    if opts["factor"] and (len(opts["levels"]) != 2 or len(set(opts["levels"])) != 2):
        raise ValueError("Select two distinct groups.")
    if len(project["features"]) > 100000:
        raise ValueError("Choose up to 100,000 features across the two polarities.")
    samples, areas, ions, roots, edges, coverage = [], {}, [], [], [], {}
    for i, mode in enumerate(MODES):
        progress(5 + 20 * i, f"Reading R{mode} · structure keys and sample roles")
        feats, meta = analysis_inputs(project, mode, paired=True)
        samples.append(meta)
        areas.update({f["key"]: f["areas"] for f in feats})
        processed = bool(project.get("processing", {}).get(mode))
        rows = []
        for k, f in project["features"].items():
            if f["mode"] != mode:
                continue
            if k != mode + "/" + f["id"] or k != f["key"]:
                raise ValueError("Check polarity and feature IDs in the source study.")
            r = _ion(f)
            if processed and f.get("aligned") and k not in areas:
                r["reason"] = "Removed by processing"
            rows.append(r)
        if not rows and not project.get("saved", {}).get(mode):
            raise ValueError(f"Import R{mode} into this study first.")
        edges.extend(
            _families(
                rows,
                areas,
                meta,
                ppm,
                rt,
                minimum,
                lambda x, i=i, mode=mode: progress(
                    9 + 20 * i + int(x * 15), f"Grouping R{mode} · isotopes and adducts"
                ),
            )
        )
        heads = [
            r
            for r in rows
            if r["id"] == r["root"] and not r["reason"] and r["role"] != "Ambiguous"
        ]
        # A structure may have been assigned only on a sodium or formate
        # channel. Use the actual annotated ion for the cross-mode check.
        reps = {r["id"]: r for r in heads}
        for child in rows:
            if (
                child["role"] == "Adduct"
                and child["key"]
                and not reps[child["root"]]["key"]
            ):
                reps[child["root"]] = child
        roots.append(list(reps.values()))
        ions.extend(rows)
        coverage[mode] = {
            "total": len(rows),
            "coordinates": sum(None not in (r["mz"], r["rt"]) for r in rows),
            "keys": len({r["key"] for r in rows if r["key"] and not r["reason"]}),
            "grouped": sum(r["id"] != r["root"] for r in rows),
            "families": sum(r["role"] == "Parent" for r in heads),
            "skipped": sum(bool(r["reason"]) for r in rows),
            "samples": len(meta),
            "processed": processed,
        }
    pairs = _pairs(samples, opts["specimen"])
    # Conflicting assignments would make a directional comparison misleading.
    if factor := opts["factor"]:
        mismatches = sum(
            samples[0][a].get(factor) != samples[1][b].get(factor) for a, b in pairs
        )
        if mismatches:
            raise ValueError(
                f"{mismatches} matched specimens have different {factor} labels. Correct Metadata or choose the correct specimen ID."
            )
    progress(46, "Comparing candidate structures and neutral masses")
    links = _cross(
        roots,
        areas,
        pairs,
        ppm,
        rt,
        shift,
        opts["wide"],
        minimum,
        lambda x: progress(46 + int(x * 16), "Checking reciprocal matches"),
    )
    progress(63, "Mapping individual compounds to panels")
    panels, counts, warnings = _panels(project, ions, links, opts, progress)
    progress(86, "Comparing saved ASCA+ summaries")
    changes = _changes(project, links, ions, opts)
    result = {
        "changes": changes,
        "coverage": coverage,
        "ions": ions,
        "edges": edges,
        "links": links,
        "panels": panels,
        "counts": counts,
        "matchedSamples": len(pairs),
        "settings": opts,
        "warnings": warnings,
        "effects": _saved(project, "effects", "Effect"),
        "contrasts": _saved(project, "contrasts", "Contrast"),
    }
    progress(94, "Illustrating the interpretation report")
    from .dual_report import report

    result["report"] = report(
        result,
        project.get("title", ""),
        project.get("demo", False),
        project.get("figures", [])
        if opts["plotFilter"] != "No images or notes"
        else [],
    )
    return result
