"""Prevent leakage and omitted misses in the offline GNPS challenge."""

from contextlib import closing
import sqlite3

from tools import validate_library as check

A = "A" * 14 + "-UHFFFAOYSA-N"
B = "B" * 14 + "-UHFFFAOYSA-N"


def test_blinded_split_removes_identical_queries_globally():
    """Order, provider label and quality changes do not rescue a self-match."""
    p = check.gnps.PAIR.pack(40.0, 5)
    q = check.gnps.PAIR.pack(60.0, 1)
    r = check.gnps.PAIR.pack(75.0, 0.1)
    scaled = check.gnps.PAIR.pack(40.0, 10) + check.gnps.PAIR.pack(60.0, 2)
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute(
            """CREATE TABLE spectra (id, key, peaks, quality, precursor DEFAULT 110,
               mode DEFAULT 'POS', adduct DEFAULT '[M+H]+')"""
        )
        db.executemany(
            "INSERT INTO spectra(id,key,peaks,quality) VALUES(?,?,?,?)",
            [
                ("LIB04", A, p + r, 1),
                ("LIB02", A, p + q, 1),
                ("LIB03", A, q + p, 1),
                ("LIB05", A, scaled, 2),
                ("LIB06", B, p + q, 3),
                ("LIB07", B, q + r, 1),
                ("LIB08", B, r + q, 1),
                ("LIB00", A, p, 1),
                ("LIB01", B, p, 1),
            ],
        )
        project, truth = check.blind_panel(db)
        assert truth == {"POS/query1": dict(accession="LIB02", inchikey=A)}
        _, second = check.blind_panel(db, last=True)
        assert second == {"POS/query1": dict(accession="LIB04", inchikey=A)}
        assert A not in repr(project) and "LIB" not in repr(project)
        excluded, remaining = check.withhold(db, project)
        assert excluded == {
            "LIB02": "raw",
            "LIB03": "raw",
            "LIB05": "normalized",
            "LIB06": "raw",
        }
        assert remaining == 5


def test_audit_keeps_unmatched_ions_and_distinguishes_stereo():
    """Full-key and connectivity agreement have separate denominators of calls."""
    report = dict(
        scanned=2,
        version="test",
        mode="POS",
        rows=[dict(key="POS/1", rank=1, ref=A, confidence="Good")],
        unmatched=["POS/2"],
    )
    truth = {
        "POS/1": dict(accession="AB1", inchikey=A[:14] + "-ABCDEFGHIJ-N"),
        "POS/2": dict(accession="AB2", inchikey=B),
    }
    panel = check.audit(report, truth, {})
    assert panel["coverage"]["estimate"] == 0.5
    assert panel["precision"]["estimate"] == 0
    assert panel["connectivityPrecision"]["estimate"] == 1
    assert panel["rows"][1]["grade"] == "Unmatched"
