"""Pin-resolution regression tests on synthetic measurements of valine."""

import pytest

from metir import automatch, dual, io, pathways, pin_policy

MZ = 118.086255
MSP = f"""Name: Valine reference
Chebi_ID: 16414
PrecursorMZ: {MZ}
Precursor_type: [M+H]+
Ion_mode: Positive
SpectrumType: experimental
Num Peaks: 4
32 1
51 2
70 3
92 4
"""
STANDARDS = "chebi_id,rt_min,authentic,method\n16414,3.2,yes,LC1\n"
PEAKS = [[32, 1], [51, 2], [70, 3], [92, 4]]


def run(policy="strong", tied=False, measured=True, status="Keep", **overrides):
    """Use one measured spectrum and vary only the reference or settings."""
    project = io.project()
    f = io.feature(project, "POS", "1")
    f.update(mz=MZ, rt=3.2, status=status)
    if measured:
        f.update(fragment=dict(precursor=MZ, peaks=PEAKS))
    else:
        f.update(
            spectra=[dict(key="KZSNJWFQEVHDMF-BYPYZUCNSA-N", cosine=1, matchedPeaks=4)]
        )
    settings = dict(
        workflow="tiers",
        pinPolicy=policy,
        method="LC1",
        standards=STANDARDS,
        msp=MSP + ("\n" + MSP.replace("16414", "27477") if tied else ""),
        adducts=["[M+H]+"],
        runModels=False,
        autoDownload=False,
    )
    return automatch.match(project, "POS", {**settings, **overrides})


@pytest.mark.parametrize("workflow", ["combined", "classic", "tiers"])
def test_name_is_not_a_structure_assignment(workflow):
    """All three workflows can accept a common name without promoting the score."""
    baseline = run(workflow=workflow)["rows"][0]
    assert "pinLabel" not in baseline and not baseline["eligible"]
    for policy in ("shared", "review"):
        report = run(policy, workflow=workflow)
        lead = report["rows"][0]
        label = lead["pinLabel"]
        assert label["kind"] == "shared" and label["name"] == "valine"
        assert label["connectivity"] == "KZSNJWFQEVHDMF"
        assert "@" not in label["smiles"] and "inchikey" not in label
        assert report["ranking"]["strong"] == 0 and report["ranking"]["shared"] == 1
        assert all(
            lead[k] == baseline[k]
            for k in ("ref", "score", "reason", "confidence", "eligible")
        )
        # A previous imported candidate must not leak its stereospecific key.
        f = dict(
            reference=label,
            candidates=[dict(inchikey=lead["ref"])],
            key="POS/1",
            mode="POS",
        )
        assert pathways._identity(f, True)[0] is None
        assert not dual._ion(f)["key"]


def test_tied_spectra_are_for_review_only():
    """A second spectrum indistinguishable from the first requires review."""
    assert "pinLabel" not in run("shared", tied=True)["rows"][0]
    report = run("review", tied=True)
    lead = report["rows"][0]
    assert not lead["eligible"] and lead["pinLabel"]["kind"] == "review"
    assert "L-valine / D-valine" in lead["pinLabel"]["name"]
    assert report["ranking"]["ambiguous"] == 1 and not report["ranking"]["shared"]


@pytest.mark.parametrize(
    "changes",
    [
        dict(status="Hold"),
        dict(status="Exclude"),
        dict(requireQC=True),
        dict(minScore=100),
        dict(measured=False, workflow="combined"),
        dict(chebi=False),
    ],
)
def test_nonambiguity_blocks_still_apply(changes):
    """No label from a quality failure, weak score or score table alone."""
    report = run("review", **changes)
    assert not any(row.get("pinLabel") for row in report["rows"])


def test_policy_validation_and_graph_safety():
    """Never infer a shared name from a common prefix or a name edit alone."""
    with pytest.raises(ValueError, match="Strong only"):
        run("invalid")
    lead = dict(
        ref="KZSNJWFQEVHDMF-BYPYZUCNSA-N",
        adduct="[M+H]+",
        _record=dict(formula="C5H11NO2", smiles="CC(C)[C@H](N)C(=O)O", name="L-valine"),
    )
    other = dict(
        lead,
        ref="KZSNJWFQEVHDMF-UHFFFAOYSA-N",
        _record=dict(formula="C5H11NO2", smiles="CCCC(N)C(=O)O", name="valine"),
    )
    assert pin_policy._shared(lead, [lead]) is None
    assert pin_policy._shared(lead, [lead, other]) is None
