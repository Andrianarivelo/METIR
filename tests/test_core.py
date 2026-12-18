"""Small independent checks for IDs, evidence, and numerical assumptions."""

import json
from email.message import EmailMessage
from pathlib import Path
import numpy as np
import pytest
from scipy.stats import ttest_ind

from metir.io import add, project, subset, analyse, confirm
from metir.stats import explore, _bh
from metir.demo import demo
from metir.chem import npclassifier, pubchem
from metir.notebook import notebooks

ROOT = Path(__file__).parent.parent / "examples"


def load(*files):
    p = project()
    for kind, name in files:
        add(p, "POS", kind, name, (ROOT / name).read_bytes())
    return p


def small():
    return load(("mzmine", "areas.csv"), ("samples", "samples.csv"))


def test_import_join_and_rank():
    p = load(
        ("asca", "selection.csv"),
        ("mzmine", "areas.csv"),
        ("sirius", "structures.csv"),
        ("canopus", "classes.tsv"),
        ("spectral", "matches.tsv"),
    )
    f = p["features"]["POS/101"]
    assert len(f["effects"]) == 2 and f["aligned"] and f["target"]
    assert f["spectra"][0]["cosine"] == 0.82
    assert f["canopus"]["family"].startswith("Indolyl")
    assert f["candidates"][0]["name"] == "L-Tryptophan"
    add(p, "NEG", "mzmine", "areas.csv", (ROOT / "areas.csv").read_bytes())
    assert len(p["features"]) == 12 and not p["features"]["NEG/101"]["target"]


def test_score_order_and_no_internal_id():
    p = project()
    add(
        p,
        "POS",
        "sirius",
        "a.tsv",
        b"mappingFeatureId\tname\tCSI:FingerIDScore\n9\tA\t-130\n9\tB\t-8",
    )
    assert p["features"]["POS/9"]["candidates"][0]["name"] == "B"
    with pytest.raises(ValueError):
        add(p, "POS", "sirius", "a.csv", b"id,name\n9,A")


def test_no_guessing_or_duplicate_rows():
    p = small()
    with pytest.raises(ValueError, match="Duplicate"):
        add(p, "POS", "mzmine", "x", (ROOT / "areas.csv").read_bytes())
    with pytest.raises(ValueError, match="Polarity"):
        add(p, "POS", "asca", "x", b"feature,polarity\n1,NEG")


def test_mgf():
    result = subset((ROOT / "ions.mgf").read_bytes(), ["101", "102"], "POS")
    assert (
        result["missing"] == ["102"]
        and result["blocks"] == 1
        and "=104" not in result["text"]
    )
    with pytest.raises(ValueError, match="charge"):
        subset((ROOT / "ions.mgf").read_bytes(), ["101"], "NEG")
    with pytest.raises(ValueError, match="FEATURE_ID"):
        subset(b"BEGIN IONS\nSCANS=101\nEND IONS", ["101"], "POS")


def test_eml_does_not_execute_code():
    msg = EmailMessage()
    msg.set_content("Test")
    for mode in ("RPPOS", "RNEG"):
        msg.add_attachment(
            (ROOT / "selection.ipynb").read_bytes(),
            maintype="application",
            subtype="octet-stream",
            filename=mode + ".ipynb",
        )
    p = project()
    add(p, "NEG", "notebook", "test.eml", msg.as_bytes())
    assert [x["mode"] for x in p["figures"]] == ["POS", "NEG"]
    assert not p["features"]
    assert p["figures"][0]["proposed"] == ["101", "102"]
    confirm(p, 0, "Diet", "101, 102, 101")
    assert len(p["features"]) == 2
    with pytest.raises(ValueError):
        confirm(p, 0, "Diet", "101")


def test_section_boundaries():
    cells = []
    for i in ("7", "8", "9", "9 bis", "9ter", "10"):
        cells.append(
            dict(
                cell_type="code",
                source=["# Section " + i + ". Title\nraise Exception()"],
                outputs=[
                    dict(
                        data={
                            "text/html": [
                                "<table><tr><th>feature_id</th></tr><tr><td>31</td></tr></table>"
                            ]
                        }
                    )
                ],
            )
        )
    figs = notebooks(json.dumps({"cells": cells}).encode(), "x.ipynb", "NEG")
    assert [f["section"] for f in figs] == ["8", "9", "9bis", "9ter"]
    assert all(f["proposed"] == ["31"] for f in figs)


def test_asca_balanced_matches_cell_means():
    p = analyse(small(), "POS", ["Diet", "Sex"], 99, "Center only")
    m = p["models"]["POS"][0]
    y = np.log2(
        1 + np.array([list(f["areas"].values()) for f in p["features"].values()]).T
    )
    expected = (
        8
        * np.square((y[4:].mean(0) - y[:4].mean(0)) / 2).sum()
        / np.square(y - y.mean(0)).sum()
    )
    assert np.isclose(m["partial"] / 100, expected)
    assert np.isclose(
        sum(f["effects"]["Diet"]["share"] for f in p["features"].values()), 100
    )
    assert m["p"] >= 0.01 and m["q"] >= m["p"]
    assert np.allclose(_bh([0.01, 0.04, 0.03, 0.002]), [0.02, 0.04, 0.04, 0.008])


def test_invalid_design():
    p = small()
    for v in p["samples"]["POS"].values():
        v["Sex"] = v["Diet"]
    with pytest.raises(ValueError, match="confounded"):
        analyse(p, "POS", ["Diet", "Sex"], 19, "Center only")
    del p["samples"]["POS"]["S08"]
    with pytest.raises(ValueError, match="match"):
        analyse(p, "POS", ["Diet"], 19, "Unit variance")


def test_pca_and_contrasts():
    p = small()
    features = list(p["features"].values())
    args = (
        features,
        p["samples"]["POS"],
        "Diet",
        ["Control", "Enriched"],
        "None",
        "Complete only",
        "Unit variance",
    )
    r = explore(*args)
    y = np.log2(np.array(list(features[0]["areas"].values())) + 1)
    assert np.isclose(
        r["tests"][0]["p"], ttest_ind(y[:4], y[4:], equal_var=False).pvalue
    )
    assert np.isclose(r["tests"][0]["delta"], y[4:].mean() - y[:4].mean())
    assert np.allclose(np.mean(r["scores"], axis=0), 0)
    assert 0 < sum(r["variances"]) <= 100
    features[0]["areas"]["S01"] = None
    assert explore(*args)["excluded"] == 1
    assert (
        explore(*args[:4], "Total area", "Half minimum", "Unit variance")["excluded"]
        == 0
    )


def test_reference_does_not_validate_a_model_prediction(monkeypatch):
    from io import BytesIO

    def response(*args, **kwargs):
        return BytesIO(
            b'{"class_results":["Branched fatty acids","Unsaturated fatty acids"],"superclass_results":[],"pathway_results":[]}'
        )

    monkeypatch.setattr("urllib.request.urlopen", response)
    result = npclassifier("CCCCCCCCCCCCCCCC(=O)O")
    assert "branch" in result["alert"] and "double bond" in result["alert"]
    with pytest.raises(ValueError):
        pubchem("INVALID")


def test_demo_isolated():
    p = demo()
    with pytest.raises(ValueError, match="clean"):
        add(p, "POS", "mzmine", "real.csv", (ROOT / "areas.csv").read_bytes())
    assert p["models"]["POS"][0]["p"] == demo()["models"]["POS"][0]["p"]


def test_percent_headings_dividers_and_saved_effects():
    """A plain log is neither an annotated plot nor a feature selection."""
    html = "<table><tr><th>Effect</th><th>DF</th><th>Adjusted_SS_percent</th><th>Partial_R2</th><th>Permutation_p</th><th>Permutation_BH</th></tr><tr><td>Group</td><td>2</td><td>3.5</td><td>.05</td><td>0.02</td><td>NaN</td></tr></table>"
    cells = [
        dict(
            cell_type="code",
            source=["# " + "-" * 1000],
            outputs=[dict(data={"text/html": html})],
        ),
        dict(
            cell_type="code",
            source=["# %% 9bis. Chart"],
            outputs=[
                dict(name="stderr", text=["warning"]),
                dict(text=["Feature IDs: 17, 26"]),
            ],
        ),
        dict(
            cell_type="code",
            source=["# %% 10. Export"],
            outputs=[dict(text=["Feature IDs: 55"])],
        ),
    ]
    p = project()
    add(p, "NEG", "notebook", "RPOS.ipynb", json.dumps({"cells": cells}).encode())
    assert len(p["figures"]) == 1
    assert p["figures"][0]["proposed"] == ["17", "26"]
    assert p["saved"]["POS"]["effects"][0]["Permutation_BH"] is None
