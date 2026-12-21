"""Read SIRIUS 6 CLI summaries into isolated evidence patches for one run.

The CLI sorts results by retention time. Only mappingFeatureId is a join key.
Internal alignedFeatureId, row number, mass and name never substitute for it.
See https://v6.docs.sirius-ms.io/io/ for the summary and mapping conventions.
"""

import csv
from pathlib import Path
import re

from . import gnps, io
from .chem import normal


# Prefer the richer export for structures and spectra, but use the resolved
# top formula and class when SIRIUS also exports tied adducts or alternatives.
TABLES = {
    "structure_identifications": "candidates",
    "formula_identifications": "siriusFormula",
    "canopus_structure_summary": "canopus",
    "canopus_formula_summary": "canopus",
    "spectral_matches": "spectra",
    "spectral_matches_analog": "spectra",
}
MISSING = {"", "n/a", "nan", "null", "-infinity", "infinity"}


def _tables(folder):
    """Choose one version per table, avoiding duplicated top hits and ranks."""
    paths = [p for p in Path(folder).iterdir() if p.is_file() and not p.is_symlink()]
    for stem, field in TABLES.items():
        choices = []
        for path in paths:
            match = re.fullmatch(
                stem + r"(?:(?:_top-|-)(\d+)|(_all))?\.(tsv|csv)", path.name, re.I
            )
            if not match:
                continue
            k, full, ext = match.groups()
            level = float("inf") if full else int(k or 1)
            resolved = field in ("siriusFormula", "canopus") and level == 1
            choices.append((resolved, level, ext.lower() == "tsv", path))
        if choices:
            yield max(choices)[-1], field, stem.endswith("_analog")


def _rows(path):
    """Stream native summary tables, keeping IDs as strings including leading zeros."""
    with path.open(encoding="utf-8-sig", newline="") as stream:
        delim = "\t" if path.suffix.lower() == ".tsv" else ","
        reader = csv.reader(stream, delimiter=delim, strict=True)
        # The CLI's optional --column-prefix applies to every field including
        # its mapping ID. Preserve the actual "SiriusScore" column name.
        names = [normal(n.removeprefix("SIRIUS_")) for n in next(reader, [])]
        if not names:
            return
        if "mappingfeatureid" not in names or len(set(names)) != len(names):
            raise ValueError(
                f"{path.name} requires unique columns and mappingFeatureId."
            )
        for values in reader:
            if not values:
                continue
            if len(values) != len(names):
                raise ValueError(
                    f"Unexpected columns in {path.name} at row {reader.line_num}."
                )
            yield {
                name: value
                for name, item in zip(names, values)
                if (value := item.strip()).casefold() not in MISSING
                or name == "mappingfeatureid"
            }


def _mapping(keys, id_map):
    """Require a single polarity and a one-to-one map for exported spectra."""
    if not keys or len(set(keys)) != len(keys):
        raise ValueError("Supply unique SIRIUS feature keys.")
    mode = keys[0].partition("/")[0]
    if mode not in ("POS", "NEG") or not all(
        re.fullmatch(mode + r"/[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", key) for key in keys
    ):
        raise ValueError("Use feature keys from one polarity.")
    if id_map is None:
        return mode, {key.split("/")[1]: key for key in keys}
    if (
        not id_map
        or not set(id_map.values()).issubset(keys)
        or len(set(id_map.values())) != len(id_map)
        or not all(isinstance(k, str) and k and k == k.strip() for k in id_map)
    ):
        raise ValueError("Invalid SIRIUS feature mapping.")
    return mode, id_map


def _spectral(row, analog, adduct):
    """Preserve library identity, analog status and measured similarity separately."""
    cosine = io.number(io.pick(row, "similarity", "cosine", "cosineSimilarity"))
    peaks = io.number(io.pick(row, "sharedPeaks", "matchedPeaks"))
    flag = io.pick(row, "analogHit", "isAnalog").casefold()
    if cosine is None or not 0 <= cosine <= 1:
        return None
    if peaks is not None and (not peaks.is_integer() or peaks < 0):
        return None
    if flag not in ("", "false", "true", "1", "0", "yes", "no"):
        return None
    return dict(
        database=io.pick(row, "database", "library") or "SIRIUS",
        accession=io.pick(row, "referenceLinks", "spectrumId", "referenceSplash"),
        name=io.pick(row, "referenceName", "name"),
        key=io.pick(row, "inchikey", "inchikey2D", "referenceInChIKey").upper(),
        smiles=io.pick(row, "referenceSmiles", "smiles"),
        formula=io.pick(row, "molecularFormula", "formula"),
        referenceMz=io.number(io.pick(row, "referencePrecursorMz")),
        matchedPeaks=peaks,
        cosine=cosine,
        adduct=adduct,
        analog=analog or flag in ("true", "1", "yes"),
    )


def _entry(row, field, path, analog, mode):
    """Parse one result, keeping a formula prediction distinct from a structure."""
    adduct = (
        io.pick(row, "referenceAdduct", "adduct", "ionType")
        .replace(" ", "")
        .replace("−", "-")
    )
    # Share the same chemical aliases as local GNPS scoring. Unrecognized
    # SIRIUS adducts remain explicit, never coerced into a protonated ion.
    form = gnps.FORMS.get(adduct.upper())
    if form:
        adduct = form[1]
    if adduct.endswith("-" if mode == "POS" else "+"):
        return None
    if field == "spectra":
        return _spectral(row, analog, adduct)
    if field == "candidates":
        # Current SIRIUS names this structurePerIdRank. formulaRank orders
        # formulas independently and cannot be used to order structures.
        if "structureperidrank" in row:
            row["structurerank"] = row["structureperidrank"]
        row["adduct"] = adduct
        return io.candidate(row)
    formula = io.pick(row, "molecularFormula", "formula")
    rank = io.number(row.get("formularank"))
    if field == "siriusFormula":
        if not formula:
            return None
        return dict(
            formula=formula,
            adduct=adduct,
            rank=rank,
            score=io.number(row.get("siriusscore")),
            zodiac=io.number(row.get("zodiacscore")),
            quality=row.get("overallfeaturequality", ""),
        )
    family = io.pick(
        row,
        "ClassyFire#most specific class",
        "most specific class",
        "ClassyFire#class",
        "NPC#class",
        "class",
        "family",
        "NPC#superclass",
    )
    if family:
        return dict(family=family, formula=formula, file=path.name, rank=rank)
    return None


def read(folder, keys, *, id_map=None):
    """Return sparse feature patches, coverage counts and actionable warnings."""
    mode, mapping = _mapping(keys, id_map)
    tables = list(_tables(folder))
    if not tables:
        raise ValueError("No SIRIUS summary tables found. Export TSV or CSV summaries.")
    features = {}
    unmapped = skipped = 0
    for path, field, analog in tables:
        # The structure-specific CANOPUS table was visited first. Only use
        # formula-level classes to fill gaps, even if a formula ranked higher.
        filled = (
            {k for k, item in features.items() if field in item}
            if field == "canopus"
            else set()
        )
        for row in _rows(path):
            key = mapping.get(row.get("mappingfeatureid"))
            if key is None:
                unmapped += 1
                continue
            if key in filled:
                continue
            try:
                entry = _entry(row, field, path, analog, mode)
            except ValueError:
                entry = None
            if entry is None:
                skipped += 1
                continue
            patch = features.setdefault(key, {})
            if field in ("candidates", "spectra"):
                patch.setdefault(field, []).append(entry)
            elif field not in patch or (entry["rank"] or 1) < (
                patch[field]["rank"] or 1
            ):
                patch[field] = entry
    for patch in features.values():
        if "candidates" in patch:
            patch["ranking"] = io.rank(patch["candidates"])
    stats = dict(
        requested=len(keys),
        matched=len(features),
        structures=sum("candidates" in f for f in features.values()),
        candidates=sum(len(f.get("candidates", ())) for f in features.values()),
        formulas=sum("siriusFormula" in f for f in features.values()),
        classes=sum("canopus" in f for f in features.values()),
        spectral=sum("spectra" in f for f in features.values()),
        unmapped=unmapped,
        skipped=skipped,
    )
    warnings = []
    if unmapped:
        warnings.append(
            f"{unmapped} SIRIUS rows had no matching exported mappingFeatureId."
        )
    if skipped:
        warnings.append(f"{skipped} SIRIUS rows had missing or incompatible values.")
    if not features:
        warnings.append(
            "SIRIUS returned no usable results for the submitted feature IDs."
        )
    return dict(features=features, stats=stats, warnings=warnings)
