"""Check comparison denominators without a private project or model download."""

import pytest
from tools import benchmark_workflows as benchmark


def test_recurrence_keeps_missing_pairs_and_overlapping_policy_sets_separate():
    """Alternative accessions must not inflate counts or leak into the fixed audit."""

    def pair(method, group, hit, a, b):
        return dict(
            workflow=method,
            group=group,
            repeat_cosine=0.9 if hit is not None else None,
            repeat_basic=hit,
            repeat_strict=hit,
            original_injection=a,
            other_injection=b,
            inchikey="A" * 14,
        )

    rows = [
        pair("combined", "Shared", True, "a", "b"),
        pair("classic", "Shared", False, "a", "b"),
        pair("combined", "Combined only", False, "b", "c"),
        pair("combined", "Combined only", None, "c", None),
    ]
    table, sensitivity = benchmark.recurrence(rows, ["a", "b", "c"])
    metrics = {r["group"]: r for r in table if r["criterion"] == "basic"}
    assert metrics["Shared"]["hits"] == 1
    assert metrics["Classic"]["hits"] == 0
    assert metrics["Combined"]["rate"] == 0.5
    assert metrics["Combined only"]["no_other_scan"] == 1
    assert metrics["Combined"]["unique_connectivities"] == 1
    dropped = [
        x
        for x in sensitivity
        if x["group"] == "Combined" and x["omitted_sample"] == "b"
    ]
    assert all(x["rate"] is None for x in dropped)


def test_matching_requires_both_similarity_and_reference_coverage():
    """An intense shared subset may pass the cosine screen while coverage fails."""
    opts = dict(
        fragmentDa=0.02,
        minCosine=0.80,
        minFragments=3,
        minLipidCoverage=0.30,
        minLipidScore=0.70,
    )
    query = [[50, 100], [75, 100], [100, 100]]
    ref = query + [[i, 1] for i in range(110, 119)]
    hit = benchmark.reference_check(dict(mz=200, peaks=query), ref, 200, opts)
    assert hit["basic"] and not hit["strict"]
    assert hit["coverage"] == pytest.approx(0.25)
    assert hit["tiers"] and hit["explained"] == pytest.approx(1.0)
    contaminated = dict(mz=200, peaks=query + [[140, 300]])
    check = benchmark.reference_check(
        contaminated, query, 200, dict(opts, minCosine=0.65, minExplained=0.6)
    )
    assert (
        check["basic"]
        and not check["tiers"]
        and check["explained"] == pytest.approx(0.5)
    )
    assert hit["similarity"] > 0.70
    repeat = benchmark.reference_check(dict(precursor=200, peaks=ref), ref, 200, opts)
    assert repeat["strict"] and repeat["coverage"] == 1


def test_decision_comparison_requires_paired_keys():
    """A missing feature must never become an apparent method difference."""
    with pytest.raises(ValueError, match="candidate pools"):
        benchmark.compare_decisions(
            {"combined": {"records": {"POS/1": {}}}, "classic": {"records": {}}}
        )
