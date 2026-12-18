"""Non-destructive checks that run without internet or access to a study."""

import importlib
import sys
import tempfile
from pathlib import Path


def check():
    print("METIR doctor  •  Python", sys.version.split()[0])
    errors = []

    def step(label, task):
        try:
            detail = task()
            print("[OK]", label, detail or "")
        except Exception as exc:
            errors.append(label)
            print("[FAIL]", label, exc)

    for name in ("numpy", "scipy", "rdkit", "PySide6", "PySide6.QtWebEngineWidgets"):
        step(name, lambda: getattr(importlib.import_module(name), "__version__", ""))

    def analysis():
        from .demo import demo
        from .stats import explore
        from .chem import drawing

        study = demo()
        rows = [f for f in study["features"].values() if f["mode"] == "POS"]
        stats = explore(
            rows,
            study["samples"]["POS"],
            "Diet",
            ["Control", "Enriched"],
            "None",
            "Complete only",
            "Unit variance",
        )
        if not len(stats["tests"]) == 158 or not drawing("CCO"):
            raise ValueError("Unexpected demo result.")
        return "158 features, 3 effects, 32 samples and an SVG structure"

    def resources():
        from .server import STATIC, serve

        for name in ("index.html", "style.css", "studio.js", "charts.js", "mark.svg"):
            if not (STATIC / name).is_file():
                raise FileNotFoundError(name)
        with serve():
            pass
        with tempfile.TemporaryDirectory(prefix="metir-check-") as directory:
            (Path(directory) / "check").write_text("ok")

    step("Engine and molecule drawing", analysis)
    step("Interface, loopback and temporary folder", resources)
    print(
        "Re-run the installer if a check fails. For display issues try --browser."
        if errors
        else "Ready. Launch METIR or use --browser if the native display is unavailable."
    )
    return int(bool(errors))
