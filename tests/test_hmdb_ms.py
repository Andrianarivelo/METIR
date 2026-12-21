"""Use synthetic records mirroring the HMDB experimental tandem MS XML schema."""

from contextlib import closing
import sqlite3
from zipfile import ZIP_DEFLATED, ZipFile

import pytest

from metir import hmdb_ms


ACCESSION = "HMDB0001847"


def spectrum(
    identifier=1, accession=ACCESSION, mode="Positive", extra="", predicted="false"
):
    """Include nested reference IDs which must never be treated as identifiers."""
    return f"""<ms-ms><id>{identifier}</id><ionization-mode>{mode}</ionization-mode>
    <predicted>{predicted}</predicted><database-id>{accession}</database-id>
    <mono-mass>194.0804</mono-mass>{extra}
    <references><reference><database-id>HMDB0000011</database-id></reference></references>
    <ms-ms-peaks><ms-ms-peak><ms-ms-id>{identifier}</ms-ms-id>
    <mass-charge>138.066</mass-charge><intensity>100</intensity></ms-ms-peak>
    </ms-ms-peaks></ms-ms>"""


def library(tmp_path, *records):
    """Write distinct XML members into a test archive and capture progress."""
    path, db = tmp_path / "references.zip", tmp_path / "spectra.sqlite3"
    with ZipFile(path, "w", ZIP_DEFLATED) as archive:
        for i, record in enumerate(records):
            archive.writestr(f"spectrum_{i}.xml", record)
    ticks = []
    summary = hmdb_ms.build(path, db, lambda n, msg: ticks.append(n))
    assert ticks == sorted(ticks) and ticks[-1] == 100
    return summary, db


def test_hmdb_spectrum_identity_and_reference_precursor(tmp_path):
    """Polarity alone supplies no verified precursor. Keep reported ions separate."""
    summary, path = library(
        tmp_path,
        spectrum(),
        spectrum(2, extra="<precursor-mz>195.09</precursor-mz>"),
        spectrum(3, extra="<adduct>[M+Na]+</adduct>"),
        spectrum(4, mode="negative", extra="<adduct>[M-H]-</adduct>"),
        spectrum(5, extra="<adduct>[M-H]-</adduct>"),
        spectrum(6, extra="<precursor-mz>NaN</precursor-mz>"),
        spectrum(7, extra="<charge>2+</charge>"),
        spectrum(8, predicted="true"),
        spectrum(9, extra="<notes>Predicted by CFM-ID</notes>"),
        spectrum(10, extra="<database-id>HMDB0000001</database-id>"),
    )
    assert summary["count"] == 4 and summary["unresolved"] == 1
    assert summary["skipped"] == 6 and summary["metabolites"] == 1
    with closing(sqlite3.connect(path)) as db:
        hits = list(hmdb_ms.spectra(db, ACCESSION, "POS", "[M+H]+", 195.088))
        assert [(key, mz) for key, mz, _ in hits] == [("1", None), ("2", 195.09)]
        assert hits[0][2] == [(138.066, 100)]
        hits = list(hmdb_ms.spectra(db, ACCESSION, "POS", "[M+Na]+", 217.07))
        assert [(key, mz) for key, mz, _ in hits] == [("1", None), ("3", 217.07)]
        hits = list(hmdb_ms.spectra(db, ACCESSION, "NEG", "[M-H]-", 193.07))
        assert [(key, mz) for key, mz, _ in hits] == [("4", 193.07)]
        assert not list(hmdb_ms.spectra(db, "HMDB0000011", "POS", "[M+H]+", 195.088))
        assert not list(hmdb_ms.spectra(db, ACCESSION, "NEG", "[M+H]+", 195.088))


def test_duplicate_ids_conflicts_and_unreported_predictions(tmp_path):
    """Two incompatible versions of one spectral ID invalidate both copies."""
    summary, _ = library(
        tmp_path,
        spectrum(1),
        spectrum(1),
        spectrum(2),
        spectrum(2, "HMDB0000002"),
        spectrum(3, predicted=""),
    )
    assert summary["count"] == 1
    assert summary["reasons"] == {"duplicate": 1, "conflict": 2, "provenance": 1}


def test_safe_xml_and_cancellation(tmp_path):
    """Plain XML also works. Unsafe or interrupted imports cannot publish a file."""
    path, db = tmp_path / "one.xml", tmp_path / "spectra.sqlite3"
    path.write_text("<!DOCTYPE ms-ms>" + spectrum())
    with pytest.raises(ValueError, match="safely"):
        hmdb_ms.build(path, db)
    assert not db.exists()
    path.write_text(spectrum())

    def cancel(*args):
        raise InterruptedError("cancelled")

    with pytest.raises(InterruptedError):
        hmdb_ms.build(path, db, cancel)
    assert not db.exists()
    assert hmdb_ms.build(path, db)["count"] == 1
