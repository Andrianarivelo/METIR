"""Isolated CPU worker for the pinned Coley group MIST CANOPUS checkpoint.

The parent supplies a JSON stream on stdin. The working directory contains
only the verified source archive, checkpoint and private Python runtime. Never
open a path supplied in a scan or invoke external programs from this worker.
"""

from collections import Counter, defaultdict
from functools import lru_cache
import json
import math
import os
from pathlib import Path
import re
import sys

import numpy as np
from rdkit import Chem, rdBase
from rdkit.Chem import rdMolDescriptors


# The released CANOPUS compact-cache builder selects ten peaks plus a
# precursor token. Limit enumeration before allocating any formula grids.
MAX_PEAKS = 10
MAX_HEAVY_COMBINATIONS = 100_000
BATCH_SIZE = 32
IONS = {
    "[M+H]+": "[M+H]+",
    "[M+Na]+": "[M+Na]+",
    "[M+K]+": "[M+K]+",
    "[M]+": "[M]+",
    "[M+NH4]+": "[M+H3N+H]+",
    "[M-H2O+H]+": "[M-H2O+H]+",
    "[M-2H2O+H]+": "[M-H4O2+H]+",
}
ALIASES = {
    **{k.upper(): k for k in IONS},
    **{v.upper(): k for k, v in IONS.items()},
    "[M+NH3+H]+": "[M+NH4]+",
    "[M+H+NH3]+": "[M+NH4]+",
    "[M+H-H2O]+": "[M-H2O+H]+",
    "[M+H-2H2O]+": "[M-2H2O+H]+",
}
SKIP_MESSAGES = {
    "noPeaks": "scans without usable fragment peaks",
    "unsupportedAdduct": "unsupported or conflicting ion assignments",
    "invalidStructure": "invalid structures or mismatched identifiers",
    "unsupportedFormula": "unsupported, inconsistent or overly complex formulas",
    "precursorMismatch": "candidates outside the precursor tolerance",
    "insufficientFragments": "formula and ion groups with too few assigned fragments",
}


def _ion(text):
    """Translate equivalent spellings without inventing a missing ion."""
    return ALIASES.get(text.replace(" ", "").upper())


def _report(**payload):
    """Separate process messages from any diagnostic lines emitted by libraries."""
    print(
        "@mist " + json.dumps(payload, allow_nan=False, separators=(",", ":")),
        flush=True,
    )


@lru_cache(maxsize=8192)
def _structure(smiles):
    """Validate a connected neutral molecule and cache its chiral-free bits."""
    from mist.data.atlas import morgan4096_packed, unpack_fingerprints

    with rdBase.BlockLogs():
        mol = Chem.MolFromSmiles(smiles)
        if (
            mol is None
            or not mol.GetNumAtoms()
            or Chem.GetFormalCharge(mol)
            or len(Chem.GetMolFrags(mol)) != 1
            or any(atom.GetIsotope() for atom in mol.GetAtoms())
        ):
            return None
        key = Chem.MolToInchiKey(mol)
        formula = rdMolDescriptors.CalcMolFormula(mol)
        indices = np.flatnonzero(unpack_fingerprints(morgan4096_packed(mol)))
    return key, formula, indices


def _groups(scan, settings, counts):
    """Pool isomers for one prediction per formula and ion in this scan."""
    from mist.utils import chem_utils as chem

    groups = defaultdict(list)
    seen = set()
    observed = scan["adduct"]
    for candidate in scan["candidates"]:
        adduct = _ion(candidate["adduct"] or observed)
        if scan["charge"] != 1 or not adduct or (observed and _ion(observed) != adduct):
            counts["unsupportedAdduct"] += 1
            continue
        try:
            structure = _structure(candidate["smiles"])
        except (ValueError, RuntimeError, OverflowError):
            # A single malformed reference must not discard the entire batch.
            structure = None
        key = candidate["key"]
        if not structure or (
            re.fullmatch(r"[A-Z]{14}(?:-[A-Z]{10}-[A-Z])?", key)
            and structure[0][: len(key)] != key
        ):
            counts["invalidStructure"] += 1
            continue
        _, formula, indices = structure
        try:
            dense = chem.formula_to_dense(formula)
            claimed = chem.formula_to_dense(candidate["formula"])
        except ValueError:
            counts["unsupportedFormula"] += 1
            continue
        combinations = math.prod(
            int(n) + 1 for i, n in enumerate(dense) if i != chem.element_to_ind["H"]
        )
        # 255 is reserved by MIST's integer embedder. Do not feed an atom
        # count that could index a reserved token or exceed the lookup table.
        if (
            combinations > MAX_HEAVY_COMBINATIONS
            or np.any(dense >= 255)
            or not np.array_equal(dense, claimed)
        ):
            counts["unsupportedFormula"] += 1
            continue
        expected = (
            float(dense @ chem.VALID_MONO_MASSES) + chem.ion_to_mass[IONS[adduct]]
        )
        if (
            expected <= 0
            or abs(scan["mz"] - expected) > settings["ppm"] * expected * 1e-6
        ):
            counts["precursorMismatch"] += 1
            continue
        if (key, adduct) not in seen:
            seen.add((key, adduct))
            groups[(formula, adduct)].append((key, candidate["name"], indices))
    return groups


def _make_encoder():
    """Use MIST's featurizer on an in-memory table in place of its HDF5 store."""
    from mist.data.featurizers import PeakFormula

    class MemoryPeaks(PeakFormula):
        def __init__(self):
            # The upstream initializer requires a training HDF5 path. Supply
            # pre-assigned tables directly to the standard inference method.
            self.max_peaks = MAX_PEAKS

        def _peak_dict(self, spectrum):
            return self.peaks

    return MemoryPeaks()


def _encode(encoder, merged, formula, adduct, settings):
    """Assign the closest precursor-consistent formulas using MIST's own code."""
    from mist.data.data import Spectra
    from mist.data.featurizers import assign_subformulae

    ion = IONS[adduct]
    tree = dict(
        cand_form=formula,
        cand_ion=ion,
        output_tbl={"mz": merged[:, 0], "ms2_inten": merged[:, 1]},
    )
    table = assign_subformulae(tree, settings["fragmentPpm"])["output_tbl"]
    if not table:
        return None
    order = np.argsort(table["ms2_inten"])[::-1][:MAX_PEAKS]
    selected = [i for i in order if table["formula"][i]]
    fragments = [table["formula"][i] for i in selected]
    # Do not let a precursor peak or repeated mass estimates count toward
    # the minimum fragment evidence. MIST's internal formula order differs
    # from Hill notation, so compare canonicalized values.
    from mist.utils.chem_utils import formula_to_dense, vec_to_formula

    count = len(set(fragments) - {vec_to_formula(formula_to_dense(formula))})
    if count < settings["minPeaks"]:
        return None
    encoder.peaks = dict(
        fragments=fragments,
        intensities=[table["ms2_inten"][i] for i in selected],
        ions=[ion] * len(selected),
        root_formula=formula,
        root_ion=ion,
    )
    spectrum = Spectra(
        spectra_name="scan",
        spectra_formula=formula,
        instrument=settings["instrument"],
        ionization=ion,
    )
    features = encoder.featurize(spectrum)
    length = len(features["ion_vec"])
    padding = MAX_PEAKS + 1 - length
    # Mirror the released compact cache, including half-precision intensity
    # storage before the official inference collator promotes it to float32.
    row = dict(
        form_vec=np.pad(features["form_vec"], ((0, padding), (0, 0))),
        ion_vec=np.pad(features["ion_vec"], (0, padding)),
        intens=np.pad(features["frag_intens"].astype(np.float16), (0, padding)),
        peak_type=np.pad(features["peak_type"], (0, padding)),
        lengths=length,
        instruments=features["instrument"],
        row_index=0,
    )
    return row, count


def _predict(model, batch, hits):
    """Compare each probability vector to binary Morgan bits using cosine."""
    import torch
    from mist.data.input_signal import collate_spectrum_only

    inputs = collate_spectrum_only([item[0] for item in batch])
    inputs.pop("row_indices")
    with torch.inference_mode():
        predictions, _ = model(inputs)
        predictions = predictions.float().numpy()
    if predictions.shape != (len(batch), 4096) or not np.isfinite(predictions).all():
        raise ValueError("Invalid MIST output.")
    for values, (_, feature, formula, adduct, n, candidates) in zip(predictions, batch):
        norm = float(np.linalg.norm(values))
        if not norm:
            continue
        for key, name, indices in candidates:
            if not len(indices):
                continue
            similarity = float(values[indices].sum()) / (norm * math.sqrt(len(indices)))
            hits[feature].append(
                dict(
                    key=key,
                    adduct=adduct,
                    score=min(1.0, max(0.0, similarity)),
                    name=name,
                    formula=formula,
                    assigned=n,
                )
            )
    batch.clear()


def _run(scans, settings):
    """Load verified EMA weights once, then batch across eligible formulas."""
    import torch
    from mist.data.featurizers import _heavy_formula_space, merge_ms_spectrum
    from mist.models.scaled_mist import ScaledMIST

    torch.set_num_threads(min(6, os.cpu_count() or 1))
    torch.set_num_interop_threads(1)
    checkpoint = torch.load(
        "mist_canopus_noaug.ckpt", map_location="cpu", weights_only=True
    )
    if checkpoint["config"]["data"]["dataset_name"] != "canopus_all":
        raise ValueError("Unexpected MIST dataset.")
    model = ScaledMIST(**checkpoint["config"]["model"])
    model.load_state_dict(checkpoint["ema_model"], strict=True)
    del checkpoint
    model.eval()
    encoder = _make_encoder()
    counts = Counter(scans=len(scans), candidates=0, formulas=0)
    batch, hits = [], defaultdict(list)
    for index, (feature, scan) in enumerate(scans.items()):
        if index % 20 == 0:
            _report(
                progress=10 + int(84 * index / len(scans)),
                message=f"MIST · assigning fragments and scoring {index + 1:,} of {len(scans):,} spectra",
            )
        counts["candidates"] += len(scan["candidates"])
        lines = [f">parentmass {scan['mz']}"] + [f"{mz} {y}" for mz, y in scan["peaks"]]
        merged = merge_ms_spectrum("\n".join(lines))
        if not len(merged):
            counts["noPeaks"] += 1
            continue
        for (formula, ion), candidates in _groups(scan, settings, counts).items():
            encoding = _encode(encoder, merged, formula, ion, settings)
            if _heavy_formula_space.cache_info().currsize >= BATCH_SIZE:
                _heavy_formula_space.cache_clear()
            if encoding is None:
                counts["insufficientFragments"] += 1
                continue
            row, n = encoding
            batch.append((row, feature, formula, ion, n, candidates))
            counts["formulas"] += 1
            if len(batch) == BATCH_SIZE:
                _predict(model, batch, hits)
    if batch:
        _predict(model, batch, hits)
    for results in hits.values():
        results.sort(key=lambda hit: (-hit["score"], hit["key"], hit["adduct"]))
        # Unchiral fingerprints cannot break stereoisomer ties.
        for i, hit in enumerate(results):
            hit["rank"] = (
                i + 1
                if not i or hit["score"] != results[i - 1]["score"]
                else results[i - 1]["rank"]
            )
    counts.update(scored=len(hits), hits=sum(map(len, hits.values())))
    warnings = [
        f"{counts[k]:,} {message}." for k, message in SKIP_MESSAGES.items() if counts[k]
    ]
    return {"hits": dict(hits), "stats": dict(counts), "warnings": warnings}


if __name__ == "__main__":
    # Only the parent chooses the pinned revision and working directory.
    sys.path.insert(
        0, str(Path("source.zip").resolve() / ("MIST-" + sys.argv[1]) / "src")
    )
    request = json.load(sys.stdin.buffer)
    _report(result=_run(request["scans"], request["settings"]))
