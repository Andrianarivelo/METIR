"""Non-destructive checks that run without internet or access to a study."""

import importlib
import sys
import tempfile
from pathlib import Path


def check():
    print("METIR doctor  •  Python", sys.version.split()[0])
    print("Interpreter", sys.executable)
    errors = []

    def step(label, task):
        try:
            detail = task()
            print("[OK]", label, detail or "")
        except Exception as exc:  # noqa: BLE001 - Run the remaining independent checks.
            errors.append(label)
            print("[FAIL]", label, exc)

    for name in (
        "openpyxl",
        "defusedxml",
        "numpy",
        "scipy",
        "rdkit",
        "PySide6",
        "PySide6.QtWebEngineWidgets",
    ):
        step(
            name,
            lambda name=name: getattr(importlib.import_module(name), "__version__", ""),
        )

    def analysis():
        from .chem import drawing
        from .demo import demo
        from .stats import explore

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
        from .dual import run

        combined = run(study, {})
        if (
            not any(r["status"] == "Key" for r in combined["links"])
            or "<svg" not in combined["report"]
        ):
            raise ValueError("Check the two-mode reference study and report.")
        return "158 features, 3 effects, 32 samples, SVG structure and RPOS/RNEG report"

    def resources():
        from .server import STATIC, serve
        from . import hmdb, rodent

        if not hmdb.crossrefs("16828") or not rodent.lookup(
            "ATHGHQPFGPMSJY-UHFFFAOYSA-N"
        ):
            raise ValueError(
                "Check the installed HMDB links and rodent reference index."
            )

        for name in (
            "index.html",
            "style.css",
            "studio.js",
            "picker.js",
            "feature_labels.js",
            "matching.js",
            "match_review.js",
            "matching.css",
            "sirius.js",
            "sirius.css",
            "charts.js",
            "results.js",
            "lcms.js",
            "library.js",
            "workflow.js",
            "sheet.js",
            "grid_edit.js",
            "reference.js",
            "insights.js",
            "discovery.css",
            "tour.js",
            "tour.css",
            "processing.js",
            "plots.js",
            "plots.css",
            "formats.js",
            "blocks.js",
            "pathways.js",
            "pathways.css",
            "dual.js",
            "dual.css",
            "motion.css",
            "motion.js",
            "pulse.svg",
            "block_charts.js",
            "blocks.css",
            "manual.html",
            "manual.css",
            "manual.js",
            *(
                f"guide-{name}.gif"
                for name in (
                    "board",
                    "blocks",
                    "pathways",
                    "dual",
                    "insights",
                    "mapping",
                    "matching",
                    "metadata",
                    "model",
                    "quality",
                    "raw",
                    "review",
                    "spectra",
                    "statistics",
                    "style",
                )
            ),
            "writers.js",
            "DejaVuSans.ttf",
            "study_pca.js",
            "study_pca.css",
            "workflow.css",
            "synthetic-1.mzML",
            "synthetic-2.mzML",
            "mark.svg",
        ):
            if not (STATIC / name).is_file():
                raise FileNotFoundError(name)
        with serve():
            pass
        with tempfile.TemporaryDirectory(prefix="metir-check-") as directory:
            (Path(directory) / "check").write_text("ok")

    def raw():
        from .lcms import engine

        masses = engine().detect([100.0, 200.0], [3.0, 5.0], False, 5.0)
        if list(masses[0]) != [200.0]:
            raise ValueError("Embedded centroid detection failed.")
        return "mzmine 4.11.15 adapted core · in-process JVM"

    def reference():
        from .reference import lookup

        results = lookup("CHEBI:16828")
        if not results["records"] or results["records"][0]["formula"] != "C11H12N2O2":
            raise ValueError("Missing or invalid ChEBI index.")
        return f"ChEBI {results['release']} · {results['size']:,} records"

    def panels():
        from .pathways import _catalog, _crosswalk

        sets = _catalog("panels", "")
        codes = set(_crosswalk().values())
        if len(sets) != 24 or any(not set(s[2]) <= codes for s in sets):
            raise ValueError("Check the pathway panels and ChEBI identifiers.")
        return f"{len(sets)} offline panels"

    step("Offline reference library", reference)
    step("Pathway comparisons", panels)
    step("Embedded LC-MS detection", raw)
    step("Engine and molecule drawing", analysis)
    step("Interface, loopback and temporary folder", resources)
    print(
        "Re-run the installer if a check fails. For display issues try --browser."
        if errors
        else "Ready. Launch METIR or use --browser if the native display is unavailable."
    )
    return int(bool(errors))
