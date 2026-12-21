"""Regression checks for source launches from a different Python environment."""

import os
import subprocess
import sys
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import pytest

# The IDE script lives outside the installed metir package. Load that exact
# checkout even when pytest's console entry point omits it from sys.path.
ROOT = Path(__file__).resolve().parents[1]
spec = spec_from_file_location("run_metir", ROOT / "run_metir.py")
run_metir = module_from_spec(spec)
spec.loader.exec_module(run_metir)


@pytest.mark.parametrize("stage", ["headers", "body"])
def test_closed_display_abandons_only_the_outgoing_response(stage):
    """A closed view cannot receive a pending preview or acknowledgement."""
    from unittest.mock import Mock

    from metir.server import Handler

    client = Mock()
    send = client.end_headers if stage == "headers" else client.wfile.write
    send.side_effect = ConnectionAbortedError("view closed")
    Handler.send(client, b"{}", "application/json")
    assert client.close_connection is True
    send.assert_called_once()
    if stage == "headers":
        client.wfile.write.assert_not_called()
    send.side_effect = OSError("unexpected error")
    with pytest.raises(OSError, match="unexpected"):
        Handler.send(client, b"{}", "application/json")


def test_desktop_compositing_preserves_other_webengine_settings(monkeypatch):
    """Avoid GPU composition on Windows without turning off canvas acceleration."""
    from metir.__main__ import DEFAULT_COMPOSITING, configure_compositing

    assert DEFAULT_COMPOSITING == ("software" if sys.platform == "win32" else "auto")
    key = "QTWEBENGINE_CHROMIUM_FLAGS"
    monkeypatch.setenv(key, "--lang=fr")
    configure_compositing("auto")
    assert os.environ[key] == "--lang=fr"
    configure_compositing("software")
    configure_compositing("software")
    assert os.environ[key] == "--lang=fr --disable-gpu-compositing"
    monkeypatch.setenv(key, "--disable-gpu")
    configure_compositing("software")
    assert os.environ[key] == "--disable-gpu"


@pytest.mark.skipif(sys.platform != "win32", reason="Windows desktop regression")
def test_native_renderer_recovery():
    """Isolate Qt from the test process and the user's active project library."""
    result = subprocess.run(
        [sys.executable, "-u", str(ROOT / "tools" / "check_desktop_recovery.py")],
        cwd=ROOT,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        env=dict(os.environ, PYTHONUTF8="1"),
        timeout=120,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.count("PASS") == 3


def test_missing_rdkit_uses_named_conda_environment(tmp_path, monkeypatch):
    """Reproduce an editor using base Python with no project .venv."""
    base = tmp_path / "Conda installation"
    monkeypatch.setenv("CONDA_EXE", str(base / "Scripts" / "conda.exe"))
    monkeypatch.setattr(run_metir, "find_spec", lambda name: name != "rdkit")
    target = (
        base / "envs" / "metir" / ("python.exe" if os.name == "nt" else "bin/python")
    )
    target.parent.mkdir(parents=True)
    target.touch()
    assert run_metir.source_python(tmp_path) == target


def test_environment_precedence(tmp_path, monkeypatch):
    """A working interpreter stays active unless this checkout has a .venv."""
    monkeypatch.setattr(sys, "prefix", str(tmp_path / "plain-python"))
    monkeypatch.setattr(run_metir, "find_spec", lambda name: True)
    assert run_metir.source_python(tmp_path) is None
    local = tmp_path / ".venv"
    target = local / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    target.parent.mkdir(parents=True)
    target.touch()
    assert run_metir.source_python(tmp_path) == target
    monkeypatch.setattr(sys, "prefix", str(local))
    assert run_metir.source_python(tmp_path) is None


def test_no_relaunch_into_same_incomplete_environment(tmp_path, monkeypatch):
    """A broken environment should reach diagnostics without starting a loop."""
    monkeypatch.setattr(run_metir, "find_spec", lambda name: None)
    monkeypatch.setattr(run_metir, "conda_environments", lambda: [Path(sys.prefix)])
    assert run_metir.source_python(tmp_path) is None


def test_missing_packages_do_not_disable_diagnostics():
    """-S simulates a fresh Python with no site-packages, independent of Conda."""
    for args, message in (
        (["--doctor"], "[FAIL] rdkit"),
        ([], "python install.py --no-launch"),
    ):
        result = subprocess.run(
            [sys.executable, "-S", "-m", "metir", *args],
            check=False,
            cwd=ROOT,
            env=dict(os.environ, PYTHONPATH="", PYTHONUTF8="1"),
            capture_output=True,
            encoding="utf-8",
            timeout=20,
        )
        assert result.returncode == 1
        assert message in result.stdout + result.stderr
        assert "Traceback" not in result.stderr
