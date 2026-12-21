"""Verify exact row identity, signed DDA selection, bounded uploads and cancellation."""

import base64
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import gzip
import hashlib
from io import BytesIO
import json
import math
from pathlib import Path
import struct
import sys

import pytest

from metir import fragment_link, raw
from metir.fragment_link import FragmentBatch
from metir.match_library import MatchLibrary

ROW = dict(key="POS/041", mz=200.0, rt=2)
FIXTURE = Path(__file__).resolve().parents[1] / "metir/static/synthetic-1.mzML"


def scan(
    *,
    number=4,
    mz=200,
    rt=120,
    unit="UO:0000010",
    polarity="MS:1000130",
    charge=1,
    level=2,
    extra="",
    product=90,
    precursor=400,
):
    """Make one XML spectrum using exact IEEE-754 centroids and synthetic intensities."""

    def array(code, values):
        data = base64.b64encode(struct.pack("<4d", *values)).decode()
        return (
            f'<binaryDataArray><cvParam accession="{code}"/><cvParam accession="MS:1000523"/>'
            f"<binary>{data}</binary></binaryDataArray>"
        )

    z = (
        f'<cvParam accession="MS:1000041" value="{charge}"/>'
        if charge is not None
        else ""
    )
    return f"""<spectrum id="scan={number}" defaultArrayLength="4">
        <cvParam accession="MS:1000511" value="{level}"/><cvParam accession="{polarity}"/>
        <cvParam accession="MS:1000127"/>{extra}
        <scanList><scan><cvParam accession="MS:1000016" value="{rt}" unitAccession="{unit}"/></scan></scanList>
        <precursorList><precursor><selectedIonList><selectedIon>
        <cvParam accession="MS:1000744" value="{mz}"/>{z}
        </selectedIon></selectedIonList></precursor></precursorList>
        <binaryDataArrayList>{array("MS:1000514", [41, 58, 65, 200])}
        {array("MS:1000515", [45, 50, product, precursor])}</binaryDataArrayList>
        </spectrum>"""


def xml(*spectra):
    """A conventional mzML envelope with a declared spectrum count."""
    return (
        f'<mzML><run><spectrumList count="{len(spectra)}">'
        + "".join(spectra)
        + "</spectrumList></run></mzML>"
    ).encode()


def run(payload, **options):
    """Round-trip through the same stream interface as the desktop API."""
    batch = FragmentBatch()
    config = dict(mode="POS", names=["Q1.mzML"], features=[ROW])
    config.update(options)
    original = deepcopy(config)
    token = batch.begin(config)["token"]
    body = BytesIO(payload + b"following request")
    progress = batch.add(token, body, len(payload), "0")
    assert body.read() == b"following request"
    assert progress["completed"] == progress["total"] == 1
    result = batch.finish(token)
    assert result["runs"][0]["sha256"] == hashlib.sha256(payload).hexdigest()
    assert config == original
    json.dumps(result, allow_nan=False)
    return result


def test_link_preserves_peaks_and_ids_and_is_usable_in_query_spectra():
    """A high precursor alone cannot win. Preserve the observed ion and its products."""
    data = xml(
        scan(level=1),
        scan(number=5, product=70, precursor=10000),
        scan(number=8, mz=200.0017, rt=2.06, unit="UO:0000031", product=95),
    )
    result = run(data)
    assert result["stats"]["scans"] == result["stats"]["linked"] == 2
    assert list(result["fragments"]) == ["POS/041"]
    hit = result["fragments"]["POS/041"]
    assert hit["sample"] == "Q1.mzML" and hit["scan"] == "scan=8"
    assert hit["rt"] == 2.06 and hit["deltaRt"] == pytest.approx(0.06)
    assert hit["ppm"] == pytest.approx(8.5) and hit["linkPpm"] == 10
    assert hit["peaks"] == [[41, 45], [58, 50], [65, 95], [200, 400]]
    project = dict(features={ROW["key"]: dict(ROW, fragment=hit)})
    query = MatchLibrary(project, "POS", dict(ppm=5)).query_spectra()[ROW["key"]]
    assert query["source"] == "DDA" and query["peaks"] == hit["peaks"]
    assert query["mz"] == 200.0017


def test_mixed_polarities_and_unknown_charge():
    """A negative acquisition need not have an explicit charge when polarity is known."""
    data = gzip.compress(
        xml(
            scan(),
            scan(rt=120000, unit="UO:0000028", polarity="MS:1000129", charge=None),
        )
    )
    result = run(
        data,
        mode="NEG",
        names=["Q1.mzML.gz"],
        features=[dict(ROW, key="NEG/041", areas={"q1.raw": 14})],
    )
    assert result["stats"]["scans"] == 2 and result["stats"]["linked"] == 1
    hit = result["fragments"]["NEG/041"]
    assert hit["mode"] == "NEG" and hit["rt"] == 2 and hit["charge"] is None


def test_skip_ambiguous_scans_and_require_injection_specific_positive_area():
    """Ambiguity is a rejection even if one of two matches is slightly closer."""
    data = xml(scan())
    other = dict(ROW, key="POS/15", mz=200.001, rt=2.04)
    result = run(data, features=[ROW, other])
    assert result["stats"]["ambiguous"] == 1 and not result["fragments"]
    for areas in ({"Q1.raw": None}, {"Q1": 0}, {"Q12.raw": 32}):
        result = run(data, features=[dict(ROW, areas=areas), other])
        assert list(result["fragments"]) == ["POS/15"]


@pytest.mark.parametrize(
    "params",
    [
        dict(mz=200.0021),
        dict(rt=126.1),
        dict(unit="unknown"),
        dict(charge=2),
        dict(charge=-1),
        dict(polarity=""),
        dict(polarity="MS:1000129"),
        dict(product=0),
        dict(extra='<cvParam accession="MS:1000129"/>'),
        dict(extra='<cvParam accession="MS:1000128"/>'),
        dict(extra='<cvParam accession="MS:1000744" value="199"/>'),
        dict(extra="<selectedIon/>"),
        dict(extra="<precursor/>"),
        dict(
            extra='<cvParam accession="MS:1000827" value="200"/>'
            '<cvParam accession="MS:1000828" value="8"/>'
            '<cvParam accession="MS:1000829" value="8"/>'
        ),
    ],
)
def test_skip_unreliable_or_out_of_window_spectra(params):
    result = run(xml(scan(**params)))
    assert result["stats"]["skipped"] == 1 and not result["fragments"]


def test_rt_edges_and_reference_group_conflicts():
    """A closed RT window must include its endpoints, but not a contradictory scan."""
    data = xml(scan(rt=126), scan(rt=114), scan(rt=126.0001))
    assert run(data)["stats"]["linked"] == 2
    data = xml(scan(extra='<referenceableParamGroupRef ref="g"/>')).replace(
        b"<run>",
        b'<referenceableParamGroup id="g"><cvParam accession="MS:1000744" '
        b'value="201"/></referenceableParamGroup><run>',
    )
    assert not run(data)["fragments"]
    with pytest.raises(ValueError, match="mzML document"):
        run(b"<not_a_spectrum/>")


def test_concurrent_arrivals_deterministic_selection_and_progress():
    """File order, not scheduling, resolves an exact tie between two valid spectra."""
    batch = FragmentBatch()
    names = [f"Q{i}.mzML" for i in range(4)]
    token = batch.begin(dict(names=names, features=[ROW], mode="POS"))["token"]
    payload = xml(scan())
    with ThreadPoolExecutor(max_workers=4) as pool:
        jobs = [
            pool.submit(batch.add, token, BytesIO(payload), len(payload), str(i))
            for i in reversed(range(4))
        ]
        assert sorted(job.result()["completed"] for job in jobs) == [1, 2, 3, 4]
    with pytest.raises(ValueError, match="duplicate"):
        batch.add(token, BytesIO(payload), len(payload), 1)
    result = batch.finish(token)
    assert [r["name"] for r in result["runs"]] == names
    assert result["fragments"][ROW["key"]]["sample"] == names[0]
    assert result["stats"]["linked"] == 4 and result["stats"]["matched"] == 1
    with pytest.raises(ValueError):
        batch.finish(token)


def test_thermo_private_copy_signed_ms2_and_cleanup(monkeypatch):
    """Test the real converter contract using only METIR's shipped synthetic mzML."""
    monkeypatch.setenv("METIR_THERMO_PARSER", sys.executable)
    payload = raw.SIGNATURE + b"stub"
    paths = []

    class Parser:
        def __init__(self, args, **kwargs):
            path = Path(args[1][3:])
            assert path.name == "input.raw" and path.read_bytes() == payload
            assert "-L=2" in args and "-f=1" in args and "-s" in args
            paths.append(path)
            self.stdout = BytesIO(FIXTURE.read_bytes())

        def __enter__(self):
            return self

        def __exit__(self, *_):
            self.stdout.close()

        def wait(self):
            return 0

        poll = wait

        def kill(self):
            pytest.fail("A completed parser should not be killed.")

    monkeypatch.setattr(fragment_link.subprocess, "Popen", Parser)
    result = run(
        payload, names=["injection 01.RAW"], features=[dict(ROW, mz=237.172, rt=1.30)]
    )
    assert not paths[0].parent.exists()
    assert result["fragments"]["POS/041"]["peaks"][3] == [143, 1900]
    with pytest.raises(ValueError, match="Finnigan"):
        run(b"not RAW", names=["injection 01.RAW"])


@pytest.mark.parametrize(
    "options",
    [
        dict(names=["../a.raw"]),
        dict(names=["C:input.raw"]),
        dict(names=["a.mgf"]),
        dict(names=["test.mzML", "TEST.raw"]),
        dict(mode="NEG"),
        dict(ppm=0),
        dict(rtWindow=math.inf),
        dict(features=[ROW, ROW]),
        dict(features=[dict(ROW, mz=math.nan)]),
        dict(features=[dict(ROW, areas={"test": 22, "test.raw": 0})]),
    ],
)
def test_invalid_requests(options):
    config = dict(mode="POS", names=["test.mzML"], features=[ROW])
    with pytest.raises(ValueError):
        FragmentBatch().begin({**config, **options})


def test_cancellation_truncation_and_xml_safety():
    """A failed or cancelled run invalidates its batch, including previous files."""
    batch = FragmentBatch()
    config = dict(mode="POS", features=[ROW], names=["a.mzML", "b.mzML"])
    data = xml(scan())
    dtd = b"<!DOCTYPE mzML><mzML/>"
    for content, length in [(data, len(data) + 1), (dtd, len(dtd))]:
        token = batch.begin(config)["token"]
        batch.add(token, BytesIO(data), len(data), 0)
        with pytest.raises(ValueError):
            batch.add(token, BytesIO(content), length, 1)
        with pytest.raises(ValueError):
            batch.finish(token)

    class Cancel(BytesIO):
        def read(self, size):
            batch.abort(token)
            return super().read(size)

    token = batch.begin(config)["token"]
    with pytest.raises(ValueError, match="cancelled"):
        batch.add(token, Cancel(data), len(data), 0)
    assert not batch._active
