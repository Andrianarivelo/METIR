"""Embedded mzmine LC-MS workflow. No GUI automation or external mzmine process.

Only arrays cross the Java boundary. A run retains resolved peaks and a small
TIC overview, so the complete raw spectra need not travel into the GUI.
"""

import base64
from bisect import bisect_left, bisect_right
from dataclasses import dataclass, fields, asdict
import gzip
import math
import os
from pathlib import Path
import sys
import threading
import time
import zlib

from defusedxml import ElementTree as XML
import numpy as np

from .io import feature, project
from .results import ion_links

_JVM_LOCK = threading.Lock()
_JAVA = None


def engine():
    """Load the packaged runtime once, even if a batch begins on a worker thread."""
    global _JAVA
    with _JVM_LOCK:
        if _JAVA is not None:
            return _JAVA
        import jdk4py
        import jpype

        root = jdk4py.JAVA_HOME
        lib = {"win32": "bin/server/jvm.dll", "darwin": "lib/server/libjvm.dylib"}.get(
            sys.platform, "lib/server/libjvm.so"
        )
        jar = Path(__file__).parent / "mzmine" / "engine.jar"
        started_here = not jpype.isJVMStarted()
        if started_here:
            if os.name == "nt":
                # Keep the dependent Java runtime DLLs discoverable on Windows.
                engine.dll_dir = os.add_dll_directory(str(root / "bin"))
            jpype.startJVM(
                str(root / lib),
                "-Xrs",
                "-Djava.awt.headless=true",
                "-Djava.util.concurrent.ForkJoinPool.common.parallelism=4",
                "-XX:MaxRAMPercentage=40",
                classpath=[str(jar)],
                interrupt=False,
            )
        else:
            jpype.addClassPath(str(jar))
        _JAVA = jpype.JClass("metir.lcms.Engine")
        # A first upload usually starts the JVM on a short-lived HTTP worker.
        # Release its initial non-daemon attachment before that worker exits.
        # JPype reattaches automatically as a daemon on the next Java call.
        if started_here and threading.current_thread() is not threading.main_thread():
            jpype.java.lang.Thread.detach()
        return _JAVA


@dataclass(frozen=True)
class Parameters:
    noise: float = 1000
    height: float = 5000
    scans: int = 5
    ppm: float = 5
    absolute: float = 0.001
    width: float = 0.05
    ratio: float = 1.5
    quantile: float = 0
    duration: float = 1.5
    rt: float = 0.10
    ms2ppm: float = 15
    prevalence: float = 0

    @classmethod
    def parse(cls, values):
        if not isinstance(values, dict) or values.keys() - {
            f.name for f in fields(cls)
        }:
            raise ValueError("Unexpected LC-MS parameter.")
        opts = {k: float(v) for k, v in values.items()}
        if not all(math.isfinite(x) and x >= 0 for x in opts.values()):
            raise ValueError("Use finite, non-negative LC-MS thresholds.")
        if "scans" in opts:
            if not opts["scans"].is_integer():
                raise ValueError("Scan count must be an integer.")
            opts["scans"] = int(opts["scans"])
        q = cls(**opts)
        if not 3 <= q.scans <= 10000 or not q.height >= q.noise or not 1 <= q.ratio:
            raise ValueError("Require ≥3 scans, height ≥ noise and apex/edge ratio ≥1.")
        if not (
            0 < q.ppm <= 1000
            and 0 < q.ms2ppm <= 1000
            and q.absolute <= 1
            and 0 < q.rt
            and 0 < q.width <= q.duration
        ):
            raise ValueError(
                "Check ppm, absolute m/z tolerance, search width, duration and RT."
            )
        if q.quantile >= 1 or q.prevalence > 100:
            raise ValueError("Quantile must be in [0,1) and prevalence in [0,100].")
        return q


# PSI-MS CV accessions are stable across different instrument vendor labels.
def _tag(e):
    return e.tag.rsplit("}", 1)[-1]


def _cv(e, groups):
    values = {}
    for x in e.iter():
        if _tag(x) == "cvParam":
            values[x.get("accession")] = x.attrib
        elif _tag(x) == "referenceableParamGroupRef":
            values.update(groups[x.get("ref")])
    return values


def _array(element, cv, length):
    if any(
        k in cv
        for k in (
            "MS:1002312",
            "MS:1002313",
            "MS:1002314",
            "MS:1002746",
            "MS:1002747",
            "MS:1002748",
        )
    ):
        raise ValueError(
            "MS-Numpress is unsupported. Convert to IEEE 32/64-bit mzML with optional zlib."
        )
    dtype = "<f8" if "MS:1000523" in cv else "<f4" if "MS:1000521" in cv else None
    if not dtype:
        raise ValueError("Expected 32-bit or 64-bit floating-point arrays.")
    size = length * np.dtype(dtype).itemsize
    if not 0 <= size <= 128 * 1024**2:
        raise ValueError("Invalid mzML binary length.")
    data = base64.b64decode(
        "".join((element.findtext("{*}binary") or "").split()), validate=True
    )
    if "MS:1000574" in cv and data:
        reader = zlib.decompressobj()
        data = reader.decompress(data, size + 1)
        if not reader.eof or reader.unused_data:
            raise ValueError("Truncated or oversized zlib stream.")
    if len(data) != size:
        raise ValueError("Binary array size disagrees with defaultArrayLength.")
    a = np.frombuffer(data, dtype=dtype).astype(np.float64, copy=False)
    if not np.isfinite(a).all():
        raise ValueError("Non-finite raw data.")
    return a


def spectra(handle, mode):
    """Read ordinary or indexed mzML in acquisition order, one spectrum at a time."""
    if mode not in ("POS", "NEG"):
        raise ValueError("Choose POS or NEG.")
    groups = {}
    for _, el in XML.iterparse(handle, events=("end",), forbid_dtd=True):
        if _tag(el) == "referenceableParamGroup":
            groups[el.get("id")] = _cv(el, groups)
        if _tag(el) != "spectrum":
            continue
        cv = _cv(el, groups)
        level = int(cv.get("MS:1000511", {}).get("value", 0))
        if level not in (1, 2):
            el.clear()
            continue
        if ("MS:1000130" in cv) == ("MS:1000129" in cv):
            raise ValueError(
                "Missing or ambiguous polarity. Export mzML with signed scans."
            )
        if ("MS:1000130" in cv) != (mode == "POS"):
            el.clear()
            continue
        if any(
            k in cv
            for k in (
                "MS:1002476",
                "MS:1002815",
                "MS:1003008",
                "MS:1002893",
                "MS:1002816",
            )
        ):
            raise ValueError("Resolve ion mobility before using this LC-MS workflow.")
        scan = cv.get("MS:1000016", {})
        factor = {"UO:0000031": 1, "UO:0000010": 1 / 60, "UO:0000028": 1 / 60000}.get(
            scan.get("unitAccession")
        )
        if factor is None:
            raise ValueError(
                "Expected scan start time in minutes, seconds or milliseconds."
            )
        rt = float(scan["value"]) * factor
        if not math.isfinite(rt) or rt < 0:
            raise ValueError("Invalid retention time.")
        profile = "MS:1000128" in cv
        length = int(el.get("defaultArrayLength"))
        if length and profile == ("MS:1000127" in cv):
            raise ValueError("Label spectra as centroid or profile before import.")
        arrays = {}
        for element in el.findall(".//{*}binaryDataArray"):
            meta = _cv(element, groups)
            for code in ("MS:1000514", "MS:1000515"):
                if code in meta:
                    arrays[code] = _array(element, meta, length)
        if length and len(arrays) != 2:
            raise ValueError("Missing m/z or intensity array.")
        mz, y = (
            (arrays["MS:1000514"], arrays["MS:1000515"])
            if length
            else (np.empty(0), np.empty(0))
        )
        if (mz <= 0).any() or (mz[1:] < mz[:-1]).any():
            raise ValueError("Expected ordered positive m/z values.")
        precursor = cv.get("MS:1000744", {}).get("value")
        charge = cv.get("MS:1000041", {}).get("value")
        if level == 2 and (len(el.findall(".//{*}selectedIon")) != 1 or not precursor):
            precursor = None
        yield (
            level,
            rt,
            mz,
            np.maximum(y, 0),
            profile,
            float(precursor) if precursor else None,
            abs(int(charge)) if charge else None,
        )
        el.clear()


def _attach_ms2(peaks, spectra, q):
    # Assign only unambiguous DDA scans within both the precursor tolerance
    # and resolved peak boundaries. Keep the highest fragment TIC as exemplar.
    peaks.sort(key=lambda x: x["mz"])
    masses = [x["mz"] for x in peaks]
    matched = 0
    for s in spectra:
        mz = s["precursor"]
        tol = mz * q.ms2ppm * 1e-6
        options = [
            a
            for a in peaks[
                bisect_left(masses, mz - tol) : bisect_right(masses, mz + tol)
            ]
            if a["lo"] <= s["rt"] <= a["hi"]
        ]
        if len(options) != 1:
            continue
        candidate = options[0]
        if s["tic"] > candidate.get("ms2", {}).get("tic", 0):
            candidate["ms2"] = s
        matched += 1
    return matched


def process(handle, name, mode, q):
    """Process one binary stream. Report measured, skipped and matched counts."""
    t0 = time.perf_counter()
    if not name.lower().endswith((".mzml", ".mzml.gz")) or any(
        c in name for c in "/\\\r\n\x00"
    ):
        raise ValueError("Use a named .mzML or .mzML.gz file.")
    if name.lower().endswith(".gz"):
        handle = gzip.GzipFile(fileobj=handle)
    core = engine()(
        q.noise,
        q.absolute,
        q.ppm,
        q.height,
        q.scans,
        q.width,
        q.ratio,
        q.quantile,
        q.duration,
    )
    tic = []
    fragments = []
    n2 = 0
    profile_count = 0
    for level, rt, mz, y, profile, precursor, charge in spectra(handle, mode):
        if level == 1:
            if tic and rt <= tic[-1][0]:
                raise ValueError(
                    "MS1 times must increase strictly. Separate channels or mobility first."
                )
            core.addScan(rt, mz, y, profile)
            tic.append([rt, float(y.sum())])
            profile_count += int(profile)
        else:
            n2 += 1
            if not precursor or not math.isfinite(precursor) or precursor <= 0:
                continue
            if profile:
                mz, y = map(np.asarray, core.detect(mz, y, True, 0.0))
            mask = y > 0
            if not mask.any():
                continue
            fragments.append(
                dict(
                    precursor=precursor,
                    rt=rt,
                    tic=float(y.sum()),
                    charge=charge,
                    mz=mz[mask],
                    intensity=y[mask],
                )
            )
    if not tic:
        raise ValueError(f"No {mode} MS1 scans in {name}. Check polarity.")
    peaks = []
    for a in core.finish():
        v = np.asarray(a)
        peaks.append(
            dict(
                mz=float(v[0]),
                rt=float(v[1]),
                height=float(v[2]),
                area=float(v[3]),
                lo=float(v[4]),
                hi=float(v[5]),
                trace=v[6:].reshape(-1, 2).copy(),
            )
        )
    matched = _attach_ms2(peaks, fragments, q)
    # Downsample the overview by retaining the strongest TIC point in each bin.
    step = max(1, math.ceil(len(tic) / 500))
    summary = dict(
        name=name,
        scans=len(tic),
        profile=profile_count,
        ms2=n2,
        matched=matched,
        peaks=len(peaks),
        seconds=round(time.perf_counter() - t0, 3),
        tic=[
            max(tic[i : i + step], key=lambda t: t[1]) for i in range(0, len(tic), step)
        ],
    )
    return dict(summary=summary, peaks=peaks)


def align(runs, q):
    """Join by MZmine centre score with equal weights and one peak per file.

    Largest list first. Candidate scores use the row mean at the start of
    each pass, so accepting one pair cannot move a competing row mid-pass.
    """
    rows = []
    for run in sorted(runs, key=lambda r: (-len(r["peaks"]), r["summary"]["name"])):
        name = run["summary"]["name"]
        rows.sort(key=lambda r: r["mz"])
        masses = [r["mz"] for r in rows]
        choices = []
        for i, peak in enumerate(run["peaks"]):
            mz = peak["mz"]
            tol = max(q.absolute, mz * q.ppm * 1e-6)
            for j in range(
                bisect_left(masses, mz - tol), bisect_right(masses, mz + tol)
            ):
                dr = abs(peak["rt"] - rows[j]["rt"])
                if dr <= q.rt:
                    loss = (abs(mz - masses[j]) / tol + dr / q.rt) / 2
                    choices.append((loss, i, j))
        used = set()
        for _, i, j in sorted(choices):
            row = rows[j]
            if i in used or name in row["samples"]:
                continue
            used.add(i)
            peak = run["peaks"][i]
            row["samples"][name] = peak
            for key in ("mz", "rt"):
                row[key] += (peak[key] - row[key]) / len(row["samples"])
        for i, peak in enumerate(run["peaks"]):
            if i not in used:
                rows.append(dict(mz=peak["mz"], rt=peak["rt"], samples={name: peak}))
    return sorted(rows, key=lambda a: (a["rt"], a["mz"]))


def assemble(runs, mode, q):
    names = sorted(run["summary"]["name"] for run in runs)
    if not names or len(set(names)) != len(names):
        raise ValueError("Each injection needs a unique file name.")
    p = project("LC-MS · " + mode)
    for r in runs:
        p["files"].append(
            dict(
                name=r["summary"]["name"],
                mode=mode,
                kind="mzML",
                rows=len(r["peaks"]),
                new=0,
            )
        )
    aligned = align(runs, q)
    p["raw"] = {
        mode: dict(
            engine="mzmine 4.11.15 · METIR adaptation 1",
            settings=asdict(q),
            runs=[r["summary"] for r in runs],
            before=len(aligned),
        )
    }
    for row in aligned:
        samples = row["samples"]
        if 100 * len(samples) < q.prevalence * len(runs):
            continue
        f = feature(p, mode, str(len(p["features"]) + 1))
        best = max(samples, key=lambda k: samples[k]["height"])
        f.update(
            mz=row["mz"],
            rt=row["rt"],
            aligned=True,
            detection=len(samples) / len(names),
            areas={k: samples[k]["area"] if k in samples else None for k in names},
            apex=best,
            trace=samples[best]["trace"].tolist(),
        )
        choices = [k for k in samples if "ms2" in samples[k]]
        if choices:
            source = max(choices, key=lambda k: samples[k]["ms2"]["tic"])
            ms = samples[source]["ms2"]
            f["fragment"] = dict(
                sample=source,
                rt=ms["rt"],
                precursor=ms["precursor"],
                charge=ms["charge"],
                peaks=np.column_stack((ms["mz"], ms["intensity"])).tolist(),
            )
    if not p["features"]:
        raise ValueError(
            "No retained peaks. Check mode, noise, height, prevalence, scan count and shape."
        )
    ion_links(p, mode)
    return p
