"""Conformance checks at the embedded Java / Python / mzML boundary."""

import gzip
from io import BytesIO
from pathlib import Path

import numpy as np
import pytest

from metir.batches import Batches
from metir.lcms import Parameters, assemble, engine, process

FIXTURES = Path(__file__).resolve().parents[1] / "metir" / "static"


def stream(i):
    return (FIXTURES / f"synthetic-{i}.mzML").read_bytes()


def test_mzmine_centroid_and_profile():
    E = engine()
    assert list(E.detect([1, 2, 3], [2, 5, 8], False, 5)[0]) == [2, 3]
    x = [100, 101, 102, 103, 104, 105, 106]
    y = [0, 1, 6, 10, 7, 1, 0]
    # The half-height crossings are 101.8 and 104 + 1/3.
    result = E.detect(x, y, True, 2)
    assert list(result[0]) == pytest.approx([(101.8 + 104 + 1 / 3) / 2])
    assert list(result[1]) == [10]
    assert not list(E.detect(x, y, True, 10)[0])


def test_adap_and_resolver():
    E = engine()
    worker = E(1.0, 0.001, 5, 50, 3, 0.05, 1.5, 0, 1.5)
    for i, n in enumerate([0, 5, 90, 120, 70, 6, 0]):
        worker.addScan(i * 0.02, [100, 100.0001, 200], [n, n / 2, 2 * n], False)
    peaks = np.asarray([list(t) for t in worker.finish()])
    # Same-scan doublets contribute the strongest observation exactly once.
    assert peaks[:, 0] == pytest.approx([100, 200])
    assert peaks[:, 1] == pytest.approx([0.06, 0.06])
    assert peaks[:, 3] == pytest.approx([349.2, 698.4])
    worker = E(1, 0.001, 5, 40, 3, 0.019, 1.5, 0, 1.5)
    for i, n in enumerate([0, 5, 90, 120, 70, 6, 70, 140, 80, 5, 0]):
        worker.addScan(i * 0.02, [100], [n], False)
    assert [row[1] for row in worker.finish()] == pytest.approx([0.06, 0.14])


def test_binary_gzip_alignment_missingness_and_dda():
    q = Parameters()
    first = process(BytesIO(stream(1)), "A.mzML", "POS", q)
    second = process(BytesIO(gzip.compress(stream(2))), "B.mzML.gz", "POS", q)
    assert first["summary"]["peaks"] == 3 and first["summary"]["matched"] == 1
    assert second["summary"]["peaks"] == 2
    p = assemble([second, first], "POS", q)
    assert len(p["features"]) == 3
    assert p["features"]["POS/1"]["rt"] == pytest.approx(71.5 / 60)
    assert p["features"]["POS/2"]["fragment"]["peaks"][3] == [143, 1900]
    assert p["features"]["POS/3"]["areas"]["B.mzML.gz"] is None
    strict = assemble([first, second], "POS", Parameters(prevalence=100))
    assert len(strict["features"]) == 2


def test_invalid_inputs_and_aborted_jobs():
    with pytest.raises(ValueError, match="No NEG"):
        process(BytesIO(stream(1)), "A.mzML", "NEG", Parameters())
    with pytest.raises(ValueError, match="Numpress"):
        process(
            BytesIO(stream(1).replace(b"1000574", b"1002312")),
            "A.mzML",
            "POS",
            Parameters(),
        )
    with pytest.raises(ValueError):
        Parameters.parse({"scans": 1})
    jobs = Batches()
    config = {"mode": "POS", "names": ["A.mzML", "B.mzML"], "settings": {}}
    token = jobs.begin(config)["token"]
    jobs.add(token, BytesIO(stream(1)), len(stream(1)))
    jobs.abort(token)
    with pytest.raises(ValueError):
        jobs.finish(token)


def test_reciprocal_landmarks_correct_stable_shift_without_changing_original_times():
    from metir.lcms import align

    def run(name, shift):
        return {
            "summary": {"name": name},
            "peaks": [{"mz": 100 + i, "rt": i * 0.5 + 1 + shift} for i in range(14)],
        }

    a, b = run("a", 0), run("b", 0.2)
    assert len(align([b, a], Parameters())) == 28
    rows = align([b, a], Parameters(correct_rt=True))
    assert len(rows) == 14
    assert b["summary"]["anchors"] == 14
    assert b["summary"]["rtShift"] == pytest.approx(0.2)
    assert rows[0]["rt"] == pytest.approx(1)
    assert rows[0]["samples"]["b"]["rt"] == pytest.approx(1.2)
    b["peaks"] = b["peaks"][:6]
    assert len(align([b, a], Parameters(correct_rt=True))) == 20
    assert b["summary"]["rtShift"] == 0


def test_fast_reader_blocks_declarations_and_preserves_groups():
    from defusedxml.common import DTDForbidden

    from metir.lcms import spectra

    with pytest.raises(ValueError, match="mobility"):
        list(spectra(BytesIO(stream(1).replace(b"1000514", b"1003008")), "POS"))
    with pytest.raises(DTDForbidden):
        list(
            spectra(
                BytesIO(b'<!DOCTYPE mzML [<!ENTITY x "123">]><mzML>&x;</mzML>'), "POS"
            )
        )
    xml = b"""<mzML><referenceableParamGroup id="g"><cvParam accession="MS:1000130"/>
    <cvParam accession="MS:1000511" value="1"/></referenceableParamGroup>
    <spectrum defaultArrayLength="0"><referenceableParamGroupRef ref="g"/>
    <cvParam accession="MS:1000016" unitAccession="UO:0000010" value="90"/>
    </spectrum></mzML>"""
    assert next(iter(spectra(BytesIO(xml), "POS")))[1] == 1.5


def test_dense_sort_ties_and_window_boundaries():
    # The high-density branch uses a stable byte-wise priority sort. A tie
    # inside one trace must keep the first observed centroid in the scan.
    w = engine()(1, 0.001, 5, 50, 3, 0.05, 1.5, 0, 1.5)
    x = np.arange(1600, dtype=float) * 0.5 + 100
    masses = np.column_stack([x, x + 0.0001]).ravel()
    for i, y in enumerate([0, 5, 90, 120, 70, 6, 0]):
        w.addScan(i * 0.02, masses, np.full_like(masses, y), False)
    rows = w.finish()
    assert len(rows) == len(x)
    assert [t[0] for t in rows] == pytest.approx(x, abs=1e-10)
    assert all(t[3] == pytest.approx(349.2) for t in rows)


def _batch(jobs, names, reuse=None, settings=None):
    """Run one batch through the job API, uploading the given fixture indices."""
    config = {
        "mode": "POS",
        "names": [n for n, _ in names],
        "settings": settings or {},
        "reuse": reuse,
    }
    token = jobs.begin(config)["token"]
    for slot, (_, i) in enumerate(names):
        jobs.add(token, BytesIO(stream(i)), len(stream(i)), slot)
    return jobs.finish(token)


def test_sample_manager_realigns_cached_runs_exactly():
    """Removing or replacing injections re-aligns cached peak lists exactly."""
    jobs = Batches()
    full = _batch(jobs, [("A.mzML", 1), ("B.mzML", 2)])
    settings = full["raw"]["POS"]["settings"]
    batch = full["raw"]["POS"]["batch"]
    assert jobs.cached({"batch": batch})["names"] == ["A.mzML", "B.mzML"]
    # Replace A by a new upload with the same name and keep B from memory.
    replaced = _batch(
        jobs,
        [("A.mzML", 2)],
        reuse={"batch": batch, "keep": ["B.mzML"]},
        settings=settings,
    )
    assert [r["name"] for r in replaced["raw"]["POS"]["runs"]] == ["A.mzML", "B.mzML"]
    assert replaced["raw"]["POS"]["runs"][0]["peaks"] == 2
    # Only the latest batch of a polarity stays in memory.
    assert jobs.cached({"batch": batch})["names"] == []
    batch = replaced["raw"]["POS"]["batch"]
    # Remove A: nothing is uploaded, B is re-aligned from memory and equals
    # a fresh alignment of that single file.
    token = jobs.begin(
        {
            "mode": "POS",
            "names": [],
            "settings": settings,
            "reuse": {"batch": batch, "keep": ["B.mzML"]},
        }
    )["token"]
    removed = jobs.finish(token)
    fresh = _batch(Batches(), [("B.mzML", 2)])

    def strip(p):
        return {k: {x: v for x, v in f.items() if x != "key"} for k, f in p["features"].items()}

    assert strip(removed) == strip(fresh)
    assert [r["name"] for r in removed["raw"]["POS"]["runs"]] == ["B.mzML"]
    batch = removed["raw"]["POS"]["batch"]
    # Different parameters or an unknown batch cannot reuse cached peaks.
    with pytest.raises(ValueError, match="original parameters"):
        jobs.begin(
            {
                "mode": "POS",
                "names": [],
                "settings": {"noise": 2000},
                "reuse": {"batch": batch, "keep": ["B.mzML"]},
            }
        )
    with pytest.raises(ValueError, match="no longer in memory"):
        jobs.begin(
            {
                "mode": "POS",
                "names": [],
                "settings": settings,
                "reuse": {"batch": "missing", "keep": ["B.mzML"]},
            }
        )
