"""Streaming import and local mass/spectrum lookups for GNPS2 reference MGF.

The application supplies a downloaded public library or a user-selected MGF
and a fresh staging database. No study data, network requests or credentials
are involved here. Keep reference peaks on disk until a linked scan needs them.
"""

from contextlib import closing
from functools import lru_cache
import math
from pathlib import Path
import re
import sqlite3
import struct

from rdkit import Chem, rdBase
from rdkit.Chem import rdMolDescriptors

from .reference import ADDUCTS


# Version 2 adds ammoniated precursors from GNPS. The table layout is
# unchanged, so previously indexed libraries remain readable.
VERSION = 2
MAX_PEAKS = 30000
MAX_LINE = 65536
MAX_MATCHES = 1000
PAIR = struct.Struct("<dd")
KEY = re.compile(r"[A-Z]{14}-[A-Z]{10}-[A-Z]")
TAGS = {
    "SPECTRUMID",
    "TITLE",
    "NAME",
    "SUBMITTED_NAME",
    "PREFERRED_NAME",
    "SMILES",
    "INCHI",
    "INCHIAUX",
    "INCHIKEY",
    "FORMULA",
    "IONMODE",
    "ION_MODE",
    "CHARGE",
    "ADDUCT",
    "PRECURSORTYPE",
    "MSLEVEL",
    "PEPMASS",
    "PEPMASS_THEORETICAL",
    "LIBRARYQUALITY",
    "CHEMONT_CLASS",
}


def _forms():
    """Translate common GNPS spellings without guessing unknown ion chemistry."""
    forms = {}
    for mode, entries in ADDUCTS.items():
        for adduct, shift in entries.items():
            short = adduct[1:-2].upper()
            for value in (
                adduct.upper(),
                adduct[:-1].upper(),
                short,
                short + adduct[-1],
            ):
                forms[value] = (mode, adduct, 1, shift)
        first = next(iter(entries))
        dimer = first.replace("[M", "[2M")
        forms[dimer] = mode, dimer, 2, entries[first]
    # GNPS writes ammonium as neutral ammonia plus one proton. Only these
    # singly charged spellings have the same composition as [M+NH4]+.
    # _entry still checks polarity, charge, structure and measured precursor.
    for alias in ("M+NH3+H", "M+H+NH3"):
        for value in (alias, alias + "+", f"[{alias}]", f"[{alias}]+"):
            forms[value] = forms["[M+NH4]+"]
    return forms


FORMS = _forms()


def _blocks(source, tags=TAGS):
    """Read one bounded record at a time, retaining only relevant tags.

    A broken record boundary is a possible incomplete download. Reject the
    entire staging file in this case. Individual invalid records are counted.
    """
    headers = None
    line_no = 0
    while raw := source.readline(MAX_LINE + 1):
        line_no += 1
        if len(raw) > MAX_LINE:
            raise ValueError(f"GNPS MGF line {line_no} is too long.")
        if line_no == 1:
            raw = raw.removeprefix(b"\xef\xbb\xbf")
        line = raw.strip()
        if not line or line.startswith((b"#", b";", b"!")):
            continue
        if line.upper() == b"BEGIN IONS":
            if headers is not None:
                raise ValueError("Incomplete GNPS record before BEGIN IONS.")
            headers, peaks, invalid = {}, [], False
        elif line.upper() == b"END IONS":
            if headers is None:
                raise ValueError("Unexpected END IONS in GNPS MGF.")
            yield headers, peaks if not invalid else []
            headers = None
        elif headers is not None and not invalid:
            if b"=" in line and not line[:1].isdigit():
                tag, value = line.split(b"=", 1)
                tag = tag.strip().decode("ascii", "replace").upper()
                if tag in tags:
                    value = value.strip().decode("utf-8", "replace")
                    if value.upper() in {"", "N/A", "NA", "NULL", "NONE"}:
                        continue
                    if tag in headers and headers[tag] != value:
                        invalid = True
                    headers[tag] = value
            else:
                try:
                    mz, intensity = map(float, line.split(None, 2)[:2])
                    if (
                        not math.isfinite(mz)
                        or not math.isfinite(intensity)
                        or mz <= 0
                        or intensity < 0
                        or len(peaks) >= MAX_PEAKS
                    ):
                        invalid = True
                    elif intensity:
                        peaks.append((mz, intensity))
                except ValueError:
                    invalid = True
    if headers is not None:
        raise ValueError("Incomplete GNPS MGF. Missing END IONS.")


def _structure(smiles, inchi):
    """Derive mass, key and formula from a real single neutral structure."""
    if not (smiles or inchi) or len(smiles) > 2048 or len(inchi) > 4096:
        return None
    try:
        with rdBase.BlockLogs():
            if smiles:
                if "." in smiles or any(ch.isspace() for ch in smiles):
                    return None
                mol = Chem.MolFromSmiles(smiles)
            else:
                mol = Chem.MolFromInchi(inchi)
            if (
                not mol
                or not mol.GetNumAtoms()
                or Chem.GetFormalCharge(mol)
                or len(Chem.GetMolFrags(mol)) != 1
            ):
                return None
            key = Chem.MolToInchiKey(mol)
            if not KEY.fullmatch(key):
                return None
            return (
                key,
                smiles or Chem.MolToSmiles(mol),
                rdMolDescriptors.CalcMolFormula(mol),
                rdMolDescriptors.CalcExactMolWt(mol),
            )
    except (ValueError, RuntimeError, OverflowError):
        return None


def _entry(h, peaks, structure):
    """Validate metadata and encode an accession or return a skipped reason."""
    if not peaks or h.get("MSLEVEL", "2").upper() not in ("2", "MS2", "MS/MS"):
        return "fragments"
    accession = h.get("SPECTRUMID", "")
    if not accession and re.fullmatch("CCMSLIB[0-9]+", h.get("TITLE", "")):
        accession = h["TITLE"]
    if not re.fullmatch("[A-Za-z0-9][A-Za-z0-9_-]{1,63}", accession):
        return "accession"
    ion = h.get("ADDUCT") or h.get("PRECURSORTYPE") or ""
    form = FORMS.get(ion.replace(" ", "").replace("−", "-").upper())
    if not form:
        return "adduct"
    mode, adduct, mult, shift = form
    polarity = (h.get("IONMODE") or h.get("ION_MODE") or "").upper()
    sign = adduct[-1]
    if polarity not in (
        "",
        mode,
        mode[0],
        sign,
        "POSITIVE" if mode == "POS" else "NEGATIVE",
    ):
        return "polarity"
    if h.get("CHARGE", "") not in ("", "1", sign + "1", "1" + sign, sign):
        return "charge"
    data = structure(
        h.get("SMILES", ""), h.get("INCHI", "") if not h.get("SMILES") else ""
    )
    if not data:
        return "structure"
    key, smiles, formula, mass = data
    for field in ("INCHIAUX", "INCHIKEY"):
        if h.get(field) and h[field].upper() != key:
            return "identity"
    if h.get("FORMULA", formula).replace(" ", "") != formula:
        return "formula"
    precursor = mult * mass + shift
    try:
        reported = float(
            (h.get("PEPMASS_THEORETICAL") or h.get("PEPMASS", "")).split()[0]
        )
    except (ValueError, IndexError):
        return "precursor"
    # Older GNPS exports round PEPMASS to two decimal places. The actual
    # search uses the calculated ion mass at the user's full ppm precision.
    if (
        not math.isfinite(reported)
        or precursor <= 0
        or abs(precursor - reported) > max(0.0051, precursor * 5e-5)
    ):
        return "precursor"
    packed = b"".join(PAIR.pack(mz, i) for mz, i in peaks if mz < precursor)
    if not packed:
        return "fragments"
    name = h.get("PREFERRED_NAME") or h.get("SUBMITTED_NAME") or h.get("NAME") or key
    quality = h.get("LIBRARYQUALITY", "")
    return (
        accession,
        mode,
        adduct,
        mass,
        key,
        name[:240],
        formula,
        smiles,
        h.get("CHEMONT_CLASS", "")[:160],
        int(quality) if quality in {"1", "2", "3"} else 4,
        precursor,
        packed,
    )


def build(source: Path, destination: Path, progress=None):
    """Build a new SQLite index. Never replace an active library on error."""
    source, destination = Path(source), Path(destination)
    size = source.stat().st_size
    if not size or source.resolve() == destination.resolve():
        raise ValueError("Choose a nonempty GNPS MGF and a separate staging file.")
    if destination.is_symlink() or destination.exists() and destination.stat().st_size:
        raise ValueError("Use a fresh destination for the GNPS index.")
    created = not destination.exists()
    if created:
        destination.touch(exist_ok=False)
    count = positive = 0
    reasons = {}
    structure = lru_cache(maxsize=8192)(_structure)
    try:
        with (
            source.open("rb") as handle,
            closing(sqlite3.connect(destination)) as db,
            db,
        ):
            db.execute(f"PRAGMA user_version={VERSION}")
            db.execute("""CREATE TABLE spectra (
                id TEXT PRIMARY KEY, mode TEXT, adduct TEXT, mass REAL, key TEXT,
                name TEXT, formula TEXT, smiles TEXT, family TEXT, quality INTEGER,
                precursor REAL, peaks BLOB
            )""")
            for index, (headers, peaks) in enumerate(_blocks(handle)):
                if progress and index % 250 == 0:
                    progress(
                        int(90 * handle.tell() / size),
                        f"Reading GNPS · {index:,} records",
                    )
                row = _entry(headers, peaks, structure)
                if isinstance(row, str):
                    reasons[row] = reasons.get(row, 0) + 1
                    continue
                result = db.execute(
                    "INSERT OR IGNORE INTO spectra VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", row
                )
                if not result.rowcount:
                    reasons["duplicate"] = reasons.get("duplicate", 0) + 1
                    continue
                count += 1
                positive += row[1] == "POS"
            if not count:
                raise ValueError(
                    "No compatible GNPS MS² records. Check structure IDs, adducts and precursors."
                )
            if progress:
                progress(91, f"Indexing {count:,} GNPS spectra")
            db.execute("CREATE INDEX spectra_mass ON spectra(mode,adduct,mass)")
            db.execute(
                "CREATE INDEX spectra_identity ON spectra(key,mode,adduct,quality,id)"
            )
            structures = db.execute(
                "SELECT COUNT(DISTINCT key) FROM spectra"
            ).fetchone()[0]
        if progress:
            progress(100, f"GNPS ready · {count:,} spectra · {structures:,} structures")
        return dict(
            version=VERSION,
            count=count,
            skipped=sum(reasons.values()),
            structures=structures,
            positive=positive,
            negative=count - positive,
            reasons=reasons,
        )
    except BaseException:
        if created:
            destination.unlink(missing_ok=True)
        raise
    finally:
        structure.cache_clear()


def matches(db, lo, hi, mode, adduct):
    """Retrieve distinct structures within neutral mass bounds, without peaks."""
    records = db.execute(
        """SELECT id, key, name, formula, mass, smiles, family FROM spectra
           WHERE mode=? AND adduct=? AND mass BETWEEN ? AND ?
           ORDER BY quality, id LIMIT ?""",
        (mode, adduct, lo, hi, MAX_MATCHES + 1),
    )
    results = {}
    for i, (acc, key, name, formula, mass, smiles, family) in enumerate(records):
        if i >= MAX_MATCHES:
            raise ValueError(
                "Too many GNPS spectra in one window. Reduce the ppm tolerance."
            )
        if key not in results:
            results[key] = dict(
                source="GNPS",
                id=acc,
                accession=acc,
                key=key,
                name=name,
                formula=formula,
                mass=mass,
                smiles=smiles,
                parents=[family] if family else [],
                roles=[],
                aliases=[],
                kegg="",
            )
    return list(results.values())


def spectra(db, key, mode, adduct):
    """Yield the original reference fragments for this exact structure and ion."""
    rows = db.execute(
        """SELECT id, precursor, peaks FROM spectra
           WHERE key=? AND mode=? AND adduct=? ORDER BY quality,id""",
        (key, mode, adduct),
    )
    for accession, precursor, packed in rows:
        yield accession, precursor, list(PAIR.iter_unpack(packed))
