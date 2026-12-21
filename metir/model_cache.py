"""Bounded local cache of model outputs. Never store study IDs or query spectra."""

from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3

# Increment for any change to worker output semantics. Model version, polarity,
# model options, complete candidate set and measured scan are already hashed.
SCHEMA = 1
MAX_BYTES = 192 * 1024**2
MAX_ITEM = 4 * 1024**2


class ModelCache:
    """Share expensive successful predictions across local desktop sessions."""

    def __init__(self, directory):
        self.path = Path(directory) / f"predictions-v{SCHEMA}.sqlite3"

    def read(self, keys):
        """Fetch only matching requests. A failure is an ordinary cache miss."""
        out = {}
        if not keys or not self.path.is_file():
            return out
        try:
            with closing(sqlite3.connect(self.path, timeout=0.25)) as db:
                db.execute("BEGIN")
                for key, digest in keys.items():
                    row = db.execute(
                        "SELECT payload, checksum FROM predictions WHERE digest=?",
                        (digest,),
                    ).fetchone()
                    if not row:
                        continue
                    payload, checksum = row
                    if (
                        len(payload) > MAX_ITEM
                        or sha256(digest + payload).digest() != checksum
                    ):
                        continue
                    values = json.loads(payload)
                    if isinstance(values, list) and all(
                        isinstance(v, dict) for v in values
                    ):
                        out[key] = values
        except (OSError, sqlite3.Error, ValueError, TypeError):
            pass
        return out

    def write(self, records):
        """Write one transaction per completed batch and evict oldest rows first."""
        try:
            self.path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
            with closing(sqlite3.connect(self.path, timeout=0.5)) as db, db:
                db.execute(
                    "CREATE TABLE IF NOT EXISTS predictions (digest BLOB UNIQUE, "
                    "payload BLOB, checksum BLOB)"
                )
                for digest, results in records:
                    payload = json.dumps(
                        results, allow_nan=False, separators=(",", ":")
                    ).encode()
                    if len(payload) <= MAX_ITEM:
                        db.execute(
                            "INSERT OR REPLACE INTO predictions VALUES (?, ?, ?)",
                            (digest, payload, sha256(digest + payload).digest()),
                        )
                used = db.execute(
                    "SELECT COALESCE(SUM(length(payload)+128),0) FROM predictions"
                ).fetchone()[0]
                if used > MAX_BYTES:
                    # Free a quarter of the cache so subsequent writes reuse pages.
                    for rowid, size in db.execute(
                        "SELECT rowid, length(payload)+128 FROM predictions ORDER BY rowid"
                    ):
                        used -= size
                        if used <= MAX_BYTES * 0.75:
                            db.execute(
                                "DELETE FROM predictions WHERE rowid<=?", (rowid,)
                            )
                            break
        except (OSError, sqlite3.Error, TypeError, ValueError):
            # A read-only folder or a busy cache must not invalidate inference.
            pass
