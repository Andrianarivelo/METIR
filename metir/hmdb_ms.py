"""Local index for HMDB experimental tandem MS XML files, one per spectrum.

Most HMDB records give a polarity but no adduct or precursor. Keep these
spectra available for comparison with an explicit unresolved-ion marker.
Never infer protonation, deprotonation or a precursor from polarity alone.
"""

from collections import Counter
from contextlib import closing
import math
from pathlib import Path
import re
import sqlite3
from zipfile import BadZipFile, ZIP_DEFLATED, ZIP_STORED, ZipFile, is_zipfile
import zlib

from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException

from . import gnps, hmdb

VERSION = 1
MAX_FILES = 250_000
MAX_XML = 16 * 1024**2
MAX_EXPANDED = 8 * 1024**3
POLARITIES = {"positive": "POS", "negative": "NEG", "pos": "POS", "neg": "NEG"}


def _documents(source):
    """Read bounded XML bodies directly, never extracting archive paths."""
    if not is_zipfile(source):
        if source.stat().st_size > MAX_XML:
            raise ValueError("Choose one HMDB MS² XML up to 16 MiB or its ZIP.")
        yield 0, source.name, source.read_bytes()
        return
    with ZipFile(source) as archive:
        files = [f for f in archive.infolist() if f.filename.lower().endswith(".xml")]
        if len(files) > MAX_FILES or sum(f.file_size for f in files) > MAX_EXPANDED:
            raise ValueError(
                "HMDB MS² archive exceeds the file or expanded size limit."
            )
        for i, member in enumerate(files):
            if (
                member.flag_bits & 1
                or member.compress_type not in (ZIP_DEFLATED, ZIP_STORED)
                or member.file_size > MAX_XML
                or member.file_size > hmdb.MAX_RATIO * member.compress_size
            ):
                raise ValueError("Unsupported or oversized HMDB MS² XML member.")
            yield i / len(files), member.filename, archive.read(member)


def _field(node, *tags):
    """Only direct children identify the spectrum. References have their own IDs."""
    values = {
        child.text.strip()
        for tag in tags
        for child in node.findall(tag)
        if child.text and child.text.strip()
    }
    if len(values) > 1:
        raise ValueError("Conflicting HMDB spectrum fields.")
    return next(iter(values), "")


def _entry(name, document):
    """Validate experimental provenance, charge and positive finite peak pairs."""
    root = ElementTree.fromstring(document, forbid_dtd=True)
    if root.tag != "ms-ms":
        return "format"
    if (
        _field(root, "predicted").lower() not in ("false", "0")
        or "predicted" in Path(name).name.lower()
        or re.search(r"predicted|in silico|cfm-id", _field(root, "notes"), re.I)
    ):
        return "provenance"
    identifier = _field(root, "id")
    accession = _field(root, "database-id").upper()
    if not re.fullmatch(r"[0-9]{1,16}", identifier) or not hmdb.ACCESSION.fullmatch(
        accession
    ):
        return "accession"
    mode = POLARITIES.get(_field(root, "ionization-mode").lower())
    if not mode:
        return "polarity"
    sign = "+" if mode == "POS" else "-"
    if _field(root, "charge", "precursor-charge") not in (
        "",
        "1",
        sign,
        sign + "1",
        "1" + sign,
    ):
        return "charge"
    ion = _field(root, "adduct", "precursor-type", "adduct-type")
    if ion:
        form = gnps.FORMS.get(ion.replace(" ", "").replace("−", "-").upper())
        if not form or form[0] != mode:
            return "adduct"
        ion = form[1]
    # HMDB's mono-mass and sample-mass fields are not measured precursor m/z.
    reported = _field(root, "precursor-mz", "precursor-mass-charge")
    precursor = float(reported) if reported else None
    if precursor is not None and (not math.isfinite(precursor) or precursor <= 0):
        return "precursor"
    peaks = root.findall("ms-ms-peaks/ms-ms-peak")
    if not 0 < len(peaks) <= gnps.MAX_PEAKS:
        return "fragments"
    packed = bytearray()
    for peak in peaks:
        if _field(peak, "ms-ms-id") not in ("", identifier):
            return "accession"
        mz, intensity = (
            float(_field(peak, "mass-charge")),
            float(_field(peak, "intensity")),
        )
        if not (0 < mz < math.inf and 0 <= intensity < math.inf):
            return "fragments"
        if intensity:
            packed.extend(gnps.PAIR.pack(mz, intensity))
    if not packed:
        return "fragments"
    return identifier, accession, mode, ion, precursor, packed


def build(source, output, progress=None):
    """Create a staged index. Discard conflicting copies of the same spectrum ID."""
    source, output = Path(source), Path(output)
    reasons, conflicts = Counter(), set()
    output.touch(exist_ok=False)
    try:
        with closing(sqlite3.connect(output)) as db, db:
            db.execute("""CREATE TABLE spectra (
                id TEXT PRIMARY KEY, accession TEXT, mode TEXT, adduct TEXT,
                precursor REAL, peaks BLOB
            )""")
            for n, (fraction, name, data) in enumerate(_documents(source)):
                if progress and n % 100 == 0:
                    progress(95 * fraction, f"Reading HMDB MS² · {n:,} spectra")
                try:
                    item = _entry(name, data)
                except DefusedXmlException:
                    raise
                except (ValueError, ElementTree.ParseError):
                    reasons["invalid"] += 1
                    continue
                if isinstance(item, str):
                    reasons[item] += 1
                    continue
                key = (item[0],)
                if item[0] in conflicts:
                    reasons["conflict"] += 1
                    continue
                if not db.execute(
                    "INSERT OR IGNORE INTO spectra VALUES(?,?,?,?,?,?)", item
                ).rowcount:
                    if (
                        db.execute("SELECT * FROM spectra WHERE id=?", key).fetchone()
                        == item
                    ):
                        reasons["duplicate"] += 1
                    else:
                        db.execute("DELETE FROM spectra WHERE id=?", key)
                        conflicts.add(item[0])
                        reasons["conflict"] += 2
            db.execute(
                "CREATE INDEX spectra_accession ON spectra(accession, mode, adduct)"
            )
            count, metabolites, unresolved = db.execute(
                """SELECT count(*), count(DISTINCT accession),
                          sum(adduct='' AND precursor IS NULL) FROM spectra"""
            ).fetchone()
            if not count:
                raise ValueError("No compatible experimental HMDB MS² XML spectra.")
            if progress:
                progress(100, f"HMDB MS² ready · {count:,} experimental spectra")
            return dict(
                version=VERSION,
                count=count,
                metabolites=metabolites,
                unresolved=unresolved,
                skipped=sum(reasons.values()),
                reasons=dict(reasons),
                format="HMDB experimental MS² XML",
            )
    except BaseException as exc:
        output.unlink(missing_ok=True)
        if isinstance(exc, (DefusedXmlException, BadZipFile, zlib.error)):
            raise ValueError("Cannot safely read the HMDB MS² XML or ZIP.") from exc
        raise


def spectra(db, accession, mode, form, theory):
    """Yield (ID, precursor or None, peaks) for one exact HMDB-linked candidate.

    A missing precursor with no reported adduct means review only. A supplied
    precursor can resolve an unspecified ion form only when it agrees with the
    candidate's theoretical m/z within the reference rounding tolerance.
    """
    ion_form = gnps.FORMS.get(form.upper())
    if not ion_form or ion_form[:2] != (mode, form) or not (0 < theory < math.inf):
        return
    rows = db.execute(
        """SELECT id, adduct, precursor, peaks FROM spectra
           WHERE accession=? AND mode=? AND adduct IN ('', ?) ORDER BY id""",
        (accession, mode, form),
    )
    for identifier, ion, precursor, packed in rows:
        if precursor is not None and abs(precursor - theory) > max(
            0.0051, theory * 5e-6
        ):
            continue
        if ion and precursor is None:
            precursor = theory
        yield identifier, precursor, list(gnps.PAIR.iter_unpack(packed))
