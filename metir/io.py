"""Polarity-specific imports, SIRIUS ranking and explicit MGF subsetting."""

import csv
import io
import math
import re
from pathlib import Path
from .chem import annotate, normal
from .notebook import notebooks
from .stats import fit


def project(title="Untitled study"):
    return dict(
        version=1,
        title=title,
        demo=False,
        features={},
        samples={"POS": {}, "NEG": {}},
        models={"POS": [], "NEG": []},
        files=[],
        figures=[],
    )


def feature(p, mode, label):
    label = re.sub(r"^(\d+)\.0+$", r"\1", str(label).strip())
    if not re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}", label):
        raise ValueError(
            f"Missing or invalid feature ID '{label}'. Use explicit MZmine row IDs."
        )
    key = mode + "/" + label
    return p["features"].setdefault(
        key,
        dict(
            key=key,
            id=label,
            mode=mode,
            mz=None,
            rt=None,
            areas={},
            effects={},
            candidates=[],
            status="Open",
            notes="",
            target=False,
        ),
    )


def number(value):
    if value is None or str(value).strip().lower() in ("", "na", "nan", "n/a", "null"):
        return None
    num = float(str(value).replace(",", "."))
    if not math.isfinite(num):
        raise ValueError(f"Nonfinite number {value}.")
    return num


def rows(content):
    text = content.decode("utf-8-sig")
    header = text.splitlines()[0]
    delim = max("\t;,", key=header.count)
    reader = csv.reader(io.StringIO(text), delimiter=delim)
    names = [x.strip() for x in next(reader)]
    if len(set(names)) != len(names):
        raise ValueError("Duplicate column name.")
    for i, line in enumerate(reader, 2):
        if not any(x.strip() for x in line):
            continue
        if len(line) != len(names):
            raise ValueError(f"Unexpected column count on line {i}.")
        yield dict(zip(names, (v.strip() for v in line)))


def pick(row, *fields):
    for field in fields:
        if row.get(normal(field)):
            return row[normal(field)]
    return ""


def parse_areas(raw):
    areas = {}
    # Classic and current MZmine exports use different area suffixes.
    for key, value in raw.items():
        match = re.fullmatch(
            r"(?:(?:datafile|sample)[:_ ])?(.+?)(?:[:_ ](?:peak )?area)", key, re.I
        )
        if match and normal(match[1]) not in {
            "row",
            "average",
            "max",
            "min",
            "sum",
            "peak",
        }:
            sample = match[1].strip()
            if sample in areas:
                raise ValueError(f"Ambiguous area columns for {sample}.")
            areas[sample] = number(value)
    return areas


def candidate(row):
    c = dict(
        name=pick(row, "name", "compoundName", "structureName", "preferredName"),
        formula=pick(row, "molecularFormula", "formula"),
        adduct=pick(row, "adduct", "ionType"),
        smiles=pick(row, "smiles", "canonicalSmiles"),
        inchikey=pick(row, "inchikey", "inchikey2D"),
        iupac=pick(row, "iupacname", "iupac"),
        family=pick(row, "family", "chemicalClass"),
        rank=number(pick(row, "structureRank", "rank", "candidateRank")),
        score=number(pick(row, "CSI:FingerIDScore", "csiScore", "CSI:FingerID")),
        confidence=number(
            pick(row, "confidenceScoreExact", "confidenceScore", "confidence")
        ),
        quality=pick(row, "overallFeatureQuality"),
    )
    if not any(c[k] for k in ("name", "smiles", "inchikey", "iupac")):
        raise ValueError("No structure candidate columns. Check the SIRIUS file type.")
    return annotate(c)


def rank(candidates):
    """Preserve reported structure rank. Only compare like-for-like CSI scores."""
    if all(c["rank"] is not None for c in candidates):
        field, reverse, reason = "rank", False, "Reported rank"
    elif all(c["score"] is not None for c in candidates):
        field, reverse, reason = "score", True, "Highest CSI:FingerID"
    else:
        return "Single hit" if len(candidates) == 1 else "Unresolved order"
    candidates.sort(key=lambda c: c[field], reverse=reverse)
    if len(candidates) > 1 and candidates[0][field] == candidates[1][field]:
        return "Tied leaders"
    return reason


def add(p, mode, kind, filename, content):
    # HTTP imports receive a private JSON copy. A rejected row aborts the
    # request, so the browser still holds the previous valid project.
    if mode not in ("POS", "NEG"):
        raise ValueError("Select polarity.")
    if p["demo"]:
        raise ValueError("Start a clean study before importing real files.")
    if any(r.get("simulated") for r in p.get("raw", {}).values()):
        raise ValueError(
            "Start a clean study before mixing real measurements with the simulated example."
        )
    filename = Path(filename).name
    n = 0
    before = len(p["features"])
    seen = set()
    if kind == "results":
        from .results import load_results

        n = load_results(p, mode, filename, content)
    elif kind == "notebook":
        figs = notebooks(content, filename, mode)
        for figure in figs:
            summary = figure.pop("summary", None)
            if summary:
                p.setdefault("saved", {})[figure["mode"]] = summary
        p["figures"].extend(figs)
        mode = " + ".join(sorted(set(x["mode"] for x in figs)))
        n = len(figs)
    else:
        for n, raw in enumerate(rows(content), 1):
            row = {normal(k): v for k, v in raw.items()}
            polarity = pick(row, "polarity", "ionMode").upper()
            if polarity in ("POS", "NEG", "POSITIVE", "NEGATIVE", "+", "-") and (
                (polarity in ("POS", "POSITIVE", "+")) != (mode == "POS")
            ):
                raise ValueError(f"Polarity mismatch on row {n}. Split modes first.")
            if kind == "samples":
                sample = pick(row, "sample", "sampleid", "filename")
                values = {
                    k: v
                    for k, v in raw.items()
                    if normal(k) not in ("sample", "sampleid", "filename", "polarity")
                }
                if not sample or not values or sample in p["samples"][mode]:
                    raise ValueError(
                        "Expected unique sample IDs and at least one grouping column."
                    )
                p["samples"][mode][sample] = values
                continue
            label = pick(
                row,
                "mappingFeatureId",
                "row id",
                "featureid",
                "feature",
                "id" if kind in ("mzmine", "asca") else "mzmineid",
            )
            f = feature(p, mode, label)
            k = f["key"]
            if kind == "mzmine":
                if f.get("aligned"):
                    raise ValueError("Duplicate aligned row " + k)
                mz = number(pick(row, "row m/z", "mz", "average m/z", "precursorMz"))
                rt = number(
                    pick(
                        row,
                        "row retention time",
                        "rt",
                        "rtmin",
                        "retentiontime",
                        "retentiontimemin",
                    )
                )
                if not mz or mz <= 0 or rt is None or rt < 0:
                    raise ValueError(
                        "MZmine requires a positive m/z and RT in minutes for " + k
                    )
                from .results import reconcile

                reconcile(f, mz, rt)
                f.update(aligned=True, mz=mz, rt=rt, areas=parse_areas(raw))
            elif kind == "asca":
                term = (
                    pick(row, "effect", "term", "factor", "comparison")
                    or "Imported selection"
                )
                if term in f["effects"]:
                    raise ValueError(
                        "Duplicate effect and feature pair " + k + " · " + term
                    )
                f["effects"][term] = dict(
                    source="table",
                    loading=number(pick(row, "loading", "loading1", "pc1")),
                    share=number(
                        pick(row, "contribution", "contributionpercent", "share")
                    ),
                    section=pick(row, "section", "figure"),
                )
                f["target"] = True
            elif kind == "sirius":
                if k not in seen and f["candidates"]:
                    raise ValueError(
                        "Structure results already loaded for "
                        + k
                        + ". Start a clean study to replace them."
                    )
                f["candidates"].append(candidate(row))
            elif kind == "canopus":
                family = pick(
                    row,
                    "ClassyFire#most specific class",
                    "most specific class",
                    "ClassyFire#class",
                    "NPC#class",
                    "class",
                    "family",
                    "NPC#superclass",
                )
                if not family or f.get("canopus"):
                    raise ValueError(
                        "Expected one CANOPUS top class per row ID. Check " + k
                    )
                f["canopus"] = dict(
                    family=family,
                    formula=pick(row, "molecularformula", "formula"),
                    file=filename,
                )
            elif kind == "spectral":
                match = dict(
                    name=pick(
                        row, "name", "compoundName", "libraryName", "referenceName"
                    ),
                    cosine=number(
                        pick(
                            row,
                            "cosine",
                            "similarity",
                            "cosineSimilarity",
                            "spectralSimilarity",
                        )
                    ),
                    analog=pick(row, "analogHit", "isAnalog").lower()
                    in ("true", "1", "yes"),
                    key=pick(row, "inchikey", "inchikey2d", "referenceInChIKey"),
                )
                if not match["name"] and match["cosine"] is None:
                    raise ValueError("No spectral match name or cosine column found.")
                f.setdefault("spectra", []).append(match)
            else:
                raise ValueError("Unknown format.")
            seen.add(k)
        if kind == "sirius":
            for k in seen:
                f = p["features"][k]
                f["ranking"] = rank(f["candidates"])
    if kind in ("results", "mzmine"):
        from .results import ion_links

        ion_links(p, mode)
    if not n:
        raise ValueError("No rows found.")
    p["files"].append(
        dict(
            mode=mode, name=filename, kind=kind, rows=n, new=len(p["features"]) - before
        )
    )
    return p


def analyse(p, mode, factors, permutations, scaling):
    feats = [
        f for f in p["features"].values() if f["mode"] == mode and f.get("aligned")
    ]
    fits = fit(feats, p["samples"][mode], factors, int(permutations), scaling=scaling)
    for f in feats:
        f["effects"] = {k: v for k, v in f["effects"].items() if v["source"] != "fit"}
    for result in fits:
        name = result["term"]
        if any(name in f["effects"] for f in feats):
            name += " (fit)"
            result["term"] = name
        for f, loading, share in zip(
            feats, result.pop("loadings"), result.pop("contributions")
        ):
            f["effects"][name] = dict(source="fit", loading=loading, share=share)
    p["models"][mode] = fits
    return p


def confirm(p, index, term, values):
    fig = p["figures"][index]
    ids = list(dict.fromkeys(re.split(r"[\s,;]+", values.strip())))
    if not term or not values.strip():
        raise ValueError("Enter an effect and the verified feature IDs.")
    if fig["confirmed"]:
        raise ValueError("This output was already confirmed.")
    for label in ids:
        f = feature(p, fig["mode"], label)
        f["target"] = True
        effect = f["effects"].setdefault(
            term, dict(source="figure", loading=None, share=None)
        )
        effect.setdefault("figures", []).append(index)
    fig.update(confirmed=ids, term=term)
    return p


def subset(content, ids, mode):
    # SCANS is often an acquisition scan number. Do not substitute it for FEATURE_ID.
    blocks = []
    found = set()
    skipped = 0
    for block in re.findall(
        r"(?ims)^BEGIN IONS\s*?$.*?^END IONS[ \t\r]*$", content.decode("utf-8-sig")
    ):
        match = re.search(r"(?im)^FEATURE_ID\s*=\s*(\S+)", block)
        if not match:
            skipped += 1
            continue
        label = match[1]
        if label in ids:
            charge = re.search(r"(?im)^CHARGE\s*=\s*([^\r\n]+)", block)
            if charge and ("-" if mode == "POS" else "+") in charge[1]:
                raise ValueError("Contradictory charge for row " + label)
            found.add(label)
            blocks.append(block.strip())
    if not blocks:
        raise ValueError(
            "No matching FEATURE_ID tags in MGF. Check row IDs, polarity and MZmine export."
        )
    return dict(
        text="\n\n".join(blocks) + "\n",
        matched=len(found),
        blocks=len(blocks),
        missing=sorted(set(ids) - found),
        untagged=skipped,
    )
