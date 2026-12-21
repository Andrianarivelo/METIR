"""Independent synthetic checks for evidence levels, QC and competing spectra."""

from copy import deepcopy
import json

import pytest

from metir import automatch, evidence_tiers, io, match_batches
from metir.ion_evidence import IonEvidence

KEY = "RYYVLZVUVIJVGH-UHFFFAOYSA-N"
MZ = 195.087652
PEAKS = [[50, 1], [70, 2], [110, 4], [138, 8]]
STANDARD = f"inchikey,rt_min,authentic,method,standard_id\n{KEY},4.2,yes,LC1,Caf1\n"
MSP = f"""Name: Caffeine
SMILES: Cn1c(=O)c2c(ncn2C)n(C)c1=O
PrecursorMZ: {MZ}
Precursor_type: [M+H]+
Ion_mode: Positive
SpectrumType: experimental
Method: LC1
StandardID: Caf1
Num Peaks: 4
50 1
70 2
110 4
138 8
"""


def run(peaks=PEAKS, **changes):
    """One explicit sample spectrum, plus a no-hit control with a class prediction."""
    data = io.project()
    f = io.feature(data, "POS", "1")
    f.update(mz=MZ, rt=4.2, spectra=[dict(key=KEY, cosine=1, matchedPeaks=5)])
    if peaks:
        f["fragment"] = dict(precursor=MZ, peaks=peaks)
    io.feature(data, "POS", "2").update(mz=5900, canopus={"family": "Test class"})
    original = deepcopy(data)
    settings = dict(
        workflow="tiers",
        method="LC1",
        msp=MSP,
        standards=STANDARD,
        runModels=False,
        chebi=False,
        rodents=False,
        autoDownload=False,
        adducts=["[M+H]+"],
    )
    settings.update(changes)
    report = automatch.match(data, "POS", settings)
    assert original == data
    assert sum(report["levels"].values()) == report["scanned"] == 2
    assert report["claims"]["POS/2"]["level"] == "Unknown"
    assert report["claims"]["POS/2"]["predictedClass"] == "Test class"
    json.dumps(report, allow_nan=False)
    return report


def test_paired_standard_requires_both_measurements_and_same_id():
    """An externally sourced spectrum plus RT stays putative even at score 93."""
    report = run(ms2=False, retention=False)
    assert report["settings"]["ms2"] and report["settings"]["retention"]
    assert report["levels"] == {"Standard supported": 1, "Unknown": 1}
    lead = report["rows"][0]
    assert lead["eligible"] and lead["evidence"]["ms2"]["standardId"] == "Caf1"
    assert "Evidence tiers" in report["methods"]["text"]
    assert "No automatic confirmation" in str(report["methods"]["details"])
    for change in ("StandardID: Other", "StandardID: "):
        assert (
            run(msp=MSP.replace("StandardID: Caf1", change))["claims"]["POS/1"]["level"]
            == "Putative structure"
        )
    assert (
        run(msp=MSP.replace("Method: LC1", "Method: LC2"))["claims"]["POS/1"]["level"]
        == "Putative structure"
    )
    assert not run(method="")["rows"][0]["eligible"]
    assert not run(requireQC=True)["rows"][0]["eligible"]
    assert not run(standards=STANDARD.replace("4.2", "6.8"))["rows"][0]["eligible"]


@pytest.mark.parametrize(
    "changes",
    [
        dict(peaks=None),
        dict(msp=MSP.replace("experimental", "predicted")),
        dict(msp=MSP.replace("experimental", "unspecified")),
        dict(msp=MSP.replace("[M+H]+", "")),
    ],
)
def test_reported_score_or_nonexperimental_reference_cannot_name_an_ion(changes):
    """A perfect imported cosine and RT cannot replace a measured pair."""
    report = run(**changes)
    lead = report["rows"][0]
    assert not lead["eligible"] and not lead["preview"]
    assert report["claims"]["POS/1"]["level"] == "Unresolved"
    assert not lead["evidence"]["ms2"]["verified"]


def test_query_intensity_is_not_reference_coverage():
    """Four reference peaks match, but half of the sample signal is unexplained."""
    opts = dict(peaks=PEAKS + [[170, 15]], minCosine=0.65)
    lead = run(**opts)["rows"][0]
    ms = lead["evidence"]["ms2"]
    assert ms["coverage"] == 1 and ms["explained"] == pytest.approx(0.5)
    assert lead["eligible"]
    assert not run(**opts, minExplained=0.51)["rows"][0]["eligible"]


def test_median_background_and_missing_qc_detection():
    """A single high sample cannot rescue the median. Count missing QC injections."""
    f = dict(
        id="1", key="POS/1", areas=dict(s1=8, s2=8, s3=800, b1=2, q1=1, q2=1, q3=1)
    )
    sample_types = dict(
        s1="sample",
        s2="sample",
        s3="sample",
        b1="process blank",
        q1="QC",
        q2="QC",
        q3="QC",
        q4="QC",
    )
    project = dict(
        features={},
        samples={"POS": {k: dict(sample_type=v) for k, v in sample_types.items()}},
    )
    assess = IonEvidence(project, "POS", dict(workflow="tiers")).quality
    a = assess(f)
    assert a["blankRatio"] == 4 and a["qcDetection"] == 75 and a["status"] == "conflict"
    f["areas"].update(s2=10)
    assert assess(f)["status"] == "conflict"
    f["areas"]["q4"] = 1
    assert assess(f)["status"] == "support"
    f["areas"]["b1"] = 0
    assert assess(f)["blankRatio"] is None
    f["areas"]["q4"] = 10
    assert assess(f)["qcRsd"] > 30 and assess(f)["status"] == "conflict"


def test_experimental_priority_and_competing_spectra_before_trimming():
    """A high-scoring mass hit cannot outrank measured fragments or hide a rival."""
    lead = run()["rows"][0]
    rival = deepcopy(lead)
    rival.update(ref="X" * 14 + "-UHFFFAOYSA-N", score=55)
    rival["evidence"]["ms2"].pop("standardId")
    rival["evidence"]["ms2"]["cosine"] = 0.98
    candidate = deepcopy(lead)
    candidate.update(score=100, ref="Y" * 14 + "-UHFFFAOYSA-N")
    candidate["evidence"]["ms2"].update(verified=False, points=0)
    rows = [candidate, rival, lead]
    evidence_tiers.order(rows)
    assert rows == [lead, rival, candidate]
    settings = automatch._options(dict(workflow="tiers"))
    automatch._decide({}, rows, settings)
    assert not lead["eligible"] and "Unresolved experimental" in lead["reason"]
    assert lead["spectralGap"] == pytest.approx(0.02)
    assert rival in match_batches.shortlist(rows, 1, {})
    rival["evidence"]["ms2"]["cosine"] = 0.91
    automatch._decide({}, rows, settings)
    assert lead["eligible"] and lead["gap"] is None


def test_class_marker_and_formula_are_distinct():
    """An unverified name or a prediction alone never proves a class or formula."""
    f = dict(key="POS/5")
    lipid = dict(passed=1, hits=[dict(passes=True, diagnostic="184", family="PC")])
    claim = evidence_tiers.describe(
        f, [], lipid, dict(status="missing"), dict(sirius=True)
    )
    assert claim["level"] == "Putative class" and "supportedFormula" not in claim
    lipid["hits"][0]["diagnostic"] = ""
    claim = evidence_tiers.describe(
        f, [], lipid, dict(status="missing"), dict(sirius=True)
    )
    assert claim["level"] == "Unknown"


def test_neutral_groups_require_reciprocal_support_and_the_same_accepted_key():
    """A partner label by itself cannot merge peaks or rescue an ineligible ion."""
    from types import SimpleNamespace

    def groups(eligible=True, other_key=KEY, reciprocal=True):
        rows = [
            dict(key="POS/1", ref=KEY, eligible=True, adduct="[M+H]+"),
            dict(key="POS/2", ref=other_key, eligible=eligible, adduct="[M+Na]+"),
        ]
        claims = {
            "POS/1": dict(
                level="Putative structure",
                neutralGroup="POS/1",
                partner="POS/2",
                partnerForm="[M+Na]+",
            ),
            "POS/2": dict(
                level="Putative structure",
                neutralGroup="POS/2",
                partner="POS/1" if reciprocal else None,
                partnerForm="[M+H]+",
            ),
        }
        report = dict(rows=rows, methods=dict(details=[]))
        evidence_tiers.summarize(
            report, claims, SimpleNamespace(blank=5, min_detection=75)
        )
        return {r["neutralGroup"] for r in claims.values()}

    assert groups() == {"POS/1"}
    assert len(groups(eligible=False)) == 2
    assert len(groups(reciprocal=False)) == 2
    assert len(groups(other_key="OTHER")) == 2


@pytest.mark.parametrize(
    "changes",
    [
        dict(minExplained=1.1),
        dict(minSpectralGap=-0.01),
        dict(tierBlankRatio=-1),
        dict(minQcDetection=100),
    ],
)
def test_tier_cutoffs_are_validated(changes):
    """Reject invalid inputs even when no QC measurements exist."""
    with pytest.raises(ValueError):
        run(**changes)
