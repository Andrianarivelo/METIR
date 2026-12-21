"""Install and run the local-only Coley group MIST CPU model.

Only the installer uses the network. A scan, its candidate list and the
predicted similarities travel over local pipes, never through an argument,
temporary study file, remote request or system Python package installation.
"""

from hashlib import sha256
import json
import math
import os
from pathlib import Path
import platform
import queue
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request


REVISION = "16611b064d6879e1ee6e50a4f97413940835f3e4"
VERSION = "1.0.0-" + REVISION[:8] + "-canopus-noaug"
ROOT = Path.home() / ".metir" / "tools" / ("mist-" + VERSION)
SOURCE = "source.zip"
MODEL = "mist_canopus_noaug.ckpt"
RECORD = "10.5281/zenodo.24964821"
# Archive pinned at a specific commit. The CANOPUS digest is published in
# that commit's src/mist/artifacts.json. No generic deserialization is needed.
FILES = {
    SOURCE: (
        f"https://codeload.github.com/coleygroup/MIST/zip/{REVISION}",
        146329,
        "3f0da2aa43d043a0f825566eabcebe7824546df064997d738a3469e8046f8c27",
    ),
    MODEL: (
        f"https://zenodo.org/records/24964821/files/{MODEL}",
        289222983,
        "ff1f6897ca3b77eeed5ee17efc46ede61f80db0579bf028fffb85b86cb07752c",
    ),
}
DOWNLOAD_MB = 480
WORKER = Path(__file__).with_name("mist_worker.py").resolve()
RUNTIME = Path("runtime") / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
DEFAULTS = {"ppm": 10, "fragmentPpm": 20, "minPeaks": 3, "instrument": "Unknown"}
MAX_SCANS = 10_000
MAX_PEAKS = 2_000_000
MAX_CANDIDATES = 120_000
_INSTALL = threading.Lock()


def _managed_python():
    """A frozen app executable cannot run 'python -m venv'."""
    compatible_python = (3, 11) <= sys.version_info[:2] <= (3, 13)
    return getattr(sys, "frozen", False) or not compatible_python


def _verified(path, filename):
    """Verify exact bytes before importing code or reading a checkpoint."""
    _, size, digest = FILES[filename]
    if not path.is_file() or path.stat().st_size != size:
        return False
    hasher = sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            hasher.update(chunk)
    return hasher.hexdigest() == digest


def status(mode):
    """Check local readiness without starting Python, PyTorch or any download."""
    reason = ""
    if mode != "POS":
        reason = "MIST supports positive, singly charged ions only."
    elif sys.platform not in {"win32", "linux"} or platform.machine().lower() not in {
        "amd64",
        "x86_64",
    }:
        reason = "The MIST CPU installer needs x86-64 Windows or Linux."
    elif not WORKER.is_file():
        reason = "The MIST worker is missing. Reinstall METIR."
    try:
        installed = (
            (ROOT / RUNTIME).is_file()
            and (ROOT / "ready").read_text(encoding="ascii") == VERSION
            and all(
                (ROOT / filename).stat().st_size == spec[1]
                for filename, spec in FILES.items()
            )
        )
    except (OSError, UnicodeError):
        installed = False
    return dict(
        mode=mode,
        installed=installed,
        available=not reason,
        reason=reason,
        version=VERSION,
        downloadMB=(DOWNLOAD_MB + (70 if _managed_python() else 0))
        if not reason
        else 0,
        record=RECORD,
        device="CPU",
    )


def _download(filename, start, end, report):
    """Stream a bounded HTTPS artifact, then atomically publish verified bytes."""
    url, size, _ = FILES[filename]
    destination = ROOT / filename
    if _verified(destination, filename):
        return
    title = "MIST source" if filename == SOURCE else "CANOPUS checkpoint"
    report(start, f"Downloading {title}")
    request = urllib.request.Request(url, headers={"User-Agent": "METIR/1.0"})
    with tempfile.TemporaryDirectory(dir=ROOT) as folder:
        path = Path(folder) / filename
        try:
            with (
                urllib.request.urlopen(request, timeout=90) as stream,
                path.open("wb") as target,
            ):
                if stream.geturl().split(":", 1)[0] != "https":
                    raise ValueError(f"{title} did not use HTTPS.")
                while chunk := stream.read(1024 * 1024):
                    if target.tell() + len(chunk) > size:
                        raise ValueError(f"{title} exceeded its published size.")
                    target.write(chunk)
                    n = target.tell()
                    report(
                        start + int((end - start) * n / size),
                        f"{title} · {n / 1e6:.1f} of {size / 1e6:.1f} MB",
                    )
        except InterruptedError:
            raise
        except OSError as exc:
            raise ValueError(
                f"Could not download {title}. Check your network and disk space."
            ) from exc
        if not _verified(path, filename):
            raise ValueError(
                f"{title} failed SHA-256 verification. Retry installation."
            )
        path.replace(destination)


def _process(command, report, percent, message, payload=None, timeout=1200):
    """Relay progress while retaining cancellation during imports and CPU work."""
    report(percent, message)
    deadline = time.monotonic() + timeout
    # -I avoids implicit imports from the current directory and user packages.
    # Keep BLAS work bounded while MIST batches run on the CPU.
    env = dict(
        os.environ,
        OPENBLAS_NUM_THREADS="1",
        MKL_NUM_THREADS="4",
        OMP_NUM_THREADS="4",
        CUDA_VISIBLE_DEVICES="",
    )
    with subprocess.Popen(
        command,
        cwd=ROOT,
        env=env,
        creationflags=HIDDEN,
        stdin=subprocess.PIPE if payload is not None else subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    ) as process:
        lines = queue.Queue()

        def relay():
            """Use ordinary pipes on Windows, where select cannot poll a pipe."""
            try:
                if payload is not None:
                    with process.stdin as target:
                        target.write(payload)
                for line in process.stdout:
                    if line.startswith(b"@mist "):
                        lines.put(line[6:])
            except OSError:
                pass
            finally:
                lines.put(None)

        reader = threading.Thread(target=relay, daemon=True)
        reader.start()
        result = None
        try:
            while True:
                if time.monotonic() > deadline:
                    raise ValueError(
                        f"{message} timed out. Try a smaller batch or retry."
                    )
                try:
                    line = lines.get(timeout=0.5)
                except queue.Empty:
                    report(percent, message)
                    continue
                if line is None:
                    break
                update = json.loads(line)
                if "result" in update:
                    result = update["result"]
                elif payload is not None:
                    percent = max(percent, update["progress"])
                    if percent == update["progress"]:
                        message = update["message"]
                    report(percent, message)
            try:
                status_code = process.wait(timeout=10)
            except subprocess.TimeoutExpired as exc:
                raise ValueError(
                    f"{message} did not exit. Retry the operation."
                ) from exc
            if status_code or (payload is not None and result is None):
                advice = (
                    "Reinstall MIST or check available memory."
                    if payload is not None
                    else "Check network access, disk space and Python support."
                )
                raise ValueError(f"{message} failed. {advice}")
            return result
        finally:
            if process.poll() is None:
                process.kill()
            reader.join(timeout=2)


def _worker(request, report, start=4):
    """The CLI receives only trusted paths and a hard-coded source revision."""
    return _process(
        [str(ROOT / RUNTIME), "-I", str(WORKER), REVISION],
        report,
        start,
        "Loading the MIST CPU model",
        json.dumps(request, allow_nan=False, separators=(",", ":")).encode(),
        timeout=3600,
    )


def _probe():
    """Synthetic formula-compatible peaks for an installation check only."""
    candidate = dict(
        key="RYYVLZVUVIJVGH-UHFFFAOYSA-N",
        smiles="Cn1c(=O)c2c(ncn2C)n(C)c1=O",
        formula="C8H10N4O2",
        adduct="[M+H]+",
        name="Install check",
    )
    scan = dict(
        mz=195.087652,
        adduct="[M+H]+",
        charge=1,
        candidates=[candidate],
        peaks=[[58.028741, 20], [69.044725, 30], [112.050539, 50], [138.066189, 100]],
    )
    return {"scans": {"POS/probe": scan}, "settings": DEFAULTS}


def _environment(report):
    """Prepare an isolated dependency stack even without a system Python."""
    if not _managed_python():
        _process(
            [sys.executable, "-I", "-m", "venv", "runtime"],
            report,
            54,
            "Creating the private MIST environment",
        )
        return

    # Keep MIST separate from MS2Query. Their pinned NumPy and torch releases
    # are incompatible. uv installs a managed interpreter and seeds pip in a
    # private environment without changing the app or the user's packages.
    from . import ms2query_tool

    def bootstrap(percent, message):
        report(54 + percent, message)

    with ms2query_tool.verified_installer(ROOT, bootstrap) as (uv, work):
        ms2query_tool._run(
            [
                uv,
                "venv",
                "--no-config",
                "--no-project",
                "--managed-python",
                "--python",
                "3.12",
                "--seed",
                "--allow-existing",
                ROOT / "runtime",
            ],
            work,
            lambda seconds: report(59, f"Preparing private MIST Python ({seconds} s)"),
            tool="MIST",
        )


def install(mode, settings, progress=None):
    """Install pinned wheels into a private venv and exercise a real forward pass."""
    info = status(mode)
    if not info["available"]:
        raise ValueError(info["reason"])
    if settings not in ({"confirm": VERSION}, {"confirm": VERSION, "version": VERSION}):
        raise ValueError("Confirm the displayed MIST version and download size first.")
    if not _INSTALL.acquire(blocking=False):
        raise ValueError("MIST installation is already running.")
    report = progress or (lambda n, msg: None)
    try:
        if info["installed"] and all(_verified(ROOT / name, name) for name in FILES):
            report(100, "MIST is already installed")
            return info
        ROOT.mkdir(exist_ok=True, parents=True)
        (ROOT / "ready").unlink(missing_ok=True)
        _download(SOURCE, 2, 4, report)
        _download(MODEL, 4, 53, report)
        _environment(report)
        pip = [
            str(ROOT / RUNTIME),
            "-I",
            "-m",
            "pip",
            "--isolated",
            "--disable-pip-version-check",
            "install",
            "--no-input",
            "--only-binary=:all:",
            "--no-compile",
            "--index-url",
        ]
        _process(
            [*pip, "https://download.pytorch.org/whl/cpu", "torch==2.9.1"],
            report,
            60,
            "Installing CPU PyTorch",
        )
        _process(
            [
                *pip,
                "https://pypi.org/simple",
                "numpy==2.2.6",
                "rdkit==2025.9.6",
                "h5py==3.15.1",
            ],
            report,
            81,
            "Installing MIST chemistry packages",
        )
        probe = _worker(_probe(), report, start=95)
        if not probe["hits"].get("POS/probe"):
            raise ValueError("MIST failed its local fingerprint check.")
        (ROOT / "ready").write_text(VERSION, encoding="ascii")
        report(100, "MIST CPU inference verified")
        return status(mode)
    finally:
        _INSTALL.release()


def _number(value, low, high, label):
    """Reject booleans, nonfinite values, and values beyond numeric bounds."""
    if (
        type(value) not in (int, float)
        or not low <= value <= high
        or not math.isfinite(value)
    ):
        raise ValueError(f"Invalid MIST {label}. Use {low} to {high}.")
    return value


def _text(value, limit, required=False):
    """Keep only bounded text identifiers and chemistry strings in the payload."""
    if (
        not isinstance(value, str)
        or len(value) > limit
        or "\0" in value
        or (required and not value.strip())
    ):
        raise ValueError("Check MIST candidate identifiers, structures and formulas.")
    return value.strip()


def _request(scans, settings):
    """Whitelist settings and omit source filenames, RT and study metadata."""
    if not isinstance(settings, dict) or settings.keys() - DEFAULTS.keys():
        raise ValueError("Unknown MIST settings.")
    cfg = {**DEFAULTS, **settings}
    for key in ("ppm", "fragmentPpm"):
        _number(cfg[key], 0.1, 100, key)
    if type(cfg["minPeaks"]) is not int or not 1 <= cfg["minPeaks"] <= 10:
        raise ValueError("Choose 1 to 10 assigned MIST fragments.")
    if cfg["instrument"] not in ("Unknown", "QTOF", "Orbitrap"):
        raise ValueError("Choose Unknown, QTOF or Orbitrap for MIST.")
    if not isinstance(scans, dict) or not 0 < len(scans) <= MAX_SCANS:
        raise ValueError(f"Provide 1 to {MAX_SCANS:,} spectra for MIST.")
    clean = {}
    peaks_total = candidates_total = 0
    for key, scan in scans.items():
        if (
            not isinstance(key, str)
            or not key.startswith("POS/")
            or not key[4:].strip()
            or len(key) > 256
            or not isinstance(scan, dict)
        ):
            raise ValueError("MIST requires a positive feature ID per spectrum.")
        peaks, candidates = scan.get("peaks"), scan.get("candidates")
        if not isinstance(peaks, list) or not isinstance(candidates, list):
            raise ValueError("MIST requires a peak list and candidate list.")
        peaks_total += len(peaks)
        candidates_total += len(candidates)
        if peaks_total > MAX_PEAKS or candidates_total > MAX_CANDIDATES:
            raise ValueError(
                "Too many MIST peaks or candidates. Narrow the scope or mass tolerance."
            )
        for pair in peaks:
            if not isinstance(pair, (list, tuple)) or len(pair) != 2:
                raise ValueError("MIST needs m/z and intensity pairs.")
            _number(pair[0], 0.0001, 100_000, "fragment m/z")
            _number(pair[1], 0, 1e100, "fragment intensity")
        rows = []
        for candidate in candidates:
            if not isinstance(candidate, dict):
                raise ValueError("Invalid MIST structure candidate.")
            rows.append(
                dict(
                    key=_text(candidate.get("key"), 256, True),
                    name=_text(candidate.get("name", ""), 2048),
                    smiles=_text(candidate.get("smiles"), 4096, True),
                    formula=_text(candidate.get("formula"), 256, True),
                    adduct=_text(candidate.get("adduct", ""), 64),
                )
            )
        clean[key] = dict(
            mz=_number(scan.get("mz"), 0.0001, 100_000, "precursor m/z"),
            charge=_number(scan.get("charge", 1), -100, 100, "charge"),
            adduct=_text(scan.get("adduct", ""), 64),
            peaks=peaks,
            candidates=rows,
        )
    return dict(scans=clean, settings=cfg)


def search(scans, mode, settings=None, progress=None):
    """Score only the supplied candidate structures. Never install on a search."""
    info = status(mode)
    if not info["available"]:
        raise ValueError(info["reason"])
    request = _request(scans, {} if settings is None else settings)
    if not info["installed"]:
        raise ValueError("Install MIST in SIRIUS & MS² before running it.")
    report = progress or (lambda n, msg: None)
    report(1, "Checking the local MIST checkpoint")
    if not all(_verified(ROOT / name, name) for name in FILES):
        # A corrupt file may have the expected size. Re-enable the installer
        # on the next local status check without downloading anything here.
        (ROOT / "ready").unlink(missing_ok=True)
        raise ValueError(
            "MIST source or checkpoint failed verification. Reinstall MIST."
        )
    result = _worker(request, report)
    report(100, f"MIST · scored {result['stats']['hits']:,} structures")
    return result
