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


def test_mist_is_optional_candidate_specific_and_spectral_credit_is_bounded(
    local, monkeypatch
):
    monkeypatch.setattr(ms2query_tool, "search", lambda *_: results(HIT))

    def predict(scans, mode, opts, progress):
        assert list(scans) == [QUERY]
        assert any(c["key"] == KEY for c in scans[QUERY]["candidates"])
        assert opts["minPeaks"] == 3 and opts["fragmentPpm"] == 20
        return results(dict(key=KEY, adduct=FORM, score=0.9, rank=1))

    monkeypatch.setattr(mist_tool, "search", predict)
    p = project()
    assert row(local(p))["evidence"]["mist"]["status"] == "disabled"
    assert row(local(p, mist=True))["evidence"]["mist"]["points"] == 7.2
    assert (
        row(local(p, mist=True, minMistScore=0.95))["evidence"]["mist"]["points"] == 0
    )
    p["features"][QUERY].update(
        candidates=[dict(inchikey=KEY, rank=1, confidence=1)],
        spectra=[dict(key=KEY, cosine=1, matchedPeaks=8)],
    )
    r = local(p, mist=True)
    evidence = row(r)["evidence"]
    assert (
        sum(evidence[k]["points"] for k in ("ms2", "ms2query", "mist", "sirius")) == 44
    )
    assert evidence["ms2"]["points"] == 40 and evidence["ms2query"]["points"] == 4
    json.dumps(r, allow_nan=False)


def test_cancel_is_never_converted_to_missing_model(local, monkeypatch):
    def cancel(*args):
        raise InterruptedError("cancelled")

    monkeypatch.setattr(ms2query_tool, "search", cancel)
    with pytest.raises(InterruptedError):
        local()


@pytest.mark.parametrize(
    "options",
    [
        dict(minMistScore=1.1),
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
