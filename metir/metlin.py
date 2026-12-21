"""Index user-authorized METLIN exports locally, without a remote resolver.

Each import is a complete CSV/TSV structure table or MSP/MGF spectral file.
Prediction status is carried through to the caller. Only an explicitly measured
reference can support a verified experimental match.
"""

from collections import Counter
from contextlib import closing
import csv
from functools import lru_cache
import math
from pathlib import Path
import re
import sqlite3

from . import gnps, hmdb
from .chem import normal


VERSION = 1
ACCESSION = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.: -]{0,127}")
PREDICTION = re.compile(
    r"predict|in[\s_-]*silico|theoretic|simulat|computational|calculated|virtual|cfm[\s_-]*id",
    re.I,
)
FIELDS = {
    "id": ("metlinid", "metlin", "mid", "metlinaccession"),
    "accession": ("id", "accession", "db", "compoundid"),
    "spectrum": ("spectrumid", "spectrumaccession"),
    "name": ("name", "compoundname", "metabolitename"),
    "title": ("title",),
    "family": ("family", "class", "chemicalclass", "compoundclass", "chemontclass"),
    "smiles": ("smiles", "isomericsmiles", "canonicalsmiles"),
    "inchi": ("inchi",),
    "key": ("key", "inchikey", "inchiaux"),
    "formula": ("formula", "molecularformula", "chemicalformula"),
    "mass": ("mass", "neutralmass", "monoisotopicmass", "exactmass"),
    "ion": ("adduct", "precursortype", "iontype", "precursoriontype"),
    "mode": ("ionmode", "mode", "polarity", "ionizationmode"),
    "charge": ("charge",),
    "precursor": ("pepmass", "precursormz", "parent", "precursormass"),
    "level": ("mslevel", "mstype"),
    "n": ("numpeaks",),
}
COLUMNS = {alias: key for key, names in FIELDS.items() for alias in names}


def _lines(stream):
    """Read bounded UTF-8 lines without depending on the upload filename."""
    while raw := stream.readline(gnps.MAX_LINE + 1):
        if len(raw) > gnps.MAX_LINE or b"\0" in raw:
            raise ValueError("Choose a UTF-8 METLIN CSV, TSV, MSP or MGF export.")
        text = raw.decode("utf-8-sig")
        if text.strip() and not text.lstrip().startswith(("#", "!", ";")):
            yield text


def _table(lines, header, delimiter):
    """Map named columns once. Ignore unrelated vendor metadata."""
    columns = [
        COLUMNS.get(normal(v)) for v in next(csv.reader([header], delimiter=delimiter))
    ]
    known = [k for k in columns if k]
    if len(known) != len(set(known)):
        raise ValueError("Use one METLIN table column per field.")
    if not (
        {"id", "accession"} & set(known) and {"key", "smiles", "inchi"} & set(known)
    ):
        raise ValueError(
            "Provide METLIN_ID, Name and neutral SMILES or InChIKey with Formula."
        )
    for values in csv.reader(lines, delimiter=delimiter, strict=True):
        if len(values) != len(columns):
            raise ValueError("Inconsistent column count in the METLIN table.")
        yield {k: v.strip() for k, v in zip(columns, values) if k}, None


def _header(fields, tag, value):
    """Do not infer experimental origin from a library name or collision energy."""
    tag = normal(tag)
    if tag in {"spectrumtype", "spectrumorigin", "provenance", "origin", "datatype"}:
        if normal(value) in {"experimental", "measured"}:
            fields["measured"] = True
    if tag == "experimental" and normal(value) in {"yes", "true", "1"}:
        fields["measured"] = True
    if (
        (
            tag
            in {
                "predicted",
                "ispredicted",
                "prediction",
                "insilico",
                "simulated",
                "theoretical",
            }
            and normal(value) not in {"no", "false", "0"}
        )
        or (tag == "experimental" and normal(value) not in {"yes", "true", "1"})
        or PREDICTION.search(value)
    ):
        fields["review"] = True
    field = COLUMNS.get(tag)
    if field and value and fields.setdefault(field, value) != value:
        fields["invalid"] = "conflicting fields"


def _blocks(lines, kind):
    """Read one spectrum at a time. Reject truncation before replacing an index."""
    mgf = kind == "MGF"
    fields, peaks = None, []
    for raw in lines:
        line = raw.strip()
        tag, sep, value = line.partition("=" if mgf else ":")
        if mgf and line.upper() == "END IONS":
            if fields is None:
                raise ValueError("Unexpected END IONS in METLIN MGF.")
            yield fields, peaks
            fields = None
            continue
        if mgf and line.upper() == "BEGIN IONS":
            if fields is not None:
                raise ValueError("Incomplete METLIN MGF spectrum.")
            fields, peaks = {}, []
            continue
        if not mgf and sep and normal(tag) == "name":
            if fields is not None:
                if "n" not in fields:
                    fields["invalid"] = "missing Num Peaks"
                yield fields, peaks
            fields, peaks = {}, []
        if fields is None:
            raise ValueError("Unexpected text outside a METLIN spectrum.")
        if sep and not line[0].isdigit():
            _header(fields, tag, value.strip())
            continue
        for pair in line.split(";"):
            if not pair.strip():
                continue
            if len(peaks) >= gnps.MAX_PEAKS:
                raise ValueError(
                    f"Limit METLIN spectra to {gnps.MAX_PEAKS:,} peaks each."
                )
            try:
                mz, intensity = map(float, pair.split(None, 2)[:2])
                if not (0 < mz < math.inf and 0 <= intensity < math.inf):
                    raise ValueError
                peaks.append((mz, intensity))
            except ValueError:
                fields["invalid"] = "invalid peaks"
    if fields is not None:
        if mgf:
            raise ValueError("Incomplete METLIN MGF. Missing END IONS.")
        if fields.get("n") != str(len(peaks)):
            raise ValueError("Incomplete METLIN MSP. Check the final Num Peaks.")
        yield fields, peaks


def _record(row, peaks, structure):
    """Cross-check neutral identity and ion chemistry before indexing."""
    if row.get("invalid"):
        return row["invalid"]
    acc = row.get("id") or row.get("accession") or row.get("spectrum", "")
    spectrum = row.get("spectrum") or acc
    name = row.get("name") or row.get("title")
    if not ACCESSION.fullmatch(acc) or not ACCESSION.fullmatch(spectrum) or not name:
        return "identity"
    key = row.get("key", "").upper().removeprefix("INCHIKEY=")
    formula = row.get("formula", "").replace(" ", "")
    smiles, inchi = row.get("smiles", ""), row.get("inchi", "")
    if len(formula) > 256 or "*" in smiles or len(smiles) > 2048 or len(inchi) > 4096:
        return "structure"
    if smiles or inchi:
        data = structure(smiles, "" if smiles else inchi)
        if not data:
            return "structure"
        full, smiles, composition, mass = data
        if (key and key != full) or (formula and formula != composition):
            return "identity"
        if inchi and row.get("smiles"):
            other = structure("", inchi)
            if not other or other[0] != full:
                return "identity"
        key, formula = full, composition
    else:
        # A supplied full InChIKey is not reversible. Only the neutral
        # formula/mass pair can be checked when a structure is unavailable.
        mass = hmdb._formula_mass(formula)
        if not mass or not gnps.KEY.fullmatch(key):
            return "identity"
    tolerance = max(hmdb.MASS_ROUNDING, mass * hmdb.MASS_PPM / 1e6)
    if row.get("mass"):
        try:
            if not abs(float(row["mass"]) - mass) <= tolerance:
                return "mass"
        except ValueError:
            return "mass"
    base = (acc, key, name[:240], formula, mass, smiles, row.get("family", "")[:160])
    if peaks is None and not any(
        row.get(k) for k in ("ion", "mode", "charge", "precursor")
    ):
        return (*base, "", "", "", None, None, False)

    form = gnps.FORMS.get(row.get("ion", "").replace(" ", "").replace("−", "-").upper())
    if not form:
        return "adduct"
    mode, adduct, mult, shift = form
    sign = adduct[-1]
    polarity = "POSITIVE" if mode == "POS" else "NEGATIVE"
    if row.get("mode", "").upper() not in ("", mode, mode[0], sign, polarity):
        return "polarity"
    if row.get("charge", "") not in ("", "1", sign, sign + "1", "1" + sign):
        return "charge"
    precursor = mult * mass + shift
    if peaks is not None or row.get("precursor"):
        try:
            reported = float(row.get("precursor", "").split()[0])
        except (ValueError, IndexError):
            return "precursor"
        if precursor <= 0 or not abs(reported - precursor) <= max(
            0.0051, precursor * 5e-5
        ):
            return "precursor"
    if peaks is None:
        return (*base, mode, adduct, "", None, None, False)
    if row.get("level", "2").upper() not in ("2", "MS/MS", "MS2"):
        return "MS level"
    if row.get("n", str(len(peaks))) != str(len(peaks)):
        return "invalid peaks"
    packed = b"".join(gnps.PAIR.pack(mz, y) for mz, y in peaks if mz < precursor and y)
    if not packed:
        return "invalid peaks"
    measured = bool(row.get("measured") and not row.get("review"))
    return (*base, mode, adduct, spectrum, precursor, packed, measured)


def build(source, output, progress=None):
    """Stage an index atomically, counting all rejected reference records."""
    source, output = Path(source), Path(output)
    size = source.stat().st_size
    if not size or output.is_symlink() or output.exists():
        raise ValueError("Choose a nonempty METLIN export and a new staging file.")
    reasons = Counter()
    structure = lru_cache(maxsize=8192)(gnps._structure)
    output.touch(exist_ok=False)
    try:
        with source.open("rb") as stream, closing(sqlite3.connect(output)) as db, db:
            lines = _lines(stream)
            header = next(lines, "")
            if (
                header.strip().upper() == "BEGIN IONS"
                or normal(header.partition(":")[0]) == "name"
            ):
                kind = "MGF" if header.strip().upper() == "BEGIN IONS" else "MSP"
                stream.seek(0)
                records = _blocks(_lines(stream), kind)
            else:
                if not header:
                    raise ValueError("Empty METLIN export.")
                delimiter = max("\t,;", key=header.count)
                kind = "TSV" if delimiter == "\t" else "CSV"
                records = _table(lines, header, delimiter)
            db.execute(f"PRAGMA user_version={VERSION}")
            db.execute("""CREATE TABLE records (
                id TEXT, key TEXT, name TEXT, formula TEXT, mass REAL, smiles TEXT,
                family TEXT, mode TEXT, adduct TEXT, accession TEXT, precursor REAL,
                peaks BLOB, experimental INTEGER
            )""")
            count = spectra_count = experimental = 0
            for n, (fields, peaks) in enumerate(records):
                if progress and n % 250 == 0:
                    progress(
                        90 * stream.tell() / size, f"Reading METLIN · {n:,} records"
                    )
                record = _record(fields, peaks, structure)
                if isinstance(record, str):
                    reasons[record] += 1
                    continue
                db.execute(
                    "INSERT INTO records VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", record
                )
                count += 1
                spectra_count += record[-2] is not None
                experimental += record[-1]
            if not count:
                raise ValueError(
                    "No compatible METLIN records. Check identifiers, structures, adducts and precursors."
                )
            if progress:
                progress(91, f"Indexing {count:,} METLIN records")
            db.execute("CREATE INDEX metlin_mass ON records(mass)")
            db.execute(
                "CREATE INDEX metlin_ion ON records(key,mode,adduct,experimental DESC,accession)"
            )
            structures = db.execute(
                "SELECT COUNT(DISTINCT key) FROM records"
            ).fetchone()[0]
        if progress:
            progress(
                100,
                f"METLIN ready · {structures:,} structures · {spectra_count:,} spectra",
            )
        return dict(
            version=VERSION,
            format=kind,
            count=count,
            structures=structures,
            spectra=spectra_count,
            experimental=experimental,
            skipped=sum(reasons.values()),
            reasons=dict(reasons),
        )
    except BaseException as exc:
        output.unlink(missing_ok=True)
        if isinstance(exc, (csv.Error, UnicodeError)):
            raise ValueError(
                "Choose a valid UTF-8 METLIN CSV, TSV, MSP or MGF export."
            ) from exc
        raise


def matches(db, lo, hi, mode, form):
    """Search neutral masses, enforcing any reference-specific ion restriction."""
    if gnps.FORMS.get(form.upper(), (None,))[0] != mode:
        return []
    rows = db.execute(
        """SELECT id, key, name, formula, mass, smiles, family FROM records
           WHERE mass BETWEEN ? AND ? AND (mode='' OR (mode=? AND adduct=?))
           ORDER BY experimental DESC, id""",
        (lo, hi, mode, form),
    )
    results = {}
    for acc, key, name, formula, mass, smiles, family in rows:
        if key not in results:
            results[key] = dict(
                source="METLIN",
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


def spectra(db, key, mode, form):
    """Return all energy variants for one full structure key and ion only."""
    rows = db.execute(
        """SELECT accession, precursor, peaks, experimental FROM records
           WHERE key=? AND mode=? AND adduct=? AND peaks IS NOT NULL
           ORDER BY experimental DESC, accession""",
        (key, mode, form),
    )
    for accession, precursor, packed, measured in rows:
        yield accession, precursor, list(gnps.PAIR.iter_unpack(packed)), bool(measured)
