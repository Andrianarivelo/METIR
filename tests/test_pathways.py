"""Independent references for comparison, membership, networks and fast projection."""

import copy
import json

import numpy as np
import pytest
from scipy import stats

from metir.demo import demo
from metir.pathways import _catalog, _crosswalk, _tests
from metir.stats import _axes, fit
from metir.workflow import perform


@pytest.fixture(scope="module")
def demo_data():
    return demo()


@pytest.fixture
def study(demo_data):
    return copy.deepcopy(demo_data)


def compare(p, **opts):
    args = {
        "kind": "panels",
        "factor": "Diet",
        "levels": ["Control", "Enriched"],
        **opts,
    }
    calls = []
    result = perform(
        {"project": p, "mode": "POS", "task": "pathways", "settings": args},
        lambda n, s: calls.append(n),
    )
    assert calls == sorted(calls)
    json.dumps(result, allow_nan=False)
    return result


def test_gmt_spreadsheet_edges():
    assert _catalog("ids", "\ufeffName\tNotes\t001\t002")[0][2] == ["001", "002"]
    with pytest.raises(ValueError):
        _catalog("ids", "\tNotes\t001\t002\t003")
    with pytest.raises(ValueError):
        _catalog("ids", "Name\t\t001\t002")


def test_catalog_is_unique_and_cross_referenced():
    panels = _catalog("panels", "")
    ids = set(_crosswalk().values())
    assert len({name for name, *_ in panels}) == len(panels) == 24
    for _, number, members, context in panels:
        assert len(set(members)) == len(members) >= 2
        assert set(members) <= ids and context and number.isdigit()


def test_simulated_contrast_is_reversible_and_adjusted(study):
    original = copy.deepcopy(study)
    r = compare(study)
    assert r["eligible"] == 5 and len(r["members"]) == 11 and r["matched"] == 11
    assert sum(t["q"] is not None and t["q"] < 0.05 for t in r["results"]) == 2
    selected = [t for t in r["results"] if t["scores"]]
    np.testing.assert_allclose(
        [t["q"] for t in selected],
        stats.false_discovery_control([t["p"] for t in selected]),
    )
    aromatic = selected[0]
    assert aromatic["name"] == "Aromatic amino acids"
    assert aromatic["loo"][0] < 0 < aromatic["loo"][1]
    other = compare(study, levels=["Enriched", "Control"])["results"][0]
    assert other["delta"] == pytest.approx(-aromatic["delta"])
    assert other["high"] == pytest.approx(-aromatic["low"])
    assert study == original


def test_candidate_rules_and_duplicate_profiles(study):
    row = study["features"]["POS/1042"]
    duplicate = copy.deepcopy(row)
    duplicate.update(
        key="POS/9999", id="9999", areas={k: v * 2 for k, v in row["areas"].items()}
    )
    study["features"]["POS/9999"] = duplicate
    r = compare(study)
    assert r["matched"] == 12 and len(r["members"]) == 11
    member = next(m for m in r["members"] if m["unit"] == "C00078")
    assert set(member["ids"]) == {"1042", "9999"}
    a = np.array([row["areas"][k] for k in r["ids"]])
    np.testing.assert_allclose(
        member["means"][0], np.log2(1 + np.stack([a, 2 * a]))[:, :16].mean()
    )
    row["reference"] = row["candidates"].pop()
    duplicate["status"] = "Exclude"
    assert compare(study)["matched"] == 10
    assert compare(study, pins=True)["matched"] == 11
    row["candidates"] = [dict(row["reference"], inchikey="Z" * 14)]
    assert (
        compare(study, pins=True)["mapping"][0]["reason"]
        == "Candidate and pin disagree"
    )
    del row["reference"]
    assert compare(study)["matched"] == 10
    row["ranking"] = "Tied leaders"
    assert "unresolved" in compare(study)["mapping"][0]["reason"]


@pytest.mark.parametrize("method", ["Paired", "Welch", "Kruskal–Wallis"])
def test_against_scipy_with_ties(method):
    groups = 3 if method == "Kruskal–Wallis" else 2
    x = np.random.default_rng(61).integers(0, 6, (groups * 12, 4)).astype(float)
    x[:, 3] = 0
    results = _tests(x, [12] * groups, method)
    assert results[-1]["p"] is None and results[-1]["q"] is None
    for i, row in enumerate(results[:3]):
        parts = np.split(x[:, i], groups)
        if groups == 3:
            ref = stats.kruskal(*parts)
            assert row["H"] == pytest.approx(ref.statistic)
            assert row["delta"] is None
        else:
            a, b = parts
            ref = (
                stats.ttest_rel(b, a)
                if method == "Paired"
                else stats.ttest_ind(b, a, equal_var=False)
            )
            np.testing.assert_allclose(
                [row["low"], row["high"]], ref.confidence_interval()
            )
        assert row["p"] == pytest.approx(ref.pvalue)


def test_paired_alignment_and_subject_safety(study):
    rows = study["samples"]["POS"]
    for i, s in enumerate(rows.values()):
        s["rat_id"] = str(i % 16 if i < 16 else 31 - i)
    with pytest.raises(ValueError, match="Repeated"):
        compare(study)
    r = compare(study, method="Paired", pair="rat_id")
    for a, b in zip(r["ids"][:16], r["ids"][16:], strict=True):
        assert rows[a]["rat_id"] == rows[b]["rat_id"]
    rows["S01"]["rat_id"] = "unmatched"
    with pytest.raises(ValueError, match="incomplete pairs"):
        compare(study, method="Paired", pair="rat_id")
    rows["S01"]["rat_id"] = "1"
    with pytest.raises(ValueError, match="unique"):
        compare(study, method="Paired", pair="rat_id")


def test_gmt_keeps_background_and_audit(study):
    rows = study["samples"]["POS"]
    rows["S03"]["sample_type"] = "Blank"
    rows["S04"]["sample_type"] = "QC"
    study["features"]["POS/1042"]["areas"]["S05"] = None
    r = compare(study, kind="ids", gmt="Test\tNotes\t1042\t1079\t1116\t1116\t34567")
    t = r["results"][0]
    assert len(r["ids"]) == 30 and t["size"] == 2
    assert t["absent"] == ["1042", "34567"] and t["expected"] == 4
    assert r["tested"] == 157 and t["tested"] == 2
    assert t["ora"] == pytest.approx(
        stats.fisher_exact(
            [[2, 0], [r["hits"] - 2, 157 - r["hits"]]], alternative="greater"
        ).pvalue
    )
    assert t["oraQ"] == t["ora"]
    assert r["mapping"][0]["reason"] == "Missing area"
    result = compare(study, kind="gmt", gmt="Custom\tA\tC00079\tC00082\tC00078", min=3)[
        "results"
    ][0]
    assert result["q"] is None and result["size"] == 2 and not result["scores"]


@pytest.mark.parametrize(
    "text",
    [
        "x\tmissing\tC00078",
        "x\ty\t123\t124",
        "z\ty\tC00078\tC00078",
        "x\ty\tC00078\tC00079\nx\ty\tC00078\tC00079",
    ],
)
def test_gmt_rejects_bad_sets(text):
    with pytest.raises(ValueError):
        _catalog("gmt", text)


@pytest.mark.parametrize("kind", ["som", "tree"])
def test_unsupervised_membership_and_repeatability(study, kind):
    def groups(r):
        return {
            row["name"]: sorted(r["members"][i]["unit"] for i in row["indices"])
            for row in r["results"]
        }

    a = compare(study, kind=kind, k=5)
    b = compare(study, kind=kind, k=5)
    assert groups(a) == groups(b)
    assert sum(t["size"] for t in a["results"]) == 158
    assert 1 < len(a["results"]) <= 5
    with pytest.raises(ValueError, match="2–24"):
        compare(study, kind=kind, k=1)


def test_blocks_and_omnibus(study):
    for i, s in enumerate(study["samples"]["POS"].values()):
        s["Time"] = str(i % 4)
    for f in list(study["features"].values())[:4]:
        f["block"] = {"name": "Test"}
    r = compare(study, kind="blocks", factor="Time", method="Kruskal–Wallis")
    assert r["counts"] == [8] * 4 and r["results"][0]["size"] == 4
    assert r["results"][0]["p"] is not None
    assert r["results"][0]["delta"] is None


def test_fast_wide_projection_and_rank_deficiency():
    x = np.random.default_rng(71).normal(size=(19, 92))
    u, s, v = _axes(x, 2)
    a, b, c = np.linalg.svd(x, full_matrices=False)
    np.testing.assert_allclose(s, b, rtol=1e-10)
    np.testing.assert_allclose(
        u[:, :2] @ np.diag(s[:2]) @ v, a[:, :2] @ np.diag(b[:2]) @ c[:2], atol=1e-10
    )
    assert np.isfinite(_axes(np.ones((5, 35)), 2)[2]).all()


def test_fast_permutations_against_explicit_projection(study):
    meta = study["samples"]["POS"]
    features = [f for f in study["features"].values() if f["mode"] == "POS"]
    results = fit(features, meta, ["Diet", "Sex"], 49)
    y = np.log2(1 + np.array([list(f["areas"].values()) for f in features]).T)
    y = (y - y.mean(0)) / y.std(0, ddof=1)
    rng = np.random.default_rng(82)
    a, b = [
        np.array([float(s[k] == v) * 2 - 1 for s in meta.values()])
        for k, v in [("Diet", "Enriched"), ("Sex", "Male")]
    ]
    x = np.column_stack([np.ones(len(y)), a, b, a * b])
    residual = np.eye(len(y)) - x @ np.linalg.pinv(x)
    for i, r in enumerate(results, 1):
        z = np.delete(x, i, axis=1)
        fitted = z @ np.linalg.pinv(z) @ y
        reduced = np.eye(len(y)) - z @ np.linalg.pinv(z)
        hits = 0
        for _ in range(49):
            perm = fitted + rng.permutation(y - fitted)
            error = ((residual @ perm) ** 2).sum()
            value = (((reduced @ perm) ** 2).sum() - error) * 28 / error
            hits += value >= r["F"] - 1e-10
        assert r["p"] == (1 + hits) / 50
