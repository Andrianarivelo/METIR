"""Embedded mzmine LC-MS workflow. No GUI automation or external mzmine process.

Only arrays cross the Java boundary. A run retains resolved peaks and a small
TIC overview, so the complete raw spectra need not travel into the GUI.
"""

import base64
import gzip
import math
import os
import sys
import threading
import time
import zlib
from bisect import bisect_left, bisect_right
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from xml.etree import ElementTree as LocalXML

import numpy as np
from defusedxml.common import DTDForbidden

from . import openmsio, raw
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
    ms1_only: bool = False
    profile: bool = False
    cdf_confirm: bool = False
    cdf_profile: bool = False
    correct_rt: bool = False

    @classmethod
    def parse(cls, values):
        if not isinstance(values, dict) or values.keys() - {
            f.name for f in fields(cls)
        }:
            raise ValueError("Unexpected LC-MS parameter.")
        flags = {"correct_rt", "ms1_only", "profile", "cdf_confirm", "cdf_profile"}
        if any(not isinstance(values[k], bool) for k in flags & values.keys()):
            raise ValueError("Invalid acquisition settings.")
        opts = {k: v if k in flags else float(v) for k, v in values.items()}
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
class _SpectrumReader:
    """Streaming XML target. Only retain CV terms and arrays for a single chunk.

    The native parser handles namespaces and encoding. Reject every DOCTYPE at
    its start, before any internal subset or entity declaration can be read.
    No external resource handler or XInclude expansion is enabled.
    """

    def __init__(self):
        self.groups = {}
        self.ready = []
        self.cv = None
        self.binary = None
        self.total = 0

    def doctype(self, name, pubid, system):
        raise DTDForbidden(name, system, pubid)

    def start(self, tag, attrs):
        tag = tag.rpartition("}")[2]
        if tag == "spectrumList":
            self.total = int(attrs.get("count", 0))
        elif tag == "referenceableParamGroup":
            self.cv = self.groups[attrs["id"]] = {}
        elif tag == "spectrum":
            self.attrs, self.cv, self.arrays, self.ions = attrs, {}, [], 0
            self.main = self.cv
        elif self.cv is not None:
            if tag == "cvParam":
                self.cv[attrs.get("accession")] = attrs
            elif tag == "referenceableParamGroupRef":
                self.cv.update(self.groups[attrs["ref"]])
            elif tag == "selectedIon":
                self.ions += 1
            elif tag == "binaryDataArray":
                self.cv = {}
                self.parts = []
            elif tag == "binary":
                self.binary = self.parts

    def data(self, text):
        if self.binary is not None:
            self.binary.append(text)

    def end(self, tag):
        if self.cv is None:
            return
        tag = tag.rpartition("}")[2]
        if tag == "binary":
            self.binary = None
        elif tag == "binaryDataArray":
            # Mobility accessions may be attached to a binary array rather
            # than the spectrum itself. Keep the same rejection checks.
            self.main.update(self.cv)
            self.arrays.append((self.parts, self.cv))
            self.cv = self.main
        elif tag == "referenceableParamGroup":
            self.cv = None
        elif tag == "spectrum":
            self.ready.append((self.attrs, self.cv, self.arrays, self.ions))
            self.cv = None

    def read(self, handle):
        parser = LocalXML.XMLParser(target=self)
        while chunk := handle.read(128 * 1024):
            parser.feed(chunk)
            yield from self.ready
            self.ready.clear()
        parser.close()


def _array(parts, cv, length):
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
    data = base64.b64decode("".join("".join(parts).split()), validate=True)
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


def spectra(handle, mode, *, progress=None, converted=False, ms1_only=False):
    """Read ordinary or indexed mzML in acquisition order, one spectrum at a time."""
    if mode not in ("POS", "NEG"):
        raise ValueError("Choose POS or NEG.")
    reader = _SpectrumReader()
    for count, (el, cv, buffers, ions) in enumerate(reader.read(handle), 1):
        total = reader.total
        if progress and (count % 64 == 1 or count == total):
            step = "Converting RAW and detecting" if converted else "Detecting ions"
            fraction = min(1, count / total) if total > 0 else 0
            observed = f"{count:,} / {total:,}" if total else f"{count:,}"
            progress(0.1 + 0.7 * fraction, f"{step} · {observed} scans")
        level = int(cv.get("MS:1000511", {}).get("value", 0))
        if level not in (1, 2) or (ms1_only and level != 1):
            continue
        if ("MS:1000130" in cv) == ("MS:1000129" in cv):
            raise ValueError(
                "Missing or ambiguous polarity. Export mzML with signed scans."
            )
        if ("MS:1000130" in cv) != (mode == "POS"):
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
        for element, meta in buffers:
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
        if level == 2 and (ions != 1 or not precursor):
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


def validate_name(name):
    """Keep the original injection ID, but never treat it as a local path."""
    if (
        not isinstance(name, str)
        or not (
            name.lower().endswith(".raw")
            or name.lower()
            .removesuffix(".gz")
            .endswith((".mzml", ".mzxml", ".mzdata", ".cdf", ".nc", ".csv", ".tsv"))
        )
        or any(c in name for c in "/\\\r\n\x00")
    ):
        raise ValueError(
            "Use a named Thermo RAW, mzML, mzXML, mzData, ANDI-MS or MS1 centroid CSV/TSV file."
        )


def process(handle, name, mode, q, progress=None):
    """Read an open injection or stream an uploaded RAW directly to staging."""
    validate_name(name)
    t0 = time.perf_counter()
    if name.lower().endswith(".raw"):
        chunks = (
            iter(lambda: handle.read(1024**2), b"")
            if hasattr(handle, "read")
            else handle
        )
        try:
            with raw.converted(
                chunks, profile=q.profile, ms1_only=q.ms1_only, progress=progress
            ) as stream:
                result = _process(stream, name, mode, q, progress, t0, converted=True)
        except LocalXML.ParseError as exc:
            raise ValueError(
                "ThermoRawFileParser did not return a complete mzML stream. "
                "Check the RAW file, or convert to mzML independently."
            ) from exc
        result["summary"]["converter"] = (
            "ThermoRawFileParser " + raw.capabilities()["version"]
        )
        return result
    if name.lower().endswith(".gz"):
        handle = gzip.GzipFile(fileobj=handle)
    return _process(handle, name, mode, q, progress, t0)


def _process(handle, name, mode, q, progress, t0, converted=False):
    """Pass measured spectra into the shared engine, whichever the file format."""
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
    if converted or openmsio.kind(name) == "mzML":
        scans = spectra(
            handle, mode, progress=progress, converted=converted, ms1_only=q.ms1_only
        )
    else:
        scans = openmsio.scans(handle, name, mode, q, progress)
    for level, rt, mz, y, profile, precursor, charge in scans:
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
                {
                    "precursor": precursor,
                    "rt": rt,
                    "tic": float(y.sum()),
                    "charge": charge,
                    "mz": mz[mask],
                    "intensity": y[mask],
                }
            )
    if not tic:
        raise ValueError(f"No {mode} MS1 scans in {name}. Check polarity.")
    if progress:
        progress(0.81, f"Resolving peaks · {len(tic):,} MS¹ scans")
    peaks = []
    for a in core.finish():
        v = np.asarray(a)
        peaks.append(
            {
                "mz": float(v[0]),
                "rt": float(v[1]),
                "height": float(v[2]),
                "area": float(v[3]),
                "lo": float(v[4]),
                "hi": float(v[5]),
                "trace": v[6:].reshape(-1, 2).copy(),
            }
        )
    if progress:
        progress(0.96, f"Matching fragments · {len(peaks):,} peaks")
    matched = _attach_ms2(peaks, fragments, q)
    # Downsample the overview by retaining the strongest TIC point in each bin.
    step = max(1, math.ceil(len(tic) / 500))
    summary = {
        "name": name,
        "format": openmsio.kind(name),
        "scans": len(tic),
        "profile": profile_count,
        "ms2": n2,
        "matched": matched,
        "peaks": len(peaks),
        "seconds": round(time.perf_counter() - t0, 3),
        "tic": [
            max(tic[i : i + step], key=lambda t: t[1]) for i in range(0, len(tic), step)
        ],
    }
    return {"summary": summary, "peaks": peaks}


def _candidates(rows, peaks, q, summary):
    """Expand only mass-window hits. Fit an optional constant run offset first."""
    masses = np.fromiter((r["mz"] for r in rows), float)
    mz = np.fromiter((p["mz"] for p in peaks), float)
    times = np.fromiter((p["rt"] for p in peaks), float)
    tol = np.maximum(q.absolute, mz * q.ppm * 1e-6)
    left = masses.searchsorted(mz - tol)
    right = masses.searchsorted(mz + tol, side="right")
    count = right - left
    if count.sum() > 5_000_000:
        raise ValueError(
            "Too many candidate pairs. Narrow the alignment m/z tolerance."
        )
    i = np.repeat(np.arange(len(peaks)), count)
    j = left[i] + np.arange(len(i)) - (count.cumsum() - count)[i]
    reference = np.fromiter((r["rt"] for r in rows), float)[j]
    residual = times[i] - reference
    shift = 0.0
    if q.correct_rt:
        # Use reciprocal mass singletons only. Refuse an extrapolation from
        # too few landmarks, one small RT region, or highly variable drift.
        ok = (
            (count[i] == 1)
            & (np.bincount(j, minlength=len(rows))[j] == 1)
            & (abs(residual) <= 3 * q.rt)
        )
        anchors = residual[ok]
        mad = None
        reason = "reference" if not rows else "too few anchors"
        if len(anchors) >= 8:
            center = float(np.median(anchors))
            mad = float(np.median(abs(anchors - center)))
            reason = "variable drift or narrow RT span"
            if (
                center <= times.min()
                and mad <= q.rt / 3
                and np.ptp(times[i[ok]]) >= max(1.0, np.ptp(times) * 0.5)
            ):
                shift = center
                reason = "corrected"
        summary.update(rtShift=shift, anchors=len(anchors), rtMAD=mad, alignment=reason)
    dr = abs((times[i] - shift) - reference) if shift else abs(residual)
    valid = dr <= q.rt
    i, j = i[valid], j[valid]
    # Only competing candidates require a score and a sort. During this
    # pass no match can change the centre used to resolve another match.
    compete = (np.bincount(i)[i] > 1) | (np.bincount(j)[j] > 1)
    if compete.any():
        a, b = i[compete], j[compete]
        loss = abs(mz[a] - masses[b]) / tol[a] + dr[valid][compete] / q.rt
        order = np.argsort(loss, kind="stable")
        i = np.r_[i[~compete], a[order]]
        j = np.r_[j[~compete], b[order]]
    return shift, zip(i.tolist(), j.tolist())


def align(runs, q, progress=None):
    """Largest list first. Keep original apex and trace times in every run."""
    rows = []
    ordered = sorted(runs, key=lambda r: (-len(r["peaks"]), r["summary"]["name"]))
    for index, run in enumerate(ordered):
        if progress:
            progress(
                0.65 * index / len(ordered),
                f"Aligning · {index + 1} / {len(ordered)} injections",
            )
        name = run["summary"]["name"]
        peaks = run["peaks"]
        rows.sort(key=lambda r: r["mz"])
        shift, choices = _candidates(rows, peaks, q, run["summary"])
        used = bytearray(len(peaks))
        for i, j in choices:
            row = rows[j]
            samples = row["samples"]
            if used[i] or name in samples:
                continue
            used[i] = 1
            peak = peaks[i]
            samples[name] = peak
            n = len(samples)
            row["mz"] += (peak["mz"] - row["mz"]) / n
            row["rt"] += (peak["rt"] - shift - row["rt"]) / n
        for i, peak in enumerate(peaks):
            if not used[i]:
                rows.append(
                    {
                        "mz": peak["mz"],
                        "rt": peak["rt"] - shift,
                        "samples": {name: peak},
                    }
                )
    return sorted(rows, key=lambda a: (a["rt"], a["mz"]))


def assemble(runs, mode, q, progress=None):
    names = sorted(run["summary"]["name"] for run in runs)
    if not names or len(set(names)) != len(names):
        raise ValueError("Each injection needs a unique file name.")
    p = project("LC-MS · " + mode)
    for r in runs:
        p["files"].append(
            {
                "name": r["summary"]["name"],
                "mode": mode,
                "kind": openmsio.kind(r["summary"]["name"]),
                "rows": len(r["peaks"]),
                "new": 0,
            }
        )
    aligned = align(runs, q, progress)
    if progress:
        progress(0.65, f"Filtering · {len(aligned):,} aligned rows")
    p["raw"] = {
        mode: {
            "engine": "mzmine 4.11.15 · METIR adaptation 2",
            "settings": asdict(q),
            "runs": [r["summary"] for r in runs],
            "before": len(aligned),
            # Keep the distribution before filtering. The marginal counts
            # explain the effect of the threshold without storing excluded rows.
            "detectionCounts": [0] * len(names),
        }
    }
    for row in aligned:
        samples = row["samples"]
        p["raw"][mode]["detectionCounts"][len(samples) - 1] += 1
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
            f["fragment"] = {
                "sample": source,
                "rt": ms["rt"],
                "precursor": ms["precursor"],
                "charge": ms["charge"],
                "peaks": np.column_stack((ms["mz"], ms["intensity"])).tolist(),
            }
    if not p["features"]:
        raise ValueError(
            "No retained peaks. Check mode, noise, height, prevalence, scan count and shape."
        )
    if progress:
        progress(0.8, f"Checking ion relationships · {len(p['features']):,} rows")
    ion_links(p, mode)
    return p
