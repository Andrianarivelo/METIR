"""Collect dependency notices supplied by the wheels in the build environment."""

from pathlib import Path
import importlib.metadata
import shutil
import sysconfig

root = Path(__file__).resolve().parents[1]
folder = root / "dist" / "METIR" / "licenses"
for name in (
    "PySide6",
    "PySide6_Addons",
    "PySide6_Essentials",
    "shiboken6",
    "numpy",
    "scipy",
    "rdkit",
    "pillow",
    "pyinstaller",
    "packaging",
    "jdk4py",
    "JPype1",
    "openpyxl",
    "et_xmlfile",
    "defusedxml",
):
    dist = importlib.metadata.distribution(name)
    target = folder / (name + "-" + dist.version)
    target.mkdir(exist_ok=True, parents=True)
    for f in dist.files or []:
        if (
            f.name.lower().startswith(
                ("license", "licence", "copying", "notice", "copyright")
            )
            and f.locate().is_file()
        ):
            shutil.copyfile(f.locate(), target / str(f).replace("/", "_"))
stdlib = Path(sysconfig.get_path("stdlib")) / "LICENSE.txt"
if stdlib.is_file():
    shutil.copyfile(stdlib, folder / "Python-LICENSE.txt")
