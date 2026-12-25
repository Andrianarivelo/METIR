"""Offline MS2Query setup, query alignment, integrity checks and model smoke tests."""

import hashlib
import io
import json
import os

import pytest

from metir import ms2query_tool as tool


SCAN = dict(
    mz=180.1,
    peaks=[
        [50.0, 1.0],
        [76.0, 2.0],
        [94.0, 3.0],
        [96.0, 1.0],
        [108.0, 0.5],
        [114.0, 0.1],
    ],
)
BLOB = b"synthetic release fixture"


@pytest.fixture
def private(tmp_path, monkeypatch):
    """Stand in for an isolated engine. Never launch a shell or use real models."""
    monkeypatch.setattr(tool, "ROOT", tmp_path)
    signature = len(BLOB), hashlib.sha256(BLOB).hexdigest()
    monkeypatch.setattr(
        tool, "MODELS", {"POS": {"model.pt": signature}, "NEG": {"model.pt": signature}}
    )
    env, python, folder = tool._paths("POS")
    python.parent.mkdir(parents=True)
    python.touch()
    (env / ".verified").write_text(tool.VERSION)
    folder.mkdir()
    return folder / "model.pt"


def test_inventory_and_confirmation(private, monkeypatch):
    """A search and an unconfirmed install must stay offline."""
    monkeypatch.setattr(
        tool.urllib.request, "urlopen", lambda *_a, **_kw: pytest.fail("Network used")
    )
    with monkeypatch.context() as computer:
        computer.setattr(tool, "_platform", lambda: ("darwin", "x86_64"))
        assert "requires 64-bit" in tool.status("POS")["reason"]
    monkeypatch.setattr(tool, "_platform", lambda: ("linux", "x86_64"))
    with pytest.raises(ValueError, match="POS or NEG"):
        tool.status("../../bad")
    with pytest.raises(ValueError, match="Confirm"):
        tool.install("POS", {"version": "outdated"})
    with pytest.raises(ValueError, match="Install MS2Query"):
        tool.search({"POS/8": SCAN}, "POS", {})
    assert tool.status("POS")["engineInstalled"]
    assert not tool.status("POS")["available"]
    private.write_bytes(BLOB)
    assert tool.install("POS", {"confirm": tool.VERSION})["available"]
    assert not tool.status("NEG")["available"]


def test_recover_interrupted_download(private, monkeypatch):
    """A partial transfer can be resumed from the fixed Zenodo release only."""
    part = private.with_name("model.pt.part")
    part.write_bytes(BLOB[:6])

    def download(request, **kwargs):
        assert (
            request.full_url
            == "https://zenodo.org/records/13348638/files/model.pt?download=1"
        )
        assert request.get_header("Range") == "bytes=6-"
        stream = io.BytesIO(BLOB[6:])
        stream.status = 206
        stream.headers = {"Content-Range": f"bytes 6-{len(BLOB) - 1}/{len(BLOB)}"}
        return stream

    monkeypatch.setattr(tool.urllib.request, "urlopen", download)
    info = tool.install(
        "POS", {"version": tool.VERSION, "url": "https://invalid.invalid/"}
    )
    assert info["installed"] and info["downloadMB"] == 0
    assert private.read_bytes() == BLOB and not part.exists()


def test_never_load_or_publish_invalid_model(private, monkeypatch):
    """Incorrect bytes, even at the expected exact size, cannot reach pickle."""
    private.write_bytes(BLOB[::-1])
    monkeypatch.setattr(
        tool, "_run", lambda *_a, **_kw: pytest.fail("Loaded invalid weights")
    )
    with pytest.raises(ValueError, match="verification"):
        tool.search({"POS/8": SCAN}, "POS", {})
    assert not tool.status("POS")["installed"]
    assert tool.status("POS")["downloadMB"] > 0

    def download(*_args, **_kwargs):
        stream = io.BytesIO(BLOB[::-1])
        stream.status = 200
        return stream

    private.unlink()
    monkeypatch.setattr(tool.urllib.request, "urlopen", download)
    with pytest.raises(ValueError, match="SHA-256"):
        tool.install("POS", {"confirm": tool.VERSION})
    assert not private.exists()
    private.write_bytes(BLOB)
    assert tool.install("POS", {"confirm": tool.VERSION})["installed"]


def test_missing_interpreter_can_be_repaired(private, monkeypatch):
    """Keep the setup action when the model is complete but the engine is gone."""
    monkeypatch.setattr(tool, "_platform", lambda: ("win32", "x86_64"))
    private.write_bytes(BLOB)
    tool._paths("POS")[1].unlink()
    status = tool.status("POS")
    assert not status["installed"] and status["downloadMB"] > 0


def test_cancellation_reaps_the_private_process(tmp_path):
    """The job cancellation exception must survive process teardown."""

    def cancel(_seconds):
        raise InterruptedError("cancelled")

    with pytest.raises(InterruptedError, match="cancelled"):
        tool._run(
            [tool.sys.executable, "-I", "-c", "import time; time.sleep(8)"],
            tmp_path,
            cancel,
        )


def test_query_validation_no_measured_peaks(private, monkeypatch):
    """Invalid mode, charge, nonfinite or sparse spectra cannot launch the model."""
    monkeypatch.setattr(tool, "_run", lambda *_a, **_kw: pytest.fail("Worker launched"))
    scans = {
        "POS/5": dict(SCAN, charge=-1),
        "NEG/1": SCAN,
        "POS/2": dict(SCAN, mz=float("nan")),
        "POS/8": dict(SCAN, peaks=[[50, 1000], [60, 0.1], [70, 0.1], [1100, 1000]]),
        "POS/9": dict(SCAN, peaks=[[50, 1], [60, 2], [70, float("inf")]]),
    }
    res = tool.search(scans, "POS", {})
    assert not res["hits"] and res["warnings"]
    assert res["stats"]["filtered"] == len(scans)


def test_batch_privacy_alignment_and_cleanup(private, monkeypatch):
    """One local batch gets numeric scans only. No filtered row shifts a match."""
    private.write_bytes(BLOB)
    workdirs = []

    def run(args, work, heartbeat, timeout):
        workdirs.append(work)
        assert args[1] == "-I" and args[-1] == private.parent
        source = (work / "worker.py").read_text(encoding="utf-8")
        compile(source, "worker.py", "exec")
        payload = json.loads((work / "queries.json").read_text())
        assert payload["top"] == 10 and payload["ion"] == "positive"
        assert payload["queries"] == [dict(SCAN, charge=1)] * 2
        with (work / "hits.jsonl").open("wb") as stream:
            stream.write(b"[0, []]" + b"\n" + b"[1, [")
            stream.flush()
            heartbeat(1)
            stream.write(b'{"score": 0.91}]]' + b"\n")

    monkeypatch.setattr(tool, "_run", run)
    scans = {"POS/123": dict(SCAN, source="study name"), "POS/39": SCAN, "NEG/42": SCAN}
    ticks = []
    result = tool.search(
        scans, "POS", {"ms2queryTopK": 50}, lambda p, _m: ticks.append(p)
    )
    assert result["hits"] == {"POS/39": [{"score": 0.91}]}
    assert result["stats"]["matched"] == result["stats"]["filtered"] == 1
    assert ticks == sorted(ticks) and ticks[-1] == 100
    assert len(workdirs) == 1 and not workdirs[0].exists()


@pytest.mark.parametrize("line", [b"", b"[1, []]\n"])
def test_partial_or_misaligned_worker_output(private, monkeypatch, line):
    """An incomplete result can never be silently assigned a feature identity."""
    private.write_bytes(BLOB)

    def run(args, work, heartbeat, timeout):
        (work / "hits.jsonl").write_bytes(line)

    monkeypatch.setattr(tool, "_run", run)
    with pytest.raises(ValueError, match="incomplete batch|spectrum index"):
        tool.search({"POS/1": SCAN}, "POS", {})


@pytest.mark.skipif(
    os.environ.get("METIR_TEST_MS2QUERY") != "1",
    reason="Use the already verified local NEG library for the slow smoke test",
)
def test_real_model_reproduces_official_ranking():
    """Compare optimized inference against unmodified MS2Query 1.5.4 on a synthetic fixture."""
    result = tool.search({"NEG/3": SCAN}, "NEG", {"ms2queryTopK": 3})
    hits = result["hits"]["NEG/3"]
    # Independent reference from the stock MS2Library and ONNX model, release 13348683.
    assert [h["spectrumId"] for h in hits] == [111378, 41780, 40892]
    assert [h["score"] for h in hits] == pytest.approx(
        [0.320976, 0.315979, 0.315979], abs=1e-5
    )
    assert [h["key"][:14] for h in hits] == [
        "BLHCMGRVFXRYRN",
        "PVNIIMVLHYAWGP",
        "WWNNZCOKKKDOPX",
    ]
