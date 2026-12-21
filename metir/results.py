"""Read a saved ASCA+ export layout without evaluating workbook formulas.

Each (polarity, source contrast, row ID) is one observation. The stratified
export often repeats a source comparison with a presentation-friendly name.
Keep aliases for traceability. Never count them a second time.
"""

import io
import math
import re
from zipfile import ZipFile

from .io import feature, number, rows


def sheet_records(ws):
    records = ws.iter_rows(values_only=True)
    names = [str(x or "").strip() for x in next(records, ())]
    if not all(names) or len(set(names)) != len(names):
        raise ValueError(f"{ws.title} needs unique nonempty column names.")
    for values in records:
        if any(x is not None for x in values):
            yield dict(zip(names, values))


def probability(value):
    v = number(value)
    if v is not None and not 0 <= v <= 1:
        raise ValueError("p, BH and detection fractions must be between 0 and 1.")
    return v


def reconcile(f, mz, rt, *, rounded=False):
    """Allow figure rounding, but stop a join if the same ID maps to another peak."""
    for k, v, tolerance in (("mz", mz, 0.00006), ("rt", rt, 0.0051)):
        if v is None:
            continue
        if v < 0 or (k == "mz" and v == 0):
            raise ValueError(f"Invalid {k} for {f['key']}.")
        old = f[k]
        # Some CSV exports use six significant figures. Account for the last
        # retained decimal without relaxing checks for full-precision workbooks.
        if k == "mz" and v and (rounded or f.get("csvMass")):
            tolerance += 0.5 * 10 ** (math.floor(math.log10(v)) - 5)
        if old is not None and abs(old - v) > tolerance:
            raise ValueError(
                f"Conflicting {k} for {f['key']}. Check file and polarity."
            )
        if not f.get("aligned"):
            f[k] = v
            if k == "mz":
                f["csvMass"] = rounded


def load_results(p, mode, filename, content):
    from openpyxl import load_workbook

    if mode in p.get("results", {}):
        raise ValueError(
            "This polarity already has results. Start a new study to replace them."
        )
    if re.search(r"RP?" + ("POS" if mode == "NEG" else "NEG"), filename.upper()):
        raise ValueError("Polarity disagrees with the filename.")
    feature_cache = {}
    groups = {}
    effects = []
    repeats = count = 0
    selections = []
    xlsx = filename.lower().endswith(".xlsx")

    def resolve(row):
        key = str(
            row.get("Feature_ID") if row.get("Feature_ID") is not None else ""
        ).strip()
        if key not in feature_cache:
            feature_cache[key] = feature(p, mode, key)
        f = feature_cache[key]
        reconcile(f, number(row.get("mz")), number(row.get("RT")), rounded=not xlsx)
        if row.get("Annotation"):
            f["annotation"] = str(row["Annotation"])
        if row.get("Detection_fraction") is not None:
            f["detection"] = probability(row.get("Detection_fraction"))
        return f

    def consume(records):
        nonlocal repeats, count
        for row in records:
            if not {"Feature_ID", "Contrast", "BH", "Log2FC"} <= row.keys():
                raise ValueError(
                    "Use Contrasts_all_features with Feature_ID, Contrast, Log2FC and BH."
                )
            count += 1
            f = resolve(row)
            name = str(row["Contrast"] or "").strip()
            if not name:
                raise ValueError("A contrast name is missing.")
            source = str(row.get("Source_Contrast") or "").strip() or name
            family = str(row.get("Family") or "")
            descriptive = "descript" in (family + str(row.get("Stratum") or "")).lower()
            group = groups.setdefault(
                source,
                {
                    "name": source,
                    "aliases": [],
                    "family": family,
                    "descriptive": descriptive,
                    "data": {},
                },
            )
            if name != source and name not in group["aliases"]:
                group["aliases"].append(name)
            if name == source:
                group["family"] = family
            # Keep columnar values small enough to save the complete study.
            # The index order is named in the exported schema below.
            values = [
                number(row["Log2FC"]),
                probability(row.get("p")),
                probability(row["BH"]),
                number(row.get("Log2FC_with_order")),
                probability(row.get("BH_with_order")),
                number(row.get("SE_log2")),
            ]
            previous = group["data"].get(f["id"])
            if previous is not None:
                if previous != values or group["descriptive"] != descriptive:
                    raise ValueError(
                        f"Conflicting duplicate for {source}, ID {f['id']}."
                    )
                repeats += 1
            else:
                group["data"][f["id"]] = values

    if xlsx:
        with ZipFile(io.BytesIO(content)) as archive:
            if sum(i.file_size for i in archive.infolist()) > 900 * 1024**2:
                raise ValueError(
                    "Workbook too large. Import the full contrast CSV instead."
                )
        workbook = load_workbook(
            io.BytesIO(content), read_only=True, data_only=True, keep_links=False
        )
        try:
            if "Contrasts_all_features" not in workbook:
                raise ValueError(
                    "Missing sheet Contrasts_all_features. Use the complete ASCA+ results file."
                )
            consume(sheet_records(workbook["Contrasts_all_features"]))
            if "Effects_summary" in workbook:
                for row in sheet_records(workbook["Effects_summary"]):
                    if not row.get("Effect"):
                        raise ValueError("Missing Effect in Effects_summary.")
                    effects.append(
                        dict(
                            Effect=str(row["Effect"]),
                            **{
                                k: number(row.get(k))
                                for k in (
                                    "DF",
                                    "Adjusted_SS_percent",
                                    "Partial_R2",
                                    "Permutation_p",
                                    "Permutation_BH",
                                    "N_features_BH_F",
                                    "Adjusted_SS_percent_with_order",
                                    "Feature_rank_rho_with_order",
                                )
                            },
                        )
                    )
            # Read the saved selections directly. Sorting a rounded q column
            # again can change tie order and the list displayed in a heatmap.
            for sheet, field, kind in [
                ("Heatmap_feature_selection", "Comparison", "Heatmap"),
                ("Interaction_profile_candidates", "Best_contrast", "Profile"),
            ]:
                if sheet in workbook:
                    for row in sheet_records(workbook[sheet]):
                        fid = resolve(row)["id"]
                        selections.append(
                            ["9ter", kind, str(row.get(field) or ""), fid]
                        )
            for name in workbook.sheetnames:
                if not re.match(r"^E\d+_", name):
                    continue
                candidates = []
                for row in sheet_records(workbook[name]):
                    term = str(row.get("Effect") or "").strip()
                    if not term:
                        raise ValueError(f"Missing Effect in {name}.")
                    f = resolve(row)
                    entry = f["effects"].setdefault(term, {})
                    if entry.get("source") not in (None, "figure"):
                        raise ValueError(
                            f"Effect already loaded for {f['key']} and {term}."
                        )
                    entry.update(
                        source="workbook",
                        section="8",
                        rank=number(row.get("Rank")),
                        share=number(row.get("Contribution_percent")),
                        loading=number(row.get("Loading_SC1")),
                        partial=number(row.get("Partial_R2")),
                        q=probability(row.get("BH_F_exploratory")),
                        qOrder=probability(row.get("BH_F_with_order")),
                    )
                    candidates.append(
                        (f["id"], entry, number(row.get("Effect_matrix_SS")))
                    )
                if not candidates:
                    continue
                ranked = sorted(
                    (c for c in candidates if c[1]["rank"] is not None),
                    key=lambda c: c[1]["rank"],
                )
                selections.extend(
                    ["8", "Partial R² · top 15", term, c[0]] for c in ranked[:15]
                )
                if any(
                    e["Effect"] == term and e["Permutation_p"] is not None
                    for e in effects
                ):
                    selections.extend(
                        ["8", "Partial R² · profiles", term, c[0]] for c in ranked[:6]
                    )
                multi = any(e["Effect"] == term and (e["DF"] or 0) > 1 for e in effects)
                if multi:
                    ordered = sorted(
                        (c for c in candidates if c[2] is not None), key=lambda c: -c[2]
                    )
                    selections.extend(
                        ["8", "Effect SS · top 10", term, c[0]] for c in ordered[:10]
                    )
                else:
                    ordered = sorted(
                        (c for c in candidates if c[1]["loading"] is not None),
                        key=lambda c: -abs(c[1]["loading"]),
                    )
                    selections.extend(
                        ["8", "Absolute SC1 · top 15", term, c[0]] for c in ordered[:15]
                    )
        finally:
            workbook.close()
    else:
        consume(rows(content))

    if not count:
        raise ValueError("No comparison results found.")
    saved = p.setdefault("saved", {}).setdefault(mode, {})
    # Catch accidental joins to another experiment even if a few IDs overlap.
    sizes = {
        int(r["N_features"]) for r in saved.get("contrasts", []) if r.get("N_features")
    }
    if sizes and any(len(g["data"]) not in sizes for g in groups.values()):
        raise ValueError(
            "Feature counts differ from the notebook. Use the full matched export."
        )
    for fig in p["figures"]:
        if (
            fig["mode"] == mode
            and fig.get("confirmed")
            and any(x not in feature_cache for x in fig["confirmed"])
        ):
            raise ValueError(
                "A verified notebook ID is missing from this results file."
            )
    if effects:
        saved["effects"] = effects
    p.setdefault("results", {})[mode] = {
        "columns": [
            "Log2FC",
            "p",
            "BH",
            "Log2FC_with_order",
            "BH_with_order",
            "SE_log2",
        ],
        "groups": list(groups.values()),
        "selections": selections + concordance_ids(groups),
        "duplicates": repeats,
        "rows": count - repeats,
    }
    return count


# Monoisotopic steps for singly charged ions. A match is a screening flag,
# never a structure assignment or an instruction to throw away an observation.
COMMON = [
    ("¹³C", 1.003354835),
    ("CH₂", 14.015650064),
    ("C₂H₄O", 44.02621475),
    ("2 × C₂H₄O", 88.05242950),
    ("H₂O", 18.01056468),
]
ADDUCTS = {
    "POS": [("Na ↔ H", 21.981944), ("K ↔ H", 37.955881), ("NH₄ ↔ H", 17.026549)],
    "NEG": [("formate ↔ H", 46.005479), ("Cl ↔ H", 35.976678)],
}


def correlations(pending):
    """Batch complete pairs by length so every rank has the correct tie set."""
    if not pending:
        return
    from scipy.stats import rankdata

    for group in pending.values():
        ranks = rankdata([pairs for _, pairs in group], axis=1)
        ranks -= ranks.mean(axis=1, keepdims=True)
        for (edge, _), r in zip(group, ranks):
            x, y = r.T
            denom = math.sqrt((x @ x) * (y @ y))
            if denom > 0:
                edge["rho"] = max(-1.0, min(1.0, float(x @ y) / denom))
    pending.clear()


def ion_links(p, mode, ppm=5, minutes=0.08):
    """Vectorized mass windows. Rank only positive paired areas, in bounded batches."""
    from collections import defaultdict

    import numpy as np

    fs = sorted(
        (
            f
            for f in p["features"].values()
            if f["mode"] == mode and f.get("mz") and f.get("rt") is not None
        ),
        key=lambda f: f["mz"],
    )
    masses = np.array([f["mz"] for f in fs])
    names, steps = zip(*(COMMON + ADDUCTS[mode]))
    edges = []
    pending = defaultdict(list)
    size = 0
    for start in range(0, len(fs), 4096):
        targets = masses[start : start + 4096, None] + steps
        tol = targets * ppm / 1e6
        left = masses.searchsorted(targets - tol)
        right = masses.searchsorted(targets + tol, side="right")
        for i, k in zip(*np.nonzero(left < right)):
            f = fs[start + i]
            target = float(targets[i, k])
            for j in range(left[i, k], right[i, k]):
                g = fs[j]
                dt = abs(f["rt"] - g["rt"])
                if dt > minutes or f is g:
                    continue
                other = g["areas"]
                pairs = [
                    (x, y)
                    for s, x in f["areas"].items()
                    if (x or 0) > 0 and ((y := other.get(s)) or 0) > 0
                ]
                edge = {
                    "left": f["id"],
                    "right": g["id"],
                    "step": names[k],
                    "delta": g["mz"] - f["mz"],
                    "ppm": (g["mz"] - target) / target * 1e6,
                    "dt": dt,
                    "n": len(pairs),
                    "rho": None,
                }
                edges.append(edge)
                if len(pairs) >= 6:
                    pending[len(pairs)].append((edge, pairs))
                    size += len(pairs)
                    if size >= 32000:
                        correlations(pending)
                        size = 0
    correlations(pending)
    p.setdefault("ions", {})[mode] = {
        "edges": edges,
        "measured": len(fs),
        "ppm": ppm,
        "minutes": minutes,
    }


def concordance_ids(groups):
    """Recover concordance annotations in source row order, including ties.

    Adjacent panels compare the two levels along each dimension, holding the
    other fixed. Preserve the exploratory fallback when neither axis has hits.
    """
    import itertools

    panel_groups = {}
    for key, group in groups.items():
        if "|cell_" in key:
            name, cell = key.split("|cell_", 1)
            if cell.count("_") == 1:
                panel_groups.setdefault(name, {})[cell] = group["data"]
    rows = []
    for name, cells in panel_groups.items():
        for a, b in itertools.combinations(cells, 2):
            if sum(x != y for x, y in zip(a.split("_"), b.split("_"))) != 1:
                continue
            eligible = []
            for fid, x in cells[a].items():
                y = cells[b].get(fid)
                if y is None or x[0] is None or y[0] is None:
                    continue
                qa = x[2] if x[2] is not None else 1
                qb = y[2] if y[2] is not None else 1
                eligible.append((fid, min(qa, qb), abs(x[0] - y[0])))
            hits = [c for c in eligible if c[1] < 0.05]
            top = (
                sorted(hits, key=lambda c: c[1])[:6]
                if hits
                else sorted(eligible, key=lambda c: -c[2])[:5]
            )
            label = "Concordance" if hits else "Concordance · exploratory"
            rows.extend(["9ter", label, f"{name} | {a} vs {b}", c[0]] for c in top)
    return rows
