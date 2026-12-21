"""Start METIR from an editor, including one using a bare Python interpreter."""

import os
import subprocess
import sys
from importlib.util import find_spec
from pathlib import Path


def conda_environments():
    """Find named metir environments even when an IDE hasn't activated Conda."""
    home = Path.home()
    if os.environ.get("CONDA_EXE"):
        yield Path(os.environ["CONDA_EXE"]).parent.parent / "envs" / "metir"
    yield Path(sys.base_prefix) / "envs" / "metir"
    yield home / ".conda" / "envs" / "metir"
    for distribution in ("miniconda3", "anaconda3", "miniforge3"):
        yield home / distribution / "envs" / "metir"


def local_python(root, prefix):
    """Keep the editor's selected Conda interpreter, even without activation."""
    local = root / ".venv"
    if (prefix / "conda-meta").is_dir() or prefix.resolve() == local.resolve():
        return None
    python = local / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    return python if python.is_file() else None


def source_python(root):
    """Prefer the installed checkout, then a working editor Python, then Conda."""
    active = Path(sys.prefix).resolve()
    python = local_python(root, active)
    if python:
        return python

    # Check availability before importing native extensions into this process.
    # Leave an already configured interpreter alone, including custom installs.
    required = ("rdkit", "numpy", "scipy", "defusedxml", "openpyxl", "jpype", "jdk4py")
    if not any(flag in sys.argv for flag in ("--serve", "--browser")):
        required += ("PySide6",)
    if all(find_spec(name) for name in required):
        return None
    # A Conda base interpreter may not have the packages installed.
    local = root / ".venv"
    fallback = local / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if fallback.is_file() and local.resolve() != active:
        return fallback
    for env in conda_environments():
        python = env / ("python.exe" if os.name == "nt" else "bin/python")
        if python.is_file() and env.resolve() != active:
            return python
    return None


def launch():
    """Forward arguments and the app's exit status, switching at most once."""
    if not getattr(sys, "frozen", False) and not os.environ.pop(
        "_METIR_RELAUNCHED", ""
    ):
        script = Path(__file__).resolve()
        python = source_python(script.parent)
        if python:
            args = [str(python), str(script), *sys.argv[1:]]
            env = dict(os.environ, _METIR_RELAUNCHED="1")
            if os.name == "nt":
                # Windows execv can detach from the terminal and split spaced paths.
                raise SystemExit(subprocess.run(args, env=env, check=False).returncode)
            os.execve(python, args, env)

    from metir.__main__ import main

    main()


if __name__ == "__main__":
    launch()
