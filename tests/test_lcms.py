"""Conformance checks at the embedded Java / Python / mzML boundary."""

import gzip
from io import BytesIO
from pathlib import Path

import numpy as np
import pytest
from metir.batches import Batches
from metir.lcms import engine, Parameters, process, assemble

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
