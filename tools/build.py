"""Build the native distribution on each target platform using PyInstaller."""

import shutil
import subprocess
import sys
from pathlib import Path

import jpype
from PIL import Image
from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

root = Path(__file__).resolve().parents[1]


def include_conda_runtime():
    """Copy the Windows stdlib dependencies missing in unactivated Conda venvs.

    PyInstaller can find the extension modules without discovering their DLLs.
    Use the base interpreter's binaries exclusively. Preserve any bundled
    copies already selected by PyInstaller for this exact environment.
    """
    prefix = Path(sys.base_prefix)
    if sys.platform != "win32" or not (prefix / "conda-meta").is_dir():
        return
    target = root / "dist" / "METIR" / "_internal"
    for name in (
        "liblzma.dll",
        "libbz2.dll",
        "libcrypto-3-x64.dll",
        "libssl-3-x64.dll",
        "ffi.dll",
        "libexpat.dll",
        "sqlite3.dll",
    ):
        source = prefix / "Library" / "bin" / name
        if source.is_file() and not (target / name).exists():
            shutil.copy2(source, target / name)


def make_icon():
    """Render the same vector mark for Explorer, Finder and Linux menus."""
    out = root / "build" / "METIR.png"
    out.parent.mkdir(exist_ok=True)
    image = QImage(1024, 1024, QImage.Format_ARGB32)
    image.fill(0)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setBrush(QColor("#0b1524"))
    painter.drawRoundedRect(QRectF(16, 16, 992, 992), 225, 225)
    mark = QSvgRenderer(str(root / "metir/static/mark.svg"))
    mark.render(painter, QRectF(90, 90, 844, 844))
    painter.end()
    if not mark.isValid() or not image.save(str(out)):
        raise RuntimeError("Could not render the application icon")
    return out


icon = make_icon()
options = []
if sys.platform == "darwin":
    with Image.open(icon) as img:
        img.save(icon.with_suffix(".icns"))
    options = [
        "--windowed",
        "--osx-bundle-identifier",
        "org.metir.studio",
        "--icon",
        str(icon.with_suffix(".icns")),
    ]
elif sys.platform == "win32":
    with Image.open(icon) as img:
        img.save(icon.with_suffix(".ico"))
    # Keep console output when launched from PowerShell for diagnostics.
    options = ["--hide-console", "hide-early", "--icon", str(icon.with_suffix(".ico"))]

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
        *options,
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
        "--collect-data",
        "certifi",
        # The isolated MIST environment executes this worker as Python source.
        "--add-data",
        str(root / "metir/mist_worker.py") + ":metir",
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
include_conda_runtime()
