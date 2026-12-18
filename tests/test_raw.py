"""Local RAW import, integrity checks and deterministic concurrent alignment."""

import hashlib
import io
import sys
import zipfile
from pathlib import Path

import pytest
from defusedxml.common import DTDForbidden

from metir import raw
from metir.batches import Batches
from metir.lcms import Parameters, process

FIXTURES = Path(__file__).resolve().parents[1] / "metir" / "static"


def injection(i):
    """Use only the bundled, simulated spectra as converter output in CI."""
    return (FIXTURES / f"synthetic-{i}.mzML").read_bytes()


def test_missing_converter_and_invalid_settings(monkeypatch):
    """Do not resolve executable names from untrusted current directories."""
    monkeypatch.setenv("METIR_THERMO_PARSER", "ThermoRawFileParser")
    assert not raw.capabilities()["available"]
    config = {"mode": "POS", "names": ["run.RAW"], "settings": {}}
    with pytest.raises(ValueError, match="Install"):
        Batches().begin(config)
    with pytest.raises(ValueError, match="named"):
        Batches().begin({**config, "names": ["../run.raw"]})
    with pytest.raises(ValueError, match="parallel"):
        Batches().begin({**config, "names": ["run.mzML"], "workers": 3})
    with pytest.raises(ValueError, match="acquisition"):
        Parameters.parse({"ms1_only": "yes"})
    with pytest.raises(ValueError, match="acquisition"):
        Parameters.parse({"profile": 1})


def test_installer_requires_opt_in_and_matching_digest(tmp_path, monkeypatch):
    """A changed download must fail before extraction. No network is used."""
    monkeypatch.delenv("METIR_THERMO_PARSER", raising=False)
    target = tmp_path / "parser"
    monkeypatch.setattr(raw, "INSTALL", target)
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr(raw.PARSER, b"fixture" * 100000)
    data = stream.getvalue()
    monkeypatch.setattr(
        raw, "_archive", lambda: ("test", len(data), hashlib.sha256(data).hexdigest())
    )
    with pytest.raises(ValueError, match="Confirm"):
        raw.install({})
    monkeypatch.setattr(raw, "urlopen", lambda *a, **k: io.BytesIO(data[:-1] + b"X"))
    request = {"confirm": raw.VERSION}
    with pytest.raises(ValueError, match="SHA-256"):
        raw.install(request)
    assert not target.exists()
    monkeypatch.setattr(raw, "urlopen", lambda *a, **k: io.BytesIO(data))
    assert raw.install(request)["available"]
    assert raw.install(request)["available"]
    assert (target / raw.PARSER).read_bytes() == b"fixture" * 100000


def test_raw_stream_preserves_names_and_removes_private_copy(monkeypatch):
    """The parser only sees a fixed staging name. The study keeps the original."""
    monkeypatch.setenv("METIR_THERMO_PARSER", sys.executable)
    original = "Sample ; A.raw"
    data = raw.SIGNATURE + b"synthetic stub"
    staged = []

    class FakeParser:
        """A child with the real command interface and a simulated mzML pipe."""

        def __init__(self, args, **kwargs):
            source = Path(kwargs["cwd"]) / "input.raw"
            assert source.read_bytes() == data
            assert args == [
                sys.executable,
                f"-i={source}",
                "-s",
                "-f=1",
                "-z",
                "-p",
                "-L=1",
            ]
            assert not kwargs.get("shell")
            staged.append(source)
            self.stdout = io.BytesIO(injection(1))

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.stdout.close()

        def wait(self):
            return 0

        poll = wait

        def kill(self):
            raise AssertionError("A completed converter must not be killed.")

    monkeypatch.setattr(raw.subprocess, "Popen", FakeParser)
    jobs = Batches()
    settings = {"profile": True, "ms1_only": True}
    key = jobs.begin({"names": [original], "mode": "POS", "settings": settings})[
        "token"
    ]
    measured = jobs.add(key, io.BytesIO(data), len(data))
    assert measured["name"] == original and measured["peaks"] == 3
    assert len(staged) == 1 and not staged[0].parent.exists()
    project = jobs.finish(key)
    run = project["raw"]["POS"]["runs"][0]
    assert run["ms2"] == 0 and "ThermoRawFileParser" in run["converter"]
    assert project["files"][0]["kind"] == "Thermo RAW"
    for f in project["features"].values():
        assert list(f["areas"]) == [original]
        assert "fragment" not in f


def test_wrong_vendor_and_untrusted_mzml(monkeypatch):
    """A suffix alone never grants access to the converter or to XML entities."""
    monkeypatch.setenv("METIR_THERMO_PARSER", sys.executable)
    with pytest.raises(ValueError, match="Finnigan"):
        process(io.BytesIO(injection(1)), "sample.raw", "POS", Parameters())
    with pytest.raises(DTDForbidden):
        process(io.BytesIO(b"<!DOCTYPE mzML><mzML/>"), "bad.mzML", "POS", Parameters())


def test_out_of_order_uploads_and_progress():
    """A faster second upload must never steal the first injection's ID."""
    jobs = Batches()
    names = ["first.mzML", "second.mzML"]
    key = jobs.begin({"names": names, "mode": "POS", "workers": 2, "settings": {}})[
        "token"
    ]
    assert jobs.status(key)["progress"] == 0
    second = injection(2)
    jobs.add(key, io.BytesIO(second), len(second), "1")
    snapshot = jobs.status(key)
    assert snapshot["completed"] == 1 and snapshot["progress"] == pytest.approx(1 / 3)
    with pytest.raises(ValueError, match="duplicate"):
        jobs.add(key, io.BytesIO(second), len(second), "1")
    with pytest.raises(ValueError, match="every injection"):
        jobs.finish(key)
    first = injection(1)
    jobs.add(key, io.BytesIO(first), len(first), "0")
    assert jobs.status(key)["peaks"] == 5
    project = jobs.finish(key)
    assert project["raw"]["POS"]["workers"] == 2
    assert jobs.status(key) == {"finished": True}
    assert project["raw"]["POS"]["detectionCounts"] == [1, 2]
    assert (
        project["raw"]["POS"]["elapsedSeconds"]
        >= project["raw"]["POS"]["alignmentSeconds"]
    )
    assert [r["name"] for r in project["raw"]["POS"]["runs"]] == names
    assert project["features"]["POS/3"]["areas"]["second.mzML"] is None
    assert project["features"]["POS/3"]["areas"]["first.mzML"] > 0


def test_cancellation_releases_the_token_and_shows_measured_progress():
    """Stop at a progress boundary while a binary transfer is in progress."""
    jobs = Batches()
    key = jobs.begin({"names": ["run.mzML"], "mode": "POS", "settings": {}})["token"]

    class Reader(io.BytesIO):
        def read(self, length):
            step = jobs.status(key)["steps"][0]
            assert step["stage"] == "Receiving injection"
            jobs.abort(key)
            return super().read(length)

    source = injection(1)
    with pytest.raises(ValueError, match="cancelled"):
        jobs.add(key, Reader(source), len(source))
    with pytest.raises(ValueError, match="expired"):
        jobs.status(key)
    reports = []
    process(
        io.BytesIO(source),
        "run.mzML",
        "POS",
        Parameters(),
        lambda f, s: reports.append((f, s)),
    )
    assert [f for f, _ in reports] == sorted(f for f, _ in reports)
    assert any("scans" in s for _, s in reports)
    assert any("Resolving" in s for _, s in reports)
