"""Numerical, audit and validation checks for the single-batch pipeline."""

import copy
import json
import os
from pathlib import Path

import numpy as np
import pytest

from metir import io, metadata, preprocess


def _batch():
    """Make a small known dilution and drift experiment, in reverse file order."""
    project = io.project()
    entries = [
        ("start", "Study", 1, None),
        ("blank", "Blank", 1, None),
        ("omit", "Exclude", 1, None),
    ]
    for i in range(1, 13):
        entries.append((f"p{i}", "Pool", 1, i))
        if i in (2, 4, 6):
            entries.append((f"h{i}", "Pool", 0.5, i))
            entries.append((f"q{i}", "Pool", 0.25, i))
    # This series lacks the quarter dilution. Its half-dilution measurement
    # would reverse a correlation if the incomplete series leaked into it.
    entries.extend([("h7", "Pool", 0.5, 7), ("end", "Study", 1, None)])
    for position, (name, kind, concentration, replicate) in reversed(
        list(enumerate(entries, 1))
    ):
        row = dict(sample_id=name, sample_type=kind, injection_order=str(2 * position))
        if kind == "Pool":
            row.update(
                dilution={1: "Ref", 0.5: "1/2", 0.25: "1/4"}[concentration],
                replicate=str(replicate),
            )
        project["samples"]["POS"][name] = row
        standard = 64 * concentration
        areas = {
            "IS": standard if kind not in {"Blank", "Exclude"} else None,
            "good": 2 * standard if name != "h7" else 1e5,
            "drift": standard * np.exp(0.01 * 2 * position),
            "reverse": 128 - standard,
            "absent": 0.0 if kind == "Pool" else 1.0,
            "sparse": standard if replicate in (1, 2, 3) else 0.0,
            "edge": standard if (replicate or 0) > 3 else 0.0,
            "constant": 2,
            "missing": None if name in {"start", "p5"} else standard,
            "outlier": standard * (100 if name == "p12" else 1),
        }
        for label, value in areas.items():
            feature = io.feature(project, "POS", label)
            feature["aligned"] = True
            feature["areas"][name] = value
    # Equally named rows in another polarity must not affect normalization.
    io.feature(project, "NEG", "IS").update(aligned=True, areas={"unrelated": 0})
    return project


SETTINGS = dict(standard="IS", qcLabel="Pool", referenceLabel="ref", minQC=8)


def test_stages_match_known_values_preserving_the_source():
    """Test internal standard division, two detection screens and raw dilution."""
    project = _batch()
    original = copy.deepcopy(project)
    events = []
    result = preprocess.run(project, "POS", SETTINGS, lambda n, label: events.append(n))
    assert events == sorted(events) and events[-1] == 100
    assert project == original
    assert json.loads(json.dumps(result, allow_nan=False)) == result
    assert result["samples"][0] == "start" and result["samples"][-1] == "end"
    assert result["order"][:2] == [2, 8]
    assert "blank" not in result["samples"] and "omit" not in result["samples"]
    assert "IS" not in result["matrix"]
    assert result["standard"][0]["median"] == 64
    assert result["summary"]["referenceQCs"] == 12
    assert result["summary"]["dilutionQCs"] == 9
    concentrations = dict(zip(result["samples"], result["concentration"]))
    assert concentrations["p2"] == 1 and concentrations["h2"] == 0.5
    assert concentrations["h7"] is None and concentrations["start"] is None

    rows = {r["id"]: r for r in result["metrics"]}
    # 'good' is constant after dividing by IS. Only the original areas have
    # a well-defined positive dilution correlation.
    assert rows["good"]["pearson"] == pytest.approx(1.0)
    assert rows["good"]["points"] == 9
    assert rows["good"]["retained"]
    assert rows["reverse"]["pearson"] == pytest.approx(-1.0)
    assert "Dilution response" in rows["reverse"]["reasons"]
    assert rows["constant"]["pearson"] is None
    assert rows["constant"]["retained"]
    assert rows["absent"]["reasons"] == ["No positive reference QC"]
    assert rows["sparse"]["detected"] == 3
    assert rows["sparse"]["correction"] == "Insufficient QC points"
    assert "QC detection" in rows["sparse"]["reasons"]
    assert rows["sparse"]["rsdStar"] is None
    assert rows["edge"]["poorEdge"]
    assert rows["missing"]["detected"] == 11
    assert result["matrix"]["missing"][0] is None

    # Log-linear drift should vanish between QC endpoints. Before/after the
    # endpoints the correction factor is held fixed at its nearest value.
    drift = rows["drift"]
    assert drift["rsdBefore"] > 1 and drift["rsd"] < 1e-10
    positions = np.array(result["order"])
    expected = drift["reference"] * np.exp(
        0.01 * (positions - np.clip(positions, drift["first"], drift["last"]))
    )
    np.testing.assert_allclose(result["matrix"]["drift"], expected, rtol=1e-12)
    assert len(result["curves"]["drift"]) == 12
    assert result["quality"]["Corrected"]["all"]["input"] == 8
    assert (
        result["quality"]["Filtered"]["pure"]["input"] == result["summary"]["retained"]
    )
    project["processing"] = {"POS": result}
    filtered = {f["id"]: f for f in preprocess.processed_features(project, "POS")}
    assert "absent" not in filtered and "IS" not in filtered
    assert list(filtered["drift"]["areas"]) == result["samples"]
    assert filtered["good"]["areas"]["p1"] == pytest.approx(2)
    assert preprocess.processed_features(project, "NEG")[0]["areas"] == {"unrelated": 0}
    assert preprocess.run(project, "POS", SETTINGS) == result


def test_optional_cutoffs_and_reporting_overlap():
    """Check optional classical RSD, undefined r and union of failed screens."""
    project = _batch()
    options = dict(SETTINGS, correct=False)
    base = preprocess.run(project, "POS", options)
    before = {r["id"]: r for r in base["metrics"]}
    assert before["outlier"]["retained"]
    assert before["outlier"]["rsd"] > 30 and before["outlier"]["rsdStar"] == 0
    assert before["missing"]["correction"] == "Off"
    strict = preprocess.run(
        project, "POS", dict(options, rsdMax=30, removeUndefined=True)
    )
    after = {r["id"]: r for r in strict["metrics"]}
    assert after["outlier"]["reasons"] == ["RSD"]
    assert after["constant"]["reasons"] == ["Dilution response"]
    assert set(after["sparse"]["reasons"]) == {"RSD", "RSD*", "QC detection"}
    assert strict["summary"]["retained"] == sum(r["retained"] for r in after.values())
    limited = preprocess.run(
        project, "POS", dict(SETTINGS, factorMin=0.99, factorMax=1.01)
    )
    drift = next(r for r in limited["metrics"] if r["id"] == "drift")
    assert drift["reasons"] == ["Extreme factor"]
    assert limited["summary"]["additionalExtreme"] >= 1


def test_sparse_or_absent_qc_and_unordered_data():
    """Check that short QC spans cannot produce deceptively perfect RSD."""
    project = _batch()
    result = preprocess.run(project, "POS", dict(SETTINGS, fraction=0.2))
    assert result["summary"]["corrected"] == 0
    assert any("LOWESS span" in message for message in result["warnings"])
    assert result["metrics"][0]["correction"] == "Insufficient LOWESS span"
    project["samples"]["POS"] = {}
    with pytest.raises(ValueError, match="sample sheet"):
        preprocess.run(project, "POS", SETTINGS)
    direct = preprocess.run(project, "POS", {"useQC": False})
    assert direct["summary"]["retained"] == 10
    assert all(value is None for value in direct["order"])
    assert not direct["standard"] and not any(direct["qc"])
    assert direct["scale"] == [1] * len(direct["samples"])
    assert direct["matrix"]["IS"][direct["samples"].index("blank")] is None
    json.dumps(direct, allow_nan=False)


def test_missing_dilution_data_and_no_retained_features():
    """Do not fabricate series or silently remove an entire undefined screen."""
    project = _batch()
    for sample in project["samples"]["POS"].values():
        sample.pop("replicate", None)
    with pytest.raises(ValueError, match="No complete"):
        preprocess.run(project, "POS", dict(SETTINGS, removeUndefined=True))
    no_series = preprocess.run(project, "POS", SETTINGS)
    assert no_series["summary"]["dilutionQCs"] == 0
    assert all(r["pearson"] is None for r in no_series["metrics"])
    assert any("undefined" in msg for msg in no_series["warnings"])
    for feature in project["features"].values():
        if feature["mode"] == "POS" and feature["id"] != "IS":
            feature["areas"] = dict.fromkeys(feature["areas"], None)
    empty = preprocess.run_with_pca(project, "POS", SETTINGS)
    assert empty["summary"]["retained"] == 0
    assert "studyPca" not in empty and "No features" in empty["pcaIssue"]
    assert empty["quality"]["Filtered"]["pure"]["warning"]
    assert preprocess.processed_features(project, "POS", empty) == []
    json.dumps(empty, allow_nan=False)


def test_automatic_pca_keeps_processing_on_ineligible_study():
    """Only two biological samples remain after excluding QCs and blanks."""
    project = _batch()
    project["pca"] = {"POS": {"models": [{"title": "previous fit"}]}}
    original = copy.deepcopy(project)
    result = preprocess.run_with_pca(project, "POS", SETTINGS)
    assert "studyPca" not in result
    assert "three biological" in result.pop("pcaIssue")
    assert result == preprocess.run(project, "POS", SETTINGS)
    assert project == original


@pytest.mark.parametrize(
    "change, message",
    [
        ({"fraction": 0}, "LOWESS fraction"),
        ({"iterations": -1}, "integer"),
        ({"minQC": 13}, "Only 12"),
        ({"referenceLabel": "missing"}, "reference QCs"),
        ({"pearsonMin": 1.1}, "Pearson"),
        ({"factorMin": 6}, "minimum correction"),
        ({"rsdMax": -1}, "RSD"),
        ({"standard": "invalid"}, "row ID"),
        ({"unknown": True}, "Unknown"),
    ],
)
def test_bad_options(change, message):
    """Malformed project settings must fail before any results are accepted."""
    with pytest.raises(ValueError, match=message):
        preprocess.run(_batch(), "POS", {**SETTINGS, **change})


def test_invalid_inputs_and_cancellation():
    """Reject ambiguous injection positions and invalid standard denominators."""
    for order, message in (("2", "Duplicate"), ("", "Missing"), ("1.5", "invalid")):
        project = _batch()
        project["samples"]["POS"]["p1"]["injection_order"] = order
        with pytest.raises(ValueError, match=message):
            preprocess.run(project, "POS", SETTINGS)
    for invalid in (0, None):
        project = _batch()
        project["features"]["POS/IS"]["areas"]["p1"] = invalid
        with pytest.raises(ValueError, match="positive area"):
            preprocess.run(project, "POS", SETTINGS)
    project = _batch()
    original = copy.deepcopy(project)

    def cancel(percent, message):
        """Cancel after fitting and before the result would have been accepted."""
        if percent >= 70:
            raise InterruptedError(message)

    with pytest.raises(InterruptedError):
        preprocess.run(project, "POS", SETTINGS, cancel)
    assert project == original


def test_lowess_irregular_orders_with_reference_values(monkeypatch):
    """Compare two synthetic log signals to statsmodels 0.15.0 LOWESS outputs."""
    x = np.array(
        [
            [1, 2, 4, 8, 10, 12, 14, 17, 18, 19, 20, 23],
            [2, 3, 7, 10, 12, 16, 19, 23, 27, 28, 30, 31],
        ],
        float,
    )
    y = np.array(
        [
            [1, 3, 5, 6, 8, 25, 4, 2, 3, 0, 3, 6],
            [3, 0, -0.5, 2, 1.2, 0.8, 0.6, 1.2, 3, 3.8, 4, 4.2],
        ],
        float,
    )
    expected = [
        [
            2.387338954779,
            2.891766166385,
            3.831225991653,
            5.391283275122,
            5.664930975273,
            5.262048732803,
            4.334318709773,
            3.019190622314,
            3.043756108104,
            3.176789288538,
            3.360199470281,
            4.156609499305,
        ],
        [
            0.954341666617,
            0.958035552540,
            0.958194511635,
            0.934265456676,
            0.925994905067,
            1.046724051371,
            1.290085133243,
            1.998219142310,
            3.079153140355,
            3.362551227713,
            3.943838683101,
            4.240224959081,
        ],
    ]
    # Exercise both the cached kernel and the low-memory tiling path.
    for budget in (1_000_000, 120):
        monkeypatch.setattr(preprocess, "MAX_WEIGHTS", budget)
        fitted = preprocess._lowess(x, y, 0.75, 3)
        np.testing.assert_allclose(fitted, expected, rtol=1e-11)


@pytest.mark.skipif(
    not os.environ.get("METIR_REFERENCE_STUDY"),
    reason="Optional local comparison against the reference RPPOS export.",
)
def test_reference_study():
    """Reproduce the saved preprocessing totals without loading notebook code."""
    root = Path(os.environ["METIR_REFERENCE_STUDY"])
    (aligned,) = root.glob("01_*mzmine_out.csv")
    (biological,) = root.glob("Metadata*.xlsx")
    (sequence,) = root.glob("RPPOS*_injection_order.xlsx")
    project = io.add(io.project(), "POS", "mzmine", aligned.name, aligned.read_bytes())
    state = metadata.initialize(list(next(iter(project["features"].values()))["areas"]))
    for path, matched, extra in ((biological, 99, 0), (sequence, 128, 7)):
        table = metadata.read_table(path.name, path.read_bytes())
        state = metadata.merge(
            state["samples"],
            state["sheet"],
            table,
            path.name,
            table["key"],
            table["order"],
        )
        assert state["info"]["matched"] == matched
        assert len(state["info"]["extra"]) == extra
    project["samples"]["POS"] = state["samples"]
    result = preprocess.run(project, "POS", {"standard": "2907"})
    assert result["warnings"] == []
    assert result["summary"] == dict(
        input=2433,
        normalized=2432,
        detected=2431,
        corrected=2392,
        retained=1333,
        referenceQCs=15,
        dilutionQCs=21,
        failDetection=39,
        failRsdStar=815,
        failRsd=1371,
        failDilution=299,
        extreme=504,
        additionalExtreme=133,
        retainedPoorEdge=1,
    )
    assert {
        row["n"]: round(row["rsd"], 2) for row in result["standard"] if row["n"] > 7
    } == {
        15: 16.29,
        99: 8.51,
    }
    for cohort in ("all", "pure"):
        assert [x[cohort]["used"] for x in result["quality"].values()] == [
            2432,
            2431,
            2431,
            1333,
        ]
    assert len(preprocess.processed_features(project, "POS", result)) == 1333
    json.dumps(result, allow_nan=False)

    # Optional independent comparison in an environment containing statsmodels.
    # Use original areas and reconstruct each fit without METIR's LOWESS code.
    if os.environ.get("METIR_CHECK_LOWESS") == "1":
        from statsmodels.nonparametric.smoothers_lowess import lowess

        order = np.array(result["order"])
        reference = np.array(result["reference"])
        for label in result["curves"]:
            areas = project["features"][f"POS/{label}"]["areas"]
            original = np.array([areas[k] for k in result["samples"]]) / result["scale"]
            mask = reference & (original > 0)
            x, y = order[mask], original[mask]
            knots = lowess(np.log(y), x, frac=0.75, it=3)
            predicted = np.exp(np.interp(order, knots[:, 0], knots[:, 1]))
            expected = original * (np.median(y) / predicted)
            np.testing.assert_allclose(result["matrix"][label], expected, rtol=1e-10)
