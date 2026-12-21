"""Safeguards against self-reference, denominator loss and tied predictions."""

from contextlib import closing
import sqlite3

import pytest

from tools import validate_mist as check


A, B, C = ("A" * 14, "B" * 14, "C" * 14)


def test_reference_deduplication_and_label_absence():
    """A missing library label cannot enter the pool through the GNPS query."""
    p, q = (check.gnps.PAIR.pack(m, 1) for m in (50, 75))
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute(
            """CREATE TABLE spectra (id, key, formula, precursor, peaks,
               quality DEFAULT 1, mode DEFAULT 'POS', adduct DEFAULT '[M+H]+')"""
        )
        db.executemany(
            "INSERT INTO spectra(id,key,formula,precursor,peaks) VALUES(?,?,'X',90,?)",
            [("04", A, p), ("03", A, q), ("02", C, p + q), ("01", A, q + p)],
        )
        selected, info = check.references(db)
        assert info["conflictingSpectra"] == 2
        assert list(selected) == [A] and selected[A][0] == "03"
        db.execute("CREATE TABLE metabolites(id, key, formula, smiles)")
        db.executemany(
            "INSERT INTO metabolites VALUES(?,?,'X',?)",
            [(1, B + "-1", "B1"), (2, B + "-2", "B2"), (3, C, "C")],
        )
        scans, audit = check.challenge(selected, db)
    assert audit["POS/1"]["present"] is False
    assert [r["key"] for r in scans["POS/1"]["candidates"]] == [B + "-1", C]
    assert "03" not in repr(scans) and A not in repr(scans)


def test_no_tie_or_incomplete_winner_and_paired_formula_intervals():
    """Coverage includes every unscorable query and every abstention."""
    case = dict(formula="X", candidates=2, label=A)
    top = dict(key=A, score=0.8, assigned=3)
    runner = dict(key=B, score=0.7, assigned=3)
    for hits in (
        [],
        [top],
        [top, dict(runner, score=0.8)],
        [dict(top, assigned=2), runner],
    ):
        assert not check.grade(case, hits)["unique_leader"]
    good = check.grade(case, [top, runner])
    wrong = check.grade(dict(case, label=B), [top, dict(runner, score=0.79)])
    assert wrong["cosine"] and not wrong["cosine_and_lead"]
    missing = check.grade(dict(case, formula="Y"), [])
    rows = [good, wrong, missing]
    summary = list(check.summarize(rows, "present"))
    assert summary == list(check.summarize(rows, "present"))
    strict = summary[-1]
    assert strict["formulas"] == 2 and strict["queries"] == 3
    assert strict["accepted"] == strict["agree"] == 1
    assert strict["change_agreement_among_accepted"] == pytest.approx(0.5)
    assert strict["acceptance_hi95"] == pytest.approx(0.5)
    assert "agreement_among_accepted_lo95" not in strict
