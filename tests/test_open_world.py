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


def test_bit_count():
    words = np.array([[0, 2**64 - 1], [1, 5]], np.uint64)
    assert open_world._ones(words).tolist() == [64, 3]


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
        judge = open_world.Judge("POS", db)
        result = judge.rank(195.0877, FRAGMENTS, [candidate()])
    hit = result["hits"][0]
    assert hit["id"] == "R0" and hit["references"] == 1
    assert hit["similarity"] == pytest.approx(1, abs=1e-6)
    without = open_world.Judge("POS").rank(195.0877, FRAGMENTS, [candidate()])
    assert result["confidence"] > without["confidence"]


def test_an_empty_library_still_works():
    with library([]) as db:
        result = open_world.Judge("POS", db).rank(195.0877, FRAGMENTS, [candidate()])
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
    settings = dict(workflow="odds", hmdb=False, gnps=False, **settings)
    return automatch.match(project, "POS", settings)


def leader(report):
    return next(r for r in report["rows"] if r["rank"] == 1)


def test_workflow_reports_confidence_and_methods():
    report = run(study())
    row = leader(report)
    assert row["odds"]["confidence"] * 100 == pytest.approx(row["score"], abs=0.06)
    assert all(r["score"] <= row["score"] for r in report["rows"])
    assert report["openWorld"]["judged"] == 1
    assert "Open-world odds" in report["methods"]["text"]
    assert report["settings"]["pinPolicy"] == "shared"
    assert row["evidence"]["mist"]["status"] == "disabled"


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
                odds=dict(leader=True, chance=confidence, confidence=confidence),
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
    strict = ranked(0.95, refs)
    open_world.decide({}, strict, OPTS | dict(pinPolicy="strong"))
    assert not strict[0]["eligible"] and "pinLabel" not in strict[0]
