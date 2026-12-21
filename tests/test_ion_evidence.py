"""Numerical and evidence-gating checks on synthetic, isolated peak tables."""

import json
import math
from copy import deepcopy

import pytest

from metir.io import feature, project
from metir.ion_evidence import IonEvidence

MASS = 180.0633881
PROTON = 1.007276467
C13 = 1.003354835
CL37 = 1.99704991
S34 = 1.9957959
AMOUNTS = [20, 50, 100, 30, 40, 90, 60]


def add(p, mz, mode="POS", rt=2.3, amounts=AMOUNTS):
    """Make one synthetic aligned feature and matched sample labels."""
    f = feature(p, mode, str(len(p["features"]) + 1))
    f.update(mz=mz, rt=rt, areas={str(i): x for i, x in enumerate(amounts)})
    for k in f["areas"]:
        p["samples"][mode][k] = {"sample_type": "Plasma"}
    return f


def assess(p, ion, **settings):
    """Evaluate one glucose-formula hypothesis without relying on candidate lookup."""
    return IonEvidence(p, "POS", settings).evaluate(ion, "C6H12O6", "[M+H]+", MASS)


def test_missing_observations_do_not_create_a_match():
    p = project()
    ion = add(p, MASS + PROTON)
    original = deepcopy(p)
    result = assess(p, ion)
    assert p == original
    assert result["formula"]["dbe"] == 1
    assert result["formula"]["status"] == "support"
    for k in ("quality", "adduct", "isotope"):
        assert result[k]["status"] == "missing" and result[k]["strength"] == 0
    engine = IonEvidence(p, "POS", {})
    for text in ("", "CCl3.2Na", "C6H12[18O]6", "C0H", "C13?"):
        assert engine.evaluate(ion, text, "", MASS)["formula"]["status"] == "missing"
    for text in ("C6H500", "C6H10O6"):
        assert engine.evaluate(ion, text, "", MASS)["formula"]["status"] == "conflict"
    json.dumps(result, allow_nan=False)


def test_isotope_convolution_and_child_veto():
    """Binomial odds at tight ppm separate two heavy carbons from 18O."""
    p = project()
    ion = add(p, MASS + PROTON)
    ratio = 1.07 / 98.93
    one = add(p, ion["mz"] + C13, amounts=[x * 6 * ratio for x in AMOUNTS])
    two = add(
        p,
        ion["mz"] + 2 * C13,
        amounts=[x * math.comb(6, 2) * ratio**2 for x in AMOUNTS],
    )
    # The trace of two 13C atoms is below the positive evidence floor. The
    # calculation must still retain it with its correct binomial coefficient.
    engine = IonEvidence(p, "POS", {"ppm": 1})
    result = engine.evaluate(ion, "C6H12O6", "[M+H]+", MASS)
    assert not result["isotopeChild"]
    isotope = result["isotope"]
    assert isotope["status"] == "support"
    a, b = isotope["observations"]
    assert a["expected"] == pytest.approx(6 * ratio)
    assert b["expected"] == pytest.approx(math.comb(6, 2) * ratio**2)
    assert a["partner"] == one["key"] and b["partner"] == two["key"]
    child = engine.evaluate(one, "C6H12O6", "[M+H]+", MASS)
    assert child["isotopeChild"] and child["isotope"]["status"] == "conflict"
    assert child["isotope"]["parent"] == ion["key"]


@pytest.mark.parametrize(
    "mode,formula,form,shift,ratio,isotope",
    [
        ("NEG", "C6H12O6", "[M+Cl]-", CL37, 24.22 / 75.78, "37Cl"),
        ("POS", "C2H5Cl", "[M+H]+", CL37, 24.22 / 75.78, "37Cl"),
        ("POS", "C2H6S", "[M+H]+", S34, 4.29 / 94.93, "34S"),
    ],
)
def test_heavy_atoms_and_charge_carriers(mode, formula, form, shift, ratio, isotope):
    """The measured satellite is the same when the hypothesis is changed."""
    p = project()
    ion = add(p, 150, mode)
    add(p, 150 + shift, mode, amounts=[x * ratio for x in AMOUNTS])
    engine = IonEvidence(p, mode, {})
    result = engine.evaluate(ion, formula, form, None)["isotope"]
    assert result["status"] == "support"
    hit = result["observations"][0]
    assert hit["expected"] == pytest.approx(ratio)
    assert hit["label"] == isotope
    incorrect = engine.evaluate(ion, "C6H12O6", "[M+H]+", None)
    assert incorrect["isotope"]["status"] == "conflict"


def test_dimer_carbon_count_and_reciprocal_adduct():
    p = project()
    monomer = add(p, MASS - PROTON, "NEG")
    dimer = add(p, 2 * MASS - PROTON, "NEG")
    add(p, dimer["mz"] + C13, "NEG", amounts=[0.13 * x for x in AMOUNTS])
    engine = IonEvidence(p, "NEG", {"ppm": 1})
    result = engine.evaluate(dimer, "C6H12O6", "[2M-H]-", MASS)
    assert result["isotope"]["observations"][0]["expected"] == pytest.approx(
        12 * 1.07 / 98.93
    )
    assert result["adduct"]["form"] == "[M-H]-"
    result = engine.evaluate(monomer, "C6H12O6", "[M-H]-", MASS)
    assert result["adduct"]["form"] == "[2M-H]-"


def test_adduct_needs_a_coherent_profile_and_actual_coelution():
    p = project()
    ion = add(p, MASS + PROTON)
    mz = MASS + 22.989218
    add(p, mz, "NEG")
    add(p, mz, rt=None)
    add(p, mz, rt=2.5)
    add(p, mz, amounts=[-x + 110 for x in AMOUNTS])
    add(p, mz, amounts=AMOUNTS[:5])
    add(p, mz, amounts=[5] * 8)
    add(p, mz)["status"] = "Exclude"
    assert assess(p, ion)["adduct"]["status"] == "missing"
    partner = add(p, mz, rt=2.33, amounts=[x**2 for x in AMOUNTS])
    hit = assess(p, ion)["adduct"]
    assert hit["partner"] == partner["key"] and hit["rho"] == pytest.approx(1)
    assert hit["dt"] == pytest.approx(0.03)
    assert assess(p, ion, rtWindow=0.01)["adduct"]["status"] == "missing"


def test_same_injection_trace_independent_of_sample_correlation():
    p = project()
    trace = [[i / 10, value] for i, value in enumerate([1, 4, 8, 3, 0])]
    a = add(p, MASS + PROTON, amounts=[120])
    b = add(p, MASS + 22.989218, amounts=[20])
    a.update(apex="0", trace=trace)
    b.update(apex="other", trace=trace)
    assert assess(p, a)["adduct"]["status"] == "missing"
    b.update(apex="0", trace=[[t, v / 6] for t, v in trace])
    result = assess(p, a)["adduct"]
    assert result["shape"] == pytest.approx(1) and result["rho"] is None


def test_unusable_ratios_remain_json_safe():
    """Finite raw intensity fields can still overflow when summarized."""
    p = project()
    ion = add(p, MASS + PROTON, amounts=[1.0, 1.0])
    other = add(p, ion["mz"] + C13, amounts=[1e308, 1e308])
    for f in [ion, other]:
        f.update(apex="0", trace=list(enumerate([0, 1e307, 1e308, 9e307, 0])))
    result = assess(p, ion)
    assert result["isotope"]["status"] == "missing"
    json.dumps(result, allow_nan=False)


def test_controls_keep_dilutions_separate_and_treat_absences_as_unknown():
    p = project()
    ion = add(p, MASS + PROTON, amounts=[60, 0, None])
    for k, kind, value in (
        ("blank", "Procedural blank", 10),
        ("absent", "Blank", None),
        ("q1", "QC", 70),
        ("q2", "QC", 100),
        ("q3", "QC", 130),
        ("diluted", "QC", 10),
        ("bad", "Exclude", 10000),
    ):
        p["samples"]["POS"][k] = dict(sample_type=kind)
        ion["areas"][k] = value
    p["samples"]["POS"]["diluted"].update(dilution="1/6", dilution_factor="0.16666")
    result = assess(p, ion)["quality"]
    assert result["status"] == "support" and result["strength"] == 1
    assert result["nQC"] == 3 and result["qcRsd"] == pytest.approx(30)
    assert (
        result["nSamples"] == 2 and result["nBlanks"] == 1 and result["blankRatio"] == 3
    )
    assert assess(p, ion, minBlankRatio=3.1)["quality"]["status"] == "conflict"
    assert assess(p, ion, maxQcRsd=29)["quality"]["status"] == "conflict"
    ion["areas"]["blank"] = 0
    result = assess(p, ion)["quality"]
    assert result["strength"] == 0.5 and result["blankRatio"] is None
    stat = dict(id=ion["id"], retained=True, rsd=17.1)
    p["processing"] = {"POS": dict(metrics=[stat])}
    assert assess(p, ion)["quality"]["qcRsd"] == pytest.approx(17.1)
    stat["retained"] = False
    assert assess(p, ion)["quality"]["status"] == "conflict"
