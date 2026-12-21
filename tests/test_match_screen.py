"""Verify ASCA+ feature screening against explicit restricted OLS refits."""

import json
from copy import deepcopy
from itertools import permutations, product

import numpy as np
import pytest
from scipy.stats import false_discovery_control

from metir import io, stats
from metir.match_screen import screen


def study(draws=1295, scaling="Unit variance"):
    """Four exchangeability strata, two three-level effects and one nuisance."""
    project = io.project()
    samples = project["samples"]["POS"]
    # Each batch contains plates 1 and 2. A plate label on its own would
    # incorrectly allow subjects from two batches to exchange positions.
    age = [1, 5, 8, 7, 3, 7, 10, 2, 5, 8, 2, 4]
    for i, value in enumerate(age):
        samples[f"S{i:02}"] = {
            "Batch": "AB"[i // 6],
            "Plate": str(1 + i // 3 % 2),
            "Dose": "LMX"[i % 3],
            "Age": str(value),
        }

    # Independently specify the sum-coded model, including its interaction.
    a = np.repeat([1.0, -1.0], 6)
    b = np.tile([[1, 0], [0, 1], [-1, -1]], (4, 1))
    x = np.column_stack((np.ones(12), age, a, b, a[:, None] * b))
    rng = np.random.default_rng(413)
    y = 12 + rng.normal(size=(12, 8))
    y[:, 0] += 3 * x[:, 3] + 0.4 * x[:, 1]
    y[:, 1] += 3 * x[:, 6] - 0.2 * x[:, 1]
    y[:, 2] += x[:, 4] + x[:, 5]
    y[:, -2] = 9  # Constant.
    y[:, -1] = 12 + a + 2 * b[:, 0]  # Perfect fit.
    for i, area in enumerate(np.exp2(y.T) - 1):
        f = io.feature(project, "POS", f"F{i}")
        f.update(areas=dict(zip(samples, area.tolist(), strict=True)), aligned=True)
    # A local fit must stay distinct from imported selections with the same name.
    project["features"]["POS/F0"]["effects"]["Dose"] = dict(source="table", q=0.012)
    io.analyse(
        project,
        "POS",
        ["Batch", "Dose"],
        draws,
        scaling,
        blocks=["Batch", "Plate"],
        covariates=["Age"],
        seed=403,
    )
    return project, x, y


def direct_probabilities(x, y, columns):
    """Enumerate all 6**4 orders. Refit both regressions for every order."""
    reduced = np.delete(x, columns, axis=1)
    numerator_df = len(columns)
    denominator_df = len(y) - x.shape[1]

    def fitted(matrix, data):
        return matrix @ np.linalg.lstsq(matrix, data, rcond=None)[0]

    def statistic(data):
        sse = np.sum((data - fitted(x, data)) ** 2, axis=0)
        null = np.sum((data - fitted(reduced, data)) ** 2, axis=0)
        return ((null - sse) / numerator_df) / (sse / denominator_df)

    baseline = fitted(reduced, y)
    residuals = y - baseline
    observed = statistic(y)
    counts = np.zeros_like(observed)
    strata = [permutations(range(start, start + 3)) for start in range(0, 12, 3)]
    for order in product(*strata):
        indices = np.ravel(order)
        shuffled = statistic(baseline + residuals[indices])
        counts += (shuffled >= observed) | np.isclose(
            shuffled, observed, rtol=1e-10, atol=1e-12
        )
    return counts / 1296


@pytest.mark.parametrize(
    "term,columns,scaling",
    [("Dose (fit)", [3, 4], "Unit variance"), ("Batch × Dose", [5, 6], "Center only")],
)
def test_restricted_feature_p_and_bh_against_direct_refits(term, columns, scaling):
    p, x, y = study(scaling=scaling)
    before = deepcopy(p)
    events = []
    result = screen(p, "POS", term, 0.05, lambda n, msg: events.append(n))
    assert result["exact"] and result["permutations"] == 1296
    assert result["blocks"] == ["Batch", "Plate"]
    assert len(events) > 1 and events == sorted(events)
    assert result["profileQ"] == next(
        r["q"] for r in p["models"]["POS"] if r["term"] == term
    )
    # Keep both invalid responses in the multiplicity denominator.
    independent = direct_probabilities(x, y[:, :-2], columns)
    expected_q = false_discovery_control(np.r_[independent, 1.0, 1.0])[:-2]
    keys = [f"POS/F{i}" for i in range(len(independent))]
    assert min(expected_q) < 0.05 < max(expected_q)
    for k, pv, qv in zip(keys, independent, expected_q, strict=True):
        assert result["tests"][k] == pytest.approx({"p": pv, "q": qv})
    assert result["keys"] == [
        k for k, q in zip(keys, expected_q, strict=True) if q <= 0.05
    ]
    for k in ("POS/F6", "POS/F7"):
        assert result["tests"][k] == {"p": None, "q": None}
    assert screen(p, "POS", term, 1)["keys"] == keys
    assert p == before
    json.dumps(result, allow_nan=False)


def test_seeded_monte_carlo_and_plus_one():
    p, _, _ = study(draws=99)
    first = screen(p, "POS", "Dose (fit)", 0.5)
    assert first == screen(p, "POS", "Dose (fit)", 0.5)
    assert not first["exact"] and first["permutations"] == 99 and first["seed"] == 403
    valid = [t["p"] for t in first["tests"].values() if t["p"] is not None]
    assert 0.01 <= min(valid) < max(valid) <= 1
    np.testing.assert_allclose(
        np.multiply(valid, 100), np.round(np.multiply(valid, 100))
    )


def test_import_excludes_profile_statistics_bad_q_and_other_polarity():
    p, _, _ = study(draws=19)
    for i, q in enumerate([0.05, 0.051, -0.5, 1.01, np.nan, True, "0.05"], start=1):
        p["features"][f"POS/F{i}"]["effects"]["Dose"] = dict(source="table", q=q)
    io.feature(p, "POS", "fit")["effects"]["Dose"] = dict(source="fit", q=0.001)
    io.feature(p, "NEG", "F0")["effects"]["Dose"] = dict(source="table", q=0.001)
    result = screen(p, "POS", "Dose", 0.05)
    assert result["permutations"] == 0
    assert result["keys"] == ["POS/F0", "POS/F1"]
    assert result["tests"] == {
        "POS/F0": {"p": None, "q": 0.012},
        "POS/F1": {"p": None, "q": 0.05},
        "POS/F2": {"p": None, "q": 0.051},
    }


@pytest.mark.parametrize("column", ["feature_q", "feature_bh_q", "feature_qvalue"])
def test_import_requires_an_explicit_feature_q_column(column):
    rows = (
        f"feature_id,effect,q,BH_q,{column}\n"
        "1,Dose,0.001,0.001,0.51\n"
        "2,Dose,0.001,0.001,0\n"
        "3,Dose,0.001,0.001,\n"
        "4,Other,0.001,0.001,\n"
    )
    p = io.add(io.project(), "POS", "asca", "fits.csv", rows.encode())
    result = screen(p, "POS", "Dose", 0.05)
    assert result["keys"] == ["POS/2"]
    assert result["tests"] == {
        "POS/1": {"p": None, "q": 0.51},
        "POS/2": {"p": None, "q": 0},
    }
    with pytest.raises(ValueError, match="No feature q"):
        screen(p, "POS", "Other", 0.05)
    with pytest.raises(ValueError, match="feature_q"):
        io.add(
            io.project(),
            "POS",
            "asca",
            "fits.csv",
            rows.replace("0.51", "1.5").encode(),
        )


def test_rejects_unsupported_effects_stale_studies_and_unsafe_budgets(monkeypatch):
    p, _, _ = study(draws=19)
    with pytest.raises(ValueError, match="descriptive"):
        screen(p, "POS", "Batch", 0.05)
    with pytest.raises(ValueError, match="No feature q"):
        screen(p, "POS", "Absent", 0.05)
    for alpha in (0, -1, 1.01, np.nan, True, "0.05", None):
        with pytest.raises(ValueError, match="threshold"):
            screen(p, "POS", "Dose (fit)", alpha)
    term = "Batch × Dose"
    for edit, message in (
        (lambda study: study["models"]["POS"][-1].pop("design"), "Refit"),
        (lambda study: study["features"]["POS/F2"]["effects"].pop(term), "Refit"),
        (lambda study: study["samples"]["POS"].pop("S11"), "Refit"),
        (lambda study: study["features"]["POS/F2"]["areas"].pop("S02"), "Refit"),
        (lambda study: study["features"]["POS/F2"]["areas"].update(Extra=1), "Refit"),
        (lambda study: study["features"]["POS/F2"]["areas"].update(S00=-1), "negative"),
        (
            lambda study: study["features"]["POS/F2"]["areas"].update(S00=None),
            "missing",
        ),
    ):
        changed = deepcopy(p)
        edit(changed)
        with pytest.raises(ValueError, match=message):
            screen(changed, "POS", term, 0.05)
    monkeypatch.setattr(stats, "MAX_PERMUTATION_WORK", 1)
    with pytest.raises(ValueError, match="too large"):
        screen(p, "POS", term, 0.05)
    monkeypatch.setattr(stats, "MAX_RESPONSE_CELLS", 1)
    with pytest.raises(ValueError, match="size"):
        screen(p, "POS", term, 0.05)
