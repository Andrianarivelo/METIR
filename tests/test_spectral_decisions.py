"""Regression tests for decisions on synthetic spectra. No network or installs."""

from copy import deepcopy
from pathlib import Path
import sys
import json

import pytest

from metir import (
    automatch,
    catalogs,
    io,
    mist_tool,
    model_evidence,
    ms2query_tool,
    sirius,
    sirius_tool,
    workflow,
)

KEY = "RYYVLZVUVIJVGH-UHFFFAOYSA-N"
FORM = "[M+H]+"
MZ = 195.087652
QUERY = "POS/74"
HIT = dict(
    key=KEY,
    name="Caffeine",
    score=0.92,
    referenceMz=MZ,
    adduct=FORM,
    rank=1,
    accession="synthetic",
    smiles="Cn1c(=O)c2c(ncn2C)n(C)c1=O",
)


def project():
    """Only one ion has a usable fragment spectrum."""
    p = io.project("private-title")
    io.feature(p, "POS", "74").update(
        mz=MZ,
        rt=2.15,
        aligned=True,
        fragment=dict(
            precursor=MZ,
            charge=1,
            mode="POS",
            sample="private-sample",
            peaks=[
                [58.028741, 20],
                [69.044725, 30],
                [112.050539, 50],
                [138.066189, 100],
            ],
        ),
    )
    io.feature(p, "POS", "72").update(mz=MZ, rt=5, aligned=True)
    return p


@pytest.fixture
def local(tmp_path, monkeypatch):
    """Simulate the two installed workers, keeping real identity and scoring code."""
    model_evidence._CACHE.clear()
    for tool in (ms2query_tool, mist_tool):
        monkeypatch.setattr(tool, "search", lambda *_: dict(hits={}, stats={}))
        monkeypatch.setattr(
            tool,
            "status",
            lambda mode: dict(available=True, installed=True, version="fixture"),
        )

    def start(p=None, **change):
        options = dict(
            runModels=True, adducts=[FORM], minScore=50, margin=1, rodents=False
        )
        options.update(change)
        return automatch.match(
            p or project(), "POS", options, catalog=catalogs.Catalog(tmp_path)
        )

    yield start
    model_evidence._CACHE.clear()


def results(hit):
    """A fake model response is used only to isolate the decision rule."""
    return dict(hits={QUERY: [hit]}, stats={}, warnings=[])


def row(r):
    return next(x for x in r["rows"] if x["ref"] == KEY and x["key"] == QUERY)


def test_matching_model_support_does_not_replace_verified_evidence(monkeypatch, local):
    seen = []

    def predict(scans, mode, cfg, progress):
        assert list(scans) == [QUERY] and cfg["ms2queryTopK"] == 3
        seen.append(scans)
        return results(HIT)

    monkeypatch.setattr(ms2query_tool, "search", predict)
    p = project()
    before = deepcopy(p)
    r = local(p, chebi=False)
    assert p == before
    best = row(r)
    assert best["evidence"]["ms2query"]["points"] == 22.08
    assert "MS2Query" in best["sources"]
    assert not best["eligible"] and "verified" in best["reason"]
    assert "POS/72" in r["unmatched"]
    assert row(local(p, ms2queryWeight=10))["evidence"]["ms2query"]["points"] == 9.2
    assert len(seen) == 1
    p["features"][QUERY]["fragment"]["peaks"][0][1] += 1
    local(p)
    assert len(seen) == 2


@pytest.mark.parametrize(
    "change",
    [
        dict(score=0.69),
        dict(referenceMz=MZ + 1),
        dict(referenceMz=None),
        dict(adduct="[M+Na]+"),
        dict(adduct="[M-H]-"),
        dict(key=KEY[:14]),
        dict(smiles="CCCC"),
        dict(adduct=""),
    ],
)
def test_analog_never_adds_identity_or_points(local, monkeypatch, change):
    monkeypatch.setattr(
        ms2query_tool, "search", lambda *_: results(dict(HIT, **change))
    )
    r = local(chebi=False)
    assert r["rows"] == []
    assert (
        "Compatible candidate"
        not in r["models"]["ms2query"]["neighbors"][QUERY][0]["reason"]
    )
    assert row(local())["evidence"]["ms2query"]["points"] == 0


def test_mist_is_automatic_candidate_specific_and_spectral_credit_is_bounded(
    local, monkeypatch
):
    monkeypatch.setattr(ms2query_tool, "search", lambda *_: results(HIT))

    def predict(scans, mode, opts, progress):
        assert list(scans) == [QUERY]
        assert any(c["key"] == KEY for c in scans[QUERY]["candidates"])
        assert opts["minPeaks"] == 3 and opts["fragmentPpm"] == 20
        return results(dict(key=KEY, adduct=FORM, score=0.9, assigned=4, rank=1))

    monkeypatch.setattr(mist_tool, "search", predict)
    p = project()
    assert row(local(p))["evidence"]["mist"]["points"] == 21.6
    assert row(local(p, mist=False, mistWeight=8))["evidence"]["mist"]["points"] == 21.6
    assert not row(local(p))["eligible"]  # Both models share one scan, no anchor.
    assert (
        row(local(p, mist=True, minMistScore=0.95))["evidence"]["mist"]["points"] == 0
    )
    p["features"][QUERY].update(
        candidates=[dict(inchikey=KEY, rank=1, confidence=1)],
        spectra=[dict(key=KEY, cosine=1, matchedPeaks=8)],
    )
    r = local(p, mist=True)
    evidence = row(r)["evidence"]
    assert sum(
        evidence[k]["points"] for k in ("ms2", "ms2query", "mist", "sirius")
    ) == pytest.approx(44)
    for k in ("ms2", "ms2query", "mist", "sirius"):
        assert 0 < evidence[k]["points"] < evidence[k]["uncapped"]
    assert row(r)["eligible"] and "without a competitor" in row(r)["evidencePath"]
    json.dumps(r, allow_nan=False)


def verified():
    """Provide an imported, chemically exact library hit and a measured query."""
    p = project()
    p["features"][QUERY]["spectra"] = [dict(key=KEY, cosine=0.98, matchedPeaks=6)]
    return p


@pytest.mark.parametrize(
    "runner, expected",
    [(0.749, True), (0.75, True), (0.751, False), (0.80, False), (0.95, False)],
)
def test_good_requires_mist_separation_even_with_ms2query(
    local, monkeypatch, runner, expected
):
    """Compare unrounded similarities, even for below-threshold alternatives."""
    monkeypatch.setattr(ms2query_tool, "search", lambda *_: results(HIT))
    best = dict(key=KEY, adduct=FORM, formula="C8H10N4O2", score=0.80, assigned=3)
    rival = dict(best, key="AAAAAAAAAAAAAA-UHFFFAOYSA-N", score=runner)
    rows = [
        rival,
        best,
        dict(best, key=KEY[:14] + "-ABCDEFGHSA-N", score=0.80),
        dict(rival, adduct="[M+Na]+", score=1),
        dict(rival, formula="C8H6O6", score=1),
    ]
    monkeypatch.setattr(
        mist_tool, "search", lambda *_: dict(hits={QUERY: rows}, stats={})
    )
    report = local(verified())
    leader = row(report)
    assert leader["eligible"] is expected
    assert (leader["confidence"] == "Good") is expected
    assert leader["evidence"]["mist"]["gap"] == pytest.approx(0.80 - runner)
    assert (sum(report["methods"]["paths"].values()) == 1) is expected
    if not expected:
        assert "MIST lead" in leader["reason"]
    # A cached raw similarity must be evaluated using the new cutoff.
    assert not row(local(verified(), mistMargin=0.1))["eligible"]


def test_singleton_mist_needs_extra_support_and_model_only_abstains(local, monkeypatch):
    """No runner-up cannot be reported as a successful discrimination."""
    fingerprint = dict(key=KEY, adduct=FORM, score=0.96, assigned=3)
    monkeypatch.setattr(mist_tool, "search", lambda *_: results(fingerprint))
    leader = row(local(verified()))
    assert "No scored MIST competitor" in leader["reason"] and not leader["eligible"]
    assert not row(local(project()))["eligible"]
    p = verified()
    p["features"][QUERY]["candidates"] = [dict(inchikey=KEY, rank=1)]
    assert row(local(p))["eligible"]
    assert not row(local(p, minMistScore=0.99))["eligible"]
    assert not row(local(p, mistMinPeaks=4))["eligible"]
    assert not row(local(p, runModels=False))["eligible"]


def test_mist_fresh_install_is_local_scoped_and_respects_offline(local, monkeypatch):
    """Only download for a usable query with structures, never as part of RAW."""

    def status(mode):
        return dict(version="release", installed=False, available=True)

    calls = []

    def install(mode, settings, progress):
        calls.append((mode, settings))
        progress(50, "Installing")
        return dict(status(mode), installed=True)

    def search(scans, mode, settings, progress):
        progress(50, "Running")
        return results(dict(key=KEY, adduct=FORM, score=0.95, assigned=5))

    monkeypatch.setattr(catalogs.Catalog, "ensure", lambda *_: [])
    monkeypatch.setattr(mist_tool, "status", status)
    monkeypatch.setattr(mist_tool, "install", install)
    monkeypatch.setattr(mist_tool, "search", search)
    p = project()
    local(p, autoDownload=False)
    local(p, autoDownload=True, runModels=False)
    local(p, autoDownload=True, chebi=False)
    p["targets"] = ["POS/72"]
    local(p, autoDownload=True)
    assert not calls
    report = local(p, autoDownload=True, reviewAll=True, mist=False)
    assert calls == [("POS", {"confirm": "release"})]
    assert report["models"]["mist"]["stats"]["matched"] == 1
    assert not report["settings"]["autoPin"]


def test_mist_outage_does_not_weaken_positive_rule(local, monkeypatch):
    """MS2Query cannot silently replace an unavailable positive-mode check."""

    def unavailable(*_):
        raise ValueError("model missing")

    monkeypatch.setattr(mist_tool, "search", unavailable)
    monkeypatch.setattr(ms2query_tool, "search", lambda *_: results(HIT))
    r = local(verified())
    assert "model missing" in r["warnings"][0]
    assert row(r)["confidence"] == "Average" and "MIST" in row(r)["reason"]
    assert row(
        local(verified(), standards="chebi_id,rt_min,authentic\n27732,2.15,yes\n")
    )["eligible"]


def test_cancel_is_never_converted_to_missing_model(local, monkeypatch):
    def cancel(*args):
        raise InterruptedError("cancelled")

    monkeypatch.setattr(ms2query_tool, "search", cancel)
    with pytest.raises(InterruptedError):
        local()


def test_fingerprint_batches_keep_all_competitors_and_counts(local, monkeypatch, tmp_path):
    """Exercise both many-query boundaries and a single oversized family."""
    from metir import match_batches

    p = verified()
    p["features"]["POS/72"]["fragment"] = deepcopy(p["features"][QUERY]["fragment"])
    calls = []

    def score(scans, mode, settings, progress):
        hits = {}
        for key, s in scans.items():
            calls.append(len(s["candidates"]))
            hits[key] = [
                dict(c, score=0.93 if c["key"] == KEY else 0.92, assigned=4)
                for c in s["candidates"]
            ]
        return dict(hits=hits, stats={})

    monkeypatch.setattr(mist_tool, "search", score)
    monkeypatch.setattr(ms2query_tool, "search", lambda *_: results(HIT))
    full = local(p)
    assert max(calls) > 1
    model_evidence._CACHE.clear()
    # Force both workers to run again under the smaller synthetic limit.
    from metir.model_cache import ModelCache
    ModelCache(tmp_path / "cache").path.unlink()
    calls.clear()
    monkeypatch.setattr(mist_tool, "MAX_CANDIDATES", 1)
    monkeypatch.setattr(match_batches, "REVIEW_TARGET", 2)
    split = local(p)
    assert max(calls) == 1
    assert split["models"]["mist"]["stats"]["batches"] == 2
    assert split["models"]["mist"]["stats"]["matched"] == 2
    assert split["ranking"]["evaluated"] == full["ranking"]["evaluated"]
    assert row(split)["eligible"] == row(full)["eligible"]
    assert row(split)["evidence"]["mist"]["gap"] == pytest.approx(0.01)
    assert not row(split)["eligible"] and "MIST lead" in row(split)["reason"]


@pytest.mark.parametrize(
    "options",
    [
        dict(minMistScore=1.1),
        dict(mistMargin=0),
        dict(mistMargin=1.01),
        dict(mistWeight=0, mistMargin=0.05),
        dict(mistMinPeaks=0),
        dict(ms2queryWeight=36),
        dict(mistInstrument="tool"),
        dict(ms2queryTopK=1.1),
    ],
)
def test_bad_options_rejected(local, options):
    with pytest.raises(ValueError):
        local(**options)


@pytest.mark.parametrize(
    "task",
    [
        "sirius-run",
        "sirius-install",
        "spectra-check",
        "mist-install",
        "ms2query-install",
    ],
)
def test_desktop_tools_cannot_run_in_hosted_session(task):
    with pytest.raises(ValueError, match="local"):
        workflow.perform(dict(task=task, mode="POS", project={}), lambda *_: None)


def test_no_web_services_without_per_run_authorization():
    for method in ("structure", "class", "full"):
        with pytest.raises(ValueError, match="Confirm"):
            sirius.run(project(), "POS", dict(method=method), lambda *_: None)
    with pytest.raises(ValueError, match="instrument"):
        sirius._options(dict(profile="--unknown"))
    with pytest.raises(ValueError, match="compatible"):
        sirius.run(dict(project(), targets=["POS/72"]), "POS", {}, lambda *_: None)


def test_sirius_summary_returns_to_the_right_feature_and_never_uses_sample_names(
    monkeypatch,
):
    monkeypatch.setattr(sirius_tool, "executable", lambda: Path("sirius"))
    monkeypatch.setattr(sirius_tool, "status", lambda: dict(version="test"))
    staged = []

    def execute(args, folder, count, progress):
        staged.append(folder)
        assert count == 1 and "formulas" in args and "fingerprints" not in args
        data = (folder / "spectra.mgf").read_text()
        assert "FEATURE_ID=1\n" in data and "RTINSECONDS=129" in data
        assert (
            "private" not in data and QUERY not in data and "FEATURE_ID=74" not in data
        )
        (folder / "summaries").mkdir()
        (folder / "summaries" / "formula_identifications.tsv").write_text(
            "formulaRank\tmolecularFormula\tadduct\tmappingFeatureId\n1\tC8H10N4O2\t[M+H]+\t1\n"
        )

    monkeypatch.setattr(sirius, "_execute", execute)
    p = project()
    r = sirius.run(p, "POS", {}, lambda *_: None)
    assert not staged[0].exists()
    assert r["stats"]["missingMS2"] == 1 and r["submitted"] == [QUERY]
    assert r["features"][QUERY]["siriusFormula"]["formula"] == "C8H10N4O2"
    assert "webConsent" not in r["options"]
    assert sirius.coverage(p, "POS", {}) == {"keys": [QUERY], "total": 2}
    assert "siriusFormula" not in p["features"][QUERY]


def test_exit_zero_login_failure_is_reported(tmp_path):
    with pytest.raises(ValueError, match="sign-in"):
        sirius._execute(
            [sys.executable, "-c", "print('Login ERROR Please Login')"],
            tmp_path,
            1,
            lambda *_: None,
        )


def test_large_reports_keep_every_distinct_isomer_score(local):
    """Check complete lossless recovery including references to pooled rows."""
    best = row(local(runModels=False))
    rows = [best]
    for rank in range(2, 4010):
        ev = dict(best["evidence"], mist=dict(points=rank / 1200, score=rank / 5000))
        rows.append(dict(rank=rank, evidence=ev))
    rows.append(dict(rank=4010, evidenceOf=200))
    original = deepcopy(rows)
    result = automatch.compact_evidence(dict(rows=rows))
    assert "evidence" in result["rows"][0]
    assert len(result["evidencePool"]) < 4200
    for i, item in enumerate(result["rows"][1:], start=1):
        pos = item.get("evidenceOf", i)
        decoded = {
            k: result["evidencePool"][idx]
            for k, idx in zip(
                result["evidenceOrder"], result["rows"][pos]["evidenceParts"]
            )
        }
        assert decoded == original[pos]["evidence"]
