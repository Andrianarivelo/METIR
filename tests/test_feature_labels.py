"""Names are presentation metadata, never keys for scientific joins."""

import copy

import pytest

from metir import dual, pathways
from metir.demo import demo


@pytest.fixture(scope="module")
def project():
    return demo()


@pytest.mark.parametrize("method", ["auto", "manual"])
def test_pin_changes_pathway_and_ion_labels_only(project, method):
    p = copy.deepcopy(project)
    opts = {"kind": "panels", "factor": "Diet", "levels": ["Control", "Enriched"]}
    original = pathways.run(p, "POS", opts)
    f = p["features"]["POS/1042"]
    hit = pathways._candidate(f)
    pin = {
        "name": "Reviewed label",
        "inchikey": hit["inchikey"],
        "id": "test-17",
        "source": "Standards",
        "method": method,
        "score": 91,
    }
    f["reference"] = pin
    before = copy.deepcopy(f)
    updated = pathways.run(p, "POS", opts)
    assert updated["results"] == original["results"]
    member = next(m for m in updated["members"] if f["id"] in m["ids"])
    audit = next(m for m in updated["mapping"] if m["key"] == f["key"])
    assert member["name"] == audit["name"] == dual._ion(f)["name"] == pin["name"]
    assert audit["pin_method"] == method
    assert audit["pin_source"] == pin["source"]
    assert audit["pin_score"] == pin["score"]
    assert audit["pin_accession"] == pin["id"]
    assert f == before
    del f["reference"]
    assert pathways._label(f)["name"] == hit["name"]


def test_preview_never_joins_units_or_outranks_an_import(project):
    f = copy.deepcopy(project["features"]["POS/1042"])
    hit = pathways._candidate(f)
    f["matchPreview"] = {"name": "Lead", "inchikey": hit["inchikey"], "score": 70}
    assert pathways._label(f)["name"] == hit["name"]
    f["candidates"] = []
    assert pathways._label(f) == {"name": "? Lead", "preview_score": 70}
    assert pathways._identity(f, True) == (None, "No structure key")
    assert not dual._ion(f)["key"]
    assert not dual._ion(f)["code"]
    assert pathways._preferred_name([pathways._label(f), hit]) == hit["name"]
    f["reference"] = hit
    assert pathways._label(f)["pin_method"] == "manual"
    assert pathways._identity(f, False) == (None, "Pin disabled")
    assert pathways._identity(f, True) == ("C00078", "Pinned hypothesis")
    assert not dual._ion(f)["key"]


def test_disagreement_is_still_held_out(project):
    f = copy.deepcopy(project["features"]["POS/1042"])
    f["reference"] = {"name": "Different", "inchikey": "AAAAAAAAAAAAAA-BBBBBBBBBB-C"}
    assert pathways._label(f)["name"] == "Different"
    assert pathways._identity(f, True) == (None, "Candidate and pin disagree")
    assert dual._ion(f)["reason"] == "Pin disagrees"
    assert not dual._ion(f)["code"]
