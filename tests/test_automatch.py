"""Exercise ranking, source provenance and decision boundaries on synthetic ions."""

from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json
from unittest.mock import Mock

import pytest

from metir import automatch, catalogs, io, reference

CAFFEINE = "RYYVLZVUVIJVGH-UHFFFAOYSA-N"
TRP = "QIVBCDIJIAJPQS-VIFPVBQESA-N"
MASS = 194.08037556
MZ = MASS + reference.ADDUCTS["POS"]["[M+H]+"]
HMDB = f"""<hmdb xmlns="http://www.hmdb.ca">
  <metabolite><accession>HMDB0001847</accession><name>Test entry</name>
  <chemical_formula>C8H10N4O2</chemical_formula>
  <monisotopic_molecular_weight>{MASS}</monisotopic_molecular_weight>
  <inchikey>{CAFFEINE}</inchikey>
  <biological_properties><biospecimen_locations><biospecimen>Blood</biospecimen>
  </biospecimen_locations></biological_properties></metabolite>
</hmdb>""".encode()
STANDARD = "chebi_id,rt_min,authentic,method\n27732,4.2,yes,LC1\n"


def study():
    """One caffeine ion with synthetic intensities and one negative ion."""
    data = io.project()
    io.feature(data, "POS", "A").update(mz=MZ, rt=4.2)
    io.feature(data, "NEG", "A").update(mz=MASS - 1.007276467, rt=4.2)
    return data


def scan(project, catalog=None, **options):
    """Pin the polarity and ion form to isolate database/score differences."""
    opts = dict(adducts=["[M+H]+"], rodents=False)
    opts.update(options)
    return automatch.match(project, "POS", opts, catalog=catalog)


def leader(result, key=CAFFEINE):
    """Locate the specific structure even when it is an alternative."""
    return next(row for row in result["rows"] if row["ref"] == key)


def test_combined_structure_score_and_immutable_study():
    project = study()
    io.add(
        project,
        "POS",
        "spectral",
        "gnps.tsv",
        (
            "feature_id\tSpectrumID\tMQScore\tMatchedPeaks\tCompound_Name\tInChIKey\tadduct\n"
            f"A\tCCMSLIB00000000001\t0.97\t7\tcaffeine\t{CAFFEINE}\t[M+H]+\n"
        ).encode(),
    )
    before = deepcopy(project)
    result = scan(project, standards=STANDARD)
    assert project == before
    assert result["scanned"] == result["matched"] == 1
    assert result["rows"][0]["ref"] == CAFFEINE
    best = leader(result)
    assert best["eligible"] and best["score"] >= 90
    assert best["evidence"]["ms2"]["accession"] == "CCMSLIB00000000001"
    assert best["evidence"]["ms2"]["matchedPeaks"] == 7
    assert (
        result["library"]["files"]["standards"] == sha256(STANDARD.encode()).hexdigest()
    )
    assert "standards" not in result["settings"]
    json.dumps(result, allow_nan=False)
    assert not leader(scan(project, standards=STANDARD, requireQC=True))["eligible"]
    assert not leader(scan(project, standards=STANDARD, ms2=False))["eligible"]
    assert not leader(scan(project, standards=STANDARD.replace("4.2", "8.2")))[
        "eligible"
    ]
    project["features"]["POS/A"]["status"] = "Hold"
    assert not leader(scan(project, standards=STANDARD))["eligible"]


def test_crossrefs_do_not_break_stereo_ties_or_establish_identity():
    project = study()
    project["features"]["POS/A"].update(
        mz=205.09715409,
        candidates=[dict(inchikey=TRP, confidence=1, rank=1)],
        spectra=[dict(key=TRP, cosine=1, matchedPeaks=8)],
    )
    result = scan(project, minScore=50, margin=1)
    best = leader(result, TRP)
    assert best["rank"] == 1 and not best["eligible"] and not best["preview"]
    assert "connectivity" in best["reason"]
    assert (
        best["evidence"]["sirius"]["points"] + best["evidence"]["ms2"]["points"] == 44
    )
    assert best["evidence"]["human"]["points"] == 2
    assert "HMDB0000929" in result["refs"][TRP]["hmdb"]
    assert leader(scan(project, hmdb=False), TRP)["evidence"]["human"]["points"] == 0


def test_human_evidence_weight_in_a_rat_study(tmp_path):
    catalog = catalogs.Catalog(tmp_path)
    info = catalog.install(
        dict(
            source="hmdb",
            filename="test.xml",
            **catalog.upload(BytesIO(HMDB), len(HMDB)),
        )
    )
    assert info["locations"] == 1
    project = study()
    result = scan(project, catalog, species="Rat", matrix="plasma", hmdbWeight=8)
    best = leader(result)
    assert sum(r["ref"] == CAFFEINE for r in result["rows"]) == 1
    assert (
        best["sources"]["HMDB"] == "HMDB0001847" and best["sources"]["ChEBI"] == "27732"
    )
    assert "Blood" in best["evidence"]["human"]["detail"]
    assert best["evidence"]["human"]["points"] == 8 and not best["eligible"]
    off = leader(scan(project, catalog, hmdbWeight=0))
    assert off["score"] == pytest.approx(best["score"] - 8)
    only = scan(project, catalog, chebi=False)
    assert only["refs"][CAFFEINE]["source"] == "HMDB" and only["matched"] == 1


@pytest.mark.parametrize("species", ["Rat", "Mouse"])
def test_hmdb_only_candidate_in_rodent_plasma(tmp_path, monkeypatch, species):
    """Mass lookup and human credit are independent of any rodent record."""
    catalog = catalogs.Catalog(tmp_path)
    catalog.install(
        dict(
            source="hmdb",
            filename="test.xml",
            **catalog.upload(BytesIO(HMDB), len(HMDB)),
        )
    )
    # Keep both switches enabled while simulating empty alternative sources.
    monkeypatch.setattr(automatch.rodent, "lookup", lambda key: [])
    monkeypatch.setattr(reference, "_index", lambda: ([], [], {}, "test"))
    project = study()
    settings = dict(species=species, matrix="plasma", rodents=True)
    result = scan(project, catalog, **settings)
    (hit,) = result["rows"]
    assert result["hmdbMatched"] == 1
    assert hit["ref"] == CAFFEINE and hit["sources"] == {"HMDB": "HMDB0001847"}
    assert hit["evidence"]["rodent"]["status"] == "missing"
    assert hit["evidence"]["human"]["points"] == 4
    assert not hit["eligible"]
    # Zero bonus preserves mass retrieval. Turning HMDB off removes its hits.
    unweighted = leader(scan(project, catalog, hmdbWeight=0, **settings))
    assert unweighted["score"] == pytest.approx(hit["score"] - 4)
    assert scan(project, catalog, hmdb=False, **settings)["rows"] == []


def test_asca_restricts_search_without_losing_partners_or_leaking_polarities():
    data = study()
    other = io.feature(data, "POS", "B")
    other.update(mz=MASS + 22.989218, rt=4.2)
    for f, q in zip((data["features"]["POS/A"], other), (0.01, 0.3)):
        f.update(
            effects={"diet": dict(source="table", q=q)},
            areas={str(i): i for i in range(1, 10)},
        )
    result = scan(data, term="diet", alpha=0.05)
    assert result["screen"]["keys"] == ["POS/A"]
    assert {r["key"] for r in result["rows"]} == {"POS/A"}
    assert leader(result)["evidence"]["adduct"]["status"] == "support"
    none = scan(data, term="diet", alpha=0.001)
    assert none["scanned"] == 0 and none["rows"] == []
    with pytest.raises(ValueError, match="feature q"):
        scan(data, term="unknown")


def test_dimer_negative_and_formula_prediction():
    data = study()
    data["features"]["POS/A"]["mz"] = 2 * MASS + 1.007276467
    assert abs(leader(scan(data, adducts=["[2M+H]+"]))["ppm"]) < 1e-4
    neg = automatch.match(data, "NEG", dict(adducts=["[M-H]-"], rodents=False))
    assert leader(neg)["key"] == "NEG/A"
    out = automatch.predict(data, "NEG", dict(key="NEG/A", adducts=["[M-H]-"]))
    assert any(r["formula"] == "C8H10N4O2" and r["dbe"] == 6 for r in out["rows"])
    json.dumps(out, allow_nan=False)


def test_rodent_weight_counts_one_source_and_downweights_proxies():
    """Direct evidence in the stated matrix gets the full configured weight."""
    from metir import rodent

    record = dict(rodent=rodent.lookup("ATHGHQPFGPMSJY-UHFFFAOYSA-N"))
    assert len(record["rodent"]) == 3

    def credit(species, matrix):
        opts = automatch._options(dict(species=species, matrix=matrix))
        return automatch._context(record, opts)[1]["strength"]

    assert credit("Mouse", "plasma") == 1
    assert credit("Rat", "serum") == 1
    assert credit("Human", "plasma") == 0.5
    # In rat plasma the direct serum hit outweighs an indirect plasma proxy.
    assert credit("Rat", "plasma") == 0.75
    record["rodent"] = [
        hit for hit in record["rodent"] if hit["mapping"] == "accession_mass"
    ]
    assert credit("Rat", "rat plasma") == 0.5


def test_accelerated_scoring_and_pooled_evidence_preserve_alternatives():
    """An empty independent input must not change any ranking or evidence."""
    data = study()
    for i in range(215):
        io.feature(data, "POS", "big" + str(i)).update(mz=205.09715409, rt=2.1)
    pooled = scan(data, rodents=True)
    assert any("evidenceOf" in r for r in pooled["rows"])
    # A linked but unrelated standard turns off fast-path reuse.
    check = scan(data, rodents=True, standards=STANDARD)

    def records(result):
        return [r for r in result["rows"] if r["key"].startswith("POS/big")]

    for left, right in zip(records(pooled), records(check), strict=True):
        for field in ("key", "ref", "adduct", "rank", "score", "reason", "eligible"):
            assert left[field] == right[field]
        a = left if "evidence" in left else pooled["rows"][left["evidenceOf"]]
        b = right if "evidence" in right else check["rows"][right["evidenceOf"]]
        assert a["key"] == b["key"] == left["key"]
        assert a["evidence"] == b["evidence"]


def test_shortlist_preserves_pinned_rank_and_complete_decision(monkeypatch):
    """Trimming happens after tie checks and cannot change a feature's grade."""
    from metir import match_batches

    data = study()
    data["features"]["POS/A"].update(mz=205.09715409)
    full = scan(data)
    pinned = full["rows"][-1]
    data["features"]["POS/A"]["reference"] = dict(
        inchikey=pinned["ref"], adduct=pinned["adduct"]
    )
    monkeypatch.setattr(match_batches, "REVIEW_TARGET", 2)
    compact = scan(data)
    assert len(compact["rows"]) < len(full["rows"])
    assert compact["ranking"]["evaluated"] == len(full["rows"])
    assert compact["rows"][0] == full["rows"][0]
    assert compact["rows"][-1] == pinned
    assert set(compact["refs"]) == {row["ref"] for row in compact["rows"]}
    assert compact["ranking"]["sourceCounts"] == full["ranking"]["sourceCounts"]


@pytest.mark.parametrize(
    "settings",
    [
        dict(minScore=10),
        dict(margin=0),
        dict(alpha=0),
        dict(ppm=100),
        dict(adducts=[]),
        dict(hmdbWeight=12),
        dict(ms2="false"),
    ],
)
def test_bad_options_cannot_disable_decision_safeguards(settings):
    with pytest.raises(ValueError):
        scan(study(), **settings)


def test_download_retries_rejects_bad_archive_and_reuses_cache(monkeypatch, tmp_path):
    """Emulate two private Drive indexes/archives followed by the public publisher."""
    catalog = catalogs.Catalog(tmp_path)
    monkeypatch.setattr(catalogs, "HMDB_SIZE", len(HMDB))
    monkeypatch.setattr(catalogs, "HMDB_SHA256", sha256(HMDB).hexdigest())
    calls = []

    def download(req, timeout):
        calls.append(req.full_url)
        if req.full_url != catalogs.HMDB_URLS[-1]:
            body = BytesIO(b"<html>sign in</html>")
            body.headers = {"Content-Type": "text/html"}
        else:
            body = BytesIO(HMDB)
            body.headers = {}
        return body

    monkeypatch.setattr(catalogs.urllib.request, "urlopen", download)
    # The model tools report unsupported computers. Only the database counts here.
    for _ in range(2):
        result = scan(
            study(), catalog, autoDownload=True, gnps=False, runModels=False
        )
        assert not result["warnings"] and "hmdb" in result["sources"]
    assert calls == [catalogs.INDEXES["hmdb"].url, *catalogs.HMDB_URLS]
    old = catalog.status()
    monkeypatch.setattr(catalogs, "HMDB_SHA256", "0" * 64)
    with pytest.raises(ValueError, match="verify"):
        catalog.install(dict(source="hmdb", download=True))
    assert catalog.status() == old
    failed = scan(
        study(), catalogs.Catalog(tmp_path / "new"), autoDownload=True, gnps=False
    )
    assert (
        failed["warnings"]
        and failed["matched"] == 1
        and "hmdb" not in failed["sources"]
    )


def test_review_all_keeps_selection_and_exposes_near_misses():
    project = study()
    cases = {"A": 0.05, "B": 0.050001, "C": 0.06, "D": 0.060001, "E": None}
    for key, q in cases.items():
        f = io.feature(project, "POS", key)
        if key != "E":
            f["mz"] = MZ
        f["effects"] = {"diet": {"source": "table", "q": q}}
    project["targets"] = ["POS/A"]
    strict = scan(project, term="diet")
    assert strict["scanned"] == 1
    assert strict["screen"]["nearKeys"] == ["POS/B", "POS/C"]
    full = scan(project, term="diet", reviewAll=True)
    assert full["screen"] == strict["screen"]
    assert full["screen"]["keys"] == ["POS/A"]
    assert full["scanned"] == 5 and full["unmatched"] == ["POS/E"]
    assert not full["settings"]["autoPin"] and not full["settings"]["preview"]
    assert scan(project, term="diet", nearPercent=0)["screen"]["nearKeys"] == []
    with pytest.raises(ValueError, match="nearPercent"):
        scan(project, nearPercent=-1)
    with pytest.raises(ValueError, match="review scope"):
        scan(project, reviewAll="true")


def test_review_confidence_is_independent_of_choice_and_feature_q():
    project = study()
    f = project["features"]["POS/A"]
    f.update(
        reference={"method": "manual", "inchikey": CAFFEINE},
        effects={"Treatment": {"source": "table", "q": 0.00001}},
    )
    result = scan(project)
    assert leader(result)["confidence"] == "Poor"
    ref = result["refs"][CAFFEINE]
    assert "purine alkaloid" in ref["families"] and "Xanthines" in ref["families"]
    assert ref["aliases"] and ref["roles"] and "exposure" in ref["context"]
    f.update(spectra=[{"key": CAFFEINE, "cosine": 1, "matchedPeaks": 8}])
    high = scan(project, standards=STANDARD)
    assert leader(high)["confidence"] == "Good"
    assert (
        leader(scan(project, standards=STANDARD, requireQC=True))["confidence"]
        == "Average"
    )
    conflict = leader(scan(project, standards=STANDARD.replace("4.2", "6.2")))
    assert conflict["evidence"]["retention"]["status"] == "conflict"
    assert conflict["confidence"] == "Poor"


def test_family_from_same_structure_is_kept_without_mutating_mass_records(monkeypatch):
    feature = study()["features"]["POS/A"]
    record = {
        "mass": MASS,
        "id": "human",
        "source": "HMDB",
        "key": CAFFEINE,
        "name": "caffeine",
        "formula": "C8H10N4O2",
        "parents": [],
    }
    spectral = dict(
        record, source="GNPS", id="spectrum", parents=["Xanthine derivative"]
    )
    monkeypatch.setattr(automatch.hmdb, "matches", lambda *args: [record])
    monkeypatch.setattr(automatch.gnps, "matches", lambda *args: [spectral])
    library = Mock()
    library.suggest.return_value = []
    hits = list(
        automatch._records(
            feature,
            {"[M+H]+": 1.007276467},
            5,
            library,
            ([], []),
            {"hmdb": (None,), "gnps": (None,)},
            automatch._options({}),
        )
    )
    assert len(hits) == 1
    assert hits[0][0]["parents"] == ["Xanthine derivative"]
    assert record["parents"] == []
