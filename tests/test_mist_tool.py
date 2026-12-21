"""MIST runs offline, in its own CPU environment, with verified inputs only."""

from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import sys
from types import SimpleNamespace

import pytest

from metir import mist_tool as tool
from metir.mist_worker import _ion


@pytest.fixture
def local(monkeypatch, tmp_path):
    """Provide a fake installation root without touching any installed model."""
    monkeypatch.setattr(tool, "ROOT", tmp_path)
    monkeypatch.setattr(tool, "platform", SimpleNamespace(machine=lambda: "AMD64"))
    monkeypatch.setattr(
        tool,
        "sys",
        SimpleNamespace(
            platform="win32",
            version_info=(3, 12),
            executable=sys.executable,
        ),
    )
    monkeypatch.setattr(
        tool,
        "FILES",
        {
            f: (f"https://example.invalid/{f}", len(f), sha256(f.encode()).hexdigest())
            for f in (tool.SOURCE, tool.MODEL)
        },
    )
    return tmp_path


def _unexpected(*args, **kwargs):
    pytest.fail("No network or process expected here")


def _install_fixture(folder):
    """Write tiny test bytes under a private temporary directory."""
    (folder / tool.RUNTIME).parent.mkdir(parents=True)
    (folder / tool.RUNTIME).touch()
    (folder / "ready").write_text(tool.VERSION)
    for name in tool.FILES:
        (folder / name).write_bytes(name.encode())


def test_polarity_version_and_offline_status(local, monkeypatch):
    monkeypatch.setattr(tool.urllib.request, "urlopen", _unexpected)
    monkeypatch.setattr(tool, "_worker", _unexpected)
    assert tool.status("POS")["available"] and not tool.status("POS")["installed"]
    assert not tool.status("NEG")["available"]
    with pytest.raises(ValueError, match="positive"):
        tool.install("NEG", {"confirm": tool.VERSION})
    for settings in ({}, {"confirm": "wrong"}, {"confirm": tool.VERSION, "path": "x"}):
        with pytest.raises(ValueError, match="Confirm"):
            tool.install("POS", settings)
    with pytest.raises(ValueError, match="Install"):
        tool.search(tool._probe()["scans"], "POS")
    _install_fixture(local)
    assert tool.status("POS")["installed"]
    (local / tool.SOURCE).write_bytes(b"X" * len(tool.SOURCE))
    with pytest.raises(ValueError, match="verification"):
        tool.search(tool._probe()["scans"], "POS")
    assert not tool.status("POS")["installed"]


def test_installer_requires_successful_inference(local, monkeypatch):
    """Never expose a half-installed environment as usable."""
    for name in tool.FILES:
        (local / name).write_bytes(name.encode())
    commands = []

    def fake_process(command, *_):
        commands.append(command)
        if "venv" in command:
            (local / tool.RUNTIME).parent.mkdir(parents=True, exist_ok=True)
            (local / tool.RUNTIME).touch()

    monkeypatch.setattr(tool, "_process", fake_process)
    monkeypatch.setattr(tool, "_worker", lambda *a, **k: {"hits": {}})
    options = dict(version=tool.VERSION, confirm=tool.VERSION)
    with pytest.raises(ValueError, match="fingerprint"):
        tool.install("POS", options)
    assert not tool.status("POS")["installed"]
    assert all("--only-binary=:all:" in cmd for cmd in commands if "pip" in cmd)
    assert any("https://download.pytorch.org/whl/cpu" in cmd for cmd in commands)
    monkeypatch.setattr(tool, "_worker", lambda *a, **k: {"hits": {"POS/probe": [1]}})
    assert tool.install("POS", options)["installed"]


@pytest.mark.parametrize("data", [b"short", b"!" * len(tool.MODEL), b"X" * 999])
def test_corrupt_or_unexpected_download_discarded(local, monkeypatch, data):
    class Response(BytesIO):
        def geturl(self):
            return tool.FILES[tool.MODEL][0]

    monkeypatch.setattr(tool.urllib.request, "urlopen", lambda *a, **k: Response(data))
    with pytest.raises(ValueError, match="size|verification"):
        tool._download(tool.MODEL, 10, 50, lambda *_: None)
    assert not list(local.iterdir())


@pytest.mark.parametrize(
    "settings",
    [
        {"url": "https://example.invalid"},
        {"executable": "python"},
        {"ppm": True},
        {"ppm": float("nan")},
        {"fragmentPpm": 200},
        {"minPeaks": 1.5},
        {"minPeaks": 11},
        {"instrument": "bad"},
    ],
)
def test_bad_options_rejected(settings):
    with pytest.raises(ValueError):
        tool._request(tool._probe()["scans"], settings)


def test_scan_bounds_and_whitelisted_payload():
    scans = tool._probe()["scans"]
    scan = scans["POS/probe"]
    scan.update(source="sensitive", rt=23, path="bad")
    scan["candidates"][0]["comment"] = "private"
    original = deepcopy(scans)
    request = tool._request(scans, {"ppm": 4.5, "minPeaks": 4})
    assert request["settings"]["fragmentPpm"] == 20
    clean = request["scans"]["POS/probe"]
    assert not {"source", "rt", "path"} & clean.keys()
    assert "comment" not in clean["candidates"][0]
    assert scans == original
    for field, value in (
        ("mz", -1),
        ("peaks", [[1, float("inf")]]),
        ("peaks", [[55, -1]]),
        ("peaks", [[100]]),
        ("candidates", [{"key": "bad"}]),
        ("charge", True),
    ):
        with pytest.raises(ValueError):
            tool._request({"POS/test": dict(scan, **{field: value})}, {})
    with pytest.raises(ValueError):
        tool._request({"NEG/test": scan}, {})


def test_adduct_aliases():
    assert _ion("[M+NH3+H]+") == _ion("[M+H3N+H]+") == "[M+NH4]+"
    assert _ion("[M+H-H2O]+") == "[M-H2O+H]+"
    assert _ion("[2M+H]+") is None and _ion("[M-H]-") is None


def test_cancel_idle_subprocess(local):
    """A cancellation must not have to wait for the next inferred batch."""
    calls = []

    def cancel(n, msg):
        calls.append(n)
        if len(calls) > 1:
            raise InterruptedError("cancelled")

    with pytest.raises(InterruptedError):
        tool._process(
            [sys.executable, "-I", "-c", "import time; time.sleep(20)"],
            cancel,
            4,
            "Starting",
            timeout=5,
        )


@pytest.mark.skipif(not tool.status("POS")["installed"], reason="MIST not installed")
def test_real_offline_cpu_inference(monkeypatch):
    """Use only the optional verified local model and synthetic test peaks."""
    monkeypatch.setattr(tool.urllib.request, "urlopen", _unexpected)
    scans = tool._probe()["scans"]
    scan = scans["POS/probe"]
    candidate = scan["candidates"][0]
    scans["POS/wrong-precursor"] = dict(scan, mz=211.123)
    scans["POS/wrong-charge"] = dict(scan, charge=2)
    scans["POS/precursor-only"] = dict(scan, peaks=[[scan["mz"], 90]])
    scans["POS/no-peaks"] = dict(scan, peaks=[])
    scans["POS/bad-formula"] = dict(scan, candidates=[dict(candidate, formula="C7H9N")])
    scans["POS/bad-key"] = dict(scan, candidates=[dict(candidate, key="Z" * 14)])
    # A constitutional isomer shares the subformula inference with the probe.
    scan["candidates"].append(
        dict(
            candidate,
            name="Isomer",
            smiles="Cn1cnc2c1c(=O)[nH]c(=O)n2CC",
            key="QCJOEPKBQHHYNX-UHFFFAOYSA-N",
        )
    )
    original = deepcopy(scans)
    steps = []
    result = tool.search(scans, "POS", {}, lambda n, _: steps.append(n))
    assert scans == original
    assert steps == sorted(steps) and steps[-1] == 100
    assert set(result["hits"]) == {"POS/probe"}
    first, second = result["hits"]["POS/probe"]
    assert first["key"] == candidate["key"] and first["assigned"] == 4
    assert first["score"] == pytest.approx(0.98437, abs=0.001)
    assert 0 < second["score"] < first["score"] <= 1
    assert first["rank"] == 1 and second["rank"] == 2
    assert result["stats"]["formulas"] == 1
    for key in (
        "precursorMismatch",
        "unsupportedAdduct",
        "insufficientFragments",
        "unsupportedFormula",
        "invalidStructure",
        "noPeaks",
    ):
        assert result["stats"][key] > 0
