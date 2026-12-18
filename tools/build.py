"""Build the native distribution on each target platform using PyInstaller."""

import sys
from pathlib import Path
import subprocess
import jpype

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
        # Include the JVM's original directory structure and JPype's support jar.
        "--collect-all",
        "jdk4py",
        "--copy-metadata",
        "jdk4py",
        "--collect-all",
        "jpype",
        "--add-data",
        str(Path(jpype.__file__).resolve().parent.parent / "org.jpype.jar") + ":.",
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
