"""Numerical and attribution tests for candidate-specific evidence.

All peak intensities, biological annotations and times below are synthetic
test fixtures. No asserted match is a claim about a biological sample.
"""

from copy import deepcopy
import json
import math

import pytest
from rdkit import Chem
from rdkit.Chem import rdMolDescriptors

from metir import io, reference
from metir.match_library import MatchLibrary, _cosine, _peaks


KEY = "QIVBCDIJIAJPQS-VIFPVBQESA-N"
OTHER = "QIVBCDIJIAJPQS-SECBINFHSA-N"
FORM = "[M+H]+"
ION = 205.09715409
MSP = f"""Name: Library row
Precursor_mz: {ION}
Precursor_type: {FORM}
Ion_mode: Positive
InChIKey: {KEY}
Num Peaks: 4
76.1 1; 118.06 4; 146.06 9; {ION} 5000000
"""
MGF = f"""BEGIN IONS
FEATURE_ID=101
PEPMASS={ION} 500000
SCANS=7
CHARGE=1+
MSLEVEL=2
76.1 9
118.07 16
146.06 25
{ION} 1
END IONS
"""


def ion(**kwargs):
    """Make an isolated aligned row, without implicit identity evidence."""
    data = dict(id="101", key="POS/101", mode="POS", mz=ION, rt=6.2)
    return {**data, **kwargs}


@pytest.fixture(scope="module")
def trp():
    """Use a real neutral ChEBI structure for testing exact key resolution."""
    return next(row for row in reference._index()[0] if row["id"] == "16828")


def test_linked_mgf_and_msp_against_independent_dot_product(trp):
    """The intense precursor must never dominate a spectrum comparison."""
    feature = ion()
    before = deepcopy(feature)
    library = MatchLibrary({}, "POS", dict(msp=MSP, mgf=MGF))
    assert library.suggest(feature)[0]["key"] == KEY
    result = library.evaluate(feature, trp, FORM)
    score = result["ms2"]
    expected = (1 * 3 + 2 * 4 + 3 * 5) / math.sqrt((1 + 4 + 9) * (9 + 16 + 25))
    assert score["status"] == "support" and score["verified"]
    assert score["source"].startswith("MGF vs MSP")
    assert score["cosine"] == pytest.approx(expected)
    assert score["strength"] == pytest.approx(expected) and score["matchedPeaks"] == 3
    assert result["retention"]["status"] == result["biology"]["status"] == "missing"
    assert feature == before
    json.dumps(result, allow_nan=False)


def test_explicit_feature_not_scan_number_or_precursor_only(trp):
    """A partner must agree with the exact key, feature, precursor and ion form."""
    library = MatchLibrary({}, "POS", dict(msp=MSP, mgf=MGF))
    for row, ref, adduct in [
        (ion(id="7", key="POS/7"), trp, FORM),
        (ion(mz=205.3), trp, FORM),
        (ion(), {**trp, "key": OTHER}, FORM),
        (ion(), trp, "[M+Na]+"),
        (ion(), trp, "[M-H]-"),
    ]:
        assert not library.evaluate(row, ref, adduct)["ms2"]["verified"]
    assert not library.suggest(ion(mz=206.0))
    assert not library.suggest(ion(mode="NEG"))


def test_dda_peaks_merged_without_duplicate_votes(trp):
    """Multiple near-identical lines cannot manufacture three fragments."""
    fragment = dict(
        precursor=ION, charge=1, peaks=[[76.1, 1], [118.06, 4], [146.06, 9]]
    )
    library = MatchLibrary({}, "POS", {"msp": MSP})
    ms2 = library.evaluate(ion(fragment=fragment), trp, FORM)["ms2"]
    assert ms2["verified"] and ms2["cosine"] == pytest.approx(1.0)
    assert "DDA" in ms2["source"]
    fragment["peaks"] = [[76.1, 1], [76.1001, 2], [146.06, 9]]
    ms2 = library.evaluate(ion(fragment=fragment), trp, FORM)["ms2"]
    assert ms2["matchedPeaks"] == 2 and not ms2["verified"]
    fragment["charge"] = 2
    assert (
        library.evaluate(ion(fragment=fragment), trp, FORM)["ms2"]["status"]
        == "missing"
    )
    a = _peaks([[50.0, 1], [50.03, 1]], 100, 0.02)
    b = _peaks([[50.015, 1]], 100, 0.02)
    cosine, count = _cosine(a, b, 0.02)
    assert count == 1 and cosine == pytest.approx(1 / math.sqrt(2))


@pytest.mark.parametrize(
    "changes",
    [
        dict(key=""),
        dict(key=KEY[:14]),
        dict(key=OTHER),
        dict(analog=True),
        dict(matchedPeaks=None),
        dict(matchedPeaks=2),
        dict(matchedPeaks=3.5),
        dict(cosine=0.799),
        dict(cosine=82),
        dict(adduct="[M+Na]+"),
    ],
)
def test_imported_unverified_spectra_do_not_earn_points(changes, trp):
    """A matching name, partial key or impressive unverified score is insufficient."""
    hit = dict(key=KEY, name="L-tryptophan", cosine=0.98, matchedPeaks=5)
    feature = ion(spectra=[{**hit, **changes}])
    library = MatchLibrary({}, "POS", {})
    evidence = library.evaluate(feature, trp, FORM)["ms2"]
    assert not evidence["verified"] and evidence["strength"] == 0
    if "matchedPeaks" in changes:
        assert "cosine" in evidence["detail"]


def test_imported_spectral_table_with_count_and_accession(trp):
    """Check that the actual import schema is used, including the row ID."""
    p = io.project()
    data = f"mappingFeatureId\tname\tinchikey\tmatchedPeaks\tcosine\tadduct\taccession\n101\tSample\t{KEY}\t5\t0.85\t{FORM}\tMS-01\n"
    io.add(p, "POS", "spectral", "local.tsv", data.encode())
    feature = {**p["features"]["POS/101"], "mz": ION}
    library = MatchLibrary(p, "POS", {})
    assert library.suggest(feature)[0]["key"] == KEY
    ev = library.evaluate(feature, trp, FORM)["ms2"]
    assert ev["verified"] and ev["accession"] == "MS-01" and ev["strength"] == 0.85


def test_authentic_retention_and_occurrence_are_independent(trp):
    """Only explicit same-matrix detections and declared standards count."""
    table = "chebi_id,rt_min,authentic,matrix,database,evidence,concentration,unit\nCHEBI:16828,6.1,yes,Plasma,Example,detected,2,uM\n"
    library = MatchLibrary({}, "POS", dict(standards=table, matrix="plasma"))
    assert library.suggest(ion())[0]["id"] == "16828"
    result = library.evaluate(ion(), trp, FORM)
    assert result["retention"]["authentic"]
    assert result["retention"]["delta"] == pytest.approx(0.1)
    assert result["biology"]["strength"] == 1 and "2 uM" in result["biology"]["detail"]
    mismatch = library.evaluate(ion(rt=7), trp, FORM)["retention"]
    assert mismatch["status"] == "conflict" and not mismatch["authentic"]
    for matrix in ("", "serum"):
        library = MatchLibrary(
            {}, "POS", dict(standards=table.replace(",yes,", ",no,"), matrix=matrix)
        )
        ev = library.evaluate(ion(), trp, FORM)
        assert ev["biology"]["strength"] == 0
        assert (
            0 < ev["retention"]["strength"] <= 0.25 and not ev["retention"]["authentic"]
        )
    library = MatchLibrary(
        {},
        "POS",
        dict(standards=table.replace("detected", "not detected"), matrix="Plasma"),
    )
    assert library.evaluate(ion(), trp, FORM)["biology"]["strength"] == 0


def test_standards_preserve_structure_and_adduct_specificity():
    """A neutral private structure can supply a new candidate in dimer form."""
    smi = "C1(C#CC2CC2)CCC1"
    mol = Chem.MolFromSmiles(smi)
    mass = rdMolDescriptors.CalcExactMolWt(mol)
    settings = dict(
        standards=f"smiles;name;rt_min;authentic\n{smi};Marker;4,5;true\n",
        adducts=["[2M-H]-"],
    )
    library = MatchLibrary({}, "NEG", settings)
    row = ion(mode="NEG", mz=2 * mass - 1.007276467, rt=4.5)
    ref = library.suggest(row)[0]
    assert ref["key"] == Chem.MolToInchiKey(mol)
    assert library.evaluate(row, ref, "[2M-H]-")["retention"]["authentic"]
    assert not library.suggest({**row, "mz": mass - 1.007276467})


def test_validated_local_trend_is_weak_and_never_extrapolates():
    """Use a synthetic homologous series with one structure omitted for prediction."""
    standards = "smiles,rt_min,authentic\n" + "".join(
        f"{'C' * n},{n},yes\n" for n in range(5, 18) if n != 11
    )
    library = MatchLibrary({}, "POS", {"standards": standards})
    model = library.summary()["rtModel"]
    assert model["n"] == 12 and model["q2"] > 0.99
    for n in (11, 24):
        smi = "C" * n
        candidate = dict(key=Chem.MolToInchiKey(Chem.MolFromSmiles(smi)), smiles=smi)
        ev = library.evaluate(ion(rt=n), candidate, FORM)["retention"]
        assert not ev["authentic"]
        if n == 11:
            assert 0 < ev["strength"] <= 0.25 and "leave-one-out" in ev["detail"]
        else:
            assert ev["status"] == "missing"
    poor = standards.replace(",14,yes", ",3,yes").replace(",7,yes", ",19,yes")
    assert not MatchLibrary({}, "POS", {"standards": poor}).summary()["rtModel"]


@pytest.mark.parametrize(
    "settings",
    [
        dict(standards="name,rt_min\nTryptophan,6"),
        dict(standards=f"chebi_id,inchikey,rt_min\n16828,{OTHER},6"),
        dict(standards="chebi_id,rt_min\n16828,nan"),
        dict(standards="chebi_id,rt_min,method\n16828,6,A\n16828,9,B"),
        dict(mgf=MGF.replace("FEATURE_ID", "SCAN_NUMBER")),
        dict(mgf=MGF.replace("1+", "1-")),
        dict(msp=MSP.replace(KEY, "")),
        dict(msp=MSP.replace("Num Peaks: 4", "Num Peaks: 3")),
        dict(minFragments=2.1),
        dict(fragmentDa=0),
        dict(minCosine=float("nan")),
    ],
)
def test_invalid_input_rejected(settings):
    with pytest.raises(ValueError):
        MatchLibrary({}, "POS", settings)
