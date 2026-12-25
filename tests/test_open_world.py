"""Open-world odds: exact cutting, honest refusals and safe pins."""

from contextlib import closing
import math
import sqlite3
import struct

import numpy as np
import pytest

from metir import automatch, io, open_world, scissors

CAFFEINE = "Cn1c(=O)c2c(ncn2C)n(C)c1=O"
FRAGMENTS = [[42.0338, 8], [69.0447, 12], [83.0604, 9], [110.0713, 25], [138.0662, 100]]
SMILES = [
    CAFFEINE,
    "CC(C)CC1NC(=O)C2CCCN2C(=O)C(Cc2ccccc2)NC1=O",
    "C1CC2(CC1)CCNC2",
    "OCC1OC(O)C(O)C(O)C1O",
    "C1CC2CCC1C2",
    "CCO",
]


def brute(g):
    """Remove one or two atoms, one after the other, with plain Python sets."""
    near = [{} for _ in range(g.size)]
    for a, b, kind in zip(g.a, g.b, g.bond):
        near[a][int(b)] = near[b][int(a)] = int(kind)

    def split(piece):
        for i in piece:
            rest = set(piece) - {i}
            while rest:
                part, stack = set(), [next(iter(rest))]
                while stack:
                    x = stack.pop()
                    if x not in part:
                        part.add(x)
                        stack.extend(y for y in near[x] if y in rest)
                rest -= part
                yield i, frozenset(part)

    whole = frozenset(range(g.size))
    seen, layer = {whole: 0.0}, [whole]
    for _ in range(2):
        cost, fresh = dict(seen), []
        for piece in layer:
            for i, part in split(piece):
                price = cost[piece] + sum(
                    scissors.BONDS[k] for y, k in near[i].items() if y in part
                )
                if part not in seen:
                    fresh.append(part)
                if price < seen.get(part, math.inf):
                    seen[part] = price
        layer = fresh
    return {sum(1 << i for i in piece): cost for piece, cost in seen.items()}


@pytest.mark.parametrize("smiles", SMILES)
def test_every_piece_and_its_cheapest_route(smiles):
    g = scissors.graph(smiles)
    scissors.prepare([g])
    found = dict(zip(map(int, g.pieces["mask"]), g.pieces["cost"]))
    expected = brute(g)
    assert found.keys() == expected.keys()
    assert all(found[k] == pytest.approx(expected[k]) for k in found)


def test_pieces_do_not_depend_on_batching_or_writing_style():
    together = [scissors.graph(s) for s in SMILES]
    scissors.prepare(together)
    for smiles, g in zip(SMILES, together):
        alone = scissors.graph(smiles)
        scissors.prepare([alone])
        for name, value in alone.pieces.items():
            assert np.array_equal(value, g.pieces[name])
    a, b = scissors.graph("OCC"), scissors.graph("C(C)O")
    assert np.array_equal(a.env, b.env)


def test_unreadable_and_giant_structures_are_not_cut():
    assert scissors.graph("not a molecule") is None
    assert scissors.graph("") is None
    assert scissors.graph("C" * 65) is None


def test_rings_that_rdkit_does_not_list_are_cut_exactly():
    # A dative bond closes this cycle, but RDKit does not count it as a ring.
    g = scissors.graph("CC1CCO->[Cu]CC1")
    if g is None:
        pytest.skip("RDKit cannot read the dative bond")
    scissors.prepare([g])
    found = dict(zip(map(int, g.pieces["mask"]), g.pieces["cost"]))
    expected = brute(g)
    assert found.keys() == expected.keys()
    assert all(found[k] == pytest.approx(expected[k]) for k in found)


def test_cache_is_limited_by_memory(monkeypatch):
    monkeypatch.setattr(scissors.Scissors, "CACHE", 60_000)
    tool = scissors.Scissors([])
    tool.warm(SMILES, limit=1)
    assert len(tool.graphs) < len(SMILES)
    assert tool.bytes == sum(map(scissors._weight, tool.graphs.values())) <= 60_000


def test_shared_bits():
    words = np.array([[0, 2**64 - 1], [1, 5]], np.uint64)
    bits = open_world._bits(words)
    assert (bits @ bits.T).tolist() == [[64, 2], [2, 3]]


def candidate(**kw):
    row = dict(conn="RYYVLZVUVIJVGH", smiles=CAFFEINE, formula="C8H10N4O2", ppm=0.4)
    return row | dict(adduct="[M+H]+", evidence=4, hmdb=1, lmsd=0, chebi=1) | kw


def test_all_candidates_and_none_share_one_distribution():
    rivals = [
        candidate(),
        candidate(conn="A" * 14, smiles="CCn1c(=O)c2[nH]cnc2n(C)c1=O", evidence=0),
    ]
    result = open_world.Judge("POS").rank(195.0877, FRAGMENTS, rivals)
    assert sum(result["posterior"].values()) + result["none"] == pytest.approx(1)
    assert 0 <= result["confidence"] <= 1
    assert result["cuts"][0]["peaks"] > 0


@pytest.mark.parametrize(
    "peaks",
    [[], [[0, 0]], [[math.nan, 5]], [[100, math.inf]], [[194.5, 10]], [[-5, 10]]],
)
def test_a_spectrum_without_usable_fragments_is_not_judged(peaks):
    assert open_world.Judge("POS").rank(195.0877, peaks, [candidate()]) is None


def test_no_readable_candidate_is_not_judged():
    judge = open_world.Judge("NEG")
    assert judge.rank(193.07, FRAGMENTS, []) is None
    assert judge.rank(193.07, FRAGMENTS, [candidate(smiles="")]) is None


def library(rows):
    db = sqlite3.connect(":memory:")
    db.execute(
        "CREATE TABLE spectra (id TEXT PRIMARY KEY, mode TEXT, adduct TEXT, mass REAL,"
        " key TEXT, name TEXT, formula TEXT, smiles TEXT, family TEXT, quality INTEGER,"
        " precursor REAL, peaks BLOB)"
    )
    for i, (key, peaks) in enumerate(rows):
        blob = b"".join(struct.pack("<dd", *p) for p in peaks)
        db.execute(
            "INSERT INTO spectra VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (f"R{i}", "POS", "[M+H]+", 194.08, key, "", "", "", "", 1, 195.0877, blob),
        )
    return closing(db)


def test_reference_spectra_support_their_own_structure():
    with library([("RYYVLZVUVIJVGH-UHFFFAOYSA-N", FRAGMENTS)]) as db:
        judge = open_world.Judge("POS", [db])
        result = judge.rank(195.0877, FRAGMENTS, [candidate()])
    hit = result["hits"][0]
    assert hit["id"] == "R0" and hit["references"] == 1
    assert hit["similarity"] == pytest.approx(1, abs=1e-6)
    without = open_world.Judge("POS").rank(195.0877, FRAGMENTS, [candidate()])
    assert result["confidence"] > without["confidence"]


def test_damaged_references_are_skipped_and_counted():
    good = ("RYYVLZVUVIJVGH-UHFFFAOYSA-N", FRAGMENTS)
    with library([good, good, good, good]) as db:
        db.execute("UPDATE spectra SET peaks=X'0011' WHERE id='R1'")
        db.execute("UPDATE spectra SET key=NULL WHERE id='R2'")
        db.execute("UPDATE spectra SET precursor='x' WHERE id='R3'")
        refs = open_world.References([db], "POS")
    assert refs.damaged == 3 and refs.id.tolist() == ["R0"]


def test_measured_study_spectra_count_as_references():
    peaks = np.array(FRAGMENTS, "<f8").tobytes()
    key = "RYYVLZVUVIJVGH-UHFFFAOYSA-N"
    own = [("My standard", "[M+H]+", key, 195.0877, "study", peaks)]
    judge = open_world.Judge("POS", (), own)
    result = judge.rank(195.0877, FRAGMENTS, [candidate()])
    assert result["hits"][0]["id"] == "My standard"


def test_an_empty_library_still_works():
    with library([]) as db:
        result = open_world.Judge("POS", [db]).rank(195.0877, FRAGMENTS, [candidate()])
    assert result["hits"] == {}


def study(fragments=FRAGMENTS, adduct="", **feature):
    project = io.project("odds")
    f = io.feature(project, "POS", "1")
    f.update(mz=195.08765, rt=2.0, areas=dict(a=1e6, b=1.1e6), **feature)
    if fragments:
        f["fragment"] = dict(
            precursor=195.08765, adduct=adduct, charge=1, peaks=fragments
        )
    return project


def run(project, **settings):
    settings = dict(workflow="odds", hmdb=False, gnps=False) | settings
    return automatch.match(project, "POS", settings)


def leader(report):
    return next(r for r in report["rows"] if r["rank"] == 1)


def test_workflow_reports_confidence_and_methods():
    report = run(study())
    row = leader(report)
    assert row["odds"]["confidence"] * 100 == pytest.approx(row["score"], abs=0.11)
    assert all(r["score"] <= row["score"] for r in report["rows"])
    assert report["openWorld"]["judged"] == 1
    assert "Open-world odds" in report["methods"]["text"]
    assert report["settings"]["pinPolicy"] == "shared"
    assert row["evidence"]["mist"]["status"] == "disabled"


def test_other_workflows_do_not_carry_the_confidence_setting():
    report = run(study(), workflow="tiers")
    assert "minConfidence" not in report["settings"]
    assert "minConfidence" in run(study())["settings"]


MSP = """Name: In-house caffeine
InChIKey: RYYVLZVUVIJVGH-UHFFFAOYSA-N
PrecursorMZ: 195.08765
Precursor_type: [M+H]+
Ion_mode: Positive
SpectrumType: {kind}
Num Peaks: 5
"""


@pytest.mark.parametrize("kind, used", (("experimental", 1), ("predicted", 0)))
def test_only_experimental_study_spectra_are_compared(kind, used):
    text = MSP.format(kind=kind) + "\n".join(f"{m} {i}" for m, i in FRAGMENTS)
    report = run(study(), msp=text)
    assert report["openWorld"]["studySpectra"] == used
    assert ("experimental study" in report["methods"]["text"]) == bool(used)


def test_without_fragments_nothing_is_pinned():
    report = run(study(fragments=None))
    row = leader(report)
    assert not row["eligible"] and row["score"] == 0 and "pinLabel" not in row
    assert "Link measured fragments" in row["reason"]
    assert report["openWorld"]["noSpectrum"] == 1


def test_a_stated_ion_form_excludes_the_others():
    report = run(study(adduct="[M+Na]+"))
    scored = {r["adduct"] for r in report["rows"] if r["score"] > 0}
    assert scored <= {"[M+Na]+"}


def test_a_linked_spectrum_is_never_reported_as_missing():
    form = run(study(adduct="[M+K]+"), adducts=["[M+H]+", "[M+K]+"])
    empty = run(study(fragments=[[195.0877, 100]]))
    for report, text in ((form, "ion form"), (empty, "no usable fragment")):
        assert text in leader(report)["reason"]
        assert report["openWorld"]["noSpectrum"] == 0
        assert report["openWorld"]["notJudged"] == 1


def test_odds_and_none_share_everything():
    rows = run(study())["rows"]
    chances = {}
    for row in rows:
        chances[row["ref"][:14], row["adduct"]] = row["odds"]["chance"]
    assert sum(chances.values()) + leader(run(study()))["odds"][
        "none"
    ] == pytest.approx(1, abs=0.02)


@pytest.mark.parametrize("value", (0.4, 1.0))
def test_threshold_limits(value):
    with pytest.raises(ValueError, match="minConfidence"):
        run(study(), minConfidence=value)


def ranked(confidence, refs=("RYYVLZVUVIJVGH-UHFFFAOYSA-N",), **evidence):
    names = (*open_world.VETO, "ms2")
    rows = []
    for ref in refs:
        checks = {k: dict(status="support") for k in names}
        checks.update({k: dict(status=v) for k, v in evidence.items()})
        rows.append(
            dict(
                ref=ref,
                adduct="[M+H]+",
                score=100 * confidence,
                isotopeChild=False,
                evidence=checks,
                odds=dict(
                    leader=True,
                    chance=confidence,
                    confidence=confidence,
                    cuts=dict(peaks=2, explained=0.4),
                ),
                _record=dict(name="Caffeine", smiles=CAFFEINE, formula="C8H10N4O2"),
            )
        )
    return rows


OPTS = dict(minConfidence=0.9, requireQC=False, pinPolicy="shared")


def test_only_a_confident_leader_without_conflicts_is_pinned():
    for confidence, feature, evidence, good in (
        (0.95, {}, {}, True),
        (0.89, {}, {}, False),
        (0.95, dict(status="Hold"), {}, False),
        (0.95, {}, dict(retention="conflict"), False),
        (0.95, {}, dict(isotope="conflict"), False),
        (0.95, {}, dict(formula="neutral"), False),
    ):
        rows = ranked(confidence, **evidence)
        open_world.decide(feature, rows, OPTS)
        assert rows[0]["eligible"] is good, (confidence, feature, evidence)
        assert (rows[0]["confidence"] == "Good") is good


def test_stereoisomers_share_a_name_and_never_get_an_exact_pin():
    refs = "RYYVLZVUVIJVGH-UHFFFAOYSA-N", "RYYVLZVUVIJVGH-ABCDEFGHSA-N"
    rows = ranked(0.95, refs[::-1])
    open_world.decide({}, rows, OPTS)
    assert not rows[0]["eligible"]
    assert rows[0]["pinLabel"]["kind"] == "shared"
    assert rows[0]["pinLabel"]["connectivity"] == "RYYVLZVUVIJVGH"
    # One name for every sibling, one of them without stereochemistry.
    assert rows[0]["pinLabel"]["name"] == "Caffeine"
    strict = ranked(0.95, refs)
    open_world.decide({}, strict, OPTS | dict(pinPolicy="strong"))
    assert not strict[0]["eligible"] and "pinLabel" not in strict[0]


def test_a_shared_name_never_passes_for_one_isomer():
    refs = "UDMBCSSLTHHNCD-KQYNXXCUSA-N", "UDMBCSSLTHHNCD-UHFFFAOYSA-N"
    rows = ranked(0.95, refs)
    rows[0]["_record"] = dict(rows[0]["_record"], name="AMP")
    rows[1]["_record"] = dict(rows[1]["_record"], name="Vidarabine phosphate")
    open_world.decide({}, rows, OPTS)
    label = rows[0]["pinLabel"]
    assert label["name"] == "AMP (isomer not resolved)"
    assert label["names"] == ["AMP", "Vidarabine phosphate"]


def test_tautomers_are_named_as_tautomers():
    rows = ranked(0.95, ("A" * 14 + "-UHFFFAOYSA-N", "B" * 14 + "-UHFFFAOYSA-N"))
    open_world.decide({}, rows, OPTS)
    label = rows[0]["pinLabel"]
    assert label["unresolved"] == "Tautomer" and label["alternatives"] == 2
    assert label["connectivity"] == "A" * 14 + " / " + "B" * 14
    assert "tautomer" in rows[0]["reason"] and "tautomer" in label["name"]


def test_confidence_without_any_fragment_in_support_is_not_pinned():
    rows = ranked(0.95)
    rows[0]["odds"]["cuts"] = dict(peaks=0, explained=0.0)
    open_world.decide({}, rows, OPTS)
    assert not rows[0]["eligible"] and "No fragment supports" in rows[0]["reason"]
    assert "Virtual scissors" not in rows[0]["annotationBasis"]


def test_a_rejected_confidence_never_reads_like_the_limit():
    rows = ranked(0.8999)
    open_world.decide({}, rows, OPTS)
    assert "Confidence 89.9% below 90%" in rows[0]["reason"]


def test_missing_weights_give_a_clear_message(monkeypatch, tmp_path):
    monkeypatch.setattr(open_world, "DATA", tmp_path / "none.npz")
    with pytest.raises(ValueError, match="Reinstall METIR"):
        open_world.model.__wrapped__()


def test_a_refused_scan_is_not_called_empty():
    """Charge, precursor or ion form can rule out a spectrum with good peaks."""
    peaks = [[p, i] for p, i in FRAGMENTS]
    for change in (dict(charge=2), dict(precursor=195.12), dict(adduct="[M+Fe]3+")):
        scan = {**dict(precursor=195.0877, adduct="", charge=1, peaks=peaks), **change}
        project = study()
        project["features"]["POS/1"]["fragment"] = scan
        lead = leader(run(project))
        assert "was not used" in lead["reason"], change


def test_a_leftover_threshold_never_stops_another_workflow():
    from metir import automatch

    for value in (85, None, "x"):
        opts = automatch._options(dict(workflow="combined", minConfidence=value))
        assert "minConfidence" not in opts
        with pytest.raises((ValueError, TypeError)):
            automatch._options(dict(workflow="odds", minConfidence=value))


def test_no_rival_states_a_higher_chance_than_the_leader(monkeypatch):
    """The second stage may lower the leader. Rows and export must agree."""
    monkeypatch.setattr(open_world.Judge, "_confidence", lambda *_: 0.01)
    rows = run(study())["rows"]
    lead = rows[0]["odds"]
    assert len(rows) > 1 and lead["confidence"] == 0.01
    assert all(row["odds"]["chance"] <= 0.01 for row in rows if "chance" in row["odds"])


def test_a_mac_without_the_model_tools_gets_no_warning(tmp_path, monkeypatch):
    """The odds use neither MIST nor MS2Query, so their absence is no news."""
    from metir import catalogs, mist_tool, ms2query_tool

    monkeypatch.setattr(mist_tool.platform, "machine", lambda: "arm64")
    monkeypatch.setattr(ms2query_tool, "_platform", lambda: ("darwin", "x86_64"))
    report = automatch.match(
        study(), "POS", dict(workflow="odds"), catalog=catalogs.Catalog(tmp_path)
    )
    assert report["openWorld"]["judged"] and not report["warnings"]


def test_damaged_weights_ask_for_a_reinstall(tmp_path, monkeypatch):
    whole = open_world.DATA.read_bytes()
    broken = tmp_path / "open_world.npz"
    monkeypatch.setattr(open_world, "DATA", broken)
    zeros = whole[:24576] + bytes(4096) + whole[28672:]
    for raw in (b"", whole[:9000], zeros):
        broken.write_bytes(raw)
        open_world.model.cache_clear()
        try:
            with pytest.raises(ValueError, match="Reinstall METIR"):
                open_world.model()
        finally:
            open_world.model.cache_clear()
