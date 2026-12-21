"""Protect the launcher's interpreter choice without modifying any user environment."""

import os
import sys

import pytest

import install
from run_metir import local_python


def test_conda_installer_updates_and_checks_named_env(monkeypatch, tmp_path):
    """The installer may start outside the checkout or with a different Python."""
    conda = str(tmp_path / "Conda Tools" / "conda")
    monkeypatch.setenv("CONDA_EXE", conda)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["install.py", "--conda", "--no-launch"])
    calls = []

    def record(args, *, check, cwd):
        assert check and cwd == install.ROOT
        calls.append([str(arg) for arg in args])

    monkeypatch.setattr(install.subprocess, "run", record)
    install.main()
    update, doctor = calls
    assert update == [
        conda,
        "env",
        "update",
        "--name",
        "metir",
        "--file",
        "environment.yml",
    ]
    assert doctor[:2] == [conda, "run"]
    assert doctor[doctor.index("--name") + 1] == "metir"
    assert doctor[-3:] == ["python", str(install.ROOT / "run_metir.py"), "--doctor"]


def test_missing_conda_offers_alternative(monkeypatch):
    monkeypatch.delenv("CONDA_EXE", raising=False)
    monkeypatch.setattr(install.shutil, "which", lambda _: None)
    with pytest.raises(SystemExit, match="Conda was not found"):
        install.install_conda()


def test_vscode_interpreter_selection(tmp_path, monkeypatch):
    # A VS Code interpreter can be selected without a shell activation.
    monkeypatch.delenv("CONDA_DEFAULT_ENV", raising=False)
    venv = tmp_path / ".venv"
    exe = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    exe.parent.mkdir(parents=True)
    exe.touch()
    prefix = tmp_path / "conda env"
    (prefix / "conda-meta").mkdir(parents=True)

    assert local_python(tmp_path, prefix) is None
    assert local_python(tmp_path, venv) is None
    assert local_python(tmp_path, tmp_path / "system") == exe


def test_plain_install_runs_doctor_before_launch(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["install.py"])
    monkeypatch.setattr(install, "install_venv", lambda: ["local-python"])
    calls = []
    monkeypatch.setattr(
        install.subprocess, "run", lambda args, **kwargs: calls.append(args)
    )
    install.main()
    launch = ["local-python", install.ROOT / "run_metir.py"]
    assert calls == [[*launch, "--doctor"], launch]


@pytest.mark.parametrize("flag", ["--databases", "--all"])
def test_install_setup_modes_run_in_target_environment(monkeypatch, flag):
    """Forward explicit downloads to the verified desktop interpreter."""
    monkeypatch.setattr(sys, "argv", ["install.py", "--no-launch", flag])
    monkeypatch.setattr(install, "install_venv", lambda: ["local-python"])
    calls = []
    monkeypatch.setattr(
        install.subprocess, "run", lambda args, **kwargs: calls.append(args)
    )
    install.main()
    assert calls == [["local-python", install.ROOT / "run_metir.py", "--doctor", flag]]
