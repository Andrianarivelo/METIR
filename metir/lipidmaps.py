"""Index the LIPID MAPS Structure Database SDF locally for exact-mass search.

The LMSD annotations are distributed by LIPID MAPS under CC BY 4.0.
https://lipidmaps.org/databases/lmsd/download
METIR filters these records and derives neutral masses from checked structures.
Class and abbreviation fields are descriptive, never proof of a study identity.
"""

from collections import Counter
from contextlib import closing, contextmanager
import json
import math
from pathlib import Path
import re
import sqlite3
from zipfile import BadZipFile, ZIP_DEFLATED, ZIP_STORED, ZipFile, is_zipfile
import zlib

from . import hmdb

VERSION = 1
PAGE = "https://lipidmaps.org/databases/lmsd/download"
LICENSE = "https://creativecommons.org/licenses/by/4.0/"
MAX_BYTES = 2 * 1024**3
MAX_RECORD = 1024**2
MAX_RECORDS = 500_000
CHUNK = 512 * 1024
# Prenol IDs can have two extra digits. Do not rely on a fixed ID length.
ACCESSION = re.compile(r"LM[A-Z]{2}[0-9A-Z]{7,10}")
END = re.compile(rb"(?m)^\$\$\$\$[ \t]*\r?\n")
FIELD = re.compile(rb"(?m)^>[ \t]*<([A-Z0-9_]+)>[^\n]*\n([^\r\n]*)")
CLASSES = ("SUB_CLASS", "MAIN_CLASS", "CATEGORY", "CLASS_LEVEL4")
NAMES = ("COMMON_NAME", "NAME", "SYSTEMATIC_NAME", "ABBREVIATION")
TAGS = {
    *NAMES,
    *CLASSES,
    "LM_ID",
    "INCHI_KEY",
    "INCHIKEY",
    "FORMULA",
    "EXACT_MASS",
    "SMILES",
    "KEGG_ID",
}


@contextmanager
def _open(path):
    """Read one bounded SDF, without extracting any archived paths."""
    if not 0 < path.stat().st_size <= MAX_BYTES:
        raise ValueError("Choose a nonempty LMSD SDF or ZIP up to 2 GiB.")
    if not is_zipfile(path):
        with path.open("rb") as stream:
            yield stream, path.stat().st_size, "SDF"
        return
    with ZipFile(path) as archive:
        members = [m for m in archive.infolist() if m.filename.lower().endswith(".sdf")]
        if len(members) != 1:
            raise ValueError("Choose a ZIP containing exactly one LMSD SDF file.")
        member = members[0]
        if (
            not 0 < member.file_size <= MAX_BYTES
            or member.file_size > 256 * member.compress_size
            or member.flag_bits & 1
            or member.compress_type not in (ZIP_DEFLATED, ZIP_STORED)
        ):
            raise ValueError("Unsupported or oversized LMSD archive.")
        with archive.open(member) as stream:
            yield stream, member.file_size, "SDF ZIP"


def _records(stream):
    """Stream complete records and reject an unfinished final record."""
    tail = b""
    while True:
        chunk = stream.read(CHUNK)
        parts = END.split(tail + (chunk or b"\n"))
        tail = parts.pop()
        if len(tail) > MAX_RECORD or any(len(block) > MAX_RECORD for block in parts):
            raise ValueError("LMSD record exceeds 1 MiB.")
        yield from parts
        if not chunk:
            if tail.strip():
                raise ValueError("Incomplete LMSD SDF. Check the last $$$$ delimiter.")
            return


def _entry(block):
    """Recompute the full InChIKey, formula and mass from the exported SMILES."""
    fields = {}
    for raw, value in FIELD.findall(block):
        tag = raw.decode("ascii")
        if tag in TAGS:
            text = value.decode("utf-8").strip()
            if text and text != "-":
                if len(text) > 2048 or fields.setdefault(tag, text) != text:
                    return "ambiguous"
    accession = fields.get("LM_ID", "")
    names = list(dict.fromkeys(fields[tag] for tag in NAMES if tag in fields))
    if not ACCESSION.fullmatch(accession) or not names:
        return "accession"
    smiles = fields.get("SMILES", "")
    key = fields.get("INCHI_KEY") or fields.get("INCHIKEY", "")
    if not smiles or not hmdb.KEY.fullmatch(key) or fields.get("INCHIKEY", key) != key:
        return "structure"
    try:
        reported = float(fields.get("EXACT_MASS", ""))
    except ValueError:
        return "mass"
    if not math.isfinite(reported) or reported <= 0:
        return "mass"
    checked = hmdb._structure(smiles)
    if not checked:
        return "structure"
    actual_key, formula, mass = checked
    if key != actual_key:
        return "key"
    reported_formula = fields.get("FORMULA", "")
    if formula != reported_formula:
        # LMSD sometimes puts halogens or arsenic after oxygen. Check complete
        # tokenization before comparing counts, then store RDKit's Hill order.
        if not hmdb._formula_mass(reported_formula) or sorted(
            hmdb.ATOM.findall(reported_formula)
        ) != sorted(hmdb.ATOM.findall(formula)):
            return "formula"
    if abs(mass - reported) > max(hmdb.MASS_ROUNDING, mass * hmdb.MASS_PPM * 1e-6):
        return "mass"
    parents = list(dict.fromkeys(fields[tag] for tag in CLASSES if tag in fields))
    kegg = fields.get("KEGG_ID", "")
    return (
        mass,
        accession,
        key,
        names[0],
        formula,
        smiles,
        json.dumps(names[1:]),
        json.dumps(parents),
        kegg if re.fullmatch(r"C\d{5}", kegg) else "",
    )


def build(source, output, progress=None):
    """Validate identities and index the staged SQLite file atomically."""
    path, destination = Path(source), Path(output)
    counts, kept = Counter(), 0
    destination.touch(exist_ok=False)
    try:
        with (
            _open(path) as (stream, total, kind),
            closing(sqlite3.connect(destination)) as db,
            db,
        ):
            db.execute("""CREATE TABLE lipids (
                mass REAL, id TEXT PRIMARY KEY, key TEXT, name TEXT, formula TEXT,
                smiles TEXT, aliases TEXT, parents TEXT, kegg TEXT)""")
            for i, block in enumerate(_records(stream)):
                if i >= MAX_RECORDS:
                    raise ValueError("Too many records in LMSD input.")
                if progress and i % 250 == 0:
                    progress(
                        int(94 * stream.tell() / total),
                        f"Checking LIPID MAPS · {i:,} records",
                    )
                item = _entry(block)
                if isinstance(item, str):
                    counts[item] += 1
                    continue
                result = db.execute(
                    "INSERT OR IGNORE INTO lipids VALUES(?,?,?,?,?,?,?,?,?)", item
                )
                if result.rowcount:
                    kept += 1
                else:
                    counts["duplicate"] += 1
            if not kept:
                raise ValueError(
                    "No compatible LIPID MAPS structures. Use the LMSD SDF with SMILES and InChIKeys."
                )
            if progress:
                progress(96, f"Indexing {kept:,} LIPID MAPS structures")
            db.execute("CREATE INDEX lipids_mass ON lipids(mass)")
            distinct = db.execute("SELECT COUNT(DISTINCT key) FROM lipids").fetchone()[
                0
            ]
            if progress:
                progress(100, f"LIPID MAPS ready · {distinct:,} distinct structures")
        return dict(
            version=VERSION,
            count=kept,
            structures=distinct,
            skipped=sum(counts.values()),
            reasons=dict(counts),
            format=kind,
            attribution="LIPID MAPS Structure Database (LMSD), filtered and reindexed by METIR",
            url=PAGE,
            license=LICENSE,
        )
    except BaseException as exc:
        destination.unlink(missing_ok=True)
        if isinstance(exc, (BadZipFile, zlib.error, UnicodeError, EOFError)):
            raise ValueError("Cannot read the LIPID MAPS SDF or ZIP.") from exc
        raise


def matches(db, lo, hi):
    """Return every exact-mass contender, with no arbitrary isomer cutoff."""
    rows = db.execute(
        "SELECT * FROM lipids WHERE mass BETWEEN ? AND ? ORDER BY mass,id",
        (lo, hi),
    )
    return [
        dict(
            source="LIPID MAPS",
            id=acc,
            accession=acc,
            key=key,
            name=name,
            mass=mass,
            formula=formula,
            smiles=smiles,
            aliases=json.loads(aliases),
            parents=json.loads(parents),
            roles=[],
            kegg=kegg,
        )
        for mass, acc, key, name, formula, smiles, aliases, parents, kegg in rows
    ]
