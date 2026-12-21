"""Synthetic tests of the complete database workflow and its exclusion rules."""

from copy import deepcopy
from io import BytesIO
import json

import pytest
from rdkit import Chem

from metir import automatch, catalogs, io, msdial
from metir.match_library import _peaks

KEY = "RYYVLZVUVIJVGH-UHFFFAOYSA-N"
SMILES = "Cn1c(=O)c2c(ncn2C)n(C)c1=O"
PRECURSOR = 195.087652
PEAKS = [[50, 1], [70, 2], [110, 4], [138, 8]]
STANDARD = f"inchikey,rt_min,authentic,method\n{KEY},4.2,yes,LC1\n"
METLIN = f"""Name: Caffeine
METLIN_ID: 123
SMILES: {SMILES}
PrecursorMZ: {PRECURSOR}
Precursor_type: [M+H]+
Ion_mode: Positive
SpectrumType: experimental
Num Peaks: 4
50 1
70 2
110 4
138 8
"""


def install(catalog, kind, text):
    """Use the same extensionless staging and indexing path as the desktop."""
    data = text.encode("utf-8")
    ticket = catalog.upload(BytesIO(data), len(data))
    return catalog.install(dict(ticket, source=kind, filename="sample"))


def run(catalog, mode="POS", mz=PRECURSOR, peaks=PEAKS, **changes):
    """Create one feature and prove that scoring leaves the input untouched."""
    study = io.project()
    ion = io.feature(study, mode, "1")
    ion.update(mz=mz, rt=4.2)
    if peaks:
        ion["fragment"] = dict(precursor=mz, peaks=peaks)
    before = deepcopy(study)
    options = dict(
        workflow="classic",
        chebi=False,
        rodents=False,
        autoDownload=False,
        runModels=False,
        adducts=["[M+H]+" if mode == "POS" else "[M-H]-"],
    )
    options.update(changes)
    report = automatch.match(study, mode, options, catalog=catalog)
    assert before == study
    json.dumps(report, allow_nan=False)
    return report


def test_reference_and_standard_gates(tmp_path):
    """Case controls at the same mass isolate the experimental requirement."""
    c = catalogs.Catalog(tmp_path)
    install(c, "metlin", METLIN)
    r = run(c, standards=STANDARD, ms2query=False, ms2=False, ms2queryWeight=0)
    row = r["rows"][0]
    assert row["eligible"] and row["sources"]["METLIN"] == "123"
    assert row["evidence"]["ms2"]["integrated"] == pytest.approx(1)
    assert r["settings"]["ms2query"] and r["settings"]["mist"]
    assert not r["settings"]["sirius"] and r["settings"]["ms2queryWeight"] > 0
    assert "Classic database workflow" in r["methods"]["text"]
    assert "authentic RT" in row["annotationBasis"]
    assert not run(c, metlin=False)["rows"]
    assert not run(c)["rows"][0]["eligible"]
    assert not run(c, standards=STANDARD, peaks=None)["rows"][0]["eligible"]
    partial = run(c, standards=STANDARD, peaks=PEAKS[1:], minLipidCoverage=0.8)["rows"][
        0
    ]
    assert not partial["eligible"]
    assert partial["evidence"]["ms2"]["coverage"] == 0.75
    assert partial["evidence"]["ms2"]["cosine"] > 0.95
    for label in ("predicted", ""):
        install(c, "metlin", METLIN.replace("experimental", label))
        row = run(c, standards=STANDARD)["rows"][0]
        assert not row["eligible"] and not row["preview"]
        assert row["evidence"]["ms2"]["points"] == 0


@pytest.mark.parametrize(
    "provenance,verified",
    [
        ("SpectrumType: experimental", True),
        ("SpectrumType: measured", True),
        ("SpectrumType: predicted", False),
        ("SpectrumType: experimental\nPredicted: yes", False),
        ("Comment: unknown provenance", False),
    ],
)
def test_study_msp_provenance(tmp_path, provenance, verified):
    """A user-supplied study library needs measured references in Classic."""
    msp = METLIN.replace("SpectrumType: experimental", provenance)
    report = run(catalogs.Catalog(tmp_path), standards=STANDARD, msp=msp)
    assert report["rows"][0]["eligible"] is verified


def test_hmdb_direct_link_only_and_replicate_cap(tmp_path):
    """A polarity-only spectrum is contextual. Direct adduct data enables it."""
    c = catalogs.Catalog(tmp_path)
    install(
        c,
        "hmdb",
        f"accession,name,formula,monoisotopic_mass,inchikey,biospecimen_locations\nHMDB0001847,Caffeine,C8H10N4O2,194.08037556,{KEY},Blood\n",
    )
    peaks = "".join(
        f"<ms-ms-peak><mass-charge>{x}</mass-charge><intensity>{y}</intensity></ms-ms-peak>"
        for x, y in PEAKS
    )
    xml = f"""<ms-ms><id>6</id><ionization-mode>Positive</ionization-mode>
    <predicted>false</predicted><database-id>HMDB0001847</database-id>
    <ms-ms-peaks>{peaks}</ms-ms-peaks></ms-ms>"""
    install(c, "hmdb_ms", xml)
    assert not run(c, standards=STANDARD)["rows"][0]["eligible"]
    install(c, "hmdb_ms", xml.replace("<id>", "<adduct>[M+H]+</adduct><id>"))
    row = run(c, standards=STANDARD)["rows"][0]
    assert row["eligible"] and row["evidence"]["ms2"]["database"] == "HMDB"
    assert not run(c, standards=STANDARD, hmdb_ms=False)["rows"][0]["eligible"]
    install(c, "metlin", METLIN)
    repeat = run(c, standards=STANDARD)
    assert repeat["ranking"]["evaluated"] == 1
    assert repeat["rows"][0]["score"] == row["score"]
    assert "Best hit counted once" in repeat["rows"][0]["evidence"]["ms2"]["detail"]


def test_mass_and_report_alone_never_qualify():
    """Imported aggregate similarities have no fragment pairs for rescoring."""
    data = io.project()
    io.feature(data, "POS", "1").update(
        mz=PRECURSOR, rt=4.2, spectra=[dict(key=KEY, cosine=1, matchedPeaks=8)]
    )
    opts = dict(standards=STANDARD, adducts=["[M+H]+"])
    assert automatch.match(data, "POS", opts)["rows"][0]["eligible"]
    row = automatch.match(data, "POS", dict(opts, workflow="classic"))["rows"][0]
    assert not row["eligible"] and not row["preview"]
    assert row["evidence"]["ms2"]["points"] == 0
    assert "Classic" in row["reason"]


@pytest.mark.parametrize(
    "mode,form,family,marker",
    [("POS", "[M+H]+", "PC", 184.07332), ("NEG", "[M-H]-", "PI", 241.01188)],
)
def test_atlas_screen_stays_separate(tmp_path, mode, form, family, marker):
    """Screen every atlas entry, including when there are no structure records."""
    c = catalogs.Catalog(tmp_path)
    kind = "msdial_" + mode.lower()
    text = f"""Name: {family} 16:0_18:1
PrecursorMZ: 800
Precursor_type: {form}
Ion_mode: {mode}
CompoundClass: {family}
Num Peaks: 5
{marker} 1
255.23295 10
281.2486 8
410 3
0 0
"""
    install(c, kind, text * 7)
    query = [[marker, 1], [255.23295, 10], [281.2486, 8], [410, 3]]
    r = run(c, mode, 800, query)
    screen = r["lipids"][mode + "/1"]
    assert r["matched"] == 0 and not r["rows"]
    assert screen["passed"] == screen["tested"] == 7 and len(screen["hits"]) == 5
    hit = screen["hits"][0]
    assert hit["diagnostic"] and hit["score"] == pytest.approx(1)
    if mode == "NEG":
        assert hit["chains"] == ["16:0", "18:1"]
    absent = run(c, mode, 800, query[1:])["lipids"][mode + "/1"]
    assert not absent["passed"] and absent["hits"][0]["cosine"] > 0.95
    assert not run(c, mode, 800, query, msdial=False)["lipids"]
    assert not run(c, mode, 800, None)["lipids"]
    assert not run(c, mode, 801, query)["lipids"]
    with pytest.raises(ValueError):
        install(c, kind, text.rsplit("0 0", 1)[0])
    assert c.status()[kind]["count"] == 7


def test_lipidmaps_neutral_retrieval_and_download(tmp_path, monkeypatch):
    """Use a synthetic publisher response and check one-time source selection."""
    c = catalogs.Catalog(tmp_path)
    sdf = Chem.MolToMolBlock(Chem.MolFromSmiles("CCCCCCCCCCCCCCCC(=O)O"))
    sdf += "> <LM_ID>\nLMFA01010001\n\n> <COMMON_NAME>\nPalmitic acid\n\n> <EXACT_MASS>\n256.24023\n\n> <FORMULA>\nC16H32O2\n\n$$$$\n"
    sdf = sdf.replace(
        "$$$$",
        "> <SMILES>\nCCCCCCCCCCCCCCCC(=O)O\n\n> <INCHI_KEY>\nIPCSVZSSVZVIGE-UHFFFAOYSA-N\n\n$$$$",
    )
    calls = []

    def download(url, path, size, digest, progress, label):
        calls.append(label)
        path.write_text(sdf, encoding="utf-8")
        return digest

    monkeypatch.setattr(catalogs, "_verified_download", download)
    for _ in range(2):
        r = run(
            c,
            "NEG",
            255.23295,
            None,
            autoDownload=True,
            lipidmaps=True,
            msdial=True,
            hmdb=False,
            gnps=False,
        )
        assert not r["warnings"]
        assert r["rows"][0]["sources"] == {"LIPID MAPS": "LMFA01010001"}
        assert not r["rows"][0]["eligible"]
    # Synthetic SDF is not a valid gzip mirror. Fall back to the publisher
    # once, then ensure the second search uses only the installed index.
    assert calls == ["LIPIDMAPS", catalogs.PUBLIC["lipidmaps"][3]]
    assert not run(c, "NEG", 255.23295, None, lipidmaps=False)["rows"]


def test_classic_peak_pairing():
    """Ensure one shared line cannot be counted twice, even in a dense window."""
    a = _peaks([[100, 4], [100.03, 1], [120, 1]], 200, 0.02)
    b = _peaks([[100.015, 4], [120, 1]], 200, 0.02)
    metrics, _ = msdial.compare(a, b, 0.02)
    assert metrics["matched"] == 2
    assert metrics["reverse"] == pytest.approx(1, abs=1e-6)
    assert metrics["weighted"] < metrics["reverse"]
    for field in ("workflow", "minLipidCoverage", "minLipidScore"):
        with pytest.raises(ValueError):
            automatch._options({field: 2})
