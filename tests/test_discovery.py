"""Independent numerical checks and data boundaries for the discovery workflow."""

import json
from copy import deepcopy
from io import BytesIO
from zipfile import ZipFile

import numpy as np
import pytest
from openpyxl import Workbook
from scipy.stats import fisher_exact, t

from metir import io, metadata, neural, reference
from metir.chem import references
from metir.demo import demo
from metir.insights import run
from metir.workflow import perform


def test_index_reproduces_reference_panel_and_is_searchable():
    records, masses, _, release = reference._index()
    assert release == 258 and len(records) == 33352 and sorted(masses) == masses
    for entry in references().values():
        matches = reference.lookup(entry["inchikey"])["records"]
        assert any(
            row["key"] == entry["inchikey"] and abs(row["mass"] - entry["mass"]) < 1e-6
            for row in matches
        )
    for query in ("C00078", "tryptophan", "C11H12N2O2", "CHEBI:16828", "16828"):
        assert any(r["id"] == "16828" for r in reference.lookup(query)["records"])


@pytest.mark.parametrize(
    "mode,adduct,shift",
    [("POS", "[M+Na]+", 22.989218), ("NEG", "[M-H]-", -1.007276467)],
)
def test_mass_scan_signed_error_and_key_priority(mode, adduct, shift):
    trp = references()["L-Tryptophan"]
    ion = dict(
        key=mode + "/007",
        mode=mode,
        mz=(trp["mass"] + shift) * (1 - 3e-6),
        inchikey=trp["inchikey"],
        formula=trp["formula"],
    )
    args = dict(
        project=dict(ions=[ion]),
        mode=mode,
        task="scan",
        settings=dict(adducts=[adduct], ppm=5),
    )
    before = deepcopy(args)
    result = perform(args, lambda *_: None)
    assert args == before
    best = result["rows"][0]
    assert best["basis"] == "Full key" and best["count"] > 1
    assert best["ppm"] == pytest.approx(-3, abs=0.0002)
    assert len({ref["key"] for ref in result["refs"].values()}) == len(result["rows"])
    args["settings"]["ppm"] = 1
    assert all(r["basis"] != "Full key" for r in perform(args, lambda *_: None)["rows"])
    args["settings"]["adducts"] = ["[M+H]+" if mode == "NEG" else "[M-H]-"]
    with pytest.raises(ValueError, match="adduct"):
        perform(args, lambda *_: None)


def study(n=16):
    p = io.project()
    rng = np.random.default_rng(42)
    for i in range(n):
        p["samples"]["POS"][f"s{i}"] = dict(
            group="A" if i < n // 2 else "B",
            sex="F" if i % 2 else "M",
            injection_order=str(i + 1),
            rat_id=str(i + 1),
        )
    for j in range(10):
        f = io.feature(p, "POS", str(j))
        y = (
            rng.normal(size=n) * 0.15
            + 8
            + (np.arange(n) >= n // 2) * (1 if j < 3 else 0)
            + np.arange(n) * 0.08
        )
        f.update(
            areas=dict(zip(p["samples"]["POS"], (2**y - 1).tolist())),
            aligned=True,
            family="signal" if j < 3 else "noise",
        )
    return p


OPTIONS = dict(factor="group", levels=["A", "B"])


def test_adjusted_delta_and_hc3_agree_with_sandwich_matrix():
    p = study()
    original = deepcopy(p)
    result = run(
        p, "POS", {**OPTIONS, "block": "sex", "order": True, "anchor": "POS/0"}
    )
    assert p == original
    i = np.arange(16)
    x = np.stack([np.ones(16), i >= 8, i % 2, i + 1], axis=1)
    y = np.log2(1 + np.array(list(p["features"]["POS/0"]["areas"].values())))
    bread = np.linalg.inv(x.T @ x)
    coeff = bread @ x.T @ y
    residual = y - x @ coeff
    meat = x.T @ np.diag((residual / (1 - np.diag(x @ bread @ x.T))) ** 2) @ x
    se = np.sqrt((bread @ meat @ bread)[1, 1])
    row = next(row for row in result["rows"] if row["key"] == "POS/0")
    assert result["df"] == 12
    assert row["delta"] == pytest.approx(coeff[1])
    assert row["high"] == pytest.approx(coeff[1] + t.ppf(0.975, 12) * se)
    assert row["p"] == pytest.approx(2 * t.sf(abs(coeff[1]) / se, 12))
    assert row["raw"] > row["delta"] + 0.3
    assert len(result["neighbors"]) == 9
    assert all(row["key"] != "POS/0" for row in result["neighbors"])
    assert result["enrichment"]["total"] == 10
    assert result["enrichment"]["rows"][0]["family"] == "signal"
    json.dumps(result, allow_nan=False)


def test_detection_keeps_zeros_and_missing_out_of_positive_counts():
    p = study()
    f = p["features"]["POS/0"]
    for i in range(8):
        f["areas"][f"s{i}"] = None if i % 2 else 0
    for s in ["Blank", "QC", "Exclude"]:
        p["samples"]["POS"][s] = {"sample_type": s}
        for item in p["features"].values():
            item["areas"][s] = 100
    r = run(p, "POS", OPTIONS)
    assert len(r["rows"]) == 9 and len(r["detection"]) == 10 and r["counts"] == [8, 8]
    d = r["detection"][0]
    assert d["a"] == 0 and d["b"] == 8 and d["change"] == 1
    assert d["p"] == pytest.approx(fisher_exact([[0, 8], [8, 0]]).pvalue)
    assert d["q"] == pytest.approx(d["p"] * 10)


def test_processed_source_and_exclusions():
    p = study()
    features = list(p["features"].values())
    p["processing"] = {
        "POS": dict(
            metrics=[dict(id=f["id"], retained=i > 0) for i, f in enumerate(features)],
            samples=list(p["samples"]["POS"]),
            matrix={f["id"]: list(f["areas"].values())[::-1] for f in features},
        )
    }
    result = run(p, "POS", OPTIONS)
    assert "processed" in result["source"]
    assert len(result["rows"]) == 9 and all(
        item["delta"] < 0 for item in result["rows"]
    )
    assert "POS/0" not in {d["key"] for d in result["detection"]}


def test_unsuitable_designs_and_small_groups():
    p = study()
    with pytest.raises(ValueError, match="confounded"):
        run(p, "POS", dict(**OPTIONS, block="group"))
    p["samples"]["POS"]["s0"]["injection_order"] = "2"
    with pytest.raises(ValueError, match="unique"):
        run(p, "POS", dict(**OPTIONS, order=True))
    p["samples"]["POS"]["s1"]["rat_id"] = "1"
    with pytest.raises(ValueError, match="Repeated"):
        run(p, "POS", OPTIONS)
    assert "reason" in run(study(8), "POS", dict(**OPTIONS, neural=True))["neural"]
    with pytest.raises(ValueError, match="three independent"):
        run(study(4), "POS", OPTIONS)


def test_neural_repeatability_and_folds(monkeypatch):
    s = study(20)
    options = dict(**OPTIONS, neural=True)
    a = run(s, "POS", options)["neural"]
    b = run(s, "POS", options)["neural"]
    assert a == b
    cv = a["classifier"]
    assert len(a["encoder"]["xy"]) == 20 and len(a["encoder"]["xy"][0]) == 2
    assert sum(map(sum, cv["matrix"])) == 20
    assert len(cv["null"]) == 39 and cv["p"] >= 1 / 40
    assert 0 <= cv["auc"] <= 1 and 0 <= cv["balanced"] <= 1
    # Observe the actual data at the training boundary. A held-out row must
    # never be read by the fold's feature selector or scaling calculation.
    visits = []

    def instrument(train, target, test, seed):
        assert not set(train[:, 0]) & set(test[:, 0])
        visits.extend(test[:, 0])
        return np.full(len(test), 0.5)

    monkeypatch.setattr(neural, "_predict", instrument)
    neural.cross_validate(np.arange(20)[:, None], np.arange(20) % 2)
    assert sorted(visits) == list(range(20))


def test_demo_compatible_with_grid_and_safe_for_json():
    d = demo()
    assert d["sheets"]["POS"]["factors"] == ["Diet", "Sex"]
    assert d["samples"]["POS"]["S01"]["sample_group"] == "Control-Female"
    json.dumps(d, allow_nan=False)


@pytest.mark.parametrize("suffix", [".xlsx", ".json", ".jsonl", ".ndjson", ".ods"])
def test_extra_formats_for_alignments(suffix):
    columns = ["row ID", "row m/z", "row retention time", "s Peak area"]
    row = ["007", 100, 2.1, 50]
    if suffix == ".xlsx":
        wb = Workbook()
        wb.active.append(columns)
        wb.active.append(row)
        wb.create_sheet("Metadata").append(["unrelated"])
        buf = BytesIO()
        wb.save(buf)
        raw = buf.getvalue()
    elif suffix == ".ods":
        raw = ods([columns, row])
    else:
        record = dict(zip(columns, row))
        raw = json.dumps([record] if suffix == ".json" else record).encode()
    p = io.add(io.project(), "POS", "mzmine", "areas" + suffix, raw)
    assert p["features"]["POS/007"]["areas"] == {"s": 50}
    assert p["features"]["POS/007"]["rt"] == 2.1


def ods(rows, repeat=1):
    """Minimal standards-based ODF fixture. Never launch an office suite."""
    buf = BytesIO()
    xml = '<o:document-content xmlns:o="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:t="urn:oasis:names:tc:opendocument:xmlns:table:1.0" xmlns:p="urn:oasis:names:tc:opendocument:xmlns:text:1.0"><o:body><o:spreadsheet>'
    for sheet in ("Metadata", "Sequence"):
        xml += f'<t:table t:name="{sheet}">'
        for r in rows:
            xml += f'<t:table-row t:number-rows-repeated="{repeat}">'
            for cell in r:
                xml += f"<t:table-cell><p:p>{cell}</p:p></t:table-cell>"
            xml += "</t:table-row>"
        xml += "</t:table>"
    with ZipFile(buf, "w") as archive:
        archive.writestr(
            "content.xml", xml + "</o:spreadsheet></o:body></o:document-content>"
        )
    return buf.getvalue()


def test_additional_metadata_types_and_invalid_data():
    raw = ods([["sample", "sex"], ["007", "F"]])
    sheet = metadata.read_table("a.ods", raw, "Sequence")
    assert sheet["tab"] == "Sequence" and sheet["rows"][0]["sample"] == "007"
    with pytest.raises(ValueError, match="limit"):
        metadata.read_table("a.ods", ods([["field"]], 999999999))
    table = metadata.read_table(
        "a.jsonl", b'{"sample":"x","group":"A"}\n{"sample":"y","sex":"F"}'
    )
    assert table["rows"][0]["sex"] == "" and table["rows"][1]["sex"] == "F"
    assert (
        metadata.read_table("a.txt", "sample\tsex\n007\tF".encode("utf-16"))["rows"]
        == sheet["rows"]
    )
    for bad in (
        b'[{"sample":"x","sample":"y"}]',
        b'[{"sample":"x","x":[1]}]',
        b'{"sample":"x"}',
    ):
        with pytest.raises(ValueError):
            metadata.read_table("bad.json", bad)


def test_continuous_scores_use_measured_animals_and_remove_group_rank_offsets():
    project = study()
    meta = project["samples"]["POS"]
    for s, row in meta.items():
        row["score_test"] = str(project["features"]["POS/0"]["areas"][s]).replace(
            ".", ","
        )
    meta["s1"]["score_test"] = ""
    options = dict(**OPTIONS, score="score_test")
    result = run(project, "POS", options)
    score = result["score"]
    assert score["n"] == 15 and len(result["ids"]) == 16
    assert score["rows"][0]["key"] == "POS/0"
    assert score["rows"][0]["rho"] == pytest.approx(1)
    assert score["values"][1] is None
    for row in meta.values():
        row["score_test"] = "1" if row["group"] == "A" else "0"
    assert "rank variation" in run(project, "POS", options)["score"]["reason"]
