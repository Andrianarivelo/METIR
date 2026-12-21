"""Exercise sample joins, job isolation, revision recovery and analysis scope."""

from copy import deepcopy
import json
from pathlib import Path
import sqlite3
import time

import pytest

from metir import io, metadata
from metir.workflow import Jobs, perform
from metir.workspace import Library


def test_sample_sheet_normalizes_only_unambiguous_names():
    """Conserve area keys, including suffix collisions and leading zeroes."""
    state = metadata.initialize(["F01_RPPOS.raw", "CQ-RPOS-08-B.mzML.gz"])
    assert state["samples"]["F01_RPPOS.raw"]["sample_id"] == "F01"
    qc = state["samples"]["CQ-RPOS-08-B.mzML.gz"]
    assert qc["sample_type"] == "QC" and qc["replicate"] == "8"
    assert qc["dilution"] == "1/3"
    two = metadata.initialize(["a.raw", "a.mzML"])
    assert two["samples"]["a.raw"]["sample_id"] == "a.raw"


def test_keyed_merge_preserves_order_gaps_and_unmatched_injections():
    """A sequence-only blank must not become an all-zero pseudo-sample."""
    original = metadata.initialize(["f01.raw", "f02.raw"])
    sheet = metadata.read_table("a.tsv", b"sample_id\tTreatment\nf02\tB\nf01\tA")
    merged = metadata.merge(
        **deepcopy(original), table=sheet, name="a", key="sample_id"
    )
    assert original["samples"]["f01.raw"].get("Treatment") is None
    assert merged["samples"]["f01.raw"]["Treatment"] == "A"
    seq = metadata.read_table("b.csv", b"ID;position\nf01;4\nblank;5\nf02;6")
    data = metadata.merge(
        merged["samples"], merged["sheet"], seq, "b", "ID", "position"
    )
    assert len(data["samples"]) == 2
    assert data["samples"]["f02.raw"]["injection_order"] == "6"
    assert data["info"]["extra"] == [{"ID": "blank", "position": "5"}]
    changed = metadata.read_table("c.tsv", b"sample\tTreatment\nf01\tnew\nf02\t")
    preview = metadata.merge(data["samples"], data["sheet"], changed, "c", "sample")
    assert preview["conflicts"] == [["f01", "Treatment", "A", "new"]]
    assert preview["samples"]["f02.raw"]["Treatment"] == "B"


def test_second_metadata_file_completes_only_unlinked_injections():
    """A later file fills the remaining injections and keeps earlier links."""
    names = [f"S{i}.raw" for i in range(1, 6)]
    state = metadata.initialize(names)
    first = metadata.read_table(
        "first.csv", b"sample,group,position\nS1,A,1\nS2,B,2\nS3,A,3"
    )
    one = metadata.merge(
        state["samples"], state["sheet"], first, "first.csv", "sample", "position"
    )
    assert one["info"]["linked"] == ["S1.raw", "S2.raw", "S3.raw"]
    before = deepcopy(one["samples"])
    # The second file also repeats S1 with different values: with keep, that
    # row is ignored and only S4 is filled. S1-S3 stay byte-identical.
    second = metadata.read_table(
        "second.csv", b"sample,group,position,diet\nS4,B,4,fat\nS1,C,9,lean"
    )
    two = metadata.merge(
        deepcopy(one["samples"]), deepcopy(one["sheet"]), second, "second.csv",
        "sample", "position", keep=True,
    )
    for k in ("S1.raw", "S2.raw", "S3.raw"):
        assert {c: v for c, v in two["samples"][k].items() if c != "diet"} == {
            c: v for c, v in before[k].items()
        }
        assert two["samples"][k]["diet"] == ""
    assert two["samples"]["S4.raw"]["group"] == "B"
    assert two["samples"]["S4.raw"]["injection_order"] == "4"
    assert two["samples"]["S4.raw"]["diet"] == "fat"
    assert two["conflicts"] == []
    assert two["info"]["kept"] == ["S1"]
    assert two["info"]["missing"] == ["S5"]
    # A third file only for injections already linked does nothing.
    again = metadata.read_table("third.csv", b"sample,group\nS2,Z")
    with pytest.raises(ValueError, match="already linked"):
        metadata.merge(
            deepcopy(two["samples"]), deepcopy(two["sheet"]), again, "third.csv",
            "sample", keep=True,
        )
    # Without keep, the earlier behaviour (conflicts to confirm) is unchanged.
    plain = metadata.merge(
        deepcopy(one["samples"]), deepcopy(one["sheet"]), second, "second.csv",
        "sample", "position",
    )
    assert ["S1", "group", "A", "C"] in plain["conflicts"]
    # Imports saved before links were recorded fall back to filled values.
    legacy = deepcopy(one["sheet"])
    del legacy["imports"][0]["linked"]
    assert metadata.linked(one["samples"], legacy) == {"S1.raw", "S2.raw", "S3.raw"}


@pytest.mark.parametrize(
    "data",
    [
        b"a,1\nb,1",
        b"a,0",
        b"a,-1",
        b"a,0.5",
        b"a,nan",
        b"a,",
        b"a,1\na,2",
        b"a,1\na.raw,2",
        b"unknown,4",
        b",2",
    ],
)
def test_bad_keys_or_injection_order_stop_the_join(data):
    table = metadata.read_table("seq.csv", b"id,n\n" + data)
    with pytest.raises(ValueError):
        metadata.merge(
            **metadata.initialize(["a.raw", "b.raw"]),
            table=table,
            name="seq.csv",
            key="id",
            order_field="n",
        )


def test_active_areas_omit_controls_preserve_originals_and_polarity():
    """ASCA+ must attach effects to original IDs while using retained areas."""
    project = io.project()
    path = Path(__file__).parents[1] / "examples"
    for kind, filename in (("mzmine", "areas.csv"), ("samples", "samples.csv")):
        io.add(project, "POS", kind, filename, (path / filename).read_bytes())
    for name in ("QC", "Blank", "Exclude"):
        project["samples"]["POS"][name] = {"sample_type": name}
        for f in project["features"].values():
            f["areas"][name] = 99
    backup = deepcopy(project["features"])
    features = list(project["features"].values())
    project["processing"] = {
        "POS": {
            "samples": list(project["samples"]["POS"]),
            "metrics": [
                {"id": f["id"], "retained": i != 0} for i, f in enumerate(features)
            ],
            "matrix": {f["id"]: [2 * x for x in f["areas"].values()] for f in features},
        }
    }
    inputs, samples = io.analysis_inputs(project, "POS")
    assert len(inputs) == 5 and len(samples) == 8
    assert inputs[0]["areas"]["S02"] == 2 * features[1]["areas"]["S02"]
    io.analyse(project, "POS", ["Diet", "Sex"], 19, "Unit variance")
    assert features[0]["effects"] == {} and "Diet" in features[1]["effects"]
    io.analyse(project, "POS", ["Diet", "Sex"], 19, "Unit variance")
    assert project["models"]["POS"][0]["term"] == "Diet"
    assert {k: f["areas"] for k, f in project["features"].items()} == {
        k: f["areas"] for k, f in backup.items()
    }
    for key in ("S01", "S02"):
        project["samples"]["POS"][key]["rat_id"] = "R01"
    with pytest.raises(ValueError, match="Repeated"):
        io.analysis_inputs(project, "POS")


def test_revision_roundtrip_edit_conflict_and_recovery(tmp_path):
    """A failed save rolls back and stale windows cannot overwrite revisions."""
    store = Library(tmp_path / "local.db")
    project = io.project("Trial A")
    f = io.feature(project, "POS", "012")
    blocks = {k: json.dumps(v) for k, v in project.items() if k != "features"}
    blocks["features/0"] = json.dumps({f["key"]: f})
    data = dict(title=project["title"], revision=0, label="Created", changes=blocks)
    first = store.request("save", data)
    assert store.request("open", first) == project
    data.update(first, changes={"title": json.dumps("Trial B")}, title="Trial B")
    second = store.request("save", data)
    assert Library(store.path).request("open", second)["title"] == "Trial B"
    assert store.request("open", first)["title"] == "Trial A"
    assert store.request("list", {})[0]["revision"] == 2
    assert len(store.request("history", first)) == 2
    with pytest.raises(ValueError, match="another window"):
        store.request("save", data)
    with pytest.raises(ValueError):
        store.request("save", dict(data, **second, changes={"title": "broken"}))
    assert store.request("open", second)["features"] == project["features"]
    with sqlite3.connect(store.path) as db:
        assert (
            db.execute("SELECT COUNT(*) FROM blocks").fetchone()[0]
            == len(set(blocks.values())) + 1
        )


def test_job_errors_and_tokens_are_isolated():
    """Results are returned once and a cancelled token cannot be reused."""
    jobs = Jobs()
    bad = dict(mode="POS", project=io.project(), task="processing")
    token = jobs.begin(bad)["token"]
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        result = jobs.poll(token)
        if result["done"]:
            break
        time.sleep(0.01)
    assert "aligned" in result["error"]
    with pytest.raises(ValueError, match="expired"):
        jobs.poll(token)
    token = jobs.begin(bad)["token"]
    jobs.cancel(token)
    with pytest.raises(ValueError, match="expired"):
        jobs.poll(token)
    with pytest.raises(ValueError, match="POS"):
        perform(dict(bad, mode="bad"), lambda *_: None)


def test_suggest_counts_matches_per_column_with_the_merge_rule():
    """The link dialog must show, before any join, what each column matches."""
    study = metadata.initialize(["CQ-RPOS-02-A.raw", "F01_RPPOS.mzML"])
    table = metadata.read_table(
        "m.csv",
        b"Sample_ID,RAW_Filename,Group\nF01,F01_RPPOS.mzML,Saline\nF02,,Saline",
    )
    hint = metadata.suggest(study["samples"], table)
    counts = {c["column"]: c["matched"] for c in hint["columns"]}
    # The stem rule lets F01 match F01_RPPOS.mzML, as merge() would.
    assert counts == {"Sample_ID": 1, "RAW_Filename": 1, "Group": 0}
    assert hint["injections"] == 2 and hint["best"] == "Sample_ID"
    assert hint["columns"][0]["examples"] == ["F01", "F02"]
    # A study holding only a QC run matches nothing, and the error names both sides.
    qc_only = metadata.initialize(["CQ-RPOS-02-A.raw"])
    assert metadata.suggest(qc_only["samples"], table)["best"] == ""
    with pytest.raises(ValueError, match="CQ-RPOS-02-A") as error:
        metadata.merge(**deepcopy(qc_only), table=table, name="m", key="Sample_ID")
    assert "F01, F02" in str(error.value)
