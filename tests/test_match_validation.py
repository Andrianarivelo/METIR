"""Verify that independent panel auditing cannot feed labels into the search."""

from copy import deepcopy
import csv
import json
from math import sqrt

import pytest

from metir.match_validation import validate
from tools.validate_annotations import main

CAFFEINE = "RYYVLZVUVIJVGH-UHFFFAOYSA-N"
TRP = "QIVBCDIJIAJPQS-VIFPVBQESA-N"
OTHER_TRP = "QIVBCDIJIAJPQS-SECBINFHSA-N"
ETHANOL = "LFQSCWFLJHTTHZ-UHFFFAOYSA-N"
ETHER = "LCGLNKUTAGEVQW-UHFFFAOYSA-N"
HEADER = "feature_key,inchikey\n"
PANEL = HEADER + f"POS/1,{CAFFEINE}\nPOS/2,{TRP}\nPOS/3,{ETHANOL}\nPOS/4,{ETHER}\n"


@pytest.fixture
def report():
    """Include a correct runner-up, a correct abstention and an unmatched ion."""
    return dict(
        mode="POS",
        version="1.2",
        scanned=4,
        rows=[
            dict(key="POS/1", rank=1, ref=CAFFEINE, confidence="Good"),
            dict(key="POS/2", rank=1, ref=OTHER_TRP, confidence="Good"),
            dict(key="POS/2", rank=2, ref=TRP, confidence="Average"),
            dict(key="POS/3", rank=1, ref=ETHANOL, confidence="Average"),
        ],
        unmatched=["POS/4"],
    )


def test_full_key_primary_and_exact_intervals(report):
    """Check the closed-form Clopper-Pearson limits for one success in two."""
    original = deepcopy(report)
    audit = validate(report, PANEL)
    assert original == report
    assert audit["total"] == 4 and audit["accepted"] == audit["abstained"] == 2
    assert audit["correct"] == audit["incorrect"] == 1
    assert audit["coverage"]["estimate"] == 0.5
    assert audit["precision"] == pytest.approx(
        dict(
            successes=1,
            trials=2,
            estimate=0.5,
            lower=1 - sqrt(0.975),
            upper=sqrt(0.975),
        )
    )
    assert audit["connectivityPrecision"]["estimate"] == 1
    assert audit["rows"][2]["correct"] is None
    assert audit["rows"][3]["grade"] == "Unmatched"
    json.dumps(audit, allow_nan=False)


def test_no_accepted_calls_leave_precision_undefined(report):
    audit = validate(report, f"\ufeffInChIKey\tfeature_key\n{ETHER.lower()}\tPOS/4")
    assert audit["coverage"]["upper"] == pytest.approx(0.975)
    assert audit["coverage"]["estimate"] == 0
    for metric in ("precision", "connectivityPrecision"):
        assert audit[metric] == dict(
            successes=0, trials=0, estimate=None, lower=None, upper=None
        )


@pytest.mark.parametrize(
    "text",
    [
        "",
        HEADER,
        "feature_key,feature_key\nPOS/2,POS/1",
        HEADER + f"POS/5,{ETHANOL}",
        HEADER + f"NEG/1,{ETHANOL}",
        HEADER + f"1,{ETHANOL}",
        HEADER + f"POS/1,{ETHANOL[:14]}",
        PANEL + f"POS/1,{ETHANOL}",
        HEADER + f"POS/2,{TRP}\nPOS/3,{OTHER_TRP}",
        HEADER + f"POS/1,{CAFFEINE}\nPOS/2,{CAFFEINE}",
    ],
)
def test_reject_incomplete_unknown_or_pseudoreplicated_panel(report, text):
    with pytest.raises(ValueError):
        validate(report, text)


def test_reject_ambiguous_leader_or_scope(report):
    report["rows"].append(report["rows"][0])
    with pytest.raises(ValueError, match="ambiguous"):
        validate(report, PANEL)
    report["rows"].pop()
    report["unmatched"].clear()
    with pytest.raises(ValueError, match="incomplete"):
        validate(report, PANEL)


@pytest.mark.parametrize(
    "change", [dict(rank=2), dict(ref=OTHER_TRP[:14]), dict(confidence=None)]
)
def test_incomplete_report_cannot_be_silently_graded(report, change):
    report["rows"][0].update(change)
    with pytest.raises(ValueError):
        validate(report, PANEL)


def test_cli_separate_results_and_immutable_inputs(tmp_path, report):
    """Confirm manual pins and prior output files cannot alter audit statistics."""
    project = tmp_path / "study.metir"
    truth = tmp_path / "truth.csv"
    folder = tmp_path / "audit"
    data = dict(
        matching=dict(POS=report),
        features={"POS/2": dict(reference=dict(method="manual", inchikey=TRP))},
    )
    project.write_text(json.dumps(data), encoding="utf-8")
    truth.write_text(PANEL, encoding="utf-8")
    args = [str(project), str(truth), "--mode", "POS", "--out", str(folder)]
    main(args)
    audit = json.loads((folder / "validation-POS.json").read_bytes())
    assert audit == validate(report, PANEL)
    with (folder / "validation-POS-metrics.csv").open() as stream:
        assert len(list(csv.DictReader(stream))) == 3
    with (folder / "validation-POS.csv").open() as stream:
        assert len(list(csv.DictReader(stream))) == 4
    with pytest.raises(SystemExit) as exc:
        main(args)
    assert exc.value.code == 2
    assert json.loads(project.read_bytes()) == data and truth.read_text() == PANEL
