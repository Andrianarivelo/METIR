"""Independent references for the QC and within-stratum PCA calculations."""

from copy import deepcopy
import json

import numpy as np
import pytest
from scipy.stats import false_discovery_control, spearmanr

from metir import preprocess
from metir.io import feature, project
from metir.study_pca import quality, run


def study(x):
    """Build a synthetic study with unique animals and known acquisition blocks."""
    p = project()
    names = [f"subject{i}" for i in range(len(x))]
    for i, name in enumerate(names):
        p["samples"]["POS"][name] = dict(
            sample_type="Sample",
            sex="A" if i < len(x) // 2 else "B",
            phase="early" if i % (len(x) // 2) < len(x) // 4 else "late",
            group="low" if i % 2 else "high",
            rat_id=f"ID{i + 1}",
            injection_order=str(i + 10),
        )
    for i, column in enumerate(np.array(x, dtype=object).T):
        feature(p, "POS", i).update(aligned=True, areas=dict(zip(names, column)))
    return p


@pytest.mark.parametrize("polarity", ["POS", "NEG"])
def test_process_and_pca_matches_separate_fits(polarity):
    """A combined run consumes the new normalized matrix and saved settings."""
    p = study(np.random.default_rng(42).lognormal(size=(12, 6)))
    if polarity == "NEG":
        p["samples"]["NEG"] = p["samples"].pop("POS")
        for key in list(p["features"]):
            row = p["features"].pop(key)
            row.update(mode="NEG", key=f"NEG/{row['id']}")
            p["features"][row["key"]] = row
    p["processing"] = {polarity: {"metrics": []}}
    p["pca"] = {polarity: {"models": [{"title": "previous run"}]}}
    original = deepcopy(p)
    options = dict(useQC=False, standard="0")
    pca = dict(scaling="Pareto", strata=["group"], permutations=99)
    events = []
    result = preprocess.run_with_pca(
        p, polarity, options, pca, lambda n, msg: events.append((n, msg))
    )
    fit = result.pop("studyPca")
    assert result == preprocess.run(p, polarity, options)
    assert fit == run({**p, "processing": {polarity: result}}, polarity, pca)
    assert fit["source"] == "Filtered"
    assert fit["models"][0]["input"] == 5
    assert len(fit["models"]) == 3
    assert p == original
    percentages = [n for n, _ in events]
    assert percentages == sorted(percentages)
    assert percentages[-1] == 100 and percentages[-2] < 100
    assert any(msg.startswith("1/2") for _, msg in events)
    assert any(msg.startswith("2/2") for _, msg in events)


def test_automatic_pca_cancellation_propagates():
    """Cancelling either step must leave prior results intact."""
    p = study(np.random.default_rng(24).lognormal(size=(12, 4)))
    original = deepcopy(p)

    def cancel(_, message):
        if message.startswith("2/2"):
            raise InterruptedError("Cancelled")

    with pytest.raises(InterruptedError, match="Cancelled"):
        preprocess.run_with_pca(p, "POS", dict(useQC=False), progress=cancel)
    assert p == original


def check_direct_svd(x, model, scaling="Unit variance"):
    """Check all retained components and sign conventions against direct SVD."""
    centered = x - x.mean(axis=0)
    if scaling != "Center only":
        sd = x.std(axis=0)
        centered /= np.sqrt(sd) if scaling == "Pareto" else sd
    u, s, vt = np.linalg.svd(centered, full_matrices=False)
    n = len(model["variance"])
    # For two standardized variables the eigenvectors are proportional
    # to (1, 1) and (1, -1). Both use the first feature to orient the axis.
    if x.shape[1] == 2 and scaling == "Unit variance":
        np.testing.assert_allclose(abs(vt[:n]), 1 / np.sqrt(2))
        direction = np.sign(vt[:n, 0])
    else:
        direction = np.sign(vt[np.arange(n), abs(vt[:n]).argmax(axis=1)])
    expected_scores = u[:, :n] * s[:n] * direction
    np.testing.assert_allclose(model["scores"], expected_scores, atol=1e-10)
    np.testing.assert_allclose(model["variance"], 100 * s[:n] ** 2 / (s @ s))


@pytest.mark.parametrize("features", [4, 51])
@pytest.mark.parametrize("scaling", ["Unit variance", "Pareto", "Center only"])
def test_subset_fit_matches_independent_svd(features, scaling):
    # Exercise both tall and wide matrices and recompute each subset floor.
    x = np.random.default_rng(16).lognormal(size=(24, features))
    x[::5, 0] = 0
    p = study(np.column_stack([x, np.zeros(24), np.full(24, 0.1)]))
    source = deepcopy(p)
    reports = []
    opts = dict(components=4, scaling=scaling, permutations=199)
    result = run(p, "POS", opts, lambda pct, text: reports.append(pct))
    assert p == source
    assert reports == sorted(reports) and reports[-1] == 100
    assert len(result["models"]) == 7
    assert result == run(p, "POS", opts)
    assert result["models"][0]["blocks"] == ["sex (A 10–21, B 22–33)"]
    assert result["models"][1]["blocks"] == ["phase (early 10–15, late 16–21)"]
    tests = []
    for model in result["models"]:
        ids = [int(s.removeprefix("subject")) for s in model["ids"]]
        subset = x[ids].copy()
        subset[subset[:, 0] == 0, 0] = subset[subset[:, 0] > 0, 0].min() / 2
        check_direct_svd(np.log10(subset), model, scaling)
        assert model["used"] == features and model["input"] == features + 2
        assert model["exact"] == (len(ids) <= 7)
        for pc, test in enumerate(model["tests"]):
            rho, p_value = spearmanr(np.array(model["scores"])[:, pc], model["order"])
            assert test["rho"] == pytest.approx(rho)
            assert test["asymptotic"] == pytest.approx(p_value)
            tests.append(test)
    expected = false_discovery_control([t["p"] for t in tests])
    np.testing.assert_allclose([t["q"] for t in tests], expected)
    json.dumps(result, allow_nan=False)


def test_qc_only_uses_unlogged_areas_and_original_id_order():
    x = np.random.default_rng(12).lognormal(size=(13, 30))
    x[6, 3] = np.nan
    source = x.copy()
    pure = np.arange(13) % 2 == 0
    qc = np.arange(13) != 3
    ids = list("ABCDEFGHIJKLM")
    result = quality(x, ids, pure, qc)
    np.testing.assert_equal(source, x)
    for name, mask in (("all", qc), ("pure", pure)):
        m = result[name]
        assert m["ids"] == np.array(ids)[mask].tolist()
        assert m["filled"] == 1
        check_direct_svd(np.nan_to_num(x[mask]), m)
    skipped = quality(x, ids, np.zeros(13, bool), qc)["pure"]
    assert skipped["warning"] and not skipped["scores"]
    assert quality(x[:, :0], ids, pure, qc)["all"]["warning"]


def test_exact_order_and_incomplete_subjects():
    p = study(np.arange(1, 7).reshape(6, 1))
    opts = dict(strata=[], transform="None")
    study_fit = run(p, "POS", opts)["models"][0]
    assert len(study_fit["variance"]) == 1
    assert study_fit["tests"][0]["p"] == pytest.approx(2 / 720)
    row = p["samples"]["POS"]["subject0"]
    row["rat_id"] = "ID2"
    fit = run(p, "POS", opts)["models"][0]
    assert fit["order_note"] and "p" not in fit["tests"][0]
    assert fit["tests"][0]["rho"] == pytest.approx(1.0)
    row["injection_order"] = "11"
    fit = run(p, "POS", opts)["models"][0]
    assert "distinct" in fit["order_note"] and not fit["tests"]
    row["injection_order"] = ""
    assert not run(p, "POS", opts)["models"][0]["tests"]


def test_conditional_order_separates_within_and_between_block_trends():
    # Within either block the scores decrease perfectly. The shift between
    # blocks reverses the sign of the pooled correlation.
    x = np.array([3, 2, 1, 6, 5, 4])
    p = study(x[:, None])
    opts = dict(strata=["sex"], transform="None", orderBlock="sex")
    result = run(p, "POS", opts)
    m, subgroup, _ = result["models"]
    t = m["tests"][0]
    assert t["rho"] == pytest.approx(spearmanr(x, np.arange(6)).statistic)
    assert t["rho"] > 0 and t["conditionalRho"] == pytest.approx(-1)
    # Only the two fully concordant or fully reversed orders achieve |rho|=1.
    assert m["draws"] == m["permutationsAvailable"] == 36 and m["exact"]
    assert m["blockCount"] == 2 and m["movable"] == 6
    assert t["p"] == pytest.approx(2 / 36) and "asymptotic" not in t
    assert t["q"] == pytest.approx(3 * 2 / 36)
    # The stratum's block is constant, so all three injections can shuffle.
    assert subgroup["blockCount"] == 1 and subgroup["draws"] == 6
    assert result["tests"] == 3
    json.dumps(result, allow_nan=False)


def test_conditional_order_uses_global_ranks_and_excludes_singletons():
    from scipy.stats import rankdata

    x = np.array([1, 3, 4, 2, 7, 5, 6, 8])
    p = study(x[:, None])
    labels = ["a", "b", "a", "b", "b", "a", "c", "d"]
    for row, label in zip(p["samples"]["POS"].values(), labels):
        row["batch"] = label
    opts = dict(strata=[], transform="None", orderBlock="batch")
    m = run(p, "POS", opts)["models"][0]
    # Independent reference via regression on a full set of block indicators.
    indicator = np.column_stack([np.equal(labels, k) for k in sorted(set(labels))])
    projector = np.eye(8) - indicator @ np.linalg.pinv(indicator)
    rx = projector @ rankdata(x)
    ry = projector @ np.arange(1, 9)
    assert m["tests"][0]["conditionalRho"] == pytest.approx(np.corrcoef(rx, ry)[0, 1])
    assert m["movable"] == 6 and m["blockCount"] == 4 and m["draws"] == 36


def test_order_block_safeguards_and_seeded_reproducibility():
    p = study(np.random.default_rng(42).uniform(1, 5, size=(24, 6)))
    opts = dict(strata=[], orderBlock="group", permutations=199)
    result = run(p, "POS", opts)
    assert result == run(p, "POS", opts)
    m = result["models"][0]
    assert m["draws"] == 199 and not m["exact"]
    assert all(1 / 200 <= t["p"] <= t["q"] <= 1 for t in m["tests"])
    assert all("asymptotic" not in t for t in m["tests"])
    fixed = run(p, "POS", {**opts, "orderBlock": "rat_id"})
    assert fixed["tests"] == 0
    assert "shuffled" in fixed["models"][0]["order_note"]
    assert fixed["models"][0]["tests"][0]["conditionalRho"] is None
    p["samples"]["POS"]["subject0"]["rat_id"] = "ID2"
    repeated = run(p, "POS", opts)
    assert repeated["tests"] == 0
    assert repeated["models"][0]["tests"][0]["conditionalRho"] is not None
    assert "repeated" in repeated["models"][0]["order_note"]
    p["samples"]["POS"]["subject0"]["group"] = ""
    incomplete = run(p, "POS", opts)
    assert (
        incomplete["tests"] == 0 and "Missing" in incomplete["models"][0]["order_note"]
    )


def test_roles_replacement_and_processed_matrix():
    p = study(np.random.default_rng(14).uniform(1, 15, size=(12, 4)))
    rows = list(p["samples"]["POS"].values())
    rows[0].update(sample_type="QC", dilution="pur")
    rows[1].update(sample_type="QC", dilution="1/3")
    rows[2].update(sample_type="Exclude")
    rows[3].update(sample_type="Blank")
    p["features"]["POS/1"]["areas"]["subject4"] = None
    opts = dict(strata=[], order="")
    result = run(p, "POS", opts)
    bio, combined = result["models"]
    assert len(bio["ids"]) == 8 and bio["used"] == 3
    assert combined["ids"] == bio["ids"] + ["subject0"]
    assert not combined["tests"] and result["tests"] == 0
    m = run(p, "POS", {**opts, "missing": "Replace missing"})["models"][0]
    assert m["replaced"] == 1 and m["used"] == 4

    # Processed areas differ from the input. Verify the retained rows and
    # a custom QC role with a metadata-only blank absent from the matrix.
    ids = list(p["samples"]["POS"])
    ids.remove("subject3")
    rows[0]["sample_type"] = "Pool"
    p["processing"] = {
        "POS": dict(
            samples=ids,
            qc=[True, True] + [False] * 9,
            reference=[True] + [False] * 10,
            metrics=[dict(id="0", retained=True), dict(id="1", retained=False)],
            matrix={"0": list(range(1, 12))},
        )
    }
    processed = run(p, "POS", opts)
    assert processed["source"] == "Filtered"
    assert processed["models"][0]["used"] == 1
    assert processed["models"][1]["ids"] == combined["ids"]


@pytest.mark.parametrize(
    "opts",
    [
        {"replacement": 0},
        {"missing": "guess"},
        {"components": 0},
        {"strata": ["unknown"]},
        {"strata": ["phase", "phase"]},
        {"order": "not a column"},
        {"permutations": -1},
    ],
)
def test_invalid_options(opts):
    with pytest.raises(ValueError):
        run(study([[1], [2], [3], [4]]), "POS", opts)


def test_invalid_measurements_and_unavailable_subsets():
    p = study([[1], [2], [3], [4]])
    results = run(p, "POS")
    assert results["models"][1]["warning"]
    p["features"]["POS/0"]["areas"]["subject0"] = -1
    with pytest.raises(ValueError, match="nonnegative"):
        run(p, "POS")
    with pytest.raises(ValueError, match="varying"):
        run(study([[2], [2], [2], [2]]), "POS")
    with pytest.raises(ValueError, match="positive"):
        run(study([[None], [0], [0], [0]]), "POS")


def test_block_scores_uses_full_block_excludes_qc_and_incomplete():
    from metir.server import dispatch

    p = study(
        [
            [1, 4, 8, 8],
            [2, 1, None, 8],
            [1, 2, 6, 8],
            [4, 5, 1, 8],
            [90, 2, 8, 1],
            [1, 3, 5, 1],
        ]
    )
    p["samples"]["POS"]["subject4"]["sample_type"] = "QC"
    p["samples"]["POS"]["subject5"]["sample_type"] = "blank"
    p["statistics"] = {"POS": {"tests": [{"key": "POS/0", "q": 1.0}]}}
    before = deepcopy(p)
    result = dispatch(
        "/api/block-pca",
        {"project": p, "mode": "POS", "keys": list(p["features"]), "factor": "group"},
    )
    assert result["ids"] == [f"subject{i}" for i in range(4)]
    assert result["groups"] == ["high", "low", "high", "low"]
    assert result["keys"] == ["POS/0", "POS/1"]
    check_direct_svd(np.log2(1 + np.array([[1, 4], [2, 1], [1, 2], [4, 5]])), result)
    assert p == before


def test_block_scores_constrain_selection_and_avoid_false_axes():
    from metir.study_pca import block_scores

    p = study([[1, 4, 1], [1, 2, 1], [3, 1, 3], [4, 2, 4]])
    with pytest.raises(ValueError, match="two retained"):
        block_scores(p, "POS", ["POS/0", "POS/0", "NEG/1"], "group")
    with pytest.raises(ValueError, match="one independent"):
        block_scores(p, "POS", ["POS/0", "POS/2"], "group")
    p["processing"] = {
        "POS": {
            "settings": {},
            "samples": list(p["samples"]["POS"]),
            "metrics": [
                {"id": "0", "retained": True},
                {"id": "1", "retained": False},
                {"id": "2", "retained": True},
            ],
            "matrix": {"0": [3, 4, 7, 9], "2": [6, 2, 4, 7]},
        }
    }
    result = block_scores(p, "POS", list(p["features"]), "sex")
    assert result["keys"] == ["POS/0", "POS/2"]
    check_direct_svd(np.log2(1 + np.array([[3, 6], [4, 2], [7, 4], [9, 7]])), result)


@pytest.mark.parametrize("epsilon", [-1e-15, 1e-15])
def test_equal_loadings_have_a_stable_orientation(epsilon):
    from metir.study_pca import _scores

    # Perturb one term of the covariance by a few floating-point units.
    # PC scores should still be the sum and difference in that order.
    x = np.array([[1.0, 2.0], [2.0, 4.0], [3.0, 1.0], [4.0, 3.0], [5.0, 5.0]])
    x[:, 1] *= 1 + epsilon
    scores, _, _ = _scores(x, 2, "Center only")
    expected = (x - x.mean(axis=0)) @ np.array([[1, 1], [1, -1]]) / np.sqrt(2)
    np.testing.assert_allclose(scores, expected, atol=1e-12)
