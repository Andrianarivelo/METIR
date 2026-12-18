"""Small synthetic fixtures for the workbook, alias and ion-link contracts."""

import io
import pytest
from openpyxl import Workbook

from metir.io import add, project


def workbook():
    book = Workbook()
    tab = book.active
    tab.title = "Contrasts_all_features"
    tab.append(
        [
            "Feature_ID",
            "Contrast",
            "Family",
            "Source_Contrast",
            "Log2FC",
            "BH",
            "Log2FC_with_order",
            "BH_with_order",
            "mz",
            "RT",
            "Detection_fraction",
        ]
    )
    tab.append([1, "A|cell_X", "Phenotype", None, 2, 0.001, 1, 0.03, 100, 2, 0.8])
    tab.append([1, "A X", "Phenotype", "A|cell_X", 2, 0.001, 1, 0.03, 100, 2, 0.8])
    tab.append([1, "B", "Sex (descriptif)", None, -2, 0.001, -1, 0.03, 100, 2, 0.8])
    sheet = book.create_sheet("E1_Phenotype")
    sheet.append(
        [
            "Feature_ID",
            "Effect",
            "Rank",
            "Loading_SC1",
            "Contribution_percent",
            "Partial_R2",
        ]
    )
    sheet.append([1, "Phenotype", 1, -0.1, 33, 0.44])
    effects = book.create_sheet("Effects_summary")
    effects.append(["Effect", "DF", "Permutation_BH"])
    effects.append(["Phenotype", 2, 0.007])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def test_import_workbook():
    study = add(project(), "POS", "results", "RPOS_results.xlsx", workbook())
    res = study["results"]["POS"]
    assert res["duplicates"] == 1 and res["rows"] == 2
    assert res["groups"][0]["aliases"] == ["A X"]
    assert res["groups"][0]["data"]["1"] == [2, None, 0.001, 1, 0.03, None]
    assert res["groups"][1]["descriptive"]
    assert study["saved"]["POS"]["effects"][0]["Permutation_BH"] == 0.007
    first = study["features"]["POS/1"]
    assert first["effects"]["Phenotype"]["loading"] == -0.1
    assert not first["target"] and first["detection"] == 0.8
    with pytest.raises(ValueError, match="already"):
        add(study, "POS", "results", "results.xlsx", workbook())
    with pytest.raises(ValueError, match="Conflicting"):
        add(study, "POS", "mzmine", "m.csv", b"row id,mz,rt\n1,500,2")
    with pytest.raises(ValueError, match="Polarity"):
        add(project(), "NEG", "results", "RPOS_export.xlsx", workbook())


def test_csv_rejects_bad_joins():
    head = b"Feature_ID,Contrast,Source_Contrast,Log2FC,BH\n"
    bad = head + b"3,cell,,2,.01\n3,copy,cell,3,.01"
    with pytest.raises(ValueError, match="Conflicting duplicate"):
        add(project(), "POS", "results", "c.csv", bad)
    with pytest.raises(ValueError, match="between"):
        add(project(), "POS", "results", "c.csv", head + b"1,x,,2,1.1")
    p = add(project(), "POS", "results", "c.csv", head + b"04,xyz,,1,.04")
    assert p["results"]["POS"]["groups"][0]["data"]["04"][3:] == [None, None, None]


def test_pairs_checked_by_retention_time_polarity_and_observed_areas():
    csv = (
        "row id,mz,rt,A area,B area,C area,D area,E area,F area,G area\n"
        "10,123.4,5,1,2,3,4,5,6,0\n"
        "11,167.4262,5.02,2,4,6,8,10,12,100\n"
        "12,211.4524,6.00,2,4,6,8,10,12,100\n"
        "13,145.38194,5.01,0,0,0,0,0,0,0"
    ).encode()
    data = project()
    for mode in ("POS", "NEG"):
        add(data, mode, "mzmine", "rows.csv", csv)
    edges = data["ions"]["POS"]["edges"]
    assert len(edges) == 2 and len(data["ions"]["NEG"]["edges"]) == 1
    assert edges[0]["rho"] == pytest.approx(1) and edges[0]["n"] == 6
    assert edges[1]["rho"] is None
