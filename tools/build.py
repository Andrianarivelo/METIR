"""Build the native distribution on each target platform using PyInstaller."""

import sys
from pathlib import Path
import subprocess

root = Path(__file__).resolve().parents[1]
# QtWebEngine needs its helper process and resources. Keep them alongside the
# executable to avoid extracting hundreds of megabytes on every launch.
subprocess.run(
    [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onedir",
        "--name",
        "METIR",
        "--collect-data",
        "metir",
        "--hidden-import",
        "PySide6.QtWebEngineWidgets",
        "--hidden-import",
        "PySide6.QtWebEngineCore",
        "--hidden-import",
        "rdkit.Chem",
        "--exclude-module",
        "matplotlib",
        "--exclude-module",
        "pandas",
        "--exclude-module",
        "tkinter",
        "--specpath",
        "build",
        "run_metir.py",
    ],
    cwd=root,
    check=True,
)
