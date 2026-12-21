"""Numerical and design checks for independent adjusted feature contrasts."""

import json
from copy import deepcopy

import numpy as np
import pytest
from scipy.stats import false_discovery_control, t

from metir.contrast import diagnose, explore

PAIR = ["control", "dose"]
OPTIONS = ("group", PAIR, "None", "Complete only", "Unit variance")


def _features(metadata, matrix):
    """Keep row keys stable so changes to the chosen pair can be detected."""
    return [
        dict(key=f"POS/{j}", areas=dict(zip(metadata, values.tolist(), strict=True)))
        for j, values in enumerate(matrix.T)
    ]


def _study():
    """An unbalanced synthetic study with unequal error variances and drift."""
    rng = np.random.default_rng(128)
    n = 30
    group = np.arange(n) >= 13
    sex = np.arange(n) % 2
    batch = np.arange(n) % 3
    order = rng.permutation(n) + 1
    age = rng.uniform(8, 12, n) + 2 * group
    # Use conventional dummy coding and unscaled numeric predictors for the
    # independent reference. The implementation uses contrast-coded columns.
    x = np.column_stack([np.ones(n), group, sex, batch == 1, batch == 2, order, age])
    meta = {
        f"s{i}": dict(
            group=PAIR[int(group[i])],
            sex="MF"[sex[i]],
            batch="ABC"[batch[i]],
            injection_order=str(order[i]),
            age=str(age[i]),
            rat_id=f"ID{i}",
        )
        for i in range(n)
    }
    y = 8 + rng.normal(size=(n, 32)) * (0.25 + 0.6 * group[:, None])
    y += x[:, 1:] @ rng.uniform(-0.15, 0.15, size=(6, y.shape[1]))
    return meta, np.exp2(y) - 1, x


def _reference(x, y):
    """Explicit HC3 covariance matrices and two-sided residual-df t tests."""
    inverse = np.linalg.inv(x.T @ x)
    h = np.diag(x @ inverse @ x.T)
    df = len(x) - x.shape[1]
    estimates = []
    for column in y.T:
        beta = np.linalg.lstsq(x, column, rcond=None)[0]
        residual = column - x @ beta
        omega = np.diag((residual / (1 - h)) ** 2)
        cov = inverse @ x.T @ omega @ x @ inverse
        se = np.sqrt(cov[1, 1])
        margin = t.ppf(0.975, df) * se
        estimates.append(
            [
                beta[1],
                beta[1] - margin,
                beta[1] + margin,
                2 * t.sf(abs(beta[1]) / se, df),
            ]
        )
    return np.array(estimates)


def test_adjustment_matches_full_sandwich_and_reverses_sign():
    """Check estimates, marginal intervals, multiplicity and heatmap ranking."""
    meta, raw, x = _study()
    features = _features(meta, raw)
    original = deepcopy((meta, features))
    opts = dict(adjust=["sex", "batch"], covariates=["age", "injection_order"])
    result = explore(features, meta, *OPTIONS, **opts)
    assert result["design"] == diagnose(meta, "group", PAIR, **opts)
    design = result["design"]
    assert design["columns"] == design["rank"] == 7
    assert design["df"] == result["df"] == 23
    assert design["counts"] == [13, 17] and design["n"] == 30
    assert result["method"] == "OLS HC3"
    assert result["adjust"] == opts["adjust"]
    assert result["covariates"] == opts["covariates"]
    tests = result["tests"]
    assert all(row["valid"] for row in tests)
    expected = _reference(x, np.log2(1 + raw))
    np.testing.assert_allclose(
        [[r[key] for key in ("delta", "low", "high", "p")] for r in tests],
        expected,
        atol=1e-11,
    )
    np.testing.assert_allclose(
        [r["q"] for r in tests], false_discovery_control(expected[:, 3]), atol=1e-11
    )
    best = {f"POS/{i}" for i in np.argsort(expected[:, 3])[:25]}
    assert {row["key"] for row in result["heat"]} == best
    json.dumps(result, allow_nan=False)

    reverse = explore(features, meta, "group", PAIR[::-1], *OPTIONS[2:], **opts)
    for row, other in zip(tests, reverse["tests"], strict=True):
        assert row["delta"] == pytest.approx(-other["delta"])
        assert row["low"] == pytest.approx(-other["high"])
        assert row["high"] == pytest.approx(-other["low"])
        assert row["q"] == pytest.approx(other["q"])
    assert (meta, features) == original


@pytest.mark.parametrize("policy", ["Half minimum", "Complete only"])
def test_only_selected_rows_enter_filter_imputation_normalization_and_pca(policy):
    """Extreme or missing values elsewhere cannot alter the requested pair."""
    meta, raw, x = _study()
    raw[0, 0] = 0
    raw[:6, 1] = np.nan
    raw[:7, 2] = np.nan
    expected = raw.copy()
    if policy == "Half minimum":
        expected[expected == 0] = np.nan
        expected = np.delete(expected, 2, axis=1)
        expected = np.where(
            np.isnan(expected), np.nanmin(expected, axis=0) / 2, expected
        )
    else:
        expected = np.delete(expected, [1, 2], axis=1)
    totals = expected.sum(axis=1)
    y = np.log2(1 + expected / totals[:, None] * np.median(totals))
    selected = list(meta)
    # The unselected group has neither age nor a rat ID. QC must stay out even
    # if someone gave its row one of the selected biological group labels.
    meta["unrelated"] = {"group": "other"}
    meta["pool"] = {"group": "dose", "sample_type": "QC"}
    raw = np.vstack([raw, np.full(raw.shape[1], 1e-20), np.full(raw.shape[1], np.nan)])
    result = explore(
        _features(meta, raw),
        meta,
        "group",
        PAIR,
        "Total area",
        policy,
        "Center only",
        covariates=["age"],
    )
    assert result["ids"] == selected
    assert result["excluded"] == raw.shape[1] - y.shape[1]
    np.testing.assert_allclose(result["total"], totals)
    np.testing.assert_allclose(
        [row["delta"] for row in result["tests"]],
        _reference(x[:, [0, 1, -1]], y)[:, 0],
        atol=1e-11,
    )
    sv = np.linalg.svd(y - y.mean(axis=0), compute_uv=False)
    np.testing.assert_allclose(result["variances"], 100 * sv[:2] ** 2 / (sv @ sv))


def test_two_per_group_residual_df_and_perfect_fit():
    """Support small identifiable designs without testing perfect predictions."""
    meta = {
        str(i): dict(group=PAIR[i // 2], sex="FM"[i % 2], injection_order=i + 1)
        for i in range(4)
    }
    y = np.array([[1, 2, 1], [1, 3, 5], [2, 4, 3], [2, 8, 2]], float)
    result = explore(_features(meta, np.exp2(y) - 1), meta, *OPTIONS, adjust=["sex"])
    assert result["df"] == 1
    assert result["design"]["maxLeverage"] == pytest.approx(0.75)
    assert any("injection ranges" in text for text in result["warnings"])
    assert any("degrees of freedom" in text for text in result["warnings"])
    first, *rest = result["tests"]
    assert not first["valid"] and first["p"] == first["q"] == 1
    assert first["low"] is first["high"] is None
    assert first["delta"] == pytest.approx(1)
    assert all(row["valid"] for row in rest)
    unadjusted = explore(_features(meta, np.exp2(y) - 1), meta, *OPTIONS)
    assert unadjusted["df"] == 2
    np.testing.assert_allclose(
        [row["delta"] for row in unadjusted["tests"]],
        y[2:].mean(axis=0) - y[:2].mean(axis=0),
    )
    json.dumps(result, allow_nan=False)


def test_known_batch_imbalance_reverses_the_marginal_difference():
    """The adjusted group coefficient must remove an additive batch offset."""
    # High-signal batches occur in 2 of 8 controls and 6 of 8 treated samples.
    # Alternating errors balance within each batch and group combination.
    treated = np.repeat([0, 1], 8)
    high = np.repeat([0, 1, 0, 1], [6, 2, 2, 6])
    meta = {
        str(i): dict(group=PAIR[g], batch=str(batch))
        for i, (g, batch) in enumerate(zip(treated, high))
    }
    y = 3 + 3 * high - 0.5 * treated + np.tile([-0.1, 0.1], 8)
    features = _features(meta, np.column_stack([np.exp2(y) - 1, np.arange(16) + 1]))
    marginal = explore(features, meta, *OPTIONS)["tests"][0]
    adjusted = explore(features, meta, *OPTIONS, adjust=["batch"])["tests"][0]
    assert marginal["delta"] == pytest.approx(1.0)
    assert adjusted["delta"] == pytest.approx(-0.5)
    assert adjusted["low"] < -0.5 < adjusted["high"] < 0


def test_conditional_order_blocks_and_shared_limits():
    """Separating groups by order within one sex can be hidden in pooled data."""
    meta = {
        str(i): dict(group=PAIR[(i // 2) % 2], sex="FM"[i // 4], injection_order=i + 1)
        for i in range(8)
    }
    report = diagnose(
        meta, "group", PAIR, adjust=["sex"], covariates=["injection_order"]
    )
    assert any("group within sex" in text for text in report["orderWarnings"])
    assert any("confound" in text for text in report["warnings"])
    assert report["maxVif"] > 1 and report["condition"] > 1
    with pytest.raises(ValueError, match="categorical adjustments"):
        diagnose(meta, "group", PAIR, adjust=list("abcde"))
    with pytest.raises(ValueError, match="numeric covariates"):
        diagnose(meta, "group", PAIR, covariates=list("abcdefghi"))
    subset = {k: dict(v, subject=k) for k, v in list(meta.items())[:4]}
    with pytest.raises(ValueError, match="residual degrees of freedom"):
        diagnose(subset, "group", PAIR, adjust=["subject"])


def test_invalid_design_and_incomplete_rows():
    """Reject non-identifiable adjustments and ambiguous observations."""
    meta, raw, _ = _study()
    for i, row in enumerate(meta.values()):
        row.update(alias=row["group"], singleton=str(i == 0), constant="1")
    for settings, reason in [
        (dict(adjust=["alias"]), "Rank"),
        (dict(adjust=["singleton"]), "leverage"),
        (dict(covariates=["constant"]), "constant"),
        (dict(adjust=["sex"], covariates=["sex"]), "distinct"),
        (dict(adjust=["group"]), "distinct"),
        (dict(adjust="batch"), "distinct"),
        (dict(adjust=["unknown"]), "Missing"),
        (dict(covariates=["unknown"]), "Missing"),
    ]:
        with pytest.raises(ValueError, match=reason):
            diagnose(meta, "group", PAIR, **settings)
    for change, reason in [
        ({"age": "NaN"}, "finite"),
        ({"rat_id": "ID1"}, "independent"),
        ({"group": ""}, "Missing"),
        ({"injection_order": 0}, "positive integer"),
    ]:
        modified = deepcopy(meta)
        modified["s0"].update(change)
        with pytest.raises(ValueError, match=reason):
            diagnose(modified, "group", PAIR, covariates=["age", "injection_order"])
    with pytest.raises(ValueError, match="two independent samples"):
        diagnose(meta, "group", [PAIR[0], "absent"])
    features = _features(meta, raw)
    del features[0]["areas"]["s1"]
    with pytest.raises(ValueError, match="match"):
        explore(features, meta, *OPTIONS)
