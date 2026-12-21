"""Local synthetic HMDB fixtures. Accessions are placeholders, never lookups."""

from contextlib import closing
import csv
import io
import json
import sqlite3
from zipfile import ZIP_DEFLATED, ZipFile

import pytest

from metir import hmdb


ETHANOL = "LFQSCWFLJHTTHZ-UHFFFAOYSA-N"
ETHER = "LCGLNKUTAGEVQW-UHFFFAOYSA-N"
MASS = 46.041864812
HEADER = (
    "HMDB ID",
    "name",
    "InChIKey",
    "formula",
    "monoisotopic_molecular_weight",
    "SMILES",
    "biofluid_locations",
    "evidence",
)
ENTRY = (
    "HMDB0000001",
    "Ethanol, synthetic",
    ETHANOL,
    "C2H6O",
    MASS,
    "CCO",
    "Blood|Urine;blood",
    "Reported",
)
XML = f"""<?xml version="1.0" encoding="UTF-8"?>
<hmdb xmlns="urn:synthetic">
  <metabolite>
    <accession>HMDB0000001</accession>
    <secondary_accessions><accession>HMDB9999999</accession></secondary_accessions>
    <name>Synthetic &amp; isolated</name>
    <chemical_formula>C2H6O</chemical_formula>
    <monisotopic_molecular_weight>{MASS}</monisotopic_molecular_weight>
    <average_molecular_weight>46.069</average_molecular_weight>
    <smiles>CCO</smiles><inchikey>InChIKey={ETHANOL}</inchikey>
    <status>Predicted</status>
    <biological_properties>
      <biofluid_locations>
        <biofluid>Blood</biofluid><biofluid>Urine</biofluid><biofluid>blood</biofluid>
      </biofluid_locations>
      <pathways><pathway><name>Irrelevant pathway</name></pathway></pathways>
    </biological_properties>
    <references><reference><biofluid>Ignore me</biofluid></reference></references>
  </metabolite>
  <metabolite>
    <accession>HMDB0000002</accession>
    <name>Isomer</name>
    <monoisotopic_molecular_weight>{MASS}</monoisotopic_molecular_weight>
    <chemical_formula>C2H6O</chemical_formula>
    <inchikey>{ETHER}</inchikey>
  </metabolite>
</hmdb>""".encode()


def table(rows, header=HEADER, encoding="utf-8-sig", delimiter=","):
    """Make a quoted delimited stream without consulting a real reference library."""
    data = io.StringIO(newline="")
    writer = csv.writer(data, delimiter=delimiter)
    writer.writerow(header)
    writer.writerows(rows)
    return data.getvalue().encode(encoding)


def test_offline_chebi_links_are_accessions_only():
    """Public release 258 links include ambiguous terms and no specimen claims."""
    assert hmdb.crossrefs("CHEBI:16828") == ["HMDB0000929"]
    links = hmdb.crossrefs("15441")
    assert links == ["HMDB0001188", "HMDB0059621"]
    links.clear()
    assert len(hmdb.crossrefs("15441")) == 2
    # CHEBI:42682 has a MetaCyc xref that looks like an HMDB accession.
    assert hmdb.crossrefs("42682") == []
    assert hmdb.crossrefs("tryptophan") == []


@pytest.mark.parametrize("archive", [False, True])
def test_stream_xml_and_zip_namespace_paths_and_key_search(
    tmp_path, monkeypatch, archive
):
    """Keep distinct isomers and biofluid mentions without claiming a detection."""
    src, dst = tmp_path / "source", tmp_path / "index.sqlite"
    if archive:
        with ZipFile(src, "w", compression=ZIP_DEFLATED) as z:
            z.writestr("records/metabolites.xml", XML)
            z.writestr("README", "Ignored")
    else:
        src.write_bytes(XML)
    original = src.read_bytes()
    monkeypatch.setattr(hmdb, "CHUNK", 13)
    progress = []
    info = hmdb.build(src, dst, lambda p, _msg: progress.append(p))
    assert progress == sorted(progress) and progress[-1] == 100
    assert src.read_bytes() == original and not (tmp_path / "records").exists()
    assert info["format"] == ("XML.zip" if archive else "XML")
    assert info["count"] == info["structures"] == 2 and info["locations"] == 1
    with closing(sqlite3.connect(dst)) as db:
        indexes = {i[1] for i in db.execute("PRAGMA index_list(metabolites)")}
        assert {"metabolites_mass", "metabolites_key"} <= indexes
        first, second = hmdb.matches(db, MASS, MASS)
        assert first["source"] == "HMDB" and first["id"] == "HMDB0000001"
        assert first["name"] == "Synthetic & isolated"
        assert first["key"] == ETHANOL and first["smiles"] == "CCO"
        assert first["locations"] == ["Blood", "Urine"]
        assert first["evidence"] == "Predicted"
        assert second["key"] == ETHER and second["smiles"] == ""
        assert second["locations"] == [] and second["evidence"] == ""
        assert hmdb.lookup_key(db, ETHANOL.lower()) == [first]
        assert hmdb.lookup_key(db, ETHER.split("-")[0]) == []
        assert hmdb.matches(db, MASS + 0.0001, MASS + 0.1) == []
        json.dumps((info, first, second), allow_nan=False)


@pytest.mark.parametrize(
    ("encoding", "delimiter"), [("utf-16", "\t"), ("utf-8-sig", ","), ("utf-8", ";")]
)
def test_tables_derive_identity_only_from_structure_and_keep_distinct_ids(
    tmp_path, encoding, delimiter
):
    src, dst = tmp_path / "source", tmp_path / "index.sqlite"
    rows = [
        ENTRY,
        ("HMDB00003", "Métabolite\nA", "", "", "46,041865", "CCO", "Serum", ""),
        ("HMDB00004", "Key only", ETHER, "C2H6O", MASS, "", "", ""),
    ]
    src.write_bytes(table(rows, encoding=encoding, delimiter=delimiter))
    info = hmdb.build(src, dst, lambda *_: None)
    assert info["count"] == 3 and info["structures"] == 2 and info["locations"] == 2
    with closing(sqlite3.connect(dst)) as db:
        first, second = hmdb.lookup_key(db, ETHANOL)
        assert first["name"] == ENTRY[1] and first["evidence"] == "Reported"
        assert first["locations"] == ["Blood", "Urine"]
        assert second["name"] == "Métabolite A"
        assert second["formula"] == "C2H6O" and second["mass"] == 46.041865
        assert second["locations"] == ["Serum"]


def test_skip_disagreements_and_report_each_reason(tmp_path):
    """Reject inconsistent identities, missing structure and invalid measurements."""
    rows = [ENTRY, ENTRY]
    for i, changes in enumerate(
        [
            {"HMDB ID": "unrecognized"},
            {"InChIKey": "", "SMILES": ""},
            {"InChIKey": ETHER},
            {"SMILES": "[Na+]"},
            {"SMILES": "C.C"},
            {"SMILES": "", "formula": "Unknown"},
            {"SMILES": "", "formula": "C2H6O+"},
            {"SMILES": "", "formula": "C2H4O"},
            {"formula": "C2H4O"},
            {"monoisotopic_molecular_weight": 30},
            {"monoisotopic_molecular_weight": "NaN"},
            {"monoisotopic_molecular_weight": "Inf"},
        ],
        start=2,
    ):
        record = dict(zip(HEADER, ENTRY))
        record["HMDB ID"] = f"HMDB{i:07}"
        record.update(changes)
        rows.append(tuple(record.values()))
    src, dst = tmp_path / "source", tmp_path / "index.sqlite"
    src.write_bytes(table(rows))
    info = hmdb.build(src, dst)
    assert info["count"] == 1 and info["skipped"] == len(rows) - 1
    assert info["reasons"] == {
        "duplicate": 1,
        "accession": 1,
        "identity": 2,
        "structure": 2,
        "formula": 3,
        "mass": 4,
    }


@pytest.mark.parametrize(
    "source",
    [
        b"<!DOCTYPE hmdb [<!ENTITY x 'test'>]><hmdb>&x;</hmdb>",
        XML[:-9],
        b"<records/>",
        table([ENTRY], header=(*HEADER[:4], "average_molecular_weight", *HEADER[5:])),
        table([ENTRY], header=(*HEADER, "chemical_formula")),
        table([ENTRY, ENTRY[:2]]),
    ],
)
def test_reject_unsafe_or_malformed_input_and_remove_partial_index(tmp_path, source):
    src, dst = tmp_path / "source", tmp_path / "index.sqlite"
    src.write_bytes(source)
    with pytest.raises(ValueError):
        hmdb.build(src, dst)
    assert src.read_bytes() == source and not dst.exists()


def test_archive_restrictions_and_source_ownership(tmp_path, monkeypatch):
    src, dst = tmp_path / "source", tmp_path / "index.sqlite"
    with ZipFile(src, "w", compression=ZIP_DEFLATED) as z:
        z.writestr("metabolites.xml", XML)
        z.writestr("other.xml", XML)
    with pytest.raises(ValueError, match="one HMDB"):
        hmdb.build(src, dst)
    with ZipFile(src, "w", compression=ZIP_DEFLATED) as z:
        z.writestr("metabolites.xml", XML)
    monkeypatch.setattr(hmdb, "MAX_EXPANDED", len(XML) - 1)
    with pytest.raises(ValueError, match="expanded size"):
        hmdb.build(src, dst)
    assert not dst.exists()
    raw = src.read_bytes()
    with pytest.raises(ValueError):
        hmdb.build(src, src)
    assert src.read_bytes() == raw
    dst.write_bytes(b"old index")
    with pytest.raises(ValueError, match="fresh destination"):
        hmdb.build(src, dst)
    assert dst.read_bytes() == b"old index"


def test_cancel_before_publication_and_refuse_silent_truncation(tmp_path, monkeypatch):
    src, dst = tmp_path / "source", tmp_path / "index.sqlite"
    src.write_bytes(XML)

    def cancel(percent, _message):
        if percent >= 91:
            raise RuntimeError("cancelled")

    with pytest.raises(RuntimeError, match="cancelled"):
        hmdb.build(src, dst, cancel)
    assert not dst.exists()
    dst.touch()
    with pytest.raises(RuntimeError, match="cancelled"):
        hmdb.build(src, dst, cancel)
    assert dst.read_bytes() == b""
    hmdb.build(src, dst)
    monkeypatch.setattr(hmdb, "MAX_MATCHES", 1)
    with (
        closing(sqlite3.connect(dst)) as db,
        pytest.raises(ValueError, match="Too many"),
    ):
        hmdb.matches(db, MASS, MASS)
