"""Check LMSD import boundaries with an independently generated palmitic acid molfile."""

from contextlib import closing
import sqlite3
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from rdkit import Chem

from metir import lipidmaps

SMILES = "CCCCCCCCCCCCCCCC(=O)O"
KEY = "IPCSVZSSVZVIGE-UHFFFAOYSA-N"


def record(**change):
    """Create one annotated SDF record with test-specific metadata mutations."""
    tags = dict(
        LM_ID="LMFA01010001",
        COMMON_NAME="Palmitic acid",
        ABBREVIATION="FA 16:0",
        CATEGORY="Fatty Acyls",
        SUB_CLASS="Straight chain fatty acids",
        EXACT_MASS="256.24023",
        FORMULA="C16H32O2",
        INCHI_KEY=KEY,
        SMILES=SMILES,
        KEGG_ID="C00249",
    )
    tags.update(change)
    molfile = Chem.MolToMolBlock(Chem.MolFromSmiles(SMILES))
    return (
        molfile
        + "".join(f"> <{tag}>\n{value}\n\n" for tag, value in tags.items())
        + "$$$$\n"
    ).encode()


@pytest.mark.parametrize("archive", [True, False])
def test_structure_import_and_window(tmp_path, archive, monkeypatch):
    """The importer handles CRLF and chunk boundaries without extracting files."""
    source = tmp_path / "source"
    destination = tmp_path / "index"
    monkeypatch.setattr(lipidmaps, "CHUNK", 127)
    data = (
        record() + record() + record(LM_ID="LMPR0102010001", COMMON_NAME="-")
    ).replace(b"\n", b"\r\n")
    if archive:
        with ZipFile(source, "w", ZIP_DEFLATED) as z:
            z.writestr("LMSD_sdf/LMSD.sdf", data)
    else:
        source.write_bytes(data)
    ticks = []
    info = lipidmaps.build(source, destination, lambda p, _msg: ticks.append(p))
    assert ticks == sorted(ticks) and ticks[-1] == 100
    assert info["count"] == 2 and info["structures"] == 1
    assert info["reasons"] == {"duplicate": 1}
    with closing(sqlite3.connect(destination)) as db:
        rows = lipidmaps.matches(db, 256.24, 256.241)
        first, second = rows
        assert first["source"] == "LIPID MAPS" and first["id"] == "LMFA01010001"
        assert first["key"] == KEY and first["formula"] == "C16H32O2"
        assert first["name"] == "Palmitic acid" and first["kegg"] == "C00249"
        assert first["parents"] == ["Straight chain fatty acids", "Fatty Acyls"]
        assert first["aliases"] == ["FA 16:0"] and second["name"] == "FA 16:0"
        assert lipidmaps.matches(db, first["mass"], first["mass"]) == rows
        assert not lipidmaps.matches(db, 257, 258)


def test_non_hill_formula_order_is_checked_and_normalized():
    """Alternative element order is valid only when all tokens are present."""
    alternate = lipidmaps._entry(record(FORMULA="C16O2H32"))
    assert alternate[4] == "C16H32O2"
    assert lipidmaps._entry(record(FORMULA="C16O2H32?")) == "formula"


def test_ambiguous_or_generic_structures_never_returned(tmp_path):
    """A missing structure, salt, placeholder, wrong key or formula earns no match."""
    source = tmp_path / "source"
    destination = tmp_path / "index"
    data = [
        record(),
        record(LM_ID="not-an-id"),
        record(SMILES="*"),
        record(SMILES="CC.[Na+]"),
        record(SMILES="C[N+](C)(C)C"),
        record(SMILES="-"),
        record(FORMULA="C16H30O2"),
        record(EXACT_MASS="256.4"),
        record(INCHI_KEY="HVYWMOMLDIMFJA-DPAQBDIFSA-N"),
        record(EXACT_MASS="nan"),
    ]
    source.write_bytes(b"".join(data))
    info = lipidmaps.build(source, destination)
    assert info["count"] == 1 and info["skipped"] == 9
    assert info["reasons"] == {
        "accession": 1,
        "structure": 4,
        "formula": 1,
        "mass": 2,
        "key": 1,
    }


def test_truncated_ambiguous_and_cancelled_imports_remove_staging_only(tmp_path):
    """Broken inputs never publish a partial library or modify a prior file."""
    source = tmp_path / "source"
    destination = tmp_path / "index"
    source.write_bytes(record() + record()[:-6])
    with pytest.raises(ValueError, match="Incomplete"):
        lipidmaps.build(source, destination)
    assert not destination.exists()
    with ZipFile(source, "w") as archive:
        for i in range(2):
            archive.writestr(f"{i}.sdf", record())
    with pytest.raises(ValueError, match="exactly one"):
        lipidmaps.build(source, destination)
    assert not destination.exists()

    def cancel(*args):
        raise InterruptedError("cancel")

    source.write_bytes(record())
    with pytest.raises(InterruptedError):
        lipidmaps.build(source, destination, cancel)
    assert not destination.exists()
    destination.write_bytes(b"prior index")
    with pytest.raises(FileExistsError):
        lipidmaps.build(source, destination)
    assert destination.read_bytes() == b"prior index"
