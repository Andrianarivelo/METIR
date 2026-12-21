"""Synthetic GNPS2-style MGF import, mass indexing and spectral linkage."""

from contextlib import closing
import json
import sqlite3

import pytest

from metir import gnps
from metir.match_library import MatchLibrary


KEY = "QIVBCDIJIAJPQS-VIFPVBQESA-N"
MASS = 204.08987762
PROTON = 1.007276467
POS = "[M+H]+"
NEG = "[M-H]-"


def block(index, negative=False, fragments="76.1 3\n118.064 13\n146.06 9", **overrides):
    """Make synthetic reference spectra with the public GNPS2 header layout."""
    header = dict(
        TITLE=f"CCMSLIB{index:011d}",
        SPECTRUMID=f"CCMSLIB{index:011d}",
        PEPMASS=MASS + (-PROTON if negative else PROTON),
        CHARGE=1,
        MSLEVEL=2,
        IONMODE="Negative" if negative else "Positive",
        NAME="Synthetic reference",
        SUBMITTED_NAME="Synthetic tryptophan",
        PREFERRED_NAME="N/A",
        ADDUCT=NEG if negative else POS,
        INCHIAUX=KEY,
        SMILES="N[C@@H](Cc1c[nH]c2ccccc12)C(=O)O",
        FORMULA="C11H12N2O2",
        LIBRARYQUALITY="1",
        CHEMONT_CLASS="Amino acids",
    )
    fields = "\n".join(
        f"{key}={value}" for key, value in {**header, **overrides}.items()
    )
    return f"BEGIN IONS\n{fields}\n{fragments}\nEND IONS\n"


def test_index_selection_and_lazy_ms2(tmp_path):
    """Identity duplication collapses in the mass lookup but all spectra compete."""
    source = tmp_path / "natural-products.mgf"
    destination = tmp_path / "gnps.sqlite3"
    raw = block(1, fragments="74 9\n85 5\n156 7") + block(2) + block(3, negative=True)
    source.write_text(raw, encoding="utf-8-sig")
    ticks = []
    result = gnps.build(source, destination, lambda v, msg: ticks.append(v))
    assert ticks[-1] == 100 and ticks == sorted(ticks)
    assert result["count"] == 3 and result["structures"] == 1
    assert result["positive"] == 2 and result["negative"] == 1 and not result["skipped"]
    assert source.read_text(encoding="utf-8-sig") == raw
    json.dumps(result, allow_nan=False)
    with closing(sqlite3.connect(destination)) as db:
        db.row_factory = sqlite3.Row
        refs = gnps.matches(db, MASS - 0.001, MASS + 0.001, "POS", POS)
        assert len(refs) == 1
        ref = refs[0]
        assert ref["key"] == KEY and ref["source"] == "GNPS" and "peaks" not in ref
        assert ref["name"] == "Synthetic tryptophan"
        assert not gnps.matches(db, MASS + 0.1, MASS + 0.2, "POS", POS)
        assert not gnps.matches(db, MASS - 0.1, MASS + 0.1, "NEG", POS)
        assert len(gnps.matches(db, MASS - 0.1, MASS + 0.1, "NEG", NEG)) == 1
        assert not gnps.matches(db, MASS - 0.1, MASS + 0.1, "POS", "[M+Na]+")
        # A mass-only hit should never fetch the peak BLOB or verify MS².
        calls = []
        db.set_trace_callback(calls.append)
        library = MatchLibrary({}, "POS", {})
        library.add_gnps(db)
        feature = {"mode": "POS", "mz": MASS + PROTON, "id": "41"}
        assert not library.evaluate(feature, ref, POS)["ms2"]["verified"]
        assert not any("peaks" in call for call in calls)
        measured = {
            **feature,
            "fragment": dict(
                precursor=MASS + PROTON, peaks=[[76.1, 3], [118.064, 13], [146.06, 9]]
            ),
        }
        ev = library.evaluate(measured, ref, POS)["ms2"]
        assert ev["verified"] and ev["cosine"] == pytest.approx(1.0)
        assert ev["matchedPeaks"] == 3
        assert ev["accession"] == "CCMSLIB00000000002" and ev["database"] == "GNPS"
        assert any("peaks" in call for call in calls)


def test_ammonium_aliases_require_the_same_precursor_and_charge(tmp_path):
    """Translate the GNPS ammonia-plus-proton spelling, keeping ion checks intact."""
    source = tmp_path / "ammonium.mgf"
    destination = tmp_path / "gnps.sqlite3"
    mass = MASS + 18.033823
    records = [
        block(1, ADDUCT="[M+NH3+H]+", PEPMASS=mass),
        block(2, ADDUCT="[M+H+NH3]+", PEPMASS=mass),
        block(3, ADDUCT="[M+NH3+H]+"),
        block(4, ADDUCT="[M+NH3+H]+", PEPMASS=mass, CHARGE="2+"),
        block(5, ADDUCT="[M+NH3+H]+", PEPMASS=mass, IONMODE="Negative"),
        block(6, ADDUCT="[2M+NH3+H]+", PEPMASS=mass),
    ]
    source.write_text("".join(records), encoding="utf-8")
    report = gnps.build(source, destination)
    assert report["version"] == 2 and report["count"] == 2
    assert report["reasons"] == dict(precursor=1, charge=1, polarity=1, adduct=1)
    with closing(sqlite3.connect(destination)) as db:
        assert len(list(gnps.spectra(db, KEY, "POS", "[M+NH4]+"))) == 2
        assert not list(gnps.spectra(db, KEY, "POS", POS))
        library = MatchLibrary({}, "POS", {})
        library.add_gnps(db)
        row = dict(
            id="1",
            mz=mass,
            fragment=dict(
                precursor=mass, peaks=[[76.1, 3], [118.064, 13], [146.06, 9]]
            ),
        )
        score = library.evaluate(row, dict(key=KEY), "[M+NH4]+")["ms2"]
        assert score["verified"] and score["matchedPeaks"] == 3
        assert (
            library.evaluate(row, dict(key=KEY), POS)["ms2"]["reason"]
            == "incompatibleReference"
        )
        row["fragment"]["peaks"] = [[44, 2], [60, 8]]
        mismatch = library.evaluate(dict(row), dict(key=KEY), "[M+NH4]+")["ms2"]
        assert mismatch["status"] == "neutral" and mismatch["matchedPeaks"] == 0


def test_incompatible_spectra_counted_without_inferring_names(tmp_path):
    """A malformed structure, polarity or ion form cannot vote for a hit."""
    source = tmp_path / "input.mgf"
    destination = tmp_path / "test.sqlite"
    records = [
        block(1),
        block(1),
        block(2, SMILES="N/A", INCHIAUX="N/A"),
        block(3, INCHIAUX="QIVBCDIJIAJPQS-SECBINFHSA-N"),
        block(4, CHARGE=2),
        block(5, ADDUCT="[M+H2O]+"),
        block(6, IONMODE="Negative"),
        block(7, FORMULA="C12H12"),
        block(8, PEPMASS=134.12),
        block(9, fragments="100 nan"),
        block(10, fragments="100 0"),
        block(11, MSLEVEL=1),
    ]
    source.write_text("".join(records), encoding="utf-8")
    report = gnps.build(source, destination)
    assert report["count"] == 1 and report["skipped"] == len(records) - 1
    assert report["reasons"]["duplicate"] == 1
    assert report["reasons"]["identity"] == 1
    assert report["reasons"]["precursor"] == 1


def test_incomplete_download_never_publishes_or_overwrites_existing_file(tmp_path):
    """Ensure a truncated download neither succeeds nor replaces an active index."""
    source = tmp_path / "input.mgf"
    destination = tmp_path / "fresh.sqlite"
    source.write_text(block(1) + "BEGIN IONS\nCHARGE=1\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Incomplete"):
        gnps.build(source, destination)
    assert not destination.exists()
    destination.write_bytes(b"existing library")
    with pytest.raises(ValueError):
        gnps.build(source, destination)
    assert destination.read_bytes() == b"existing library"
    with pytest.raises(ValueError):
        gnps.build(source, source)


def test_cancel_build_cleans_only_new_index(tmp_path):
    """A cancelled progress callback must roll back a partial staging build."""
    source = tmp_path / "input.mgf"
    destination = tmp_path / "index.sqlite"
    source.write_text(block(1), encoding="utf-8")

    def cancel(percent, message):
        if percent > 50:
            raise RuntimeError("cancelled")

    with pytest.raises(RuntimeError, match="cancelled"):
        gnps.build(source, destination, cancel)
    assert source.exists() and not destination.exists()
