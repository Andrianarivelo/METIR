"""Local revision store. One manifest per edit, shared immutable data blocks."""

from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import secrets
import sqlite3
import zlib


class Library:
    """Atomic saves with conflict detection across multiple desktop windows.

    The browser submits changed top-level fields, with feature rows in smaller
    blocks. Each revision references a complete set, so restoring one never
    requires replaying all prior edits. A project ID is never a filesystem path.
    """

    def __init__(self, path=None):
        self.path = path or Path.home() / ".metir" / "studies.sqlite3"

    def request(self, action, data):
        """Open connections per request. No database is created on server startup."""
        self.path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=15)) as db, db:
            db.row_factory = sqlite3.Row
            db.executescript("""
                CREATE TABLE IF NOT EXISTS blocks (
                    digest TEXT PRIMARY KEY, payload BLOB NOT NULL
                );
                CREATE TABLE IF NOT EXISTS revisions (
                    id TEXT NOT NULL, revision INTEGER NOT NULL,
                    title TEXT NOT NULL, stamp TEXT NOT NULL,
                    label TEXT NOT NULL, manifest TEXT NOT NULL,
                    PRIMARY KEY(id,revision)
                );
            """)
            if action == "save":
                return self._save(db, data)
            if action == "open":
                return self._open(db, data)
            fields = "id,revision,title,stamp,label"
            if action == "history":
                rows = db.execute(
                    f"SELECT {fields} FROM revisions WHERE id=? ORDER BY revision DESC",
                    (data["id"],),
                )
            elif action == "list":
                rows = db.execute(
                    f"SELECT {fields} FROM revisions JOIN "
                    "(SELECT id,MAX(revision) AS revision FROM revisions GROUP BY id) "
                    "USING(id, revision) ORDER BY stamp DESC"
                )
            else:
                raise ValueError("Unknown library action.")
            return [dict(row) for row in rows]

    @staticmethod
    def _save(db, data):
        """Reject stale writers instead of silently clobbering another window."""
        db.execute("BEGIN IMMEDIATE")
        key = data.get("id") or secrets.token_hex(16)
        previous = db.execute(
            "SELECT revision,manifest FROM revisions WHERE id=? "
            "ORDER BY revision DESC LIMIT 1",
            (key,),
        ).fetchone()
        revision = previous["revision"] if previous else 0
        if data.get("revision") != revision or (data.get("id") and not previous):
            raise ValueError(
                "Study changed in another window. Save a copy or reopen it."
            )
        manifest = json.loads(previous["manifest"]) if previous else {}
        for field, part in data["changes"].items():
            if part is None:
                manifest.pop(field, None)
                continue
            if not isinstance(part, str):
                raise ValueError("Invalid study block.")
            raw = part.encode("utf-8")
            digest = sha256(raw).hexdigest()
            if not db.execute(
                "SELECT 1 FROM blocks WHERE digest=?", (digest,)
            ).fetchone():
                json.loads(raw)  # Reject corrupt data before committing a revision.
                db.execute(
                    "INSERT INTO blocks VALUES (?,?)", (digest, zlib.compress(raw, 2))
                )
            manifest[field] = digest
        if not {"title", "version", "samples", "files"} <= manifest.keys():
            raise ValueError("Incomplete project snapshot.")
        db.execute(
            "INSERT INTO revisions VALUES (?,?,?,?,?,?)",
            (
                key,
                revision + 1,
                data["title"][:150],
                datetime.now(timezone.utc).isoformat(),
                data["label"][:250],
                json.dumps(manifest),
            ),
        )
        return dict(id=key, revision=revision + 1)

    @staticmethod
    def _open(db, data):
        """Reassemble ordered feature blocks without trusting a client path."""
        row = db.execute(
            "SELECT manifest FROM revisions WHERE id=? AND revision=?",
            (data["id"], data["revision"]),
        ).fetchone()
        if not row:
            raise ValueError("Revision not found.")
        project = {"features": {}}
        for field, digest in json.loads(row["manifest"]).items():
            block = db.execute(
                "SELECT payload FROM blocks WHERE digest=?", (digest,)
            ).fetchone()
            payload = zlib.decompress(block[0])
            if sha256(payload).hexdigest() != digest:
                raise ValueError("Damaged study revision.")
            value = json.loads(payload)
            if field.startswith("features/"):
                project["features"].update(value)
            else:
                project[field] = value
        return project
