"""Verify the bundled reference and its evidence gates without network access."""

from collections import Counter
import gzip
import importlib.util
import json
from pathlib import Path

import pytest

from metir import rodent


# The source generator is intentionally absent from the installed application.
# Load it by path so pytest.exe and python -m pytest exercise the same file.
spec = importlib.util.spec_from_file_location(
    "build_rodent", Path(__file__).resolve().parents[1] / "tools/build_rodent.py"
)
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)

SPERMIDINE = "ATHGHQPFGPMSJY-UHFFFAOYSA-N"
TRYPTOPHAN = "QIVBCDIJIAJPQS-VIFPVBQESA-N"
ETHANOL = "LFQSCWFLJHTTHZ-UHFFFAOYSA-N"


def test_distinguish_matrices_and_proxy_observations():
    """Keep serum and plasma distinct even when studies share a full key."""
    hits = rodent.lookup(SPERMIDINE.lower())
    assert {(h["species"], h["matrix"], h["mapping"]) for h in hits} == {
        ("rat", "serum", "reported_key"),
        ("rat", "plasma", "accession_mass"),
        ("mouse", "plasma", "reported_key"),
    }
    assert all(
        h["source"] and h["basis"] and h["url"].startswith("https://") for h in hits
    )
    hits[0]["species"] = "invalid"
    assert rodent.lookup(SPERMIDINE)[0]["species"] == "rat"


def test_require_full_key_and_do_not_infer_other_species():
    """A mouse annotation does not imply a rat annotation."""
    (hit,) = rodent.lookup(TRYPTOPHAN)
    assert hit["species"] == "mouse" and hit["accession"] == "ST001154"
    for query in ("", None, "tryptophan", TRYPTOPHAN[:14], TRYPTOPHAN[:-1] + "O"):
        assert rodent.lookup(query) == []


def test_reproducible_coverage_and_no_duplicate_studies():
    records = rodent._index()["records"]
    assert len(records) == 899
    counts = Counter()
    for key in records:
        assert rodent.KEY.fullmatch(key)
        studies = [h["accession"] for h in rodent.lookup(key)]
        assert len(studies) == len(set(studies))
        counts.update(studies)
    assert counts == {"MTBLS13869": 371, "MTBLS12949": 88, "ST001154": 505}


def test_direct_annotation_must_agree_on_structure_and_measured_ion():
    """This synthetic ethanol check never becomes part of the index."""
    row = dict(
        inchi="InChI=" + ETHANOL,
        smiles="CCO",
        reliability="MSI:2",
        modifications="[M+H]+",
        chemical_formula="C2H6O",
        mass_to_charge="47.04914",
    )
    assert build._rat_entry(row, 1, None) == ETHANOL
    for field, value in {
        "inchi": "InChI=" + ETHANOL[:14],
        "smiles": "COC",
        "reliability": "MSI:3",
        "modifications": "[M+Na]+",
        "chemical_formula": "C3H6O",
        "mass_to_charge": "47.050",
    }.items():
        assert build._rat_entry({**row, field: value}, 1, None) is None


def test_mass_and_name_alone_cannot_create_a_proxy():
    row = dict(
        database_identifier="HMDB0000001",
        metabolite_identification="Ethanol",
        mass_to_charge="47.04914",
    )
    assert build._rat_entry(row, 1, {}) is None
    proxies = {"HMDB0000001": (ETHANOL, 46.041865)}
    assert build._rat_entry(row, 1, proxies) == ETHANOL
    assert build._rat_entry(row, -1, proxies) is None
    assert not build._positive([0, "", "NA", -2, "inf", "NaN", 1, 2])
    assert build._positive([1, 2, 3])


def test_proxy_rejects_multiple_keys_and_possible_stereoisomers(tmp_path, monkeypatch):
    """Mass agreement cannot distinguish isomers, even with an accession."""
    records = [
        dict(id="1", key=ETHANOL, smiles="CCO", mass=46.041865),
        dict(id="2", key="LCGLNKUTAGEVQW-UHFFFAOYSA-N", smiles="COC", mass=46.041865),
        dict(
            id="3",
            key=TRYPTOPHAN,
            smiles="N[C@@H](Cc1c[nH]c2ccccc12)C(=O)O",
            mass=204.089878,
        ),
    ]
    links = {"1": ["unique", "ambiguous"], "2": ["ambiguous"], "3": ["chiral"]}
    for filename, rows in (
        ("chebi.json.gz", dict(records=records)),
        ("chebi_hmdb.json.gz", dict(crossrefs=links)),
    ):
        with gzip.open(tmp_path / filename, "wt", encoding="utf-8") as file:
            json.dump(dict(release=258, **rows), file)
    monkeypatch.setattr(build, "DATA", tmp_path)
    assert build._accessions() == {"unique": (ETHANOL, 46.041865)}


def test_reject_modified_public_input_before_parsing(tmp_path):
    source = tmp_path / build.MOUSE
    source.write_bytes(b"changed")
    with pytest.raises(ValueError, match="Unexpected revision"):
        build._mouse(tmp_path)
