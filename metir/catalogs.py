"""Desktop-only reference indexes. No study material is sent to a provider.

An upload or public download is streamed into private temporary storage.
An existing index stays readable until its complete replacement is validated.
Only server-side code holds the directory. Requests never specify a file path.
"""

from contextlib import contextmanager, ExitStack, closing
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import secrets
import sqlite3
import tempfile
import threading
import urllib.request

GNPS_URL = "https://library.gnps2.org/api/libraries/GNPS-LIBRARY/mgf"
# HMDB 5.0, Wishart et al. CC BY-NC 4.0. The Drive copy is unmodified.
# Never accept arbitrary URLs from a project. Require the exact distributed
# ZIP before parsing, including when using the publisher as a fallback.
HMDB_URLS = (
    "https://drive.usercontent.google.com/download?id=1RrMoKSoFlaLu7gEA4mBYgO9gEqTlbL1_&export=download&confirm=t",
    "https://hmdb.ca/system/downloads/current/hmdb_metabolites.zip",
)
HMDB_SIZE = 953913010
HMDB_SHA256 = "260ffcfa1e284de1390866aaaf5694b13a6dd68f7b77a6587669c6fffb59340b"
USER_AGENT = (
    "METIR/0.5.0 (desktop mass spectrometry; https://github.com/Andrianarivelo/METIR)"
)
SOURCES = ("gnps", "hmdb")
MAX_BYTES = 8 * 1024**3
CHUNK = 512 * 1024


def _copy(source, file, size, progress=None, label="GNPS"):
    """Stream a single bounded input and fingerprint the exact imported bytes."""
    if size is not None and not 0 < size <= MAX_BYTES:
        raise ValueError("Choose a nonempty library up to 8 GiB.")
    digest = sha256()
    received = 0
    with file.open("xb") as stream:
        while size is None or received < size:
            data = source.read(CHUNK if size is None else min(CHUNK, size - received))
            if not data:
                break
            received += len(data)
            if received > MAX_BYTES:
                raise ValueError("This library exceeds 8 GiB.")
            digest.update(data)
            stream.write(data)
            if progress:
                progress(
                    1 + 29 * received / (size or MAX_BYTES),
                    f"Downloading {label} · {received / 2**20:.1f} MiB",
                )
    if not received or (size is not None and received != size):
        raise ValueError("Incomplete library transfer. Try the download again.")
    return digest.hexdigest()


def _download_hmdb(path, progress):
    """Reject sign-in pages, rate limits, truncated archives and changed releases."""
    for i, url in enumerate(HMDB_URLS):
        if progress:
            progress(
                1,
                "Connecting to HMDB via Google Drive"
                if not i
                else "Trying the HMDB publisher",
            )
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=45) as response:
                size = response.headers.get("Content-Length")
                if "html" in response.headers.get("Content-Type", "").lower() or (
                    size and int(size) != HMDB_SIZE
                ):
                    raise ValueError("Unexpected HMDB response.")
                digest = _copy(response, path, HMDB_SIZE, progress, "HMDB")
                if digest != HMDB_SHA256 or response.read(1):
                    raise ValueError("HMDB archive failed integrity check.")
                return digest
        except InterruptedError:
            raise
        except (OSError, ValueError):
            path.unlink(missing_ok=True)
    raise ValueError(
        "Could not verify the HMDB 5.0 download. Check link access or index the All Metabolites ZIP in Settings."
    )


class Catalog:
    """Share local SQLite indexes across studies, isolated by the study library root."""

    def __init__(self, path):
        self.root = Path(path) / "match-libraries"
        self._lock = threading.Lock()
        self._building = threading.Lock()
        self._uploads = {}

    def _folder(self):
        self.root.mkdir(parents=True, mode=0o700, exist_ok=True)
        return tempfile.TemporaryDirectory(prefix="incoming-", dir=self.root)

    def upload(self, stream, length):
        """Hand off an upload to a cancellable index job using a short-lived token."""
        temp = self._folder()
        try:
            fingerprint = _copy(stream, Path(temp.name) / "source", length)
            token = secrets.token_hex(24)
            with self._lock:
                self._uploads[token] = (temp, fingerprint)
            timer = threading.Timer(600, self._expire, args=(token,))
            timer.daemon = True
            timer.start()
            return dict(token=token)
        except Exception:
            temp.cleanup()
            raise

    def _expire(self, token):
        with self._lock:
            upload = self._uploads.pop(token, None)
        if upload:
            upload[0].cleanup()

    def install(self, settings, progress=None):
        """Publish only a fully built index. An interrupted install leaves the old one."""
        kind = settings["source"]
        if kind not in SOURCES:
            raise ValueError("Select HMDB or GNPS.")
        if not self._building.acquire(blocking=False):
            raise ValueError("Another library is being indexed. Wait for it to finish.")
        try:
            if settings.get("download") is True:
                if settings.get("missingOnly") and kind in (installed := self.status()):
                    return installed[kind]
                tmp = self._folder()
                fingerprint = None
            else:
                with self._lock:
                    upload = self._uploads.pop(settings.get("token"), None)
                if not upload:
                    raise ValueError(
                        "Choose the reference file again. This upload expired."
                    )
                tmp, fingerprint = upload
            with tmp as folder:
                source = Path(folder) / "source"
                output = Path(folder) / "index.sqlite3"
                if not fingerprint and kind == "hmdb":
                    fingerprint = _download_hmdb(source, progress)
                    label = "HMDB 5.0 · hmdb_metabolites.zip"
                elif not fingerprint:
                    req = urllib.request.Request(
                        GNPS_URL, headers={"User-Agent": USER_AGENT}
                    )
                    with urllib.request.urlopen(req, timeout=45) as response:
                        size = response.headers.get("Content-Length")
                        fingerprint = _copy(
                            response, source, int(size) if size else None, progress
                        )
                    label = "GNPS-LIBRARY"
                else:
                    label = Path(str(settings.get("filename") or kind)).name[:180]
                if kind == "gnps":
                    from .gnps import build
                else:
                    from .hmdb import build

                def tick(percent, message):
                    if progress:
                        progress(30 + 0.68 * percent, message)

                tick(0, f"Indexing {kind.upper()}")
                info = build(source, output, tick)
                if not info.get("count"):
                    raise ValueError(
                        "No compatible reference entries. The old index is unchanged."
                    )
                info.update(
                    filename=label,
                    sha256=fingerprint,
                    installed=datetime.now(timezone.utc).isoformat(),
                )
                with closing(sqlite3.connect(output)) as db, db:
                    db.execute("CREATE TABLE metir_source (manifest TEXT NOT NULL)")
                    db.execute(
                        "INSERT INTO metir_source VALUES (?)",
                        (json.dumps(info, allow_nan=False),),
                    )
                tick(100, "Saving the validated local library")
                with self._lock:
                    # Windows may lock the old SQLite file for the duration
                    # of an active scan. Leave the published library intact.
                    try:
                        output.replace(self.root / (kind + ".sqlite3"))
                    except PermissionError as exc:
                        raise ValueError(
                            f"Cannot save the {kind.upper()} library. The current index is unchanged. "
                            "Wait for active scans to finish and try again. "
                            "If this persists, check write access to the library folder."
                        ) from exc
                return info
        finally:
            self._building.release()

    def ensure(self, settings, progress=None):
        """One-time setup on the first real scan. Offline use stays possible."""
        installed = self.status()
        missing = [
            kind
            for kind in SOURCES
            if settings.get(kind, True) and kind not in installed
        ]
        warnings = []
        for i, kind in enumerate(missing):

            def tick(percent, message):
                if progress:
                    progress((100 * i + percent) / len(missing), message)

            try:
                self.install(dict(source=kind, download=True, missingOnly=True), tick)
            except InterruptedError:
                raise
            except (OSError, ValueError, sqlite3.Error) as error:
                warnings.append(f"{kind.upper()} unavailable. {error}")
        return warnings

    @contextmanager
    def open(self, settings):
        """Use a consistent read-only snapshot for an entire scan."""
        with ExitStack() as stack:
            active = {}
            with self._lock:
                for kind in SOURCES:
                    path = self.root / (kind + ".sqlite3")
                    if path.is_file() and settings.get(kind, True):
                        db = stack.enter_context(
                            closing(
                                sqlite3.connect(
                                    path.resolve().as_uri() + "?mode=ro", uri=True
                                )
                            )
                        )
                        # Reuse a single read snapshot for the thousands of
                        # narrow mass windows, avoiding a file lock per query.
                        db.execute("PRAGMA cache_size=-32768")
                        db.execute("BEGIN")
                        info = json.loads(
                            db.execute("SELECT manifest FROM metir_source").fetchone()[
                                0
                            ]
                        )
                        active[kind] = (db, info)
            yield active

    def status(self):
        with self.open({}) as active:
            return {key: meta for key, (_, meta) in active.items()}
