"""Synthetic dual-polarity checks. No subject files are used."""

import json
from copy import deepcopy

import pytest

from metir.demo import demo
from metir.dual import CARBON, run
from metir.io import feature, project
from metir.reference import ADDUCTS
from metir.workflow import perform


def ion(p, mode, label, mass=200, rt=4, adduct=None, inc=0, key=""):
    adduct = adduct or next(iter(ADDUCTS[mode]))
    f = feature(p, mode, label)
    f.update(mz=mass + ADDUCTS[mode][adduct] + inc * CARBON, rt=rt)
    if key:
        f["candidates"] = [{"name": "Candidate", "inchikey": key, "adduct": adduct}]
    return f


def test_regroup_and_keep_original_observations():
    p = project()
    ion(p, "POS", "10")
    ion(p, "POS", "11", inc=1)
    ion(p, "POS", "12", inc=2)
    ion(p, "POS", "20", adduct="[M+Na]+")
    ion(p, "POS", "21", adduct="[M+Na]+", inc=1)
    ion(p, "NEG", "9")
    ion(p, "NEG", "10", adduct="[M+HCOO]-")
    original = deepcopy(p)
    events = []
    r = perform(
        {"task": "dual", "mode": "NEG", "project": p}, lambda x, _: events.append(x)
    )
    assert p == original
    assert sorted(events) == events
    assert r["coverage"]["POS"]["grouped"] == 4
    assert r["coverage"]["NEG"]["grouped"] == 1
    assert {x["root"] for x in r["ions"]} == {"POS/10", "NEG/9"}
    assert len(r["links"]) == 1
    row = r["links"][0]
    assert row["status"] == "Mass + RT" and row["mass"] == pytest.approx(200)
    assert not any(x["shared"] for x in r["panels"])
    json.dumps(r, allow_nan=False)


def test_matching_uses_neither_local_id_nor_mass_alone():
    p = project()
    f = ion(p, "POS", "1")
    g = ion(p, "NEG", "1", mass=301)
    assert not run(p, {})["links"]
    g["mz"] = 200 + ADDUCTS["NEG"]["[M-H]-"]
    g["rt"] += 0.25
    assert not run(p, {})["links"]
    assert run(p, {"shift": 0.25})["links"][0]["status"] == "Mass + RT"
    f["rt"] = None
    assert not run(p, {"shift": 0.25})["links"]


def test_ambiguous_pairs_and_inconsistent_structures():
    p = project()
    key = "AAAAAAAAAAAAAA-BBBBBBBBBB-C"
    a = ion(p, "POS", "A", key=key)
    b = ion(p, "NEG", "B", key=key)
    c = ion(p, "NEG", "C")
    assert [r["status"] for r in run(p, {})["links"]] == ["Key", "Ambiguous"]
    c["candidates"] = b["candidates"]
    assert {r["status"] for r in run(p, {})["links"]} == {"Ambiguous"}
    c["status"] = "Exclude"
    b["rt"] += 0.3
    assert run(p, {})["links"][0]["reason"] == "RT mismatch"
    b["rt"] = None
    assert run(p, {})["links"][0]["reason"] == "Missing mass or RT check"
    a["ranking"] = "Tied leaders"
    assert not run(p, {})["links"]
    a["choice"] = 0
    a["reference"] = {"inchikey": "BBBBBBBBBBBBBB-AAAAAAAAAA-C"}
    assert not run(p, {})["links"]


def test_alternate_adducts_and_rejected_isotopes():
    p = project()
    ion(p, "POS", "a", adduct="[M+NH4]+")
    ion(p, "NEG", "b", adduct="[M+Cl]-")
    ion(p, "NEG", "c", adduct="[M+Cl]-", inc=2)
    r = run(p, {})
    assert r["links"][0]["posForm"] == "[M+NH4]+"
    assert r["edges"][0]["status"] == "Missing M+1"
    assert not run(p, {"wide": False})["links"]
    with pytest.raises(ValueError):
        run(p, {"rt": float("nan")})


def test_specimen_join_excludes_blank_qc_duplicates_and_zeroes():
    p = project()
    for mode in ("POS", "NEG"):
        f = ion(p, mode, "xyz")
        f["aligned"] = True
        for i in range(12):
            name = mode + str(i)
            f["areas"][name] = i if mode == "POS" else 13 - i
            p["samples"][mode][name] = {
                "subject": str(max(1, i)),
                "sample_type": {10: "blank", 11: "QC"}.get(i, "Bio"),
            }
    assert run(p, {})["matchedSamples"] == 0
    r = run(p, {"specimen": "subject"})
    assert r["matchedSamples"] == 8 and r["links"][0]["rho"] == -1
    assert r["links"][0]["reason"] == "Low correlation"
    for i in range(3, 6):
        p["features"]["NEG/xyz"]["areas"]["NEG" + str(i)] = 0
    r = run(p, {"specimen": "subject"})
    assert r["links"][0]["n"] == 5 and r["links"][0]["rho"] is None


def cross_study():
    p = demo()
    for i in ("1042", "1079", "1116"):
        # Artificial paired observations, with independent signed m/z.
        source = deepcopy(p["features"]["POS/" + i])
        source.update(
            key="NEG/" + i, mode="NEG", mz=source["mz"] - 2 * ADDUCTS["POS"]["[M+H]+"]
        )
        source["candidates"][0]["adduct"] = "[M-H]-"
        p["features"][source["key"]] = source
    return p


def test_panels_use_same_complete_compounds_in_both_modes():
    p = cross_study()
    opts = {"factor": "Diet", "levels": ["Control", "Enriched"]}
    r = run(p, opts)
    x = next(x for x in r["panels"] if x["name"] == "Aromatic amino acids")
    assert x["shared"] == 3 and x["used"] == 3
    assert x["POSdelta"] == pytest.approx(x["NEGdelta"])
    assert x["pattern"] == "Same direction" and len(r["changes"]) == 3
    assert x["POSq"] == pytest.approx(x["NEGq"])
    p["features"]["NEG/1116"]["areas"]["S01"] = None
    x = run(p, dict(**opts, gmt="Set\tTest\tC00078\tC00079\tC00082"))["panels"][0]
    assert x["used"] == 2 and x["usedCodes"] == "C00078 C00079"
    assert x["POSdelta"] == pytest.approx(x["NEGdelta"])
    # A missing mode remains unscored. No data are imputed to rescue it.
    p["features"]["NEG/1079"]["areas"]["S01"] = None
    assert run(p, opts)["panels"][0]["used"] == 0


def test_saved_contrast_and_script_free_report():
    p = project("A <script>1</script>")
    p["results"] = {}
    for m in ("POS", "NEG"):
        ion(p, m, "1", key="AAAAAAAAAAAAAA-BBBBBBBBBB-C")
        p["results"][m] = {
            "groups": [
                {
                    "name": "A vs B",
                    "data": {
                        "1": [1, 0.001, 0.02, (-1 if m == "NEG" else 1), 0.01, 0.2]
                    },
                }
            ]
        }
    r = run(p, {"contrast": "A vs B"})
    assert r["changes"][0]["bothBH"] and not r["changes"][0]["stable"]
    assert "<script" not in r["report"] and "&lt;script&gt;" in r["report"]
    p["results"]["POS"]["groups"][0]["descriptive"] = True
    with pytest.raises(ValueError):
        run(p, {"contrast": "A vs B"})


def test_saved_only():
    p = project()
    p["saved"] = {
        m: {
            "effects": [
                {
                    "Effect": "Sex",
                    "Adjusted_SS_percent": 17.0,
                    "Adjusted_SS_percent_with_order": 2.0,
                    "Feature_rank_rho_with_order": 0.1,
                }
            ]
        }
        for m in ("POS", "NEG")
    }
    r = run(p, {})
    assert not r["links"] and "indéterminé" in r["report"]
    assert "<svg" in r["report"] and "contrôle technique" in r["report"]
    del p["saved"]["POS"]
    with pytest.raises(ValueError, match="RPOS"):
        run(p, {})


def test_disagreement_between_specimen_labels_is_visible():
    p = demo()
    p["samples"]["NEG"]["S01"]["Diet"] = "Enriched"
    with pytest.raises(ValueError, match="different Diet labels"):
        run(p, {"factor": "Diet", "levels": ["Control", "Enriched"]})


def test_optional_private_images_allow_only_embedded_rasters():
    p = project()
    ion(p, "POS", "a")
    ion(p, "NEG", "b")
    p["figures"] = [
        {
            "key": "POS/a",
            "image": "data:image/png;base64,AAAA",
            "notes": "private <script>alert(0)</script>",
        },
        {"key": "NEG/b", "image": "https://example.org/a.png", "notes": "remote"},
        {
            "key": "NEG/b",
            "image": "data:image/svg+xml;base64,AAAA",
            "notes": "svg image",
        },
    ]
    assert "private" not in run(p, {})["report"]
    html = run(p, {"plotFilter": "All selected"})["report"]
    assert html.count("<figure>") == 1 and "private &lt;script&gt;" in html
    assert "example.org" not in html and "svg image" not in html


def test_second_demo_and_competing_ion_parents():
    r = run(demo(dual=True), {"factor": "Diet", "levels": ["Control", "Enriched"]})
    assert r["coverage"]["POS"]["grouped"] == 3
    assert len([p for p in r["panels"] if p["used"]]) == 5
    p = project()
    ion(p, "POS", "a")
    ion(p, "POS", "b", mass=200.0002)
    ion(p, "POS", "c", inc=1)
    ion(p, "NEG", "d")
    r = run(p, {})
    assert all(x["status"] == "Ambiguous" for x in r["edges"])
    assert r["coverage"]["POS"]["grouped"] == 0
