"""Adapters for open LC-MS and MS/MS formats. All times entering the engine are minutes."""

import base64
import csv
import io
import math
import re
import zlib
from pathlib import Path

import numpy as np
from defusedxml import ElementTree as XML

from . import tables


def _pairs(mz, intensity):
    x = np.asarray(mz, dtype=float)
    y = np.asarray(intensity, dtype=float)
    if x.shape != y.shape or not np.isfinite(x).all() or not np.isfinite(y).all():
        raise ValueError("Invalid m/z and intensity pairs.")
    if (x <= 0).any() or (x[1:] < x[:-1]).any():
        raise ValueError("Expected increasing positive m/z values.")
    return x, np.maximum(0, y)


def _time(rt):
    value = float(rt)
    if not math.isfinite(value) or value < 0:
        raise ValueError("Invalid retention time.")
    return value


def _decode(element, count, compression="none"):
    """Bound decompression by the declared array length, including interleaved pairs."""
    precision = element.get("precision")
    endian = element.get("byteOrder", element.get("endian", "network"))
    if precision not in ("32", "64") or endian not in ("network", "big", "little"):
        raise ValueError("Use 32/64-bit IEEE data with a known byte order.")
    dtype = np.dtype(
        ("<" if endian == "little" else ">") + ("f4" if precision == "32" else "f8")
    )
    size = count * dtype.itemsize
    if not 0 <= size <= 128 * 1024**2:
        raise ValueError("Invalid spectrum size.")
    data = base64.b64decode("".join((element.text or "").split()), validate=True)
    if compression == "zlib":
        reader = zlib.decompressobj()
        data = reader.decompress(data, size + 1)
        if not reader.eof or reader.unused_data:
            raise ValueError("Truncated or oversized zlib stream.")
    elif compression != "none":
        raise ValueError("Unsupported peak compression. Use zlib or uncompressed data.")
    if len(data) != size:
        raise ValueError("Peak count and binary length disagree.")
    return np.frombuffer(data, dtype=dtype)


def _signed(sign, mode):
    sign = str(sign).lower().strip()
    if sign not in ("+", "-", "positive", "negative", "pos", "neg"):
        raise ValueError("Missing or ambiguous polarity. Provide signed scans.")
    return (sign in ("+", "positive", "pos")) == (mode == "POS")


def mzxml(handle, mode, only):
    """Nested MS2 scans finish before their parent. Only MS1 order is used for alignment."""
    centroid = None
    for _, el in XML.iterparse(handle, forbid_dtd=True):
        tag = el.tag.split("}")[-1]
        if tag == "dataProcessing":
            centroid = el.get("centroided", centroid)
        if tag != "scan":
            continue
        level = int(el.get("msLevel", "0"))
        if (
            level not in (1, 2)
            or (level == 2 and only)
            or not _signed(el.get("polarity"), mode)
        ):
            el.clear()
            continue
        if any("mobility" in k.lower() for k in el.attrib):
            raise ValueError("Separate ion mobility before LC-MS processing.")
        t = re.fullmatch(
            r"PT(?:(\d+(?:\.\d+)?)H)?(?:(\d+(?:\.\d+)?)M)?(?:(\d+(?:\.\d+)?)S)?",
            el.get("retentionTime", ""),
        )
        if not t or not any(t.groups()):
            raise ValueError("Expected an ISO duration such as PT75.5S for each scan.")
        rt = _time(
            sum(float(v or 0) * scale for v, scale in zip(t.groups(), (60, 1, 1 / 60)))
        )
        flag = el.get("centroided", centroid)
        if flag not in ("0", "1", "true", "false"):
            raise ValueError(
                "mzXML needs explicit centroided flags on scans or dataProcessing."
            )
        peaks = el.findall("{*}peaks")
        if (
            len(peaks) != 1
            or peaks[0].get("pairOrder", peaks[0].get("contentType", "m/z-int"))
            != "m/z-int"
        ):
            raise ValueError("Expected interleaved m/z-int pairs in mzXML.")
        peak = peaks[0]
        values = _decode(
            peak,
            2 * int(el.get("peaksCount", "-1")),
            peak.get("compressionType", "none"),
        )
        mz, y = _pairs(values[::2], values[1::2])
        ions = el.findall("{*}precursorMz")
        ion = ions[0] if level == 2 and len(ions) == 1 else None
        charge = ion.get("precursorCharge") if ion is not None else None
        yield (
            level,
            rt,
            mz,
            y,
            flag in ("0", "false"),
            float(ion.text) if ion is not None else None,
            abs(int(charge)) if charge else None,
        )
        el.clear()


def mzdata(handle, mode, only):
    for _, el in XML.iterparse(handle, forbid_dtd=True):
        if el.tag.split("}")[-1] != "spectrum":
            continue
        inst = el.find(".//{*}spectrumInstrument")
        spec = el.find(".//{*}acqSpecification")
        if (
            inst is None
            or spec is None
            or spec.get("spectrumType") not in ("discrete", "continuous")
        ):
            raise ValueError(
                "mzData needs spectrumInstrument and a discrete or continuous spectrumType."
            )
        level = int(inst.get("msLevel", "0"))
        cv = {x.get("accession"): x.get("value") for x in inst.findall(".//{*}cvParam")}
        if (
            level not in (1, 2)
            or (level == 2 and only)
            or not _signed(cv.get("PSI:1000037"), mode)
        ):
            el.clear()
            continue
        if "PSI:1000038" in cv:
            rt = _time(cv["PSI:1000038"])
        elif "PSI:1000039" in cv:
            rt = _time(cv["PSI:1000039"]) / 60
        else:
            raise ValueError("mzData needs TimeInMinutes or TimeInSeconds.")
        arrays = []
        for key in ("mzArrayBinary", "intenArrayBinary"):
            d = el.find("{*}" + key + "/{*}data")
            if d is None:
                raise ValueError("Missing mzData peak array.")
            arrays.append(_decode(d, int(d.get("length", "-1"))))
        mz, y = _pairs(*arrays)
        ions = el.findall(".//{*}precursor")
        values = (
            {
                x.get("accession"): x.get("value")
                for x in ions[0].findall(".//{*}cvParam")
            }
            if len(ions) == 1
            else {}
        )
        precursor = values.get("PSI:1000040")
        charge = values.get("PSI:1000041")
        yield (
            level,
            rt,
            mz,
            y,
            spec.get("spectrumType") == "continuous",
            float(precursor) if precursor else None,
            abs(int(charge)) if charge else None,
        )
        el.clear()


def centroid_table(handle, mode, delimiter):
    """One row per measured MS1 centroid. Keep only the current scan in memory."""
    text = io.TextIOWrapper(handle, encoding="utf-8-sig", newline="")
    try:
        reader = csv.DictReader(text, delimiter=delimiter)
        names = reader.fieldnames or []
        times = {"rt_min", "rt_sec"}.intersection(names)
        if (
            len(times) != 1
            or not {"polarity", "mz", "intensity"} <= set(names)
            or len(set(names)) != len(names)
        ):
            raise ValueError(
                "Expected rt_min or rt_sec, polarity, mz, intensity in an MS1 centroid table."
            )
        key = times.pop()
        rt = None
        mz = []
        y = []
        for row in reader:
            if row.get("ms_level", "1") != "1" or None in row:
                raise ValueError("Use one MS1 centroid per row, with no MS2 scans.")
            if not _signed(row["polarity"], mode):
                continue
            t = _time(row[key]) / (60 if key == "rt_sec" else 1)
            if rt is not None and rt != t:
                yield 1, rt, *_pairs(mz, y), False, None, None
                mz = []
                y = []
            rt = t
            mz.append(float(row["mz"]))
            y.append(float(row["intensity"]))
        if mz:
            yield 1, rt, *_pairs(mz, y), False, None, None
    finally:
        text.detach()


def kind(name):
    return {
        ".mzxml": "mzXML",
        ".mzdata": "mzData",
        ".cdf": "ANDI-MS",
        ".nc": "ANDI-MS",
        ".csv": "MS1 CSV",
        ".tsv": "MS1 TSV",
        ".raw": "Thermo RAW",
    }.get(Path(name.lower().removesuffix(".gz")).suffix, "mzML")


def scans(handle, name, mode, settings, progress):
    if mode not in ("POS", "NEG"):
        raise ValueError("Choose POS or NEG.")
    fmt = kind(name)
    if fmt == "mzXML":
        stream = mzxml(handle, mode, settings.ms1_only)
    elif fmt == "mzData":
        stream = mzdata(handle, mode, settings.ms1_only)
    elif fmt == "ANDI-MS":
        stream = netcdf(handle, mode, settings)
    else:
        stream = centroid_table(handle, mode, "," if fmt == "MS1 CSV" else "\t")
    for n, item in enumerate(stream, 1):
        if progress and n % 64 == 1:
            progress(0.35, f"Reading {fmt} · {n:,} scans")
        yield item


def features(content, filename, mode):
    """Convert OpenMS and mzTab-M rows to the same explicit area schema as MZmine."""
    ext = Path(filename).suffix.lower()
    if ext in (".mztab", ".mztabm"):
        header = None
        for line in tables.decode(content).splitlines():
            cols = line.split("\t")
            if cols[0] == "SFH":
                if header or len(cols) != len(set(cols)):
                    raise ValueError("Duplicate mzTab-M feature header.")
                header = cols
            elif cols[0] == "SMF":
                if not header or len(cols) != len(header):
                    raise ValueError("Expected an mzTab-M SFH feature header.")
                row = dict(zip(header, cols))
                charge = row.get("charge", "null")
                if (
                    charge != "null"
                    and int(charge)
                    and (int(charge) > 0) != (mode == "POS")
                ):
                    raise ValueError("Split mzTab-M polarities before importing.")
                out = {
                    "row ID": row["SMF_ID"],
                    "mz": row["exp_mass_to_charge"],
                    "rt": str(_time(row["retention_time_in_seconds"]) / 60),
                }
                for key, val in row.items():
                    if re.fullmatch(r"abundance_assay\[\d+\]", key):
                        out[key.removeprefix("abundance_") + " area"] = val
                yield out
        return
    root = XML.fromstring(content, forbid_dtd=True)
    if ext == ".featurexml":
        for f in root.findall(".//{*}featureList/{*}feature"):
            pos = {v.get("dim"): v.text for v in f.findall("{*}position")}
            yield {
                "row ID": f.get("id"),
                "mz": pos["1"],
                "rt": str(_time(pos["0"]) / 60),
                Path(filename).stem + " area": f.findtext("{*}intensity"),
            }
        return
    maps = {
        el.get("id"): re.split(r"[/\\]", el.get("name", ""))[-1]
        for el in root.findall(".//{*}mapList/{*}map")
    }
    if not maps or not all(maps.values()) or len(set(maps.values())) != len(maps):
        raise ValueError("Expected distinct map names in consensusXML.")
    for f in root.findall(".//{*}consensusElement"):
        center = f.find("{*}centroid")
        if center is None:
            raise ValueError("Missing OpenMS centroid.")
        out = {
            "row ID": f.get("id"),
            "mz": center.get("mz"),
            "rt": str(_time(center.get("rt")) / 60),
        }
        observed = {}
        for el in f.findall("{*}groupedElementList/{*}element"):
            key = el.get("map")
            if key not in maps or key in observed:
                raise ValueError("Unknown or duplicate map for an OpenMS feature.")
            observed[key] = el.get("it")
        out.update({name + " area": observed.get(i, "") for i, name in maps.items()})
        yield out


def map_table(rows, spec):
    """Map named columns explicitly. Avoid guessing area columns from numeric metadata."""
    for row in rows:
        keys = [spec["id"], spec["mz"], spec["rt"], *spec["samples"]]
        if (
            not spec["samples"]
            or len(set(keys)) != len(keys)
            or not set(keys) <= row.keys()
            or spec["unit"] not in ("min", "s")
        ):
            raise ValueError(
                "Choose distinct ID, m/z, RT and one or more sample columns."
            )
        rt = _time(str(row[spec["rt"]]).replace(",", ".")) / (
            60 if spec["unit"] == "s" else 1
        )
        out = {"row ID": row[spec["id"]], "mz": row[spec["mz"]], "rt": str(rt)}
        out.update({key + " area": row[key] for key in spec["samples"]})
        for key in row:
            if key.lower() in ("polarity", "ionmode", "ion mode"):
                out[key] = row[key]
        yield out


def vendor_rows(name, content):
    """Recognize MS-DIAL's class/type lines before its actual header."""
    from .metadata import read_table

    if Path(name).suffix.lower() not in tables.FORMATS:
        lines = tables.decode(content).splitlines(keepends=True)
        # R exports often leave the first header empty above the row names.
        if lines and re.match(r'^(?:"")?[,;\t]', lines[0]):
            lines[0] = "feature_id" + lines[0].removeprefix('""')
            content = "".join(lines).encode()
        for i, line in enumerate(lines[:12]):
            if line.lower().startswith("alignment id\t"):
                content = "".join(lines[i:]).encode()
                break
    return read_table(name, content, first_sheet=True)


def library(filename, content):
    """Read discrete peak lists for inspection, never infer feature IDs from scan numbers."""
    if len(content) > 16 * 1024**2:
        raise ValueError("Choose a spectral library up to 16 MiB.")
    lines = tables.decode(content).splitlines()
    ext = Path(filename).suffix.lower()
    result = []
    info = None
    peaks = []
    total = 0

    def finish():
        if info is None:
            return
        if not peaks or int(info.get("numpeaks", len(peaks))) != len(peaks):
            raise ValueError("Empty spectrum or incorrect Num Peaks.")
        if len(result) >= 5000:
            raise ValueError("Limit the library to 5,000 spectra.")
        result.append(
            {
                "title": info.get("name")
                or info.get("title")
                or info.get("featureid")
                or f"Spectrum {len(result) + 1}",
                "precursor": info.get("pepmass")
                or info.get("precursormz")
                or info.get("parent", ""),
                "polarity": info.get("ionmode") or info.get("charge", ""),
                "peaks": sorted(peaks),
            }
        )

    for raw in lines:
        line = raw.strip()
        if not line or line.startswith(("#", ";", "!")):
            continue
        if ext == ".mgf":
            if line.upper() == "BEGIN IONS":
                if info is not None:
                    raise ValueError("Expected END IONS.")
                info, peaks = {}, []
                continue
            if line.upper() == "END IONS":
                finish()
                info = None
                continue
            if info is None:
                continue
            if "=" in line and not line[0].isdigit():
                k, v = line.split("=", 1)
                info[k.lower().strip().replace("_", "")] = v.strip()
                continue
        elif ext == ".msp":
            if ":" in line and not line[0].isdigit():
                k, v = line.split(":", 1)
                key = re.sub("[ _]", "", k.lower())
                if key == "name":
                    finish()
                    info, peaks = {}, []
                if info is None:
                    raise ValueError("Expected Name at the start of each MSP record.")
                info[key] = v.strip()
                continue
            if info is None or "numpeaks" not in info:
                raise ValueError("Expected MSP Name and Num Peaks.")
        elif ext == ".ms2":
            parts = line.split()
            if parts[0] == "S":
                finish()
                if len(parts) < 4:
                    raise ValueError("Missing MS2 scan or precursor.")
                info, peaks = {"name": "Scan " + parts[1], "precursormz": parts[3]}, []
                continue
            if parts[0] in ("H", "I", "Z", "D"):
                continue
            if info is None:
                raise ValueError("Expected S record in MS2 file.")
        elif ext in (".txt", ".csv", ".tsv", ".dta"):
            if info is None:
                info = {"name": Path(filename).stem}
                if ext == ".dta":
                    mass, charge = line.split()
                    info.update(
                        parent="MH+ " + str(float(mass)), charge=str(int(charge))
                    )
                    continue
                if re.sub("[^a-z]", "", line.lower()) == "mzintensity":
                    continue
            line = line.replace(",", " ")
        else:
            raise ValueError(
                "Choose an MGF, MSP, MS2, DTA or an m/z intensity peak list."
            )
        for pair in line.split(";") if ext == ".msp" else [line]:
            if not pair.strip():
                continue
            parts = pair.split()
            if len(parts) < 2:
                raise ValueError("Expected m/z and intensity for every peak.")
            mz, y = map(float, parts[:2])
            if not math.isfinite(mz) or mz <= 0 or not math.isfinite(y) or y < 0:
                raise ValueError(
                    "Expected positive m/z and finite non-negative intensity."
                )
            total += 1
            if total > 250000 or len(peaks) >= 30000:
                raise ValueError(
                    "Limit to 30,000 peaks per spectrum and 250,000 total."
                )
            peaks.append([mz, y])
    if ext == ".mgf" and info is not None:
        raise ValueError("Incomplete MGF. Missing END IONS.")
    finish()
    if not result:
        raise ValueError("No readable spectra.")
    return result


def netcdf(handle, mode, settings):
    """Read the ANDI-MS ragged MS1 layout, never a generic multidimensional grid."""
    from scipy.io import netcdf_file

    if not settings.cdf_confirm:
        raise ValueError(
            "Confirm the polarity and scan type for the single-channel NetCDF files."
        )
    # scipy's classic reader loads the variables for file-like objects.
    # Bound expanded bytes before letting it allocate those variables.
    limit = 256 * 1024**2
    blob = handle.read(limit + 1)
    if len(blob) > limit:
        raise ValueError("NetCDF above 256 MiB. Convert this run to mzML.")
    if blob[:4] not in (b"CDF\x01", b"CDF\x02"):
        raise ValueError("Expected classic ANDI-MS NetCDF-3. Convert NetCDF-4 to mzML.")

    def text(v):
        return (
            (v.decode("ascii") if isinstance(v, bytes) else str(v)).strip("\0 ").lower()
        )

    with netcdf_file(io.BytesIO(blob), mmap=False, maskandscale=True) as file:

        def array(key):
            if key not in file.variables:
                raise ValueError(f"Missing ANDI-MS variable {key}.")
            values = file.variables[key][:]
            if np.ma.is_masked(values) or values.ndim != 1:
                raise ValueError(f"Invalid ANDI-MS variable {key}.")
            return np.asarray(values)

        polarity = text(
            getattr(file, "test_ionization_polarity", getattr(file, "polarity", ""))
        )
        if polarity and not _signed(polarity, mode):
            raise ValueError("NetCDF polarity disagrees with the selected mode.")
        data_format = text(getattr(file, "experiment_type", ""))
        if ("centroid" in data_format and settings.cdf_profile) or (
            "profile" in data_format and not settings.cdf_profile
        ):
            raise ValueError("NetCDF scan type disagrees with the selection.")
        if "ms_level" in file.variables and (array("ms_level") != 1).any():
            raise ValueError("Use single-channel MS1 NetCDF data or convert to mzML.")
        times = array("scan_acquisition_time")
        unit = text(
            getattr(file.variables["scan_acquisition_time"], "units", "seconds")
        )
        if unit not in ("s", "sec", "second", "seconds", "min", "minute", "minutes"):
            raise ValueError("NetCDF scan times must be seconds or minutes.")
        offsets = array("scan_index")
        counts = array("point_count")
        x = array("mass_values")
        y = array("intensity_values")
        if len(x) != len(y) or len(times) != len(offsets) or len(times) != len(counts):
            raise ValueError("Inconsistent ANDI-MS scan and point counts.")
        cursor = 0
        for t, offset, count in zip(times, offsets, counts):
            if (
                offset != cursor
                or count < 0
                or int(count) != count
                or cursor + int(count) > len(x)
            ):
                raise ValueError("Invalid ANDI-MS scan index or point count.")
            stop = cursor + int(count)
            mz, intensity = _pairs(x[cursor:stop], y[cursor:stop])
            yield (
                1,
                _time(t) / (1 if unit.startswith("min") else 60),
                mz,
                intensity,
                settings.cdf_profile,
                None,
                None,
            )
            cursor = stop
        if cursor != len(x):
            raise ValueError("Unassigned ANDI-MS points.")
