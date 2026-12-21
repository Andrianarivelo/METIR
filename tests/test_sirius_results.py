"""Synthetic SIRIUS v6 summaries. No live CLI, account or spectra are required."""

import json

import pytest

from metir import automatch, io, sirius_results


STRUCTURE = (
    "structurePerIdRank\tformulaRank\tConfidenceScoreExact\tCSI:FingerIDScore\t"
    "molecularFormula\tadduct\tInChIkey2D\tname\tsmiles\talignedFeatureId\t"
    "mappingFeatureId\toverallFeatureQuality\n"
)
WINNER = "1\t2\t0.71\t-17\tC8H10N4O2\t[M + H]+\tRYYVLZVUVIJVGH\tCaffeine\tCn1c(=O)c2c(ncn2C)n(C)c1=O\t62\tx\tGOOD\n"
OTHER = "2\t1\tN/A\t-18\tC8H10N4O2\t[M+H]+\t\tOther\t\t62\tx\tGOOD\n"
FORMULA = "formulaRank\tmolecularFormula\tadduct\tZodiacScore\tSiriusScore\tmappingFeatureId\n"


def _table(folder, name, data):
    """Include the optional BOM expected from some Windows installations."""
    (folder / name).write_text(data, encoding="utf-8-sig")


@pytest.mark.parametrize("suffix", ["all", "top-5"])
def test_join_structure_rank_and_top_formula_are_independent(tmp_path, suffix):
    """The structure and formula leaders may refer to different formulas."""
    _table(tmp_path, "structure_identifications.tsv", STRUCTURE + WINNER)
    _table(
        tmp_path, f"structure_identifications_{suffix}.tsv", STRUCTURE + OTHER + WINNER
    )
    _table(
        tmp_path,
        "formula_identifications.tsv",
        FORMULA
        + "1\tC7H6N4O3\t[M + H]+\tNaN\t12.7\tx\n1\tC9H11NO2\t[M+H]+\t0.2\t18\tz\n",
    )
    result = sirius_results.read(
        tmp_path, ["POS/62", "POS/102"], id_map={"x": "POS/102", "z": "POS/62"}
    )
    assert not result["warnings"]
    assert result["stats"]["matched"] == 2
    assert result["stats"]["structures"] == 1
    assert result["stats"]["candidates"] == 2
    assert result["stats"]["formulas"] == 2
    assert set(result["features"]["POS/62"]) == {"siriusFormula"}
    patch = result["features"]["POS/102"]
    assert patch["ranking"] == "Reported rank"
    first, second = patch["candidates"]
    assert (first["name"], first["adduct"], first["score"]) == (
        "Caffeine",
        "[M+H]+",
        -17,
    )
    assert first["confidence"] == 0.71 and second["confidence"] is None
    assert first["inchikey"] == "RYYVLZVUVIJVGH"
    assert patch["siriusFormula"]["formula"] == "C7H6N4O3"
    assert patch["siriusFormula"]["score"] == 12.7
    assert patch["siriusFormula"]["zodiac"] is None
    json.dumps(result, allow_nan=False)


def test_classes_and_spectral_hits_are_independent(tmp_path):
    """Preserve native reference columns. Never upgrade analog hits to exact ones."""
    columns = (
        "formulaRank,molecularFormula,ClassyFire#most specific class,mappingFeatureId\n"
    )
    _table(
        tmp_path,
        "canopus_formula_summary-5.csv",
        columns + "1,A,Other,10\n2,B,Lipid,11\n1,C,Steroid,11\n",
    )
    _table(tmp_path, "canopus_structure_summary.csv", columns + "2,D,Amine,10\n")
    spectrum = (
        "spectralMatchRank\tanalogHit\tsimilarity\tsharedPeaks\treferenceAdduct\t"
        "referencePrecursorMz\treferenceSmiles\treferenceName\treferenceLinks\t"
        "InChIkey2D\tmappingFeatureId\n"
        "1\tFALSE\t0.92\t7\t[M + H]+\t195.08765\tCn1c(=O)c2c(ncn2C)n(C)c1=O\t"
        "Caffeine\tGNPS:ABC\tRYYVLZVUVIJVGH\t10\n"
    )
    _table(tmp_path, "spectral_matches.tsv", spectrum)
    _table(tmp_path, "spectral_matches_analog.tsv", spectrum.replace("FALSE", "TRUE"))
    result = sirius_results.read(tmp_path, ["POS/10", "POS/11"])
    assert result["features"]["POS/10"]["canopus"]["family"] == "Amine"
    assert result["features"]["POS/11"]["canopus"]["family"] == "Steroid"
    assert result["stats"]["classes"] == 2 and result["stats"]["spectral"] == 1
    assert not result["stats"]["structures"]
    exact, analog = result["features"]["POS/10"]["spectra"]
    assert exact["cosine"] == 0.92 and exact["matchedPeaks"] == 7
    assert exact["referenceMz"] == 195.08765 and exact["accession"] == "GNPS:ABC"
    assert exact["key"] == "RYYVLZVUVIJVGH" and exact["smiles"]
    assert not exact["analog"] and analog["analog"]


def test_strict_ids_and_polarity_exclude_unmatched_results(tmp_path):
    """Do not match by internal ID, trim leading zeros or infer polarity."""
    _table(
        tmp_path,
        "formula_identifications_all.tsv",
        FORMULA + "2\tC3H6O\t[M-H]-\t\t13\t005\n1\tC2H6O\t[M-H]-\t\t17\t005\n"
        "1\tC2H6O\t[M-H]-\t\t17\t5\n1\tC2H6O\t[M+H]+\t\t17\t007\n",
    )
    result = sirius_results.read(tmp_path, ["NEG/005", "NEG/007"])
    assert set(result["features"]) == {"NEG/005"}
    assert result["features"]["NEG/005"]["siriusFormula"]["rank"] == 1
    assert result["stats"]["unmapped"] == result["stats"]["skipped"] == 1
    assert len(result["warnings"]) == 2
    with pytest.raises(ValueError, match="polarity"):
        sirius_results.read(tmp_path, ["NEG/005", "POS/005"])
    with pytest.raises(ValueError, match="mapping"):
        sirius_results.read(tmp_path, ["NEG/005"], id_map={"005": "NEG/99"})


def test_empty_tables_and_invalid_mapping_headers(tmp_path):
    """A valid no-hit run and an incompatible export need different diagnostics."""
    with pytest.raises(ValueError, match="No SIRIUS summary"):
        sirius_results.read(tmp_path, ["POS/1"])
    _table(tmp_path, "structure_identifications.tsv", STRUCTURE)
    result = sirius_results.read(tmp_path, ["POS/1"])
    assert not result["features"] and result["warnings"]
    _table(tmp_path, "structure_identifications.tsv", "alignedFeatureId\tname\n1\tA\n")
    with pytest.raises(ValueError, match="mappingFeatureId"):
        sirius_results.read(tmp_path, ["POS/1"])


def test_prefixed_columns_preserve_real_ids_and_chemical_aliases(tmp_path):
    """Quoted CLI exports may prefix headers. An ID is never a missing score."""
    _table(
        tmp_path,
        "formula_identifications.tsv",
        '"SIRIUS_mappingFeatureId"\t"SIRIUS_molecularFormula"\t"SIRIUS_SiriusScore"\t"SIRIUS_adduct"\n'
        '"NaN"\t"C8H10N4O2"\t4.2\t"M+Na"\n',
    )
    result = sirius_results.read(tmp_path, ["POS/NaN"])
    formula = result["features"]["POS/NaN"]["siriusFormula"]
    assert formula["adduct"] == "[M+Na]+" and formula["score"] == 4.2


def test_sirius_only_can_propose_a_candidate_without_autopin(tmp_path):
    """Use the returned patch as the app would when all mass libraries are off."""
    project = io.project()
    feature = io.feature(project, "POS", "9")
    feature.update(mz=195.087652, rt=4.2)
    _table(tmp_path, "structure_identifications.tsv", STRUCTURE + WINNER)
    result = sirius_results.read(tmp_path, ["POS/9"], id_map={"x": "POS/9"})
    feature.update(result["features"]["POS/9"])
    report = automatch.match(
        project,
        "POS",
        {
            "adducts": ["[M+H]+"],
            "chebi": False,
            "gnps": False,
            "hmdb": False,
            "rodents": False,
        },
    )
    (leader,) = report["rows"]
    assert leader["key"] == "POS/9" and set(leader["sources"]) == {"SIRIUS"}
    assert leader["evidence"]["sirius"]["basis"] == "Connectivity"
    assert leader["evidence"]["sirius"]["points"] > 0
    assert not leader["eligible"]
