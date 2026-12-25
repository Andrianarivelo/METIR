"""Offline health checks and explicit, resumable setup of local references.

The desktop and CLI use the same allowlist and the same installers. A scan
doesn't start a model, contact a provider or open a study. Only setup() may
use the network and it accepts component IDs, never paths, URLs or spectra.
"""

import importlib
from math import ceil
import sys
import tempfile
from pathlib import Path

from . import __version__, bundled, catalogs, certificates, mist_tool
from . import ms2query_tool, sirius_tool

# Names here are import names, so this also works in a frozen distribution
# without requiring pip or the package manager's metadata on the target PC.
PACKAGES = (
    "openpyxl",
    "defusedxml",
    "numpy",
    "scipy",
    "rdkit",
    "jpype",
    "jdk4py",
    "PySide6",
    "PySide6.QtWebEngineWidgets",
)
DATABASES = {
    "gnps": ("GNPS", "spectra", "Experimental MS² library."),
    "extended": (
        "Extended MS²",
        "spectra",
        "Optional measured spectra for Open-world odds.",
    ),
    "hmdb": ("HMDB", "metabolites", "Human metabolites. Noncommercial use."),
    "lipidmaps": ("LIPID MAPS", "lipids", "Structures and lipid classes."),
    "msdial_pos": ("MS-DIAL POS", "atlas", "Positive predicted lipid spectra."),
    "msdial_neg": ("MS-DIAL NEG", "atlas", "Negative predicted lipid spectra."),
    "metlin": ("METLIN", "records", "Import a licensed export in Search settings."),
    "hmdb_ms": (
        "HMDB MS²",
        "spectra",
        "Import experimental spectra in Search settings.",
    ),
}
TOOLS = {
    "mist": "MIST POS",
    "ms2query_pos": "MS2Query POS",
    "ms2query_neg": "MS2Query NEG",
    "sirius": "SIRIUS",
}
DOWNLOADS = ("bundled", *catalogs.INDEXES, *catalogs.PUBLIC, *TOOLS)


def _item(key, name, group, state, detail, size=0):
    """Keep summary information portable across JSON, CLI and frozen desktop."""
    installable = state == "missing" and key in DOWNLOADS
    return dict(
        id=key,
        name=name,
        group=group,
        state=state,
        detail=detail,
        installable=installable,
        downloadMB=int(size) if installable else 0,
    )


def _runtime():
    """Avoid starting the JVM or opening the study store on a status request."""
    missing = []
    for package in PACKAGES:
        try:
            importlib.import_module(package)
        except Exception:  # A broken native library can also raise OSError.
            missing.append(package)
    if not Path(__file__).with_name("mzmine").joinpath("engine.jar").is_file():
        missing.append("mzmine engine")
    if missing:
        remedy = (
            "Reinstall the desktop package."
            if getattr(sys, "frozen", False)
            else "Run python install.py --no-launch in the METIR folder."
        )
        return _item(
            "runtime",
            "Runtime",
            "Core",
            "error",
            f"Check {', '.join(missing)}. {remedy}",
        )
    return _item(
        "runtime",
        "Runtime",
        "Core",
        "ready",
        f"METIR {__version__}, Python {sys.version.split()[0]}, scientific packages, desktop and embedded mzmine.",
    )


def _database(catalog, key):
    """Probe one local table at a time so a broken index cannot hide the rest."""
    name, table, detail = DATABASES[key]
    try:
        flags = {source: source == key for source in catalogs.SOURCES}
        with catalog.open(flags) as active:
            if key in active:
                db, metadata = active[key]
                count = int(metadata["count"])
                # Table is a local constant. Reading a single row keeps the
                # status panel fast even on a large experimental library.
                if (
                    count < 1
                    or not db.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone()
                ):
                    raise ValueError("Empty index")
                return _item(
                    key, name, "Databases", "ready", f"{count:,} records. {detail}"
                )
    except InterruptedError:
        raise
    except Exception:
        # A local user library may have no other copy. Do not silently replace it.
        return _item(
            key,
            name,
            "Databases",
            "error",
            "Index unreadable. Check access or reimport a verified copy in Search settings.",
        )
    if key in catalogs.INDEXES:
        size = catalogs.INDEXES[key].size
        fallback = catalogs.GNPS_SIZE if key == "gnps" else catalogs.HMDB_SIZE
    elif key in catalogs.PUBLIC:
        size = catalogs.LIPID_INDEXES[key].size
        fallback = catalogs.PUBLIC[key][1]
    else:
        if key in catalogs.ASSEMBLED:
            detail += " Download them in Auto-match settings, about 2.3 GB."
        return _item(key, name, "Databases", "manual", detail)
    detail += f" Full-file fallback ~{ceil(fallback / 1e6):,} MB."
    return _item(key, name, "Databases", "missing", detail, ceil(size / 1e6))


def _weights():
    """Read the weights of Open-world odds once. A cut file must not look ready."""
    name = "Open-world odds"
    try:
        # Imported here because Doctor must also run without numpy.
        from . import open_world

        open_world.model()
    except (ImportError, OSError, ValueError) as exc:
        return _item("open_world", name, "Core", "error", str(exc))
    return _item("open_world", name, "Core", "ready", "Weights bundled with METIR.")


def _tool(key):
    """Normalize the providers' different meanings of 'available'."""
    if key == "sirius":
        info = sirius_tool.status()
        installed = info["available"]
        supported = bool(info["downloadMB"]) and not sirius_tool.ROOT.exists()
        detail = "Local CLI. Web services require a separate login and permission."
    elif key == "mist":
        info = mist_tool.status("POS")
        supported = info["available"]
        installed = supported and info["installed"]
        detail = "Local CPU model for singly charged positive ions."
    else:
        info = ms2query_tool.status(key[-3:].upper())
        installed = info["installed"]
        supported = info["supported"] or info["engineInstalled"]
        detail = "Local spectral similarity model and library."
    state = "ready" if installed else "missing" if supported else "unsupported"
    if state == "unsupported":
        detail = info.get("reason") or "Install the SIRIUS CLI and set METIR_SIRIUS."
    return _item(
        key,
        TOOLS[key],
        "Tools",
        state,
        f"{info['version']} · {detail}",
        info["downloadMB"],
    )


def report(catalog):
    """Inventory dependencies and references using only local reads."""
    missing = [key for key in bundled.FILES if not bundled.available(key)]
    items = [
        _runtime(),
        _weights(),
        _item(
            "bundled",
            "Built-in references",
            "Core",
            "missing" if missing else "ready",
            "Restore " + ", ".join(missing)
            if missing
            else "ChEBI, HMDB links, rodent records and pathway panels.",
            ceil(bundled.SIZE / 1e6),
        ),
    ]
    items.extend(_database(catalog, key) for key in DATABASES)
    for key in TOOLS:
        try:
            items.append(_tool(key))
        except OSError:
            items.append(
                _item(
                    key,
                    TOOLS[key],
                    "Tools",
                    "error",
                    "Check permissions in the local tools folder.",
                )
            )
    return dict(
        ready=all(i["state"] == "ready" for i in items if i["group"] == "Core"),
        items=items,
        downloadMB=sum(i["downloadMB"] for i in items),
        installed=[],
        errors=[],
    )


def _install(catalog, key, progress):
    """Delegate integrity checks and publication to the existing providers."""
    if key == "bundled":
        warnings = bundled.ensure({}, progress)
        if warnings:
            raise ValueError(" ".join(warnings))
    elif key in catalogs.INDEXES or key in catalogs.PUBLIC:
        catalog.install(dict(source=key, download=True, missingOnly=True), progress)
    elif key == "mist":
        mist_tool.install("POS", {"confirm": mist_tool.VERSION}, progress)
    elif key in ("ms2query_pos", "ms2query_neg"):
        ms2query_tool.install(
            key[-3:].upper(), {"confirm": ms2query_tool.VERSION}, progress
        )
    elif key == "sirius":
        sirius_tool.install({"version": sirius_tool.VERSION}, progress)
    else:
        raise ValueError("Unknown component.")


def setup(catalog, settings, progress=None):
    """Fetch only selected missing components. A retry skips prior successes."""
    sources = settings.get("sources") if isinstance(settings, dict) else None
    if (
        not isinstance(sources, list)
        or not 1 <= len(sources) <= len(DOWNLOADS)
        or set(settings) != {"sources"}
        or not all(isinstance(s, str) and s in DOWNLOADS for s in sources)
    ):
        raise ValueError("Select one or more downloadable components in Doctor.")
    tick = progress or (lambda *_: None)
    tick(0, "Checking local components")
    requested = set(sources)
    pending = [
        item
        for item in report(catalog)["items"]
        if item["id"] in requested and item["state"] != "ready"
    ]
    errors = []
    attempted = set()
    total = sum(max(1, item["downloadMB"]) for item in pending)
    completed = 0
    for item in pending:
        name, key = item["name"], item["id"]
        if not item["installable"]:
            errors.append(f"{name} · {item['detail']}")
            continue
        weight = max(1, item["downloadMB"])
        last = 0

        def update(percent, message):
            """Keep progress monotonic across retries and download mirrors."""
            nonlocal last
            last = max(last, min(percent, 100))
            tick(99 * (completed + weight * last / 100) / total, f"{name} · {message}")

        update(0, "Starting setup")
        try:
            _install(catalog, key, update)
            attempted.add(key)
        except InterruptedError:
            raise
        except Exception as exc:
            # A single failed provider should not prevent independent setup.
            errors.append(f"{name} · {exc}")
        completed += weight
    tick(99, "Verifying installed components")
    result = report(catalog)
    for item in result["items"]:
        if item["id"] in attempted:
            if item["state"] == "ready":
                result["installed"].append(item["id"])
            else:
                errors.append(f"{item['name']} · Setup incomplete. Retry Doctor.")
    result["errors"] = errors
    tick(100, "Setup finished" if not errors else "Check setup warnings")
    return result


def _console_setup(catalog, include_tools):
    """Print bounded progress, including when launched from a Windows shortcut."""
    selected = [
        item
        for item in report(catalog)["items"]
        if item["installable"] and (include_tools or item["group"] != "Tools")
    ]
    if not selected:
        return []
    sources = [item["id"] for item in selected]
    size = sum(item["downloadMB"] for item in selected)
    print(
        f"Downloading {len(sources)} components (~{size:,} MB plus runtimes or fallback files)."
    )
    for item in selected:
        print(f"  {item['name']} · ~{item['downloadMB']:,} MB")
    print("HMDB is for noncommercial use. No study data is sent.")
    last = -1

    def progress(percent, message):
        nonlocal last
        if int(percent) > last:
            last = int(percent)
            print(f"{last:3d}% {message}", flush=True)

    return setup(catalog, {"sources": sources}, progress)["errors"]


def check(*, databases=False, all_tools=False):
    """Run the numerical smoke checks even if an optional provider fails."""
    print(f"METIR {__version__} doctor  •  Python", sys.version.split()[0])
    print("Interpreter", sys.executable)
    errors = []
    catalog = catalogs.Catalog(Path.home() / ".metir")

    def step(label, task):
        try:
            detail = task()
            print("[OK]", label, detail or "")
        except Exception as exc:  # noqa: BLE001 - Run the remaining independent checks.
            errors.append(label)
            print("[FAIL]", label, exc)

    step("Secure downloads", certificates.check)
    for name in PACKAGES:
        step(
            name,
            lambda name=name: getattr(importlib.import_module(name), "__version__", ""),
        )

    # On a fresh machine, fix the interpreter before spending bandwidth on
    # model packages that cannot run. Repair bundled tables before using them.
    if databases or all_tools:
        if errors:
            print("Downloads skipped. Install the missing packages first.")
        else:
            errors.extend(_console_setup(catalog, all_tools))
            for warning in errors:
                print("[FAIL]", warning)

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
    for item in report(catalog)["items"]:
        if item["id"] == "runtime":
            continue
        size = f" (~{item['downloadMB']} MB)" if item["downloadMB"] else ""
        print(f"[{item['state'].upper()}] {item['name']}{size} · {item['detail']}")
        if item["state"] == "error" or (
            item["group"] == "Core" and item["state"] != "ready"
        ):
            errors.append(item["name"])
    print(
        "Open Doctor in METIR to set up missing components. Manual libraries are optional."
    )
    print(
        "Check the failures above. Re-run the installer for missing packages."
        if errors
        else "Ready. Launch METIR or use --browser if the native display is unavailable."
    )
    return int(bool(errors))
