"""Reference linear models, restricted randomization and design safeguards."""

from copy import deepcopy
from itertools import permutations, product
import json

import numpy as np
import pytest
from scipy.stats import false_discovery_control

from metir.design import diagnose, draw_count, exchangeability, permutation_batches
from metir.stats import fit


def factorial():
    """Unbalanced 2 × 3 × 2 design with acquisition blocks inside biology."""
    rows = {}
    for sex, phase, group in product("FM", ("early", "late"), "ABC"):
        for j in range(2 + (sex == "F") + (group == "B")):
            position = len(rows) + 1
            rows[f"run{position}"] = dict(
                sex=sex,
                phase=phase,
                group=group,
                injection_order=str(position),
                age=str(position % 7 + j * 0.6),
                batch=str(j),
                unique=str(position),
            )
    return rows


def measurements(rows, width=9):
    """Simulated positive peak areas and their independently transformed values."""
    raw = np.random.default_rng(108).lognormal(size=(len(rows), width))
    features = [dict(areas=dict(zip(rows, column))) for column in raw.T]
    y = np.log2(1 + raw)
    return features, y - y.mean(axis=0)


def least_squares(x, y):
    """Direct feature-space fit, independent of the compressed ASCA+ implementation."""
    beta = np.linalg.lstsq(x, y, rcond=None)[0]
    residual = y - x @ beta
    return beta, residual, (residual**2).sum()


@pytest.mark.parametrize("field", ["rat_id", "subject_id", "participant_id"])
def test_blocking_cannot_replace_independent_biological_units(field):
    """Preview and fit must agree on incomplete and repeated identifiers."""
    rows = factorial()
    for row in rows.values():
        row[field] = ""
    assert diagnose(rows, ["group"])["ok"]
    for key, row in rows.items():
        row[field] = key
    rows["run2"][field] = ""
    assert "Missing values" in diagnose(rows, ["group"])["errors"][0]
    rows["run2"][field] = " run1 "
    report = diagnose(rows, ["group"], blocks=[field])
    assert not report["ok"] and "repeated-measures" in report["errors"][0]
    with pytest.raises(ValueError, match="repeated-measures"):
        fit(measurements(rows)[0], rows, ["group"], blocks=[field])


def test_full_factorial_against_direct_sums_of_squares_and_svd():
    metadata = factorial()
    features, y = measurements(metadata, width=71)
    original = deepcopy((features, metadata))
    fields = ["sex", "group", "phase"]
    opts = dict(depth="full", covariates=["age", "injection_order"])
    report = diagnose(metadata, fields, **opts)
    assert report["ok"] and report["columns"] == report["rank"] == 14
    assert report["residualDf"] == len(metadata) - 14
    assert report["cells"] == 12 and report["emptyCells"] == 0
    assert report["minCell"] == 2 and report["maxCell"] == 4
    warnings = " ".join(report["orderWarnings"])
    assert "sex" in warnings and "phase within sex" in warnings
    assert "group within sex" in warnings and "phase =" in warnings
    assert any("drift" in note for note in report["warnings"])
    assert any("collinearity" in note for note in report["warnings"])
    assert len(diagnose(metadata, fields, depth=1)["terms"]) == 3
    assert len(diagnose(metadata, fields)["terms"]) == 6

    progress = []
    observed = fit(
        features,
        metadata,
        fields,
        99,
        scaling="Center only",
        progress=lambda value, _: progress.append(value),
        **opts,
    )
    assert progress == sorted(progress) and progress[-1] == 100
    assert len(observed) == 7 and observed[0]["design"] == report
    assert original == (features, metadata)
    json.dumps(observed, allow_nan=False)
    # Construct the model explicitly. Uncentered nuisance columns span the
    # same nuisance subspace because the intercept is present in every fit.
    rows = list(metadata.values())
    a = np.array([1 if r["sex"] == "F" else -1 for r in rows])[:, None]
    b = np.array([{"A": [1, 0], "B": [0, 1], "C": [-1, -1]}[r["group"]] for r in rows])
    c = np.array([1 if r["phase"] == "early" else -1 for r in rows])[:, None]
    blocks = [a, b, c, a * b, a * c, b * c, a * b * c]
    nuisance = [[1, float(r["age"]), float(r["injection_order"])] for r in rows]
    x = np.column_stack([nuisance, *blocks])
    beta, residual, error = least_squares(x, y)
    offset = 3
    for term, columns in zip(observed, blocks):
        end = offset + columns.shape[1]
        reduced = np.delete(x, np.s_[offset:end], axis=1)
        _, _, null_error = least_squares(reduced, y)
        effect = columns @ beta[offset:end]
        ss = (effect**2).sum(axis=0)
        expected = 100 * (null_error - error) / (y**2).sum()
        assert term["partial"] == pytest.approx(expected)
        assert term["df"] == [end - offset, len(x) - x.shape[1]]
        assert term["F"] == pytest.approx(
            (null_error - error) / error * term["df"][1] / term["df"][0]
        )
        np.testing.assert_allclose(
            term["contributions"], 100 * ss / ss.sum(), atol=1e-10
        )
        _, s, vt = np.linalg.svd(effect, full_matrices=False)
        loading = vt[0] * np.sign(vt[0, abs(vt[0]).argmax()])
        np.testing.assert_allclose(term["loadings"], loading, atol=1e-10)
        np.testing.assert_allclose(
            term["scores"], (effect + residual) @ loading, atol=1e-10
        )
        assert term["pc"] == pytest.approx(100 * s[0] ** 2 / ss.sum())
        offset = end


def test_restricted_freedman_lane_matches_all_direct_refits():
    # A is fixed in both exchangeability blocks. B and the interaction
    # retain independent within-block directions after adjusting for age.
    rows = {
        str(i): dict(A=str(i // 4), B=str(i % 2), age=str((3 * i) % 7))
        for i in range(8)
    }
    features, y = measurements(rows, width=13)
    observed = fit(
        features,
        rows,
        ["A", "B"],
        999,
        scaling="Center only",
        blocks=["A"],
        covariates=["age"],
    )
    a = np.repeat([1, -1], 4)
    b = np.tile([1, -1], 4)
    x = np.column_stack([np.ones(8), np.arange(8) * 3 % 7, a, b, a * b])
    _, _, full_error = least_squares(x, y)
    unsupported = observed[0]
    assert not unsupported["testable"] and unsupported["reason"]
    assert unsupported["p"] is None and unsupported["q"] is None
    assert unsupported["permutations"] == 0
    assert [t["term"] for t in observed] == ["A", "B", "A × B"]
    probabilities = []
    for term, index in zip(observed[1:], [3, 4]):
        assert term["exact"] and term["permutations"] == 576
        assert term["requestedPermutations"] == 999
        reduced = np.delete(x, index, axis=1)
        _, r0, e0 = least_squares(reduced, y)
        h0 = y - r0
        ratio = (e0 - full_error) / full_error
        count = 0
        for first, second in product(permutations(range(4)), permutations(range(4, 8))):
            synthetic = h0 + r0[list(first + second)]
            _, _, full = least_squares(x, synthetic)
            _, _, null = least_squares(reduced, synthetic)
            count += int((null - full) / full >= ratio - 1e-10)
        assert term["p"] == pytest.approx(count / 576)
        probabilities.append(count / 576)
    np.testing.assert_allclose(
        [t["q"] for t in observed[1:]], false_discovery_control(probabilities)
    )


def test_intersected_blocks_singletons_and_small_null_space():
    rows = {
        str(i): dict(
            batch=str(i // 4), phase=str((i // 2) % 2 if i < 4 else i), dose=str(i % 2)
        )
        for i in range(6)
    }
    groups, available = exchangeability(rows, ["batch", "phase"])
    assert available == 4 and draw_count(available, 999) == (4, True)
    batches = permutation_batches(
        6, groups, available, 999, np.random.default_rng(0), batch_size=3
    )
    orders = np.vstack(list(batches))
    expected = {
        a + b + (4, 5) for a, b in product(permutations((0, 1)), permutations((2, 3)))
    }
    assert set(map(tuple, orders)) == expected
    features, _ = measurements(rows)
    term = fit(features, rows, ["dose"], 199, blocks=["batch", "phase"])[0]
    assert term["design"]["blockCount"] == 4 and term["design"]["movable"] == 4
    assert term["exact"] and term["permutations"] == 4
    assert term["p"] in {0.25, 0.5, 0.75, 1.0}


def test_only_fully_supported_terms_are_tested():
    rows = factorial()
    fields = ["sex", "group", "phase"]
    diag = diagnose(rows, fields, blocks=["sex", "phase"], depth="full")
    assert diag["ok"]
    assert {t["term"] for t in diag["terms"] if not t["testable"]} == {
        "sex",
        "phase",
        "sex × phase",
    }
    # One group contrast can move but another is constant within both blocks.
    for row in rows.values():
        row["bin"] = str(row["group"] == "C")
    diag = diagnose(rows, fields, blocks=["bin"], depth=1)
    assert [t["testable"] for t in diag["terms"]] == [True, False, True]
    # Both sex and the continuous nuisance vary inside the block. The two
    # columns nevertheless become identical after removing block means.
    for row in rows.values():
        row["proxy"] = str((row["sex"] == "F") + 10 * (row["phase"] == "late"))
    diag = diagnose(
        rows, ["sex", "group"], blocks=["phase"], covariates=["proxy"], depth=1
    )
    assert diag["ok"] and [t["testable"] for t in diag["terms"]] == [False, True]


def test_empty_cells_depend_on_interaction_depth_and_replication():
    rows = factorial()
    subset = {
        k: r for k, r in rows.items() if not (r["sex"] == "M" and r["group"] == "B")
    }
    main = diagnose(subset, ["sex", "group"], depth=1)
    assert main["ok"] and main["emptyCells"] == 1 and main["minCell"] == 0
    full = diagnose(subset, ["sex", "group"], depth=2)
    assert not full["ok"] and full["rank"] < full["columns"]
    # The invalid full model must still identify the actual missing combination.
    chart = full["cellView"]
    assert chart["rows"][0] == dict(levels=["M", "B"], n=0, orders=[])
    observed = [value for row in chart["rows"] for value in row["orders"]]
    assert sorted(observed) == [int(x["injection_order"]) for x in subset.values()]
    assert chart["span"] == [min(observed), max(observed)]
    assert "confounded" in full["errors"][0]
    tiny = {str(i): dict(A=str(i % 2)) for i in range(3)}
    report = diagnose(tiny, ["A"])
    assert report["cellView"]["span"] == []
    assert not report["ok"] and report["residualDf"] == report["singletonCells"] == 1


def test_preview_is_bounded_for_large_sparse_factor_crosses():
    """A rank failure must not try to render millions of empty rows."""
    names = list("ABCDE")
    rows = {str(i): dict.fromkeys(names, str(i)) for i in range(24)}
    report = diagnose(rows, names, depth="full")
    assert not report["ok"] and report["cells"] == 24**5
    preview = report["cellView"]["rows"]
    assert len(preview) == 32 and sum(row["n"] for row in preview) == len(rows)


def test_seeded_monte_carlo_and_legacy_signature():
    rows = factorial()
    f, _ = measurements(rows)
    legacy = fit(f, rows, ["sex", "group"], 99, 123, "Center only")
    repeated = fit(
        f, rows, ["sex", "group"], 99, seed=123, scaling="Center only", depth=2
    )
    assert legacy == repeated
    assert all(t["seed"] == 123 and not t["exact"] and t["p"] >= 0.01 for t in legacy)
    assert legacy[0]["design"]["permutationsAvailable"] is None
    # Draw independently in each intersection. Repeating strata labels in
    # another block must never allow an index to cross the intersection.
    groups, available = exchangeability(rows, ["sex", "phase"])
    labels = [(r["sex"], r["phase"]) for r in rows.values()]
    batches = permutation_batches(
        len(rows), groups, available, 99, np.random.default_rng(42)
    )
    for draw in np.vstack(list(batches)):
        assert sorted(draw) == list(range(len(rows)))
        assert [labels[i] for i in draw] == labels


@pytest.mark.parametrize(
    "opts",
    [
        {"blocks": ["unique"]},
        {"blocks": ["sex"]},
        {"blocks": ["missing"]},
        {"covariates": ["sex"]},
        {"covariates": ["other"]},
        {"covariates": ["group"]},
        {"depth": 0},
        {"depth": "none"},
        {"covariates": ["age", "age"]},
    ],
)
def test_invalid_design_declines_fit(opts):
    rows = factorial()
    f, _ = measurements(rows)
    report = diagnose(rows, ["sex"], **opts)
    assert not report["ok"] and report["errors"]
    json.dumps(report, allow_nan=False)
    with pytest.raises(ValueError):
        fit(f, rows, ["sex"], 19, **opts)


def test_covariate_quality_and_cost_guards():
    rows = factorial()
    for i, row in enumerate(rows.values()):
        row["z"] = str(float(row["age"]) + i * 1e-4)
    report = diagnose(rows, ["sex"], covariates=["age", "z"])
    assert report["ok"] and report["maxVif"] > 10
    assert any("collinearity" in text for text in report["warnings"])
    for value in ("", "NaN", "inf", "unknown"):
        rows["run1"]["age"] = value
        assert not diagnose(rows, ["sex"], covariates=["age"])["ok"]
    rows["run1"]["injection_order"] = "2"
    assert not diagnose(rows, ["sex"], covariates=["injection_order"])["ok"]
    for i, row in enumerate(rows.values()):
        row.update(age="1", a=str(i % 11), b=str(i % 13), c=str(i % 17))
    assert not diagnose(rows, ["sex"], covariates=["age"])["ok"]
    report = diagnose(rows, ["a", "b", "c"], depth="full")
    assert not report["ok"] and report["columns"] == 11 * 13 * 17
