"""Extended public MS² library for Open-world odds.

GNPS2 redistributes measured reference spectra from many laboratories. This
module fetches a fixed list of those collections, applies the same record
checks as the GNPS importer and keeps only the fragments that the comparison
uses. Predicted, propagated and pattern-derived collections are not listed.

Every collection keeps its own licence and citation. METIR neither bundles nor
redistributes the spectra. No study data is involved.
"""

from contextlib import closing
from errno import ENOSPC
from functools import lru_cache
from hashlib import sha256
from http.client import HTTPException
from pathlib import Path
import re
import sqlite3
import ssl
import urllib.error
import urllib.request

import numpy as np

from . import gnps, open_world

VERSION = 1
URL = "https://library.gnps2.org/api/libraries/{}/mgf"
# Collection and approximate download in MB, December 2026. Largest first.
COLLECTIONS = {
    "MSNLIB-POSITIVE": 709,
    "BMDMS-NP": 490,
    "MSNLIB-NEGATIVE": 438,
    "MASSBANK": 159,
    "GNPS-NIH-SMALLMOLECULEPHARMACOLOGICALLYACTIVE": 100,
    "BERKELEY-LAB": 86,
    "GNPS-NIH-NATURALPRODUCTSLIBRARY_ROUND2_POSITIVE": 81,
    "MCE-DRUG": 72,
    "GNPS-NIH-NATURALPRODUCTSLIBRARY": 33,
    "WFSR-LIBRARY": 27,
    "BIRMINGHAM-UHPLC-MS-POS": 23,
    "BIRMINGHAM-UHPLC-MS-NEG": 21,
    "GNPS-SELLECKCHEM-FDA-PART2": 19,
    "GNPS-NUTRI-METAB-FEM-POS": 17,
    "GNPS-NUTRI-METAB-FEM-NEG": 13,
    "GNPS-NIH-NATURALPRODUCTSLIBRARY_ROUND2_NEGATIVE": 9,
    "GNPS-MSMLS": 9,
    "GNPS-LIPID-MAPS-STANDARDS-SPECTRA-DB": 6,
    "MASSBANKEU": 4,
    "PSU-MSMLS": 2,
    "GNPS-EMBL-MCF": 2,
    "SUMNER": 2,
}
SIZE = sum(COLLECTIONS.values()) * 1_000_000
TRIES = 3
BATCH = 5000
TAGS = gnps.TAGS | {"ANALYZER", "SOURCE_INSTRUMENT"}
# Unit-mass fragments cannot be compared within 0.01 Da.
LOW_RESOLUTION = re.compile(
    r"(^|[-_ ])(ion ?trap|q?it|qqq|tq|qtrap|quadrupole|triple quad.*)$", re.I
)
# Ion forms, collision energies, accessions, vendor codes with their formula and
# keys inside names. Brackets also close real names, so an ion form needs its M.
NOISE = re.compile(
    r"\s*\[\d?(?-i:M)(?![a-z])[^\]]*\]\d*[+-]\s*$|\s*CollisionEnergy:\s*\d*$|_CE ?\d+$"
    r"|\s+-\s+[\d.]+ ?eV$|^Massbank(EU)?:\S*\s+|\|[A-Z]{14}-[A-Z]{10}-[A-Z]\b.*$"
    r"|^(MLS|NCGC|SMR)\d+-\d+(!|_(?:C\d+H\d+[A-Za-z0-9]*_)?)",
    re.I,
)


class Untrusted(ValueError):
    """The provider could not prove its identity. Another try will not help."""


def tidy(name):
    """The compound part of a deposited name, or nothing."""
    while True:
        text = NOISE.sub("", name).strip().strip('"').strip()
        if text == name:
            return text
        name = text


class _Writer:
    """Clean spectra in batches and store each structure once per polarity."""

    def __init__(self, db):
        self.db = db
        self.rows = []
        self.count = self.positive = self.repeated = self.empty = 0

    def state(self):
        return {k: getattr(self, k) for k in ("count", "positive", "repeated", "empty")}

    def restore(self, state):
        self.rows.clear()
        self.__dict__.update(state)

    def add(self, entry, origin):
        self.rows.append((entry, origin))
        if len(self.rows) >= BATCH:
            self.flush()

    def flush(self):
        if not self.rows:
            return
        n = len(self.rows)
        blobs = [entry[11] for entry, _ in self.rows]
        size = np.array([len(b) // 16 for b in blobs])
        peaks = np.frombuffer(b"".join(blobs), "<f8").reshape(-1, 2)
        precursor = np.array([entry[10] for entry, _ in self.rows])
        owner = np.repeat(np.arange(n), size)
        owner, mz, weight = open_world.focus(
            *open_world.clean(owner, peaks[:, 0], peaks[:, 1], precursor)
        )
        ends = np.searchsorted(owner, np.arange(n + 1))
        packed = np.stack([mz, weight], 1).astype("<f8")
        for i, (entry, origin) in enumerate(self.rows):
            if ends[i] == ends[i + 1]:
                self.empty += 1
                continue
            accession, mode, adduct, mass, key, name, formula, smiles, family = entry[
                :9
            ]
            stored = self.db.execute(
                "INSERT OR IGNORE INTO spectra VALUES(?,?,?,?,?,?,?)",
                (
                    accession,
                    mode,
                    adduct,
                    key,
                    entry[10],
                    origin,
                    packed[ends[i] : ends[i + 1]].tobytes(),
                ),
            )
            if not stored.rowcount:
                self.repeated += 1
                continue
            self.count += 1
            self.positive += mode == "POS"
            self.db.execute(
                "INSERT OR IGNORE INTO structures VALUES(?,?,?,?,?,?,?,?)",
                (
                    key,
                    mode,
                    accession,
                    mass,
                    tidy(name) or key,
                    formula,
                    smiles,
                    family,
                ),
            )
        self.rows.clear()


def _coarse(headers, peaks):
    """Unit-mass spectra would count against the true structure."""
    device = headers.get("ANALYZER") or headers.get("SOURCE_INSTRUMENT", "")
    if LOW_RESOLUTION.search(device.strip()):
        return True
    # Some records name an accurate instrument but list 77.1, 105.0 and so on.
    return len(peaks) > 1 and all(abs(10 * mz - round(10 * mz)) < 1e-4 for mz, _ in peaks)


def build(sources, destination, progress=None, missing=None):
    """Index (collection, MGF path) pairs into a fresh SQLite file.

    `sources` may be a generator that downloads one file at a time. `progress`
    takes a fraction of the current file and a message. With a `missing` list, a
    malformed collection is left out and named there instead of stopping the rest.
    """
    if isinstance(sources, (str, Path)):
        sources = [("Local MGF", sources)]
    reasons, included = {}, {}
    structure = lru_cache(maxsize=65_536)(gnps._structure)

    def read(origin, path):
        size = max(1, path.stat().st_size)
        with path.open("rb") as handle:
            for i, (headers, peaks) in enumerate(gnps._blocks(handle, TAGS)):
                if progress and i % 500 == 0:
                    progress(handle.tell() / size, f"Reading {origin} · {i:,} records")
                if _coarse(headers, peaks):
                    row = "resolution"
                else:
                    row = gnps._entry(headers, peaks, structure)
                if isinstance(row, str):
                    reasons[row] = reasons.get(row, 0) + 1
                else:
                    writer.add(row, origin)
        writer.flush()

    try:
        with closing(sqlite3.connect(destination)) as db, db:
            db.execute(f"PRAGMA user_version={VERSION}")
            db.execute("""CREATE TABLE spectra (
                id TEXT PRIMARY KEY, mode TEXT, adduct TEXT, key TEXT,
                precursor REAL, origin TEXT, peaks BLOB
            )""")
            db.execute("""CREATE TABLE structures (
                key TEXT, mode TEXT, id TEXT, mass REAL, name TEXT, formula TEXT,
                smiles TEXT, family TEXT, PRIMARY KEY (key, mode)
            )""")
            writer = _Writer(db)
            for origin, path in sources:
                before, counted = writer.state(), dict(reasons)
                db.execute("SAVEPOINT collection")
                try:
                    read(origin, Path(path))
                except ValueError:
                    if missing is None:
                        raise
                    db.execute("ROLLBACK TO collection")
                    writer.restore(before)
                    reasons.clear()
                    reasons.update(counted)
                    missing.append(origin)
                else:
                    included[origin] = writer.count - before["count"]
                db.execute("RELEASE collection")
            if not writer.count:
                raise ValueError(
                    "No compatible MS² records. Check structures, adducts and precursors."
                )
            for reason in ("repeated", "empty"):
                if value := getattr(writer, reason):
                    reasons[reason] = value
            db.execute("CREATE INDEX structures_mass ON structures(mode,mass)")
            db.execute("CREATE INDEX spectra_structure ON spectra(key,mode)")
            structures = db.execute(
                "SELECT COUNT(DISTINCT key) FROM structures"
            ).fetchone()[0]
        return dict(
            version=VERSION,
            count=writer.count,
            skipped=sum(reasons.values()),
            structures=structures,
            positive=writer.positive,
            negative=writer.count - writer.positive,
            reasons=reasons,
            collections=included,
        )
    finally:
        structure.cache_clear()


def _complete(path):
    """Refuse an error page or a cut transfer, whatever the server called it."""
    with path.open("rb") as handle:
        start = handle.read(65_536)
        handle.seek(max(0, path.stat().st_size - 4096))
        end = handle.read().strip()
    if b"BEGIN IONS" not in start.upper() or not end.upper().endswith(b"END IONS"):
        raise ValueError("Unexpected GNPS2 response.")


def fetch(folder, destination, copy, agent, progress=None, required=()):
    """Download the collections one after another and index them.

    A collection that stays unavailable is named in the result. The others are
    still useful, and a later update can complete the library. Collections in
    `required` are installed already. Losing one of them stops the update.
    """
    prints, missing = {}, []
    total = sum(COLLECTIONS.values())
    done = size = 0
    answered = False

    def tick(part, message):
        if progress:
            progress(95 * part / total, message)

    def check():
        if lost := [name for name in missing if name in required]:
            raise ValueError(
                f"GNPS2 did not deliver {', '.join(lost)}. The installed library was kept. Try again later."
            )
        # Without any reply the other collections would only cost more waiting.
        if not (prints or answered) and len(missing) >= min(3, len(COLLECTIONS)):
            raise ValueError(
                "GNPS2 could not be reached. Check the internet connection. Nothing was changed."
            )

    def download(name, path):
        nonlocal answered
        request = urllib.request.Request(URL.format(name), headers={"User-Agent": agent})
        try:
            response = urllib.request.urlopen(request, timeout=60)
        except urllib.error.HTTPError:
            answered = True
            raise
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, ssl.SSLCertVerificationError):
                raise Untrusted(
                    "The connection to GNPS2 could not be verified. A company network or "
                    "missing certificates can cause this. Nothing was changed."
                ) from exc
            raise
        with response:
            length = response.headers.get("Content-Length")
            digest = copy(
                response,
                path,
                int(length) if length else None,
                # The copy reports 1 to 30 for its own share of a job.
                lambda value, _: tick(
                    done + size * (value - 1) / 58, f"Downloading {name} · {size} MB"
                ),
            )
        _complete(path)
        return digest

    def files():
        nonlocal done, size
        for name, size in COLLECTIONS.items():
            path = Path(folder) / "collection.mgf"
            for _ in range(TRIES):
                # Every attempt reports, so a silent server cannot block Cancel.
                tick(done, f"Connecting to GNPS2 · {name}")
                try:
                    prints[name] = download(name, path)
                    break
                except (InterruptedError, Untrusted):
                    raise
                except (OSError, ValueError, HTTPException) as exc:
                    path.unlink(missing_ok=True)
                    if getattr(exc, "errno", None) == ENOSPC:
                        raise ValueError(
                            "The disk is full. Free about 2 GB and try again."
                        ) from exc
            else:
                missing.append(name)
                check()
            if path.exists():
                yield name, path
                path.unlink()
                check()
            done += size
        if len(missing) == len(COLLECTIONS):
            raise ValueError(
                "GNPS2 delivered no collection. Nothing was changed. Try again later."
            )

    info = build(
        files(),
        destination,
        lambda part, message: tick(done + size * (1 + part) / 2, message),
        missing,
    )
    info["missing"] = missing
    text = "\n".join(
        f"{name} {digest}" for name, digest in sorted(prints.items()) if name not in missing
    )
    return info, sha256(text.encode()).hexdigest()


def matches(db, lo, hi, mode):
    """Structures measured in this polarity, within neutral mass bounds."""
    for key, accession, mass, name, formula, smiles, family in db.execute(
        """SELECT key, id, mass, name, formula, smiles, family FROM structures
           WHERE mode=? AND mass BETWEEN ? AND ? ORDER BY mass, key""",
        (mode, lo, hi),
    ):
        yield dict(
            source="GNPS2",
            id=accession,
            accession=accession,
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
