"""Collect dependency notices supplied by the wheels in the build environment."""

from pathlib import Path
import importlib.metadata
import json
import sys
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
    "certifi",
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


def conda_notices():
    """Preserve notices for native Windows libraries from the build environment."""
    if sys.platform != "win32":
        return
    manifests = Path(sys.base_prefix) / "conda-meta"
    for package in ("bzip2", "libexpat", "libffi", "openssl", "sqlite", "xz", "zlib"):
        for record in manifests.glob(package + "-*.json"):
            meta = json.loads(record.read_text(encoding="utf-8"))
            source = (meta.get("link") or {}).get("source")
            if not source or meta.get("name") != package:
                continue
            notices = Path(source) / "info" / "licenses"
            if notices.is_dir():
                shutil.copytree(notices, folder / record.stem, dirs_exist_ok=True)


conda_notices()
