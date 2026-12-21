"""Link measured MS² to existing aligned rows without changing the feature table."""

from bisect import bisect_left, bisect_right
from contextlib import contextmanager
import gzip
import hashlib
import math
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time

import numpy as np

from . import lcms, raw

MAX_FILE = 8 * 1024**3
MAX_XML = 32 * 1024**3
MAX_PEAKS = 1_500_000
TIMEOUT = 900
WORKERS = 4
MIN_PRODUCTS = 3
PRECURSOR_MARGIN = 0.02
MAX_ISOLATION_DA = 4
RT_UNITS = {"UO:0000031": 1, "UO:0000010": 60, "UO:0000028": 60000}
UNIQUE_CV = frozenset(
    (
        "MS:1000511",
        "MS:1000016",
        "MS:1000744",
        "MS:1000041",
        "MS:1000827",
        "MS:1000828",
        "MS:1000829",
    )
)


def _stem(name):
    """Recognize only exact acquisition names or their converted counterparts."""
    return (
        name.strip()
        .casefold()
        .removesuffix(".gz")
        .removesuffix(".mzml")
        .removesuffix(".raw")
    )


def _features(rows, mode, names):
    """Store an independent, mass-sorted snapshot and an optional injection mask."""
    if not isinstance(rows, list) or not 1 <= len(rows) <= 100000:
        raise ValueError("Select 1 to 100,000 aligned rows.")
    slots = {_stem(name): i for i, name in enumerate(names)}
    seen, index = set(), []
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Invalid feature.")
        key, mz, rt = (row.get(k) for k in ("key", "mz", "rt"))
        if (
            not isinstance(key, str)
            or not key.startswith(mode + "/")
            or not key[4:].strip()
            or key in seen
            or row.get("mode", mode) != mode
            or type(mz) not in (int, float)
            or not 0 < mz < math.inf
            or type(rt) not in (int, float)
            or not 0 <= rt < math.inf
        ):
            raise ValueError(
                "Use distinct feature IDs, positive m/z and RT in minutes for this polarity."
            )
        seen.add(key)
        mask = None
        areas = row.get("areas")
        if areas is not None and not isinstance(areas, dict):
            raise ValueError("Expected peak areas by injection name.")
        if areas:
            mask, used = 0, set()
            for name, value in areas.items():
                if not isinstance(name, str):
                    raise ValueError("Expected injection names in the area table.")
                slot = slots.get(_stem(name))
                if slot is None:
                    continue
                if slot in used:
                    raise ValueError(
                        "More than one area column corresponds to an injection."
                    )
                used.add(slot)
                if type(value) in (int, float) and 0 < value < math.inf:
                    mask |= 1 << slot
        index.append((mz, rt, key, mask))
    index.sort()
    return index


class _Stream:
    """Bound both HTTP bodies and expanded XML. Never read into the next request."""

    def __init__(self, handle, cancelled, length=None):
        self.handle = handle
        self.cancelled = cancelled
        self.remaining = length
        self.digest = hashlib.sha256() if length is not None else None
        self.total = 0
        self.deadline = time.monotonic() + TIMEOUT

    def read(self, size):
        if self.cancelled.is_set():
            raise ValueError("MS² linking cancelled.")
        if time.monotonic() > self.deadline:
            raise ValueError("Injection processing timed out.")
        if self.remaining is not None:
            size = min(size, self.remaining)
        if size == 0:
            return b""
        block = self.handle.read(size)
        if len(block) > size or (self.remaining and not block):
            raise ValueError("Incomplete injection transfer.")
        if self.remaining is not None:
            self.remaining -= len(block)
            self.digest.update(block)
        self.total += len(block)
        if self.total > MAX_XML:
            raise ValueError("Expanded mzML exceeds the 32 GiB limit.")
        return block


@contextmanager
def _xml(source, name, job, slot):
    """Stream signed MS² only. MGF loses polarity for uncharged Thermo entries."""
    lower = name.casefold()
    if lower.endswith(".gz"):
        with gzip.GzipFile(fileobj=source, mode="rb") as stream:
            yield stream
    elif lower.endswith(".mzml"):
        yield source
    else:
        exe = raw._executable()
        if not exe:
            raise ValueError(
                "Install ThermoRawFileParser in LC-MS setup or choose mzML."
            )
        with tempfile.TemporaryDirectory(prefix="metir-ms2-") as folder:
            path = Path(folder) / "input.raw"
            with path.open("w+b") as output:
                shutil.copyfileobj(source, output, 1024**2)
                output.seek(0)
                if output.read(len(raw.SIGNATURE)) != raw.SIGNATURE:
                    raise ValueError("Expected a Thermo Finnigan RAW file.")
            env = os.environ.copy()
            if getattr(sys, "frozen", False) and sys.platform == "linux":
                env["LD_LIBRARY_PATH"] = env.get("LD_LIBRARY_PATH_ORIG", "")
            with subprocess.Popen(
                [str(exe), f"-i={path}", "-s", "-f=1", "-L=2", "-z"],
                cwd=folder,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            ) as child:
                timer = threading.Timer(TIMEOUT, child.kill)
                timer.daemon = True
                timer.start()
                try:
                    with job["lock"]:
                        job["children"][slot] = child
                    yield child.stdout
                    if child.wait():
                        raise ValueError(
                            "ThermoRawFileParser could not finish this injection."
                        )
                finally:
                    timer.cancel()
                    with job["lock"]:
                        job["children"].pop(slot, None)
                    if child.poll() is None:
                        child.kill()


class _Reader(lcms._SpectrumReader):
    """Reuse the DTD-free mzML reader, rejecting conflicting scan metadata."""

    mzml = False

    def start(self, tag, attrs):
        label = tag.rpartition("}")[2]
        if label == "mzML":
            self.mzml = True
        elif label == "spectrum":
            if not self.mzml:
                raise ValueError("Expected an mzML document.")
            self.precursors = self.encoded = 0
        elif self.cv is not None and hasattr(self, "main"):
            if label == "precursor":
                self.precursors += 1
                if self.precursors > 1:
                    self.main["conflict"] = True
            elif label == "cvParam":
                code = attrs.get("accession")
                if code in UNIQUE_CV and code in self.main:
                    self.main["conflict"] = True
            elif label == "referenceableParamGroupRef":
                group = self.groups[attrs["ref"]]
                if any(code in self.main for code in UNIQUE_CV.intersection(group)):
                    self.main["conflict"] = True
        super().start(tag, attrs)

    def data(self, text):
        if self.binary is not None:
            self.encoded += len(text)
            if self.encoded > 64 * 1024**2:
                raise ValueError("A single mzML scan exceeds the encoded data limit.")
        super().data(text)


def _target(cv, ions, mode):
    """Require one selected ion, explicit scan polarity and a known RT unit."""
    if (
        ions != 1
        or "conflict" in cv
        or ("MS:1000130" in cv) != (mode == "POS")
        or ("MS:1000129" in cv) != (mode == "NEG")
        or "MS:1000127" not in cv
        or "MS:1000128" in cv
        or any(
            k in cv
            for k in (
                "MS:1002476",
                "MS:1002815",
                "MS:1003008",
                "MS:1002893",
                "MS:1002816",
            )
        )
    ):
        return None
    try:
        scan = cv["MS:1000016"]
        rt = float(scan["value"]) / RT_UNITS[scan["unitAccession"]]
        mz = float(cv["MS:1000744"]["value"])
        charge = cv.get("MS:1000041", {}).get("value")
        if charge not in (None, "1", "+1" if mode == "POS" else "-1"):
            return None
        if not (0 <= rt < math.inf and 0 < mz < math.inf):
            return None
        # A broad acquisition window or a selected ion outside the isolation
        # window cannot safely be treated as a single DDA precursor.
        if "MS:1000828" in cv or "MS:1000829" in cv:
            center = float(cv["MS:1000827"]["value"])
            lo, hi = (float(cv[c]["value"]) for c in ("MS:1000828", "MS:1000829"))
            if not (
                0 <= lo
                and 0 <= hi
                and lo + hi <= MAX_ISOLATION_DA
                and center - lo <= mz <= center + hi
            ):
                return None
        return mz, rt, 1 if charge else None
    except (ValueError, KeyError, TypeError):
        return None


def _products(buffers, length, precursor):
    """Decode only unique mass/RT matches. Preserve measured centroid intensities."""
    if not MIN_PRODUCTS <= length <= 30000:
        return None
    arrays = {}
    for parts, meta in buffers:
        if "MS:1000514" in meta and "MS:1000515" in meta:
            return None
        for code in ("MS:1000514", "MS:1000515"):
            if code in meta:
                if code in arrays:
                    return None
                arrays[code] = lcms._array(parts, meta, length)
    if len(arrays) != 2:
        return None
    x, y = arrays["MS:1000514"], arrays["MS:1000515"]
    if (x <= 0).any() or (x[1:] <= x[:-1]).any() or (y < 0).any():
        return None
    positive = y > 0
    products = positive & (x < precursor - PRECURSOR_MARGIN)
    if np.count_nonzero(products) < MIN_PRODUCTS:
        return None
    tic = float(y.sum())
    if not math.isfinite(tic):
        return None
    return (
        float(y[products].sum()),
        tic,
        np.column_stack((x[positive], y[positive])).tolist(),
    )


def _read(stream, job, slot):
    """Match in logarithmic mass windows before reading the binary peak arrays."""
    mode, masses, rows = job["mode"], job["masses"], job["rows"]
    tol, window = job["ppm"] * 1e-6, job["rtWindow"]
    name = job["names"][slot]
    best = {}
    scans = linked = ambiguous = points = 0
    reader = _Reader()
    for order, (attrs, cv, buffers, ions) in enumerate(
        reader.read(_Stream(stream, job["cancel"])), 1
    ):
        if cv.get("MS:1000511", {}).get("value") != "2":
            continue
        scans += 1
        target = _target(cv, ions, mode)
        if not target:
            continue
        mz, rt, charge = target
        start = bisect_left(masses, mz / (1 + tol))
        end = bisect_right(masses, mz / (1 - tol))
        choices = []
        for i in range(start, end):
            mass, apex, key, mask = rows[i]
            if apex - window <= rt <= apex + window and (
                mask is None or mask & (1 << slot)
            ):
                choices.append((mass, apex, key))
                if len(choices) > 1:
                    break
        if len(choices) != 1:
            ambiguous += int(bool(choices))
            continue
        mass, apex, key = choices[0]
        data = _products(buffers, int(attrs.get("defaultArrayLength", 0)), mz)
        if not data:
            continue
        intensity, tic, peaks = data
        linked += 1
        err, delta = (mz - mass) / mass * 1e6, rt - apex
        # Prioritize actual product signal over unfragmented precursor. Break
        # ties by mass, RT and original file/scan order, never library score.
        rank = (intensity, -abs(err), -abs(delta), -slot, -order)
        if key in best and rank <= best[key][0]:
            continue
        points += len(peaks) - (len(best[key][1]["peaks"]) if key in best else 0)
        if points > MAX_PEAKS:
            raise ValueError("Too many linked peaks. Select fewer features.")
        best[key] = (
            rank,
            dict(
                sample=name,
                scan=attrs.get("id") or f"spectrum {order}",
                mode=mode,
                rt=rt,
                precursor=mz,
                charge=charge,
                peaks=peaks,
                tic=tic,
                ppm=err,
                deltaRt=delta,
                linkPpm=job["ppm"],
                linkRtWindow=window,
            ),
        )
    if not reader.mzml:
        raise ValueError("Expected an mzML document.")
    return best, dict(
        name=name,
        scans=scans,
        linked=linked,
        ambiguous=ambiguous,
        skipped=scans - linked,
        matched=len(best),
    )


class FragmentBatch:
    """Short-lived independent uploads, merged deterministically in selection order."""

    def __init__(self):
        self._active = {}
        self._lock = threading.Lock()

    def _expire(self, token):
        """Only idle partial jobs expire. Each converter has a separate timeout."""
        with self._lock:
            job = self._active.get(token)
            if not job:
                return
            if not job["busy"] and time.monotonic() - job["touched"] >= TIMEOUT:
                self._active.pop(token)
                return
            job["timer"] = threading.Timer(TIMEOUT, self._expire, (token,))
            job["timer"].daemon = True
            job["timer"].start()

    def begin(self, data):
        """Validate all run names, feature identities and tolerances before upload."""
        if not isinstance(data, dict):
            raise ValueError("Expected an MS² batch configuration.")
        mode, names = data.get("mode"), data.get("names")
        ppm, window = data.get("ppm", 10), data.get("rtWindow", 0.1)
        if (
            mode not in ("POS", "NEG")
            or not isinstance(names, list)
            or not 1 <= len(names) <= 2000
        ):
            raise ValueError("Select a polarity and one or more injections.")
        if not (
            type(ppm) in (int, float)
            and 0.1 <= ppm <= 50
            and type(window) in (int, float)
            and 0.001 <= window <= 2
        ):
            raise ValueError(
                "Use 0.1 to 50 ppm and an RT window of 0.001 to 2 minutes."
            )
        for name in names:
            lcms.validate_name(name)
            if (
                len(name) > 255
                or ":" in name
                or not _stem(name)
                or not name.casefold().endswith((".raw", ".mzml", ".mzml.gz"))
            ):
                raise ValueError("Choose Thermo RAW, mzML or mzML.gz injections.")
        if len({_stem(n) for n in names}) != len(names):
            raise ValueError(
                "Select distinct injections, without duplicate conversions."
            )
        if (
            any(n.lower().endswith(".raw") for n in names)
            and not raw.capabilities()["available"]
        ):
            raise ValueError(
                "Install ThermoRawFileParser in LC-MS setup or choose mzML."
            )
        rows = _features(data.get("features"), mode, names)
        token = secrets.token_hex(24)
        now = time.monotonic()
        with self._lock:
            self._active[token] = dict(
                mode=mode,
                names=tuple(names),
                ppm=ppm,
                rtWindow=window,
                rows=rows,
                masses=[r[0] for r in rows],
                runs={},
                best={},
                points=0,
                started=now,
                touched=now,
                busy=set(),
                cancel=threading.Event(),
                children={},
                lock=self._lock,
            )
        self._expire(token)
        return {"token": token}

    def abort(self, token):
        """Discard incomplete matches and interrupt converters even on a silent pipe."""
        with self._lock:
            job = self._active.pop(token, None)
            if job:
                job["timer"].cancel()
                job["cancel"].set()
                for child in job["children"].values():
                    if child.poll() is None:
                        child.kill()
        return {}

    def add(self, token, reader, length, index=None):
        """Read a single bounded body in its HTTP worker, publishing only on success."""
        if type(length) is not int or not 0 < length <= MAX_FILE:
            raise ValueError("Each injection must be nonempty and at most 8 GiB.")
        if (
            index is not None
            and type(index) is not int
            and not (isinstance(index, str) and index.isdecimal())
        ):
            raise ValueError("Invalid injection index.")
        with self._lock:
            job = self._active.get(token)
            if not job or len(job["busy"]) >= WORKERS:
                raise ValueError("MS² batch expired or already running.")
            slot = int(index) if index is not None else len(job["runs"])
            if (
                not 0 <= slot < len(job["names"])
                or slot in job["busy"]
                or slot in job["runs"]
            ):
                raise ValueError("Unknown or duplicate injection index.")
            job["busy"].add(slot)
        name, start = job["names"][slot], time.monotonic()
        try:
            source = _Stream(reader, job["cancel"], length)
            with _xml(source, name, job, slot) as stream:
                best, run = _read(stream, job, slot)
            if source.remaining:
                raise ValueError("Incomplete injection transfer.")
            run.update(
                seconds=round(time.monotonic() - start, 3),
                sha256=source.digest.hexdigest(),
            )
            with self._lock:
                if token not in self._active:
                    raise ValueError("MS² linking cancelled.")
                for key, pair in best.items():
                    old = job["best"].get(key)
                    if old and pair[0] <= old[0]:
                        continue
                    job["points"] += len(pair[1]["peaks"]) - (
                        len(old[1]["peaks"]) if old else 0
                    )
                    if job["points"] > MAX_PEAKS:
                        raise ValueError(
                            "Too many linked peaks. Select fewer features."
                        )
                    job["best"][key] = pair
                job["runs"][slot] = run
                job["busy"].remove(slot)
                job["touched"] = time.monotonic()
                return dict(run, completed=len(job["runs"]), total=len(job["names"]))
        except Exception as error:
            self.abort(token)
            raise ValueError(f"{name} · {error}") from error

    def finish(self, token):
        """Publish original feature keys and the evidence trail for each selection."""
        with self._lock:
            job = self._active.get(token)
            if not job or job["busy"] or len(job["runs"]) != len(job["names"]):
                raise ValueError("Complete all injections before linking MS².")
            self._active.pop(token)
            job["timer"].cancel()
        runs = [job["runs"][i] for i in range(len(job["names"]))]
        fragments = {key: pair[1] for key, pair in sorted(job["best"].items())}
        stats = {
            k: sum(run[k] for run in runs)
            for k in ("scans", "linked", "ambiguous", "skipped")
        }
        stats.update(
            files=len(runs),
            features=len(job["rows"]),
            matched=len(fragments),
            seconds=round(time.monotonic() - job["started"], 3),
        )
        return dict(fragments=fragments, runs=runs, stats=stats)
