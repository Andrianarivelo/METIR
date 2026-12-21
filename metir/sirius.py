"""Run a bounded SIRIUS analysis with real, feature-linked MS² spectra.

A job uses a private, fresh directory. An anonymous integer ID ties each
spectrum to an ion in this request, without exporting sample IDs or areas.
Project updates happen in the UI only after a successful validated return.
"""

from hashlib import sha256
import math
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import time

from . import sirius_results, sirius_tool
from .match_library import MatchLibrary

_RUN = threading.Lock()
PROFILES = ("orbitrap", "qtof", "fticr", "default")
METHODS = ("formula", "structure", "class", "full")
DATABASES = ("BIO", "PUBCHEM", "HMDB", "KEGG")
MAX_TIME = 24 * 3600


def _options(settings):
    """Map controls to a closed set of CLI arguments. Never accept command text."""
    method = settings.get("method", "formula")
    profile = settings.get("profile", "orbitrap")
    database = settings.get("database", "BIO")
    if method not in METHODS or profile not in PROFILES or database not in DATABASES:
        raise ValueError("Check the SIRIUS analysis, instrument profile and database.")
    if method != "formula" and settings.get("webConsent") is not True:
        raise ValueError("Confirm this run may use the SIRIUS web services.")
    ppm, ms2 = float(settings.get("ppm", 5)), float(settings.get("ms2ppm", 15))
    top = int(settings.get("top", 5))
    cores = int(settings.get("cores", min(8, os.cpu_count() or 2)))
    if not (
        0.1 <= ppm <= 100 and 0.1 <= ms2 <= 100 and 1 <= top <= 50 and 1 <= cores <= 64
    ):
        raise ValueError("Use 0.1 to 100 ppm, 1 to 50 results and 1 to 64 workers.")
    return dict(
        method=method,
        profile=profile,
        database=database,
        ppm=ppm,
        ms2ppm=ms2,
        cores=cores,
        top=top,
        spectral=method != "formula" and settings.get("spectral") is True,
    )


def _inputs(project, mode, settings):
    """Use the same measured scans and validation as local GNPS scoring."""
    features = project["features"]
    keys = project.get("targets", list(features))
    if (
        not keys
        or len(keys) != len(set(keys))
        or any(
            k not in features
            or not k.startswith(mode + "/")
            or features[k].get("mode") != mode
            or features[k].get("key") != k
            for k in keys
        )
    ):
        raise ValueError("Select measured features from one polarity.")
    cfg = {
        k: settings[k] for k in ("mgf", "ppm", "fragmentDa", "adducts") if k in settings
    }
    scans = MatchLibrary(project, mode, cfg).query_spectra()
    return {k: scans[k] for k in keys if k in scans}, len(keys)


def coverage(project, mode, settings):
    """Report only IDs with usable queries, keeping all spectra on this machine."""
    scans, total = _inputs(project, mode, settings)
    return dict(keys=list(scans), total=total)


def _mgf(scans, mode):
    """Encode measured centroid pairs, retaining polarity. No synthetic MS¹ peaks."""
    lines = []
    id_map = {}
    for i, (key, spectrum) in enumerate(scans.items(), start=1):
        peaklist = spectrum["peaks"]
        if not peaklist or not all(
            mz is not None
            and value is not None
            and math.isfinite(mz)
            and math.isfinite(value)
            and mz > 0
            and value > 0
            for mz, value in peaklist
        ):
            raise ValueError("Invalid measured MS² peak. Check the linked spectra.")
        id_map[str(i)] = key
        lines.extend(
            [
                "BEGIN IONS",
                f"FEATURE_ID={i}",
                f"TITLE=ion{i}",
                f"PEPMASS={spectrum['mz']:.12g}",
                "CHARGE=1+" if mode == "POS" else "CHARGE=1-",
                "MSLEVEL=2",
            ]
        )
        if spectrum["rt"] is not None:
            lines.append(f"RTINSECONDS={spectrum['rt'] * 60:.10g}")
        if spectrum["adduct"]:
            lines.append("ION=" + spectrum["adduct"])
        lines.extend(f"{mz:.12g} {value:.12g}" for mz, value in peaklist)
        lines.extend(["END IONS", ""])
    return ("\n".join(lines) + "\n").encode("ascii"), id_map


def _command(cli, folder, opts):
    """Compose the official SIRIUS 6 tool chain with local, absolute paths."""
    args = [
        str(cli),
        f"--cores={opts['cores']}",
        "--input",
        str(folder / "spectra.mgf"),
        "--project",
        str(folder / "run.sirius"),
        "formulas",
        "-p",
        opts["profile"],
        f"--ppm-max={opts['ppm']:g}",
        f"--ppm-max-ms2={opts['ms2ppm']:g}",
    ]
    if opts["method"] != "formula":
        args.append("fingerprints")
        if opts["method"] in ("structure", "full"):
            args.extend(["structures", "--database", opts["database"]])
        if opts["method"] in ("class", "full"):
            args.append("classes")
        if opts["spectral"]:
            args.append("spectra-search")
    return args + [
        "write-summaries",
        "--format=TSV",
        f"--top-k-summary={opts['top']}",
        "--output",
        str(folder / "summaries"),
    ]


def _execute(args, folder, count, progress):
    """Poll for cancellation. Never pass a vendor log or account details to JS."""
    with tempfile.TemporaryFile(dir=folder) as output:
        start = time.monotonic()
        proc = subprocess.Popen(
            args,
            cwd=folder,
            stdin=subprocess.DEVNULL,
            stdout=output,
            stderr=subprocess.STDOUT,
            creationflags=sirius_tool.HIDDEN,
        )
        try:
            while proc.poll() is None:
                seconds = int(time.monotonic() - start)
                if seconds > MAX_TIME:
                    raise ValueError(
                        "SIRIUS exceeded the 24-hour job limit. Try a smaller scope."
                    )
                progress(18, f"SIRIUS · {count:,} spectra · running for {seconds}s")
                try:
                    proc.wait(timeout=0.5)
                except subprocess.TimeoutExpired:
                    continue
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
        output.seek(max(0, output.tell() - 256 * 1024))
        text = output.read().decode("utf-8", "replace").lower()
        # The CLI can exit 0 on a login error, so an exit code alone is unsafe.
        if any(
            s in text
            for s in ("login error", "please login", "not logged in", "please log in")
        ):
            raise ValueError(
                "SIRIUS requires sign-in. Open SIRIUS account, log in there and check your license. Local MS² matching remains available."
            )
        if any(
            s in text
            for s in (
                "no active subscription",
                "no valid license",
                "terms of service",
                "quota exceeded",
                "license error",
            )
        ):
            raise ValueError(
                "Check your SIRIUS license, quota and accepted terms in SIRIUS account."
            )
        if proc.returncode or not (folder / "summaries").is_dir():
            raise ValueError(
                "SIRIUS produced no summaries. Check the account, selected tools, internet connection and available memory. Earlier evidence is unchanged."
            )


def run(project, mode, settings, progress):
    """Return parsed evidence and a reproducible manifest without saving study inputs."""
    options = _options(settings)
    progress(4, "Checking linked MS² spectra")
    scans, total = _inputs(project, mode, settings)
    if not scans:
        raise ValueError(
            "No compatible measured MS² spectra in this scope. Link RAW or mzML runs, or attach an MGF with matching FEATURE_ID and precursor m/z."
        )
    cli = sirius_tool.executable()
    if not cli:
        raise ValueError("Install SIRIUS in the SIRIUS tab before running.")
    if not _RUN.acquire(blocking=False):
        raise ValueError("SIRIUS is already running. Wait for the active analysis.")
    try:
        start = time.monotonic()
        with tempfile.TemporaryDirectory(prefix="metir-sirius-") as work:
            folder = Path(work).resolve()
            data, mapping = _mgf(scans, mode)
            (folder / "spectra.mgf").write_bytes(data)
            progress(12, f"Starting SIRIUS for {len(mapping):,} of {total:,} features")
            _execute(_command(cli, folder, options), folder, len(mapping), progress)
            progress(90, "Linking results to original feature IDs")
            result = sirius_results.read(
                folder / "summaries", list(scans), id_map=mapping
            )
            stats = result["stats"]
            if stats["unmapped"] and not result["features"]:
                raise ValueError(
                    "No SIRIUS mappingFeatureId matched the submitted scans. Earlier evidence is unchanged."
                )
            if options["method"] in ("structure", "full") and not stats["structures"]:
                result["warnings"].append(
                    "No structure hits. Check the SIRIUS license, database and scan quality. Formula or class results do not identify a structure."
                )
            stats.update(
                scope=total,
                missingMS2=total - len(scans),
                seconds=round(time.monotonic() - start, 2),
            )
            progress(99, "Preparing SIRIUS evidence")
            result.update(
                options=options,
                version=sirius_tool.status()["version"],
                sha256=sha256(data).hexdigest(),
                submitted=list(scans),
            )
            return result
    finally:
        _RUN.release()
