"""Synthetic identity and spectrum cases for authorized local METLIN imports."""

from contextlib import closing
from io import BytesIO
import json
import sqlite3

import pytest

from metir import catalogs, metlin

KEY = "RYYVLZVUVIJVGH-UHFFFAOYSA-N"
SMILES = "Cn1c(=O)c2c(ncn2C)n(C)c1=O"
MASS = 194.08037556
FORM = "[M+H]+"
PRECURSOR = MASS + 1.007276467


def spectrum(kind="MSP", **overrides):
    """Render one synthetic caffeine spectrum in either upload layout."""
    fields = dict(
        Name="Caffeine",
        METLIN_ID="123",
        SpectrumID="test-1",
        SMILES=SMILES,
        InChIKey=KEY,
        Formula="C8H10N4O2",
        Precursor_type=FORM,
        Ion_mode="Positive",
        Charge="1+",
    )
    fields.update(
        dict(Num_Peaks=3, PrecursorMZ=PRECURSOR)
        if kind == "MSP"
        else dict(PEPMASS=f"{PRECURSOR} 20")
    )
    fields.update(overrides)
    sep = ": " if kind == "MSP" else "="
    text = (
        "\n".join(f"{k}{sep}{v}" for k, v in fields.items())
        + "\n58.1 3\n100 9\n149.99 2\n"
    )
    return text if kind == "MSP" else "BEGIN IONS\n" + text + "END IONS\n"


def install(tmp_path, text):
    """Exercise extensionless uploads and verify the source is unchanged."""
    source = tmp_path / "source"
    db = tmp_path / "index.sqlite3"
    source.write_text(text, encoding="utf-8-sig")
    ticks = []
    summary = metlin.build(source, db, lambda n, label: ticks.append(n))
    assert ticks == sorted(ticks) and ticks[-1] == 100
    assert source.read_text(encoding="utf-8-sig") == text
    json.dumps(summary, allow_nan=False)
    return summary, db


@pytest.mark.parametrize("delimiter", [",", "\t", ";"])
def test_structure_table(tmp_path, delimiter):
    """A neutral entry applies to both modes but can never supply an MS² hit."""
    data = f"""METLIN ID,Name,SMILES,InChIKey,Formula,Exact Mass,Chemical Class
1,Caffeine,{SMILES},{KEY},C8H10N4O2,{MASS},Xanthines
2,Bad formula,{SMILES},{KEY},C7H10N4O2,{MASS},
3,Salt,CC.[Na+],,,,
4,Partial key,,{KEY[:14]},C8H10N4O2,{MASS},
5,Bad mass,{SMILES},,,NaN,
6,Water,,XLYOFNOQVPJJNP-UHFFFAOYSA-N,H2O,18.010565,
"""
    result, file = install(tmp_path, data.replace(",", delimiter))
    assert result["count"] == result["structures"] == 2
    assert result["skipped"] == 4 and result["spectra"] == result["experimental"] == 0
    with closing(sqlite3.connect(file)) as db:
        refs = metlin.matches(db, 194, 195, "POS", FORM)
        assert len(refs) == 1
        ref = refs[0]
        assert ref["key"] == KEY and ref["id"] == "1"
        assert ref["source"] == "METLIN" and ref["parents"] == ["Xanthines"]
        assert ref["mass"] == pytest.approx(MASS)
        assert metlin.matches(db, 194, 195, "NEG", "[M-H]-") == refs
        assert metlin.matches(db, 194, 195, "POS", "[M+Na]+") == refs
        assert metlin.matches(db, 18, 19, "POS", FORM)[0]["formula"] == "H2O"
        assert not list(metlin.spectra(db, KEY, "POS", FORM))


@pytest.mark.parametrize("kind", ["MGF", "MSP"])
def test_provenance_per_reference(tmp_path, kind):
    """Only explicit experimental labels count, preserving all energy variants."""
    entries = [
        spectrum(kind),
        spectrum(kind, SpectrumID="test-2", SpectrumType="experimental"),
        spectrum(kind, SpectrumID="test-3", SpectrumType="Predicted"),
        spectrum(
            kind, SpectrumID="test-4", SpectrumType="measured", Comment="In silico"
        ),
        spectrum(
            kind, SpectrumID="test-5", SpectrumType="experimental", Predicted="yes"
        ),
        spectrum(kind, SpectrumID="test-6", SpectrumType="measured"),
        spectrum(kind, InChIKey="A" + KEY[1:]),
        spectrum(kind, Ion_mode="negative"),
        spectrum(kind, Charge="2+"),
        spectrum(kind, Precursor_type="[M+Na]+"),
        spectrum(kind, MSLEVEL=1),
        spectrum(kind, Formula="C7H10N4O2"),
    ]
    info, file = install(tmp_path, "".join(entries))
    assert info["format"] == kind
    assert info["skipped"] == 6 and info["structures"] == 1
    assert info["spectra"] == info["count"] == 6
    assert info["experimental"] == 2
    with closing(sqlite3.connect(file)) as db:
        refs = metlin.matches(db, 194, 195, "POS", FORM)
        assert len(refs) == 1 and refs[0]["id"] == "123"
        assert not metlin.matches(db, 194, 195, "NEG", "[M-H]-")
        assert not metlin.matches(db, 194, 195, "POS", "[M+Na]+")
        assert not list(metlin.spectra(db, KEY, "POS", "[M+Na]+"))
        assert not list(metlin.spectra(db, KEY[:14], "POS", FORM))
        rows = list(metlin.spectra(db, KEY, "POS", FORM))
        assert len(rows) == 6
        assert {k for k, _, _, explicit in rows if explicit} == {"test-2", "test-6"}
        assert rows[0][1] == pytest.approx(PRECURSOR)
        assert rows[0][2] == [(58.1, 3), (100, 9), (149.99, 2)]


@pytest.mark.parametrize(
    "invalid",
    [
        "Name: Test\nNum Peaks: 1\n",
        spectrum("MGF") + "BEGIN IONS\n",
        spectrum("MGF", PEPMASS="inf"),
        spectrum("MGF", SMILES="*"),
        spectrum("MSP", Num_Peaks=4),
        "METLIN_ID,Name\n123,compound\n",
        "METLIN_ID,Name,Formula,InChIKey\n123,compound,NaN,UNKNOWN\n",
    ],
)
def test_bad_exports_do_not_publish(tmp_path, invalid):
    source, dest = tmp_path / "src", tmp_path / "new"
    source.write_text(invalid, encoding="utf-8")
    with pytest.raises(ValueError):
        metlin.build(source, dest)
    assert not dest.exists()
    assert source.read_text(encoding="utf-8") == invalid


def test_cancel_keeps_existing_database(tmp_path):
    source, dest = tmp_path / "src", tmp_path / "destination"
    source.write_text(spectrum(), encoding="utf-8")

    def stop(n, label):
        raise InterruptedError("cancelled")

    with pytest.raises(InterruptedError):
        metlin.build(source, dest, stop)
    assert not dest.exists()
    dest.write_bytes(b"existing")
    with pytest.raises(ValueError):
        metlin.build(source, dest)
    assert dest.read_bytes() == b"existing"


def test_catalog_isolated_and_negative_mode(tmp_path):
    """A failed replacement leaves the prior local record searchable."""
    catalog = catalogs.Catalog(tmp_path)

    def install_bytes(raw):
        token = catalog.upload(BytesIO(raw), len(raw))["token"]
        return catalog.install(dict(source="metlin", token=token, filename="test.msp"))

    raw = spectrum(
        PrecursorMZ=MASS - 1.007276467,
        Precursor_type="[M-H]-",
        Ion_mode="negative",
        Charge="1-",
        Origin="experimental",
        IsPredicted="yes",
    ).encode()
    report = install_bytes(raw)
    assert report["spectra"] == 1 and not report["experimental"]
    with pytest.raises(ValueError):
        install_bytes(b"BEGIN IONS\n")
    with catalog.open({"metlin": True}) as active:
        db, published = active["metlin"]
        assert published["sha256"] == report["sha256"]
        assert not metlin.matches(db, 194, 195, "POS", FORM)
        assert metlin.matches(db, 194, 195, "NEG", "[M-H]-")[0]["key"] == KEY
        assert len(list(metlin.spectra(db, KEY, "NEG", "[M-H]-"))) == 1
    with catalog.open({"metlin": False}) as active:
        assert "metlin" not in active
