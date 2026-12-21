"""Small, readable methods record for a portable METIR study.

The .metir snapshot is authoritative. A sidecar is generated from that exact
snapshot, preserving current settings separately from the settings used for
the last fit. Never include a second copy of the measurements or libraries.
"""

from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import re

from . import __version__

SCHEMA = "metir.study.metadata.v1"
SETTINGS_SUFFIXES = (
    "settings",
    "options",
    "config",
    "parameters",
    "preferences",
    "view",
    "styles",
)
# Some modules save their parameters alongside results in older projects.
# Pick just the parameters for these, never the numerical result tables.
RUN_FIELDS = {
    "raw": ("engine", "workers", "simulated"),
    "ions": ("ppm", "minutes"),
    "sheets": ("columns", "factors"),
    "pca": ("seed", "source"),
    "ms2Link": ("ppm", "rtWindow", "requireArea", "at"),
    "siriusRuns": ("version", "sha256", "at"),
    "matching": ("version", "release", "at", "files", "sources"),
    "statistics": (
        "factor",
        "contrasts",
        "method",
        "scaling",
        "normalization",
        "adjust",
        "covariates",
        "missing",
    ),
    "insights": ("factor", "levels", "block", "order", "anchor", "source"),
    "models": (
        "term",
        "source",
        "requestedPermutations",
        "permutations",
        "seed",
        "scaling",
        "exact",
        "factors",
        "blocks",
        "depth",
        "covariates",
    ),
    "figures": ("mode", "source", "term", "confirmed"),
}
SENSITIVE = re.compile(
    r"password|passwd|secret|token|apikey|accesskey|privatekey|credential|"
    r"authorization|cookie|sessionid|passphrase",
    re.I,
)
PAYLOADS = {
    "data",
    "base64",
    "bytes",
    "content",
    "text",
    "rawdata",
    "rows",
    "samples",
    "features",
    "areas",
    "peaks",
    "spectra",
    "svg",
    "image",
    "html",
    "notebook",
}


def _clean(value):
    """Strip credentials and attached data from nested option dictionaries."""
    if isinstance(value, dict):
        clean = {}
        for key, item in value.items():
            field = re.sub("[^a-z0-9]", "", key.lower())
            # A figure's text color and edited axis labels are style settings.
            if field == "text" and ("palette" in value or "original" in value):
                clean[key] = item
                continue
            if field in PAYLOADS or SENSITIVE.search(field):
                continue
            if field == "matrix" and isinstance(item, (dict, list)):
                continue
            if (
                field in {"gmt", "msp", "mgf", "standards"}
                and isinstance(item, str)
                and item
                and not re.fullmatch(r"[a-fA-F0-9]{64}", item)
            ):
                clean[key] = {"sha256": sha256(item.encode()).hexdigest()}
            else:
                clean[key] = _clean(item)
        return clean
    if isinstance(value, list):
        return [_clean(item) for item in value]
    return value


def _fields(record, keys):
    """Select named settings without dropping explicit false or zero values."""
    if not isinstance(record, dict):
        return {}
    return {k: record[k] for k in keys if k in record}


def _run(stage, item):
    """Collect analysis settings for one polarity, fit or saved figure."""
    if isinstance(item, list):
        return [_run(stage, row) for row in item]
    if not isinstance(item, dict):
        return {}
    config = _fields(item, RUN_FIELDS.get(stage, ()))
    for key, value in item.items():
        if key.lower().endswith(SETTINGS_SUFFIXES):
            config[key] = value
    if stage == "models" and ("design" in item or "missing" in item):
        config["design"] = _fields(
            item.get("design"), ("factors", "covariates", "blocks", "depth")
        )
        config["missing"] = _fields(
            item.get("missing"), ("policy", "replacement", "maxMissing")
        )
    if stage == "insights" and "factor" in item:
        config["score"] = _fields(item.get("score"), ("field",))
        config["neural"] = "neural" in item
    if stage == "matching" and "library" in item:
        config["library"] = _fields(item.get("library"), ("files",))
    return config


def _settings(project):
    """Mirror project paths to distinguish editable options and executed runs."""
    options = {}
    for key, value in project.items():
        if key.lower().endswith(SETTINGS_SUFFIXES) or key in {
            "view",
            "ui",
            "workspace",
        }:
            options[key] = value
        elif key == "figures" and isinstance(value, list):
            options[key] = _run(key, value)
        elif isinstance(value, dict) and key not in {
            "features",
            "samples",
            "matchFiles",
        }:
            stage = _run(key, value)
            for mode in ("POS", "NEG"):
                if mode in value:
                    run = _run(key, value[mode])
                    if run:
                        stage[mode] = run
            if stage:
                options[key] = stage
    return _clean(options)


def study_metadata(project: dict, name: str, raw: bytes) -> dict:
    """Describe the exact bytes saved, including both polarities and input names."""
    counts = dict(features=0, pinned=0, review=0, manual=0, shared=0, locked=0)
    for feature in (project.get("features") or {}).values():
        counts["features"] += 1
        if not isinstance(feature, dict):
            continue
        pin = feature.get("reference") or {}
        counts["pinned"] += bool(pin)
        counts["manual"] += bool(
            isinstance(pin, dict) and pin.get("method") == "manual"
        )
        counts["shared"] += bool(isinstance(pin, dict) and pin.get("kind") == "shared")
        counts["review"] += bool(feature.get("matchPreview"))
        counts["locked"] += bool(feature.get("matchLocked"))
    samples = project.get("samples") or {}
    counts["samples"] = {mode: len(samples.get(mode) or {}) for mode in ("POS", "NEG")}
    counts["figures"] = len(project.get("figures") or [])
    counts["boardPanels"] = len(project.get("figureBoard") or [])
    counts["history"] = len(project.get("history") or [])
    files = []
    for source in project.get("files") or []:
        entry = _fields(source, ("name", "mode", "kind", "rows", "new", "sha256"))
        if "name" in entry:
            entry["name"] = Path(str(entry["name"]).replace("\\", "/")).name
        if isinstance(entry.get("rows"), (dict, list)):
            entry["rows"] = len(entry["rows"])
        if entry:
            files.append(entry)
    return dict(
        schema=SCHEMA,
        metirVersion=__version__,
        projectVersion=project["version"],
        title=project.get("title", ""),
        studyFile=Path(name).name,
        savedAt=datetime.now(timezone.utc).isoformat(),
        sha256=sha256(raw).hexdigest(),
        bytes=len(raw),
        counts=counts,
        files=files,
        settings=_settings(project),
    )
