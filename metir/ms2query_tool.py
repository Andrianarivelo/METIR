"""Private, offline MS2Query scoring with verified, polarity-specific models.

Only the explicit installer makes network requests. Study identifiers, files
and credentials never enter the isolated inference process. The output score
is a structural similarity prediction, not a probability of identification.
"""

from contextlib import contextmanager
from functools import lru_cache
import hashlib
import http.client
import json
import math
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import zipfile


VERSION = "1.5.4"
ROOT = Path.home() / ".metir" / "tools" / "ms2query"
RECORDS = {"POS": 13348638, "NEG": 13348683}
# MS2Query reference libraries, CC BY 4.0, https://github.com/iomega/ms2query
# Size and SHA-256 for each file, cross-checked against the Zenodo release.
# Verify *before* opening any file, especially the serialized model weights.
MODELS = {
    "POS": {
        "ms2deepscore_model.pt": (
            21610358,
            "1c0dc0ade09bc347d86bcc0196830549a32bf5f75ed0a38a142e6f03e4d1b0cb",
        ),
        "ms2ds_embeddings.parquet": (
            1155809667,
            "528b877947f511eccba27b095911f18d5ad3613012bc885e87d7105d8dfaf528",
        ),
        "ms2query_library.sqlite": (
            735911936,
            "baafcbdc0ce45b03a96c10007f7048b77840e4b8f46f5ee6c69880553f5d95e5",
        ),
        "ms2query_model.onnx": (
            587668,
            "2bef6a2009768b1733dbb7f56edf0261a708b6855d2b57823c6430825800d41b",
        ),
        "s2v_embeddings.parquet": (
            928861186,
            "15252103ed8c2b5fc9283557d608d2b84f9b3dde347bd79e38c74bc1ecf54fda",
        ),
        "spec2vec_model.model": (
            3949776,
            "98e82e5bbf4ad75026d7471d69a6397e037616936eb3ec3ff7c3095a662fbbc3",
        ),
        "spec2vec_model.model.syn1neg.npy": (
            136399328,
            "26682ab4d4e99029c7c96afb1563cb50ebf047a252d372f5856cd61dc7de08af",
        ),
        "spec2vec_model.model.wv.vectors.npy": (
            136399328,
            "7e8890b6bedf701e70236359c493753ed004d19e8c8c7bfc49fc11cf6f4cb67e",
        ),
    },
    "NEG": {
        "ms2deepscore_model.pt": (
            21610358,
            "b2306bb79512906e8442d301919b1edc1235881c951b48d11014ddd87932b2be",
        ),
        "ms2ds_embeddings.parquet": (
            425741983,
            "a25cb2ee2ba1a23b5df40701dc8ea9dd6845cb02c1aa1f8376e6c1e390e3b547",
        ),
        "ms2query_library.sqlite": (
            256196608,
            "cde86d245953d49aa33ccf46d339a4ecd2df1f240cae1484aa6d4facc6ff00c9",
        ),
        "ms2query_model.onnx": (
            587668,
            "1a53a2b503c9711830a151cbfb88c02a46dc0933511727ead2b7eaea58655d85",
        ),
        "s2v_embeddings.parquet": (
            319449427,
            "cb683dd839613f726c9934813b8609ff21c148e41305caf78cbeda8d48195505",
        ),
        "spec2vec_model.model": (
            3752869,
            "22f026b6ad35dfb2293a0dd2a1ec52c7df873018bd3558e10f74390995b510f0",
        ),
        "spec2vec_model.model.syn1neg.npy": (
            129838928,
            "bf11bf051eed5c4b39ce3436b546145403e44a55ef83a37d4bd08d5e4f3c6765",
        ),
        "spec2vec_model.model.wv.vectors.npy": (
            129838928,
            "4f86029546b9baf38aa14b5bfa6b987a0915c43034f01600e1403500d20eeff3",
        ),
    },
}
# Official PyPI wheel containing the standalone installer for Python 3.11.
# Extract only the verified executable into a temporary directory.
UV = {
    ("darwin", "arm64"): (
        "https://files.pythonhosted.org/packages/7b/5e/cf7b94ed3b1932c2a62573dcd388ad6c1da5c52111cd71ab7f20faa4a0aa/uv-0.11.26-py3-none-macosx_11_0_arm64.whl",
        22949576,
        "7b6d078d2ce83897884c2330c0676f27be4bf3d223fb2a409460f579fb5f0a98",
    ),
    ("linux", "x86_64"): (
        "https://files.pythonhosted.org/packages/d3/00/478c3a870dcac690b8c337ee950a60a952e817f574945e85155c3cc0ab34/uv-0.11.26-py3-none-manylinux_2_17_x86_64.manylinux2014_x86_64.whl",
        26260589,
        "4dcf4e0b5b5cbdc242dcb002f1f8d99e7cf8c043609869228a9ce15e095c0b18",
    ),
    ("win32", "x86_64"): (
        "https://files.pythonhosted.org/packages/d0/13/9c588226d5b478328d739e654944430719f3ffe8999d6a24d425ec9664ab/uv-0.11.26-py3-none-win_amd64.whl",
        26909320,
        "d95567e9470dc48ff03265f420c3c6973f6437f18a79d5e00b6eb4b2d9379907",
    ),
}
# This scientific stack requires Python 3.11 and cannot share METIR's NumPy.
PACKAGES = (
    "ms2query==1.5.4",
    "torch==2.5.1",
    "matchms==0.26.4",
    "numpy==1.24.4",
    "scipy==1.10.1",
    "gensim==4.3.3",
    "spec2vec==0.8.0",
    "ms2deepscore==2.0.0",
    "onnxruntime==1.15.1",
    "onnx==1.16.1",
    "skl2onnx==1.17.0",
    "scikit-learn==1.5.2",
    "pandas==2.2.3",
    "h5py==3.12.1",
    "pyarrow==18.1.0",
    "numba==0.57.1",
    "matplotlib==3.7.2",
    "rdkit==2023.9.4",
    "protobuf==5.29.5",
)
_LOCK = threading.Lock()
_CHUNK = 1024 * 1024
_INVALID = set()


def _paths(mode):
    """Resolve only internal paths, never file locations supplied by a project."""
    if mode not in RECORDS:
        raise ValueError("Choose POS or NEG for MS2Query.")
    env = ROOT / f"env-{VERSION}"
    python = env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    return env, python, ROOT / f"models-{mode}-{RECORDS[mode]}"


def _platform():
    """Map equivalent platform names to the available binary wheels."""
    cpu = platform.machine().lower()
    return sys.platform, {"amd64": "x86_64", "aarch64": "arm64"}.get(cpu, cpu)


def _size(path):
    """A missing file or a link into another directory cannot be a model."""
    return path.stat().st_size if path.is_file() and not path.is_symlink() else 0


@lru_cache(maxsize=64)
def _digest(path, stamp):
    """Recheck bytes after changes, without hashing GB on every quick search."""
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def _valid(path, size, digest):
    """Only allow exact files from the pinned release into model loaders."""
    if _size(path) != size:
        return False
    stat = path.stat()
    return (
        _digest(path, (stat.st_ino, stat.st_mtime_ns, stat.st_ctime_ns, size)) == digest
    )


def status(mode):
    """Cheap local inventory. Full digest validation runs before inference."""
    env, python, folder = _paths(mode)
    ready = python.is_file() and (env / ".verified").is_file()
    missing = sum(
        size
        for name, (size, _) in MODELS[mode].items()
        if _size(folder / name) != size or folder / name in _INVALID
    )
    supported = _platform() in UV
    available = ready and not missing
    # Include the bootstrap installer even if models are already present.
    # A missing interpreter must still expose the desktop setup action.
    bootstrap = UV[_platform()][1] if supported and not ready else 0
    reason = (
        ""
        if available
        else (
            f"Install MS2Query and the {mode} reference library."
            if supported
            else "Automatic MS2Query setup requires 64-bit Windows or Linux on x86, or Apple silicon."
        )
    )
    return dict(
        mode=mode,
        version=VERSION,
        record=RECORDS[mode],
        installed=available,
        available=available,
        engineInstalled=ready,
        supported=supported,
        downloadMB=math.ceil((missing + bootstrap) / 1e6),
        modelMB=math.ceil(sum(size for size, _ in MODELS[mode].values()) / 1e6),
        reason=reason,
    )


def _download(path, urls, size, digest, report):
    """Resume partial transfers when possible. Publish only verified files."""
    if _valid(path, size, digest):
        report(size)
        return
    part = path.with_name(path.name + ".part")
    if part.is_symlink():
        raise ValueError("Unexpected symbolic link in the MS2Query download directory.")
    for attempt in range(3):
        try:
            offset = _size(part)
            # A complete partial file may survive a cancellation during hashing.
            if offset >= size:
                if _valid(part, size, digest):
                    part.replace(path)
                    report(size)
                    return
                part.unlink()
                offset = 0
            req = urllib.request.Request(urls[attempt % len(urls)])
            if offset:
                req.add_header("Range", f"bytes={offset}-")
            with urllib.request.urlopen(req, timeout=180) as source:
                if source.status == 206:
                    if not source.headers.get("Content-Range", "").startswith(
                        f"bytes {offset}-"
                    ):
                        raise ValueError("Unexpected MS2Query download range.")
                else:
                    offset = 0
                with part.open("ab" if offset else "wb") as target:
                    while block := source.read(_CHUNK):
                        if target.tell() + len(block) > size:
                            raise ValueError("Unexpected MS2Query download size.")
                        target.write(block)
                        report(target.tell())
            if _valid(part, size, digest):
                part.replace(path)
                return
            if _size(part) == size:
                part.unlink()
                raise ValueError(
                    f"{path.name} failed MS2Query SHA-256 verification. Retry setup."
                )
            raise OSError("Truncated model transfer.")
        except InterruptedError:
            raise
        except (OSError, http.client.HTTPException) as exc:
            if attempt == 2:
                raise ValueError(
                    f"MS2Query could not download {path.name}. Retry setup to resume."
                ) from exc


def _stop(proc):
    """Reap only this job, including the interpreter spawned by Windows venv."""
    if os.name == "nt":
        # Windows python.exe in a virtual environment is a launcher. Stopping
        # it alone leaves the actual worker running with the result file open.
        killer = Path(os.environ["SystemRoot"]) / "System32" / "taskkill.exe"
        try:
            subprocess.run(
                [killer, "/pid", str(proc.pid), "/t", "/f"],
                timeout=10,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        except (OSError, subprocess.TimeoutExpired):
            pass
    if proc.poll() is None:
        proc.kill()
    proc.wait()


def _run(args, work, heartbeat, timeout=1800, *, tool="MS2Query"):
    """Keep the desktop responsive and stop the private child on cancellation."""
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.upper().startswith(("UV_", "PYTHON", "PIP_", "CONDA_", "VIRTUAL_ENV"))
    }
    env.update(
        OMP_NUM_THREADS="2",
        OPENBLAS_NUM_THREADS="2",
        MKL_NUM_THREADS="2",
        NUMBA_NUM_THREADS="2",
        UV_HTTP_TIMEOUT="180",
    )
    with tempfile.TemporaryFile(dir=work) as log:
        proc = subprocess.Popen(
            args,
            cwd=work,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        start = time.monotonic()
        try:
            while proc.poll() is None:
                seconds = time.monotonic() - start
                if seconds > timeout:
                    raise ValueError(f"{tool} timed out. Retry the operation.")
                heartbeat(int(seconds))
                time.sleep(0.35)
        finally:
            if proc.poll() is None:
                _stop(proc)
        if proc.returncode:
            log.seek(max(0, log.tell() - 1500))
            lines = log.read().decode("utf-8", "replace").strip().splitlines()
            hint = lines[-1][:280] if lines else f"Process exit {proc.returncode}."
            if os.name == "nt" and any(
                "Python minor version link directory" in line for line in lines
            ):
                hint = "Use an NTFS Windows user profile. This folder does not support Python directory links."
            raise ValueError(f"{tool} could not finish. {hint}")


@contextmanager
def verified_installer(root, progress):
    """Share only a short-lived, verified uv executable across model installers."""
    url, size, digest = UV[_platform()]
    with tempfile.TemporaryDirectory(dir=root) as temp:
        work = Path(temp)
        wheel = work / "uv.whl"
        _download(
            wheel,
            [url],
            size,
            digest,
            lambda n: progress(
                1 + 3 * n / size, "Getting the verified Python installer"
            ),
        )
        uv = work / ("uv.exe" if os.name == "nt" else "uv")
        with zipfile.ZipFile(wheel) as archive:
            (script,) = (
                name
                for name in archive.namelist()
                if name.endswith("/scripts/" + uv.name)
            )
            with archive.open(script) as source, uv.open("xb") as target:
                shutil.copyfileobj(source, target)
        uv.chmod(0o700)
        yield uv, work


def _engine(mode, progress):
    """Provision one private interpreter shared by both ionization modes."""
    env, python, _ = _paths(mode)
    if status(mode)["engineInstalled"]:
        return
    with verified_installer(ROOT, progress) as (uv, work):
        if not python.is_file():
            _run(
                [uv, "venv", "--no-config", "--no-project", "--python", "3.11", env],
                work,
                lambda s: progress(5, f"Preparing isolated Python 3.11 ({s} s)"),
            )
        cpu = ["--torch-backend", "cpu"] if sys.platform == "linux" else []
        _run(
            [
                uv,
                "pip",
                "install",
                "--no-config",
                "--python",
                python,
                "--only-binary=:all:",
                *cpu,
                *PACKAGES,
            ],
            work,
            lambda s: progress(
                10, f"Installing MS2Query {VERSION} and dependencies ({s} s)"
            ),
        )
        _run(
            [
                python,
                "-I",
                "-c",
                "from importlib.metadata import version; from ms2query.ms2library import MS2Library; "
                f"assert version('ms2query') == '{VERSION}'",
            ],
            work,
            lambda s: progress(19, f"Checking MS2Query imports ({s} s)"),
        )
        (env / ".verified").write_text(VERSION, encoding="ascii")


def install(mode, settings, progress=None):
    """Install official binaries and a verified local reference for one mode."""
    _, _, folder = _paths(mode)
    if settings.get("confirm", settings.get("version")) != VERSION:
        raise ValueError("Confirm the MS2Query version to install.")
    progress = progress or (lambda *_: None)
    with _LOCK:
        info = status(mode)
        if not info["supported"] and not info["engineInstalled"]:
            raise ValueError(info["reason"])
        folder.mkdir(parents=True, mode=0o700, exist_ok=True)
        reserve_mb = 250 if info["engineInstalled"] else 3500
        if shutil.disk_usage(ROOT).free < (info["downloadMB"] + reserve_mb) * 1_000_000:
            raise ValueError(
                "Free some space on the user drive before installing MS2Query."
            )
        _engine(mode, progress)
        total = sum(size for size, _ in MODELS[mode].values())
        done = 0
        record = RECORDS[mode]
        for name, (size, digest) in MODELS[mode].items():
            urls = [
                f"https://zenodo.org/records/{record}/files/{name}?download=1",
                f"https://zenodo.org/api/records/{record}/files/{name}/content",
            ]
            progress(
                20 + 79 * done / total, f"Checking {mode} MS2Query library, {name}"
            )
            _download(
                folder / name,
                urls,
                size,
                digest,
                lambda count: progress(
                    20 + 79 * (done + count) / total,
                    f"MS2Query {mode} library, {(done + count) / 1e6:.0f} of {total / 1e6:.0f} MB",
                ),
            )
            _INVALID.discard(folder / name)
            done += size
        progress(100, f"MS2Query {mode} ready")
        return status(mode)


def _query(key, scan, mode):
    """Sanitize measured pairs and retain only the numeric data the model needs."""
    if not isinstance(scan, dict) or not isinstance(key, str):
        return None
    if "/" in key and key.partition("/")[0] != mode:
        return None
    charge = 1 if mode == "POS" else -1
    if scan.get("mode", mode) != mode or scan.get("charge", charge) != charge:
        return None
    try:
        mz = float(scan["mz"])
        if not math.isfinite(mz) or mz <= 0 or not 3 <= len(scan["peaks"]) <= 30000:
            return None
        peaks = sorted((float(m), float(i)) for m, i in scan["peaks"])
        if any(not (0 < m < math.inf and 0 < i < math.inf) for m, i in peaks):
            return None
        # Identical limits to normalize_and_filter_peaks in MS2Query 1.5.4.
        # Skip startup entirely when all queries would be rejected upstream.
        floor = max(i for _, i in peaks) * 0.001
        if sum(m <= 1000 and i >= floor for m, i in peaks) < 3:
            return None
    except (TypeError, ValueError, KeyError, OverflowError):
        return None
    return dict(mz=mz, peaks=peaks, charge=charge)


def _batch(mode, keys, queries, top, progress):
    """Run the local model once per batch. Never zip an incomplete result set."""
    _, python, folder = _paths(mode)
    for name, (size, digest) in MODELS[mode].items():
        if not _valid(folder / name, size, digest):
            # Keep setup available after detecting a same-size corruption.
            _INVALID.add(folder / name)
            raise ValueError(
                f"{name} failed verification. Run MS2Query setup to repair it."
            )
    with tempfile.TemporaryDirectory(dir=ROOT) as temp:
        work = Path(temp)
        payload = dict(
            ion="positive" if mode == "POS" else "negative", top=top, queries=queries
        )
        (work / "queries.json").write_text(
            json.dumps(payload, allow_nan=False), encoding="utf-8"
        )
        (work / "worker.py").write_text(_WORKER, encoding="utf-8")
        results = work / "hits.jsonl"
        count = len(keys)
        hits = {}
        index = 0

        def collect(seconds):
            """Read completed rows only. A filtered query still occupies its index."""
            nonlocal index
            while True:
                offset = stream.tell()
                line = stream.readline()
                if not line.endswith(b"\n"):
                    stream.seek(offset)
                    break
                row, matches = json.loads(line)
                if row != index or index >= count:
                    raise ValueError("Invalid MS2Query spectrum index.")
                if matches:
                    hits[keys[index]] = matches
                index += 1
            if index:
                progress(
                    8 + 90 * index / count,
                    f"MS2Query {mode}, {index:,} of {count:,} spectra",
                )
            else:
                progress(5, f"Loading MS2Query {mode} library ({seconds} s)")

        results.touch()
        with results.open("rb") as stream:
            _run(
                [python, "-I", "-X", "utf8", "worker.py", folder],
                work,
                collect,
                timeout=300 + 15 * count,
            )
            collect(0)
        if index != count:
            raise ValueError("MS2Query returned an incomplete batch.")
        return hits


def search(scans, mode, settings, progress=None):
    """Rank distinct structural neighbours for real MS² scans without network I/O."""
    info = status(mode)
    start = time.monotonic()
    progress = progress or (lambda *_: None)
    try:
        top = max(1, min(10, int(settings.get("ms2queryTopK", 3))))
    except (TypeError, ValueError, OverflowError):
        top = 3
    keys, queries = [], []
    for key, scan in scans.items():
        query = _query(key, scan, mode)
        if query is not None:
            keys.append(key)
            queries.append(query)
    warnings = []
    hits = {}
    if not queries:
        warnings.append(
            "MS2Query needs a measured spectrum with at least three usable peaks."
        )
    elif not info["available"]:
        raise ValueError(info["reason"])
    else:
        progress(1, f"Verifying MS2Query {mode} models")
        with _LOCK:
            hits = _batch(mode, keys, queries, top, progress)
    filtered = len(scans) - len(keys)
    if filtered and queries:
        warnings.append(f"MS2Query skipped {filtered:,} invalid or sparse spectra.")
    stats = dict(
        mode=mode,
        version=VERSION,
        record=RECORDS[mode],
        requested=len(scans),
        filtered=filtered,
        matched=len(hits),
        hits=sum(map(len, hits.values())),
        seconds=round(time.monotonic() - start, 3),
    )
    progress(100, f"MS2Query returned neighbours for {len(hits):,} spectra")
    return dict(hits=hits, stats=stats, warnings=warnings)


# Kept inside the module so a frozen desktop build needs no extra source files.
_WORKER = r'''
"""Run one private, offline batch in the dedicated MS2Query environment."""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow
import torch
from matchms import Spectrum
from ms2query.ms2library import (MS2Library, compute_embedding_array,
    get_ms2query_model_prediction_single_spectrum)

torch.set_num_threads(2)
pyarrow.set_cpu_count(2)


class Library(MS2Library):
    """Reuse library norms and group IDs, keeping the official models and scores."""

    def prepare(self):
        # The stock cosine copies and normalizes >1 GB of invariant embeddings
        # on each positive scan. A single pass computes the same L2 norms.
        matrix = self.ms2ds_embeddings.to_numpy(copy=False)
        self.norms = np.sqrt(np.einsum("ij,ij->i", matrix, matrix))
        self.group = {key: i for i, key in enumerate(self.spectra_of_inchikey14s)}
        self.labels = np.array([self.group[self.inchikey14s_of_spectra[i]]
                                for i in self.ms2ds_embeddings.index])
        self.counts = np.bincount(self.labels, minlength=len(self.group))

    def _get_all_ms2ds_scores(self, query_spectrum):
        """Use the package's own embedding and cosine with cached denominators."""
        vector = compute_embedding_array(self.ms2ds_model, [query_spectrum])[0]
        vector = np.asarray(vector, dtype=np.float64)
        norm = np.linalg.norm(vector)
        if not np.isfinite(norm) or not norm:
            raise ValueError("No usable MS2DeepScore embedding.")
        matrix = self.ms2ds_embeddings.to_numpy(copy=False)
        scores = (matrix @ (vector / norm)) / self.norms
        return pd.Series(scores, index=self.ms2ds_embeddings.index)

    def _get_average_ms2ds_for_inchikey14(self, scores, keys):
        """Compute the same means without per-spectrum pandas lookups."""
        totals = np.bincount(self.labels, weights=scores.to_numpy(), minlength=len(self.group))
        return {key: totals[self.group[key]] / self.counts[self.group[key]] for key in keys}


def field(value):
    """Normalize nullable library metadata without inventing identities."""
    return "" if value is None or pd.isna(value) else str(value).strip()


def match(scan):
    """Run the pinned upstream feature extractor and trained ONNX ranker."""
    pairs = np.asarray(scan["peaks"], dtype=np.float64)
    query = Spectrum(mz=pairs[:, 0], intensities=pairs[:, 1],
                     metadata={"precursor_mz": scan["mz"], "charge": scan["charge"],
                               "ionmode": ion}, metadata_harmonization=False)
    table = library.calculate_features_single_spectrum(query, filter_on_ionmode=ion)
    if table is None:
        return []
    result = get_ms2query_model_prediction_single_spectrum(table, library.ms2query_model)
    # Replicates of the same connectivity must not crowd out distinct candidates.
    ranked = result.data.drop_duplicates("inchikey").head(payload["top"])
    # SQLite IN queries need not preserve rank order. Join by actual spectrum
    # ID, not by result position, to avoid attaching the wrong SMILES or name.
    records = library.sqlite_library.get_metadata_from_sqlite(ranked.index.tolist())
    classes = library.sqlite_library.get_classes_inchikeys(
        ranked.inchikey.tolist()).set_index("inchikey")
    hits = []
    for rank, (sid, row) in enumerate(ranked.iterrows(), 1):
        ref = records[sid]
        key = field(ref.get("inchikey")) or row.inchikey
        score = float(row.ms2query_model_prediction)
        if key[:14] != row.inchikey or not 0 < score <= 1:
            continue
        hits.append(dict(name=field(ref.get("compound_name")), smiles=field(ref.get("smiles")),
                         key=key, score=score, referenceMz=float(row.precursor_mz_library_spectrum),
                         rank=rank, adduct=field(ref.get("adduct")), accession=field(ref.get("spectrum_id")),
                         chemicalClass=field(classes.at[row.inchikey, "cf_class"]),
                         spectrumId=int(sid), ms2deepscore=float(row.ms2ds_score),
                         spec2vec=float(row.s2v_score) if np.isfinite(row.s2v_score) else None))
    return hits


payload = json.loads(Path("queries.json").read_text(encoding="utf-8"))
folder = Path(sys.argv[1])
ion = payload["ion"]
library = Library(*(str(folder / name) for name in (
    "ms2query_library.sqlite", "spec2vec_model.model", "ms2deepscore_model.pt",
    "s2v_embeddings.parquet", "ms2ds_embeddings.parquet", "ms2query_model.onnx")))
if library.ionization_mode != ion:
    raise ValueError("Incorrect MS2Query library polarity.")
library.prepare()
with open("hits.jsonl", "w", encoding="utf-8") as output:
    for index, scan in enumerate(payload["queries"]):
        hits = match(scan)
        output.write(json.dumps([index, hits], allow_nan=False) + "\n")
        output.flush()
'''
