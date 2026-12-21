"""Missing peak areas in ASCA+: policy, exchangeability and feature screening."""

from itertools import product

import numpy as np
import pytest

from metir import io, stats
from metir.design import diagnose
from metir.match_screen import screen

REPLACE = dict(policy="Replace missing", replacement=0.5, maxMissing=50)
COMPLETE = dict(policy="Complete only")


def rows():
    """Balanced 2 × 2 design with three samples per cell."""
    return {
        f"S{i:02}": dict(group=g, series=s)
        for i, (g, s, _) in enumerate(product(("CPPE", "nCPPE"), ("A", "B"), range(3)))
    }


def gapped(samples, width=6, seed=7):
    """Positive areas with an increasing number of gaps per feature."""
    raw = np.random.default_rng(seed).lognormal(8, 1, size=(len(samples), width))
    features = []
    for j, column in enumerate(raw.T):
        areas = dict(zip(samples, column.tolist()))
        for name in list(samples)[: 2 * j]:  # 0, 2, 4, 6, 8, 10 gaps
            areas[name] = None
        features.append(dict(areas=areas))
    return features, raw


def test_legacy_call_rejects_gaps_and_keeps_complete_results():
    samples = rows()
    features, _ = gapped(samples)
    with pytest.raises(ValueError, match="missing area policy"):
        stats.fit(features, samples, ["group"], 19)
    complete = [f for f in features if None not in f["areas"].values()]
    legacy = stats.fit(complete, samples, ["group"], 19)
    explicit = stats.fit(complete, samples, ["group"], 19, missing=COMPLETE)
    # The policy summary is the only difference on a complete matrix.
    for a, b in zip(legacy, explicit, strict=True):
        assert a["missing"] is None and b["missing"]["excluded"] == 0
        assert {k: v for k, v in a.items() if k != "missing"} == {
            k: v for k, v in b.items() if k != "missing"
        }


def test_policies_select_and_fill_exactly():
    samples = rows()
    features, raw = gapped(samples)
    y, kept, info = stats.response(features, list(samples), REPLACE)
    # 12 samples, at most 50% missing: features with 0, 2, 4 or 6 gaps.
    assert kept.tolist() == [0, 1, 2, 3]
    assert info["replaced"] == 2 + 4 + 6 and info["withGaps"] == 3
    for j in kept:
        observed = raw[2 * j :, j]
        expected = raw[:, j].copy()
        expected[: 2 * j] = 0.5 * observed.min()
        np.testing.assert_allclose(y[:, j], np.log2(1 + expected))
    _, kept, info = stats.response(features, list(samples), COMPLETE)
    assert kept.tolist() == [0] and info["excluded"] == 5
    with pytest.raises(ValueError, match="maximum missing share"):
        stats.response(features, list(samples), dict(REPLACE, maxMissing=95))
    with pytest.raises(ValueError, match="replacement fraction"):
        stats.response(features, list(samples), dict(REPLACE, replacement=0))


def test_filled_matrix_does_not_depend_on_sample_order():
    """Label-free filling commutes with permutation, keeping the test exact."""
    samples = rows()
    features, _ = gapped(samples)
    ids = list(samples)
    order = np.random.default_rng(3).permutation(len(ids))
    y, kept, _ = stats.response(features, ids, REPLACE)
    shuffled, again, _ = stats.response(features, [ids[i] for i in order], REPLACE)
    assert kept.tolist() == again.tolist()
    np.testing.assert_array_equal(shuffled, y[order])


def test_fit_maps_loadings_to_kept_features_and_screen_reuses_policy():
    project = io.project()
    samples = project["samples"]["POS"]
    samples.update(rows())
    features, _ = gapped(samples)
    for i, f in enumerate(features):
        io.feature(project, "POS", f"F{i}").update(areas=f["areas"], aligned=True)
    io.analyse(project, "POS", ["group", "series"], 199, "Unit variance", missing=REPLACE)
    fitted = {f["id"] for f in project["features"].values() if "group" in f["effects"]}
    assert fitted == {"F0", "F1", "F2", "F3"}
    model = project["models"]["POS"][0]
    assert model["missing"]["kept"] == 4 and "_kept" not in model
    result = screen(project, "POS", "group", 1.0)
    assert set(result["tests"]) == {f"POS/F{i}" for i in range(4)}
    assert result["missing"]["replaced"] == 12
    # Changing an area after the fit must not silently reuse the old policy.
    project["features"]["POS/F4"]["areas"]["S11"] = None
    project["features"]["POS/F0"]["areas"]["S00"] = None
    project["features"]["POS/F0"]["areas"]["S01"] = None
    for name in list(samples)[2:8]:
        project["features"]["POS/F0"]["areas"][name] = None
    with pytest.raises(ValueError, match="Refit"):
        screen(project, "POS", "group", 1.0)


def test_design_check_names_levels_and_single_sample_cells():
    samples = rows()
    samples.pop("S01")
    samples.pop("S02")
    report = diagnose(samples, ["group", "series"])
    levels = {k: [list(x) for x in v] for k, v in report["levelCounts"].items()}
    assert levels == {
        "group": [["CPPE", 4], ["nCPPE", 6]],
        "series": [["A", 4], ["B", 6]],
    }
    assert any("(CPPE / A)" in w for w in report["warnings"])
