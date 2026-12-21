"""Stream a local HMDB metabolites export into a neutral-mass and key index.

The source is supplied by the user. No database or resolver is contacted.
Biofluid locations and evidence are retained as reported for human records.
They never establish a measurement, concentration or species in the study.
"""

from collections import Counter
from contextlib import closing, contextmanager
import csv
from functools import lru_cache
import gzip
import io
import json
import math
from pathlib import Path
import re
import sqlite3
from zipfile import BadZipFile, ZIP_DEFLATED, ZIP_STORED, ZipFile
import zlib

from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException
from rdkit import Chem, rdBase
from rdkit.Chem import rdMolDescriptors

from . import bundled


VERSION = 2
CHUNK = 256 * 1024
MAX_BYTES = 8 * 1024**3
MAX_EXPANDED = 32 * 1024**3
MAX_RATIO = 256
MAX_RECORDS = 2_000_000
# Many positional lipid isomers share a single neutral mass.
MAX_MATCHES = 10000
MAX_TEXT = 8192
MAX_LINE = 1024 * 1024
MASS_ROUNDING = 0.00055
MASS_PPM = 5
KEY = re.compile(r"[A-Z]{14}-[A-Z]{10}-[A-Z]")
ACCESSION = re.compile(r"HMDB[0-9]{5,9}")
ATOM = re.compile(r"([A-Z][a-z]?)([1-9][0-9]{0,4})?")
TABLE = Chem.GetPeriodicTable()
MASSES = {
    TABLE.GetElementSymbol(i): TABLE.GetMostCommonIsotopeMass(i) for i in range(1, 119)
}
FIELDS = {
    "accession": "id",
    "hmdb": "id",
    "hmdbid": "id",
    "id": "id",
    "name": "name",
    "metabolitename": "name",
    "inchikey": "key",
    "key": "key",
    "chemicalformula": "formula",
    "molecularformula": "formula",
    "formula": "formula",
    # Older HMDB XML uses the single-o spelling. Never substitute average MW.
    "monisotopicmolecularweight": "mass",
    "monoisotopicmolecularweight": "mass",
    "monoisotopicmass": "mass",
    "exactmass": "mass",
    "mass": "mass",
    "smiles": "smiles",
    "biofluidlocations": "locations",
    "biospecimenlocations": "locations",
    "biospecimens": "locations",
    "locations": "locations",
    "biofluids": "locations",
    "status": "status",
    "evidence": "evidence",
}


@lru_cache(maxsize=1)
def _crossrefs():
    """Load accession links curated by ChEBI, separately from any local HMDB file."""
    path = bundled.resolve("chebi_hmdb.json.gz")
    with gzip.open(path, "rt", encoding="utf-8") as file:
        return json.load(file)["crossrefs"]


def crossrefs(chebi_id_as_string):
    """List explicit ChEBI links. These alone carry no identification evidence."""
    term = str(chebi_id_as_string).strip().upper().removeprefix("CHEBI:")
    try:
        return list(_crossrefs().get(term, ()))
    except OSError:
        return []


def _column(name):
    """Match canonical HMDB tags and human-readable table headers."""
    return FIELDS.get(re.sub("[^a-z0-9]", "", name.casefold()))


def _text(value):
    """Normalize whitespace and keep unknown fields empty."""
    text = " ".join((value or "").split())
    return "" if text.upper() in {"NA", "N/A", "NULL", "NONE"} else text


@contextmanager
def _source(path):
    """Recognize extensionless staging files and never extract archive paths."""
    with path.open("rb") as stream:
        sample = stream.read(4096)
        stream.seek(0)
        if sample.startswith(b"PK"):
            with ZipFile(stream) as archive:
                entries = archive.infolist()
                if (
                    len(entries) > 32
                    or sum(f.file_size for f in entries) > MAX_EXPANDED
                ):
                    raise ValueError(
                        "HMDB ZIP exceeds the member or expanded size limit."
                    )
                xml = [f for f in entries if f.filename.casefold().endswith(".xml")]
                if len(xml) != 1:
                    raise ValueError(
                        "Choose a ZIP containing one HMDB metabolites XML file."
                    )
                entry = xml[0]
                if (
                    entry.flag_bits & 1
                    or entry.compress_type not in (ZIP_STORED, ZIP_DEFLATED)
                    or entry.file_size > MAX_RATIO * entry.compress_size
                ):
                    raise ValueError("Unsupported HMDB ZIP encryption or compression.")
                with archive.open(entry) as member:
                    yield member, entry.file_size, "XML.zip"
        else:
            prefix = sample.removeprefix(b"\xef\xbb\xbf").lstrip()
            xml = prefix.startswith((b"<", b"\xff\xfe<", b"\xfe\xff\x00<"))
            yield stream, path.stat().st_size, "XML" if xml else "table"


class _Collector:
    """A SAX-style target that discards references, ontology and nested names.

    Parsing a whole record into a tree can still be expensive for metabolites
    with many pathways and citations. Keep only direct fields and the explicit
    biological_properties/biofluid_locations/biofluid path.
    """

    def __init__(self):
        self.stack = []
        self.records = []
        self.row = None
        self.field = None

    def start(self, tag, attrib):
        """Track namespace-independent paths with bounded nesting."""
        name = tag.rsplit("}", 1)[-1]
        if len(self.stack) >= 64:
            raise ValueError("HMDB XML nesting is too deep.")
        if not self.stack and name not in ("hmdb", "metabolites", "metabolite"):
            raise ValueError("Select an HMDB metabolites XML export.")
        self.stack.append(name)
        if name == "metabolite" and len(self.stack) <= 2 and self.row is None:
            self.depth = len(self.stack)
            self.row = {"locations": []}
            return
        if self.row is None:
            return
        depth = len(self.stack) - self.depth
        if depth == 1:
            self.field = _column(name)
        elif (
            depth in (2, 3)
            and name in ("biofluid", "biospecimen")
            and self.stack[-2] == name + "_locations"
            and (depth == 2 or self.stack[-3] == "biological_properties")
        ):
            self.field = "locations"
        else:
            self.field = None
        if self.field:
            self.text = ""

    def data(self, value):
        """Accept split character chunks without buffering unrelated XML."""
        if self.field:
            if len(self.text) + len(value) > MAX_TEXT:
                raise ValueError("An HMDB record field exceeds the text limit.")
            self.text += value

    def end(self, tag):
        """Queue a minimal plain record for the current XML input chunk."""
        if self.row is not None:
            if len(self.stack) == self.depth:
                self.records.append(self.row)
                self.row = None
            elif self.field and (value := _text(self.text)):
                if self.field == "locations":
                    if len(self.row["locations"]) >= 128:
                        raise ValueError(
                            "Too many biofluid locations in an HMDB record."
                        )
                    self.row["locations"].append(value)
                elif self.row.setdefault(self.field, value) != value:
                    self.row["ambiguous"] = True
        self.stack.pop()
        self.field = None

    def close(self):
        """The parser verifies complete XML before the staging file is published."""


def _xml(stream):
    """Read bounded XML chunks and reject DTDs, entities and external sources."""
    collector = _Collector()
    parser = ElementTree.DefusedXMLParser(
        target=collector, forbid_dtd=True, forbid_entities=True, forbid_external=True
    )
    while block := stream.read(CHUNK):
        parser.feed(block)
        yield from collector.records
        collector.records.clear()
    parser.close()


def _table(stream):
    """Support delimited exports with quoted names and optional annotations."""
    start = stream.read(2)
    stream.seek(0)
    encoding = "utf-16" if start in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig"
    with io.TextIOWrapper(stream, encoding=encoding, newline="") as file:

        def lines():
            while line := file.readline(MAX_LINE + 1):
                if len(line) > MAX_LINE:
                    raise ValueError("HMDB table line exceeds the input limit.")
                yield line

        header = next(lines(), "")
        delimiter = max("\t,;", key=header.count)
        fields = [_column(s) for s in next(csv.reader([header], delimiter=delimiter))]
        known = [s for s in fields if s]
        if len(known) != len(set(known)):
            raise ValueError("Duplicate HMDB table columns. Use one column per field.")
        if not {"id", "name", "mass"} <= set(known) or not {"key", "smiles"} & set(
            known
        ):
            raise ValueError(
                "Provide HMDB accession, name, monoisotopic_molecular_weight and InChIKey or SMILES."
            )
        for values in csv.reader(lines(), delimiter=delimiter, strict=True):
            if not values:
                continue
            if len(values) != len(fields):
                raise ValueError("Inconsistent number of columns in the HMDB table.")
            yield {k: _text(v) for k, v in zip(fields, values) if k}


def _structure(smiles):
    """Derive a full identity from a single neutral, unambiguous structure."""
    if len(smiles) > 2048 or re.search(r"[.*\s]", smiles):
        return None
    try:
        with rdBase.BlockLogs():
            mol = Chem.MolFromSmiles(smiles)
            if not mol or not mol.GetNumAtoms() or Chem.GetFormalCharge(mol):
                return None
            return (
                Chem.MolToInchiKey(mol),
                rdMolDescriptors.CalcMolFormula(mol),
                rdMolDescriptors.CalcExactMolWt(mol),
            )
    except (ValueError, RuntimeError, OverflowError):
        return None


def _formula_mass(formula):
    """Cross-check a key-only entry against a flat neutral elemental formula.

    A full key does not encode a recoverable structure. This verifies the
    formula and mass against each other, not the structure behind the key.
    """
    mass, pos = 0.0, 0
    for token in ATOM.finditer(formula):
        atom = MASSES.get(token[1])
        if token.start() != pos or not atom:
            return None
        mass += atom * int(token[2] or 1)
        pos = token.end()
    return mass if pos == len(formula) and mass else None


def _entry(row, structure):
    """Use accession and full structure identity. Never resolve a name to a key."""
    acc = row.get("id", "").upper()
    name = row.get("name", "")
    if row.get("ambiguous") or not ACCESSION.fullmatch(acc) or not name:
        return "accession"
    try:
        mass = float(row.get("mass", "").replace(",", "."))
    except ValueError:
        return "mass"
    if not math.isfinite(mass) or mass <= 0:
        return "mass"
    key = row.get("key", "").upper().removeprefix("INCHIKEY=")
    formula = row.get("formula", "").replace(" ", "")
    smiles = row.get("smiles", "")
    if len(formula) > 256:
        return "formula"
    if smiles:
        data = structure(smiles)
        if not data:
            return "structure"
        full_key, composition, exact = data
        if key and key != full_key:
            return "identity"
        if formula and formula != composition:
            return "formula"
        key, formula = full_key, composition
    if not KEY.fullmatch(key):
        return "identity"
    if not smiles:
        exact = _formula_mass(formula)
        if not exact:
            return "formula"
    if abs(mass - exact) > max(MASS_ROUNDING, exact * MASS_PPM / 1e6):
        return "mass"
    locations = row.get("locations", [])
    if isinstance(locations, str):
        locations = re.split("[,;|]", locations)
    fluids = {}
    for location in locations:
        if text := _text(location):
            fluids.setdefault(text.casefold(), text[:128])
    evidence = row.get("evidence") or row.get("status", "")
    return (
        mass,
        acc,
        key,
        name[:240],
        formula,
        smiles,
        json.dumps(list(fluids.values())[:128], ensure_ascii=False),
        evidence[:240],
    )


def build(source: Path, destination: Path, progress=None):
    """Build a fresh SQLite file. The catalog publishes it only after success."""
    source, destination = Path(source), Path(destination)
    size = source.stat().st_size
    if not 0 < size <= MAX_BYTES or source.resolve() == destination.resolve():
        raise ValueError(
            "Choose a nonempty HMDB file up to 8 GiB and a separate index."
        )
    if destination.is_symlink() or destination.exists() and destination.stat().st_size:
        raise ValueError("Use a fresh destination for the HMDB index.")
    created = not destination.exists()
    if created:
        destination.touch(exist_ok=False)
    reasons = Counter()
    count = locations = 0
    structure = lru_cache(maxsize=2048)(_structure)
    try:
        with (
            _source(source) as (handle, total, kind),
            closing(sqlite3.connect(destination)) as db,
            db,
        ):
            # Include schema creation in the rollback for cancelled jobs.
            db.execute("BEGIN")
            db.execute(f"PRAGMA user_version={VERSION}")
            db.execute("""CREATE TABLE metabolites (
                mass REAL, id TEXT PRIMARY KEY, key TEXT, name TEXT, formula TEXT,
                smiles TEXT, locations TEXT, evidence TEXT
            )""")
            rows = _xml(handle) if kind.startswith("XML") else _table(handle)
            for index, row in enumerate(rows):
                if index >= MAX_RECORDS:
                    raise ValueError("HMDB input exceeds the record limit.")
                if progress and index % 250 == 0:
                    progress(
                        int(90 * handle.tell() / total),
                        f"Reading HMDB · {index:,} records",
                    )
                item = _entry(row, structure)
                if isinstance(item, str):
                    reasons[item] += 1
                    continue
                result = db.execute(
                    "INSERT OR IGNORE INTO metabolites VALUES(?,?,?,?,?,?,?,?)", item
                )
                if not result.rowcount:
                    reasons["duplicate"] += 1
                    continue
                count += 1
                locations += item[6] != "[]"
            if not count:
                raise ValueError(
                    "No compatible HMDB metabolites. Check accessions, masses and structure identities."
                )
            if progress:
                progress(91, f"Indexing {count:,} HMDB records")
            db.execute("CREATE INDEX metabolites_mass ON metabolites(mass)")
            db.execute("CREATE INDEX metabolites_key ON metabolites(key)")
            distinct = db.execute(
                "SELECT COUNT(DISTINCT key) FROM metabolites"
            ).fetchone()[0]
            if progress:
                progress(
                    100, f"HMDB ready · {count:,} metabolites · {distinct:,} structures"
                )
        return dict(
            version=VERSION,
            count=count,
            structures=distinct,
            skipped=sum(reasons.values()),
            reasons=dict(reasons),
            locations=locations,
            format=kind,
        )
    except BaseException as exc:
        if created:
            destination.unlink(missing_ok=True)
        if isinstance(
            exc,
            (
                DefusedXmlException,
                ElementTree.ParseError,
                UnicodeError,
                csv.Error,
                BadZipFile,
                zlib.error,
            ),
        ):
            raise ValueError(
                "Cannot read the HMDB XML, ZIP or delimited table."
            ) from exc
        raise
    finally:
        structure.cache_clear()


def _records(rows):
    """Convert query results without mistaking multiple accessions for new identities."""
    output = []
    for mass, acc, key, name, formula, smiles, locations, evidence in rows:
        if len(output) >= MAX_MATCHES:
            raise ValueError(
                "Too many HMDB candidates in this window. Reduce the ppm tolerance."
            )
        output.append(
            dict(
                source="HMDB",
                id=acc,
                accession=acc,
                key=key,
                name=name,
                mass=mass,
                formula=formula,
                smiles=smiles,
                locations=json.loads(locations),
                evidence=evidence,
                aliases=[],
                roles=[],
                parents=[],
                kegg="",
            )
        )
    return output


def matches(db: sqlite3.Connection, lo: float, hi: float):
    """Search the closed interval of reported neutral monoisotopic masses."""
    return _records(
        db.execute(
            "SELECT * FROM metabolites WHERE mass BETWEEN ? AND ? ORDER BY mass,id LIMIT ?",
            (lo, hi, MAX_MATCHES + 1),
        )
    )


def lookup_key(db: sqlite3.Connection, key):
    """Cross-reference complete InChIKeys, preserving distinct accessions."""
    key = _text(key).upper()
    if not KEY.fullmatch(key):
        return []
    return _records(
        db.execute(
            "SELECT * FROM metabolites WHERE key=? ORDER BY id LIMIT ?",
            (key, MAX_MATCHES + 1),
        )
    )
