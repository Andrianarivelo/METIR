"""Desktop-only reference indexes. No study material is sent to a provider.

An upload or public download is streamed into private temporary storage.
An existing index stays readable until its complete replacement is validated.
Only server-side code holds the directory. Requests never specify a file path.
"""

from contextlib import contextmanager, ExitStack, closing
from dataclasses import dataclass
from datetime import datetime, timezone
import gzip
from hashlib import sha256
from http.client import HTTPException
import json
from pathlib import Path
import secrets
import sqlite3
import tempfile
import threading
import urllib.request

from . import bundled, certificates


def drive_url(file_id):
    """Only METIR's versioned public file IDs are used for anonymous downloads."""
    return f"https://drive.usercontent.google.com/download?id={file_id}&export=download&confirm=t"


GNPS_URL = "https://library.gnps2.org/api/libraries/GNPS-LIBRARY/mgf"
GNPS_BACKUP = drive_url("18mVC-uX2MJZ2MnbzYKsAT6DVR_8f4p9C")
GNPS_SIZE = 334856351
GNPS_SHA256 = "772a54570642f7eb0ad897609d9e05b71a852843000662b49f7cb7ab655b97dc"
# HMDB 5.0, Wishart et al. CC BY-NC 4.0. The Drive copy is unmodified.
# Never accept arbitrary URLs from a project. Require the exact distributed
# ZIP before parsing, including when using the publisher as a fallback.
HMDB_URLS = (
    drive_url("1RrMoKSoFlaLu7gEA4mBYgO9gEqTlbL1_"),
    "https://hmdb.ca/system/downloads/current/hmdb_metabolites.zip",
)
HMDB_SIZE = 953913010
HMDB_SHA256 = "260ffcfa1e284de1390866aaaf5694b13a6dd68f7b77a6587669c6fffb59340b"
USER_AGENT = (
    "METIR/0.7.0 (desktop mass spectrometry; https://github.com/Andrianarivelo/METIR)"
)
# Publisher releases only. METLIN and experimental HMDB spectra are
# user-supplied. Keep each MS-DIAL polarity in a separate replaceable index.
ATLAS = (
    "https://zenodo.org/api/records/10953284/files/MSDIAL-TandemMassSpectralAtlas-VS69-"
)
PUBLIC = {
    "lipidmaps": (
        "https://lipidmaps.org/download/files/LMSD_sdf.zip",
        22256716,
        "71c9df7ab28143129ef12324fe4d0b9db86b002e2ca4f393ee8364fb541d57fd",
        "LIPID MAPS · LMSD SDF",
    ),
    "msdial_pos": (
        ATLAS + "Pos.msp/content",
        277248272,
        "4a40c65bda471affb794e13a10961ab83b4fac6949fb4aa30ad5e419e46daa9e",
        "MS-DIAL · VS69 POS",
    ),
    "msdial_neg": (
        ATLAS + "Neg.msp/content",
        418295847,
        "8f5bc0feeb4384b6e01c3a5b12ca66c34ae8fbb968f11a23d7ae69f6128d6e66",
        "MS-DIAL · VS69 NEG",
    ),
}
SOURCES = ("gnps", "extended", "hmdb", "metlin", "hmdb_ms", *PUBLIC)
# Assembled on this computer from many collections. Never fetched unasked.
ASSEMBLED = ("extended",)
TITLES = dict(extended="Extended MS²", hmdb_ms="HMDB MS²", lipidmaps="LIPID MAPS")
MAX_BYTES = 8 * 1024**3
CHUNK = 512 * 1024


@dataclass(frozen=True)
class IndexRelease:
    """Verify both representations before SQLite sees the downloaded file."""

    url: str
    size: int
    digest: str
    unpacked_size: int
    unpacked_digest: str
    version: int


# Snapshots of the same XML/MGF sources as the manual importers. No accounts,
# credentials, project filenames or mutable remote manifests are needed.
INDEXES = {
    "hmdb": IndexRelease(
        drive_url("1ss3U-lT5ltCUoDAVUk53EuJP9vHqfuVl"),
        14653014,
        "b00329b3fec3ce61758478199bbe97174ba567148095bc3725d6d9283690d5f1",
        63856640,
        "57352f328f0f52c8645f03f61e726bf0d54c00684a9b4f1825b3ccf92ab71b42",
        2,
    ),
    "gnps": IndexRelease(
        drive_url("1Z4tSw1tzAHwaNI5Gj_i3-NZMNCD5SOLk"),
        25374870,
        "787fb26e8955acb1ba26a2b564de8925ca4b03cb756fa7c1c8276a53e2b0d9f5",
        58667008,
        "d132cfaaf7dd2529c676f36d2cbf3dbcbd4883875936113c4cf0624d76c442b0",
        2,
    ),
}


# Public, attributed indexes built by tools/build_lipid_mirrors.py.
# Mirrors must never implicitly enable an additional source.
LIPID_INDEXES = {
    "msdial_pos": IndexRelease(
        drive_url("1AbiEVddEUF5Q7mErpo2eSkAg4gnskrh2"),
        24748387,
        "3edca44fdd225cd2fd09420174d7549b0f4a40627ee6446f842467323a303037",
        105758720,
        "e5996d299e20ea8b089629890b8b234a47f22c982f3851b38582813ae1290f19",
        1,
    ),
    "msdial_neg": IndexRelease(
        drive_url("1QAfrork-SZU2so10-uoq1kuo_W60-whn"),
        39081016,
        "d1be223d586bbadccec9b8d71f43ba0e658ba10891ae0b2571ac9de606a25b2b",
        182235136,
        "01900683dd9e118e32f304e1d5574aeea1142a5252c9d550c2d220e4f7d4fe44",
        1,
    ),
    "lipidmaps": IndexRelease(
        drive_url("1r8JMpnrGAB1BtUFlrHswXxq2DdF17K0E"),
        3467293,
        "04d229709fd01d351955e319c438e615b0bd77eced3018cac03091605cc91511",
        21348352,
        "df604214aaf08d403c78fbf7514588cdb17858707b47dfe731cd206a8494dcdc",
        1,
    ),
}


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


def _verified_download(url, path, size, digest, progress, label):
    """Check length with or without Content-Length. Reject interstitial pages."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as response:
        announced = response.headers.get("Content-Length")
        if "html" in response.headers.get("Content-Type", "").lower() or (
            announced and int(announced) != size
        ):
            raise ValueError(f"Unexpected {label} response.")
        if _copy(response, path, size, progress, label) != digest or response.read(1):
            raise ValueError(f"{label} failed integrity check.")
    return digest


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
            return _verified_download(
                url, path, HMDB_SIZE, HMDB_SHA256, progress, "HMDB"
            )
        except InterruptedError:
            raise
        except (OSError, ValueError, HTTPException) as exc:
            path.unlink(missing_ok=True)
            message = certificates.refused(exc, "HMDB")
    raise ValueError(
        message
        or "Could not verify the HMDB 5.0 download. Check link access or index the All Metabolites ZIP in Settings."
    )


def _download_gnps(path, progress):
    """Fetch the current GNPS release or use the verified MGF mirror."""
    if progress:
        progress(1, "Connecting to GNPS-LIBRARY")
    try:
        req = urllib.request.Request(GNPS_URL, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=45) as response:
            if "html" in response.headers.get("Content-Type", "").lower():
                raise ValueError("Unexpected GNPS response.")
            size = response.headers.get("Content-Length")
            return _copy(response, path, int(size) if size else None, progress)
    except InterruptedError:
        raise
    except (OSError, ValueError, HTTPException) as original:
        path.unlink(missing_ok=True)
        if progress:
            progress(1, "Trying the GNPS backup")
        try:
            return _verified_download(
                GNPS_BACKUP, path, GNPS_SIZE, GNPS_SHA256, progress, "GNPS"
            )
        except InterruptedError:
            raise
        except (OSError, ValueError, HTTPException) as backup:
            raise ValueError(
                f"{original} Could not retrieve the GNPS backup. Index an MGF in Settings."
            ) from backup


def _ready_index(kind, archive, output, progress):
    """Stage an exact snapshot. A failed transfer must never become a live index."""
    spec = LIPID_INDEXES[kind] if kind in PUBLIC else INDEXES[kind]
    label = kind.upper()
    if progress:
        progress(1, f"Connecting to the {label} search index")
    _verified_download(spec.url, archive, spec.size, spec.digest, progress, label)
    if progress:
        progress(35, f"Unpacking the verified {label} search index")
    with gzip.open(archive, "rb") as stream:
        fingerprint = _copy(stream, output, spec.unpacked_size)
        if fingerprint != spec.unpacked_digest or stream.read(1):
            raise ValueError(f"Unexpected {label} index.")
    if progress:
        progress(80, f"Checking the {label} database")
    with closing(
        sqlite3.connect(output.resolve().as_uri() + "?mode=ro", uri=True)
    ) as db:
        if db.execute("PRAGMA quick_check").fetchone() != ("ok",):
            raise ValueError(f"Invalid {label} database.")
        info = json.loads(db.execute("SELECT manifest FROM metir_source").fetchone()[0])
    expected = (
        PUBLIC[kind][2]
        if kind in PUBLIC
        else (GNPS_SHA256 if kind == "gnps" else HMDB_SHA256)
    )
    if info.get("sha256") != expected or info.get("version") != spec.version:
        raise ValueError(f"Unexpected {label} source or index version.")
    info["indexSha256"] = fingerprint
    return info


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
            raise ValueError("Select a supported reference library.")
        if settings.get("download") is True and kind not in (
            *PUBLIC,
            *INDEXES,
            *ASSEMBLED,
        ):
            raise ValueError(
                "Choose an authorized local reference file for this library."
            )
        if not self._building.acquire(blocking=False):
            raise ValueError("Another library is being indexed. Wait for it to finish.")
        try:
            automatic = settings.get("missingOnly") is True
            if settings.get("download") is True:
                if automatic:
                    with self.open({k: k == kind for k in SOURCES}) as active:
                        if kind in active:
                            return active[kind][1]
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
                last = 0

                def report(percent, message):
                    """Keep progress monotonic when a mirror fails mid-transfer."""
                    nonlocal last
                    last = max(last, percent)
                    if progress:
                        progress(last, message)

                info = None
                label = (
                    "GNPS-LIBRARY"
                    if kind == "gnps"
                    else "HMDB 5.0 · hmdb_metabolites.zip"
                )
                if fingerprint:
                    label = Path(str(settings.get("filename") or kind)).name[:180]
                elif kind not in ASSEMBLED and (
                    automatic or settings.get("preferIndex") is True or kind in PUBLIC
                ):
                    if kind in PUBLIC:
                        label = PUBLIC[kind][3]
                    try:
                        info = _ready_index(kind, source, output, report)
                        fingerprint = info["sha256"]
                    except InterruptedError:
                        raise
                    except (
                        OSError,
                        EOFError,
                        ValueError,
                        HTTPException,
                        sqlite3.Error,
                    ):
                        source.unlink(missing_ok=True)
                        output.unlink(missing_ok=True)
                        report(1, f"Trying the full {kind.upper()} reference file")
                if kind in ASSEMBLED and not fingerprint:
                    from . import extended

                    label = "GNPS2 public collections"
                    info, fingerprint = extended.fetch(
                        folder, output, _copy, USER_AGENT, report, self._included(kind)
                    )
                if info is None:
                    if not fingerprint and kind in PUBLIC:
                        url, size, digest, label = PUBLIC[kind]
                        try:
                            fingerprint = _verified_download(
                                url, source, size, digest, report, label
                            )
                        except InterruptedError:
                            raise
                        except (OSError, ValueError, HTTPException) as exc:
                            raise ValueError(
                                f"{label} could not be verified. Import a local publisher file in Settings."
                            ) from exc
                    if not fingerprint:
                        fetch = _download_gnps if kind == "gnps" else _download_hmdb
                        fingerprint = fetch(source, report)
                    if kind == "gnps":
                        from .gnps import build
                    elif kind == "extended":
                        from . import extended

                        def build(path, target, tick):
                            return extended.build(
                                path, target, lambda part, msg: tick(100 * part, msg)
                            )
                    elif kind == "hmdb":
                        from .hmdb import build
                    elif kind == "lipidmaps":
                        from .lipidmaps import build
                    elif kind == "metlin":
                        from .metlin import build
                    elif kind == "hmdb_ms":
                        from .hmdb_ms import build
                    else:
                        from functools import partial
                        from . import msdial

                        build = partial(msdial.build, mode=kind[-3:].upper())

                    report(30, f"Indexing {kind.upper()}")
                    info = build(
                        source, output, lambda pct, msg: report(30 + 0.68 * pct, msg)
                    )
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
                    db.execute(
                        "CREATE TABLE IF NOT EXISTS metir_source (manifest TEXT NOT NULL)"
                    )
                    db.execute("DELETE FROM metir_source")
                    db.execute(
                        "INSERT INTO metir_source VALUES (?)",
                        (json.dumps(info, allow_nan=False),),
                    )
                report(98, "Saving the validated local library")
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

    def _included(self, kind):
        """Collections inside an installed library. A damaged one has none."""
        try:
            with self.open({k: k == kind for k in SOURCES}) as active:
                held = active[kind][1]["collections"]
                return {name for name, count in held.items() if count}
        except (KeyError, AttributeError, ValueError, OSError, sqlite3.Error):
            return set()

    def ensure(self, settings, progress=None):
        """One-time setup on the first real scan. Offline use stays possible."""
        if settings.get("autoDownload", True) is not True:
            return []
        warnings = bundled.ensure(
            settings, (lambda p, msg: progress(p * 0.05, msg)) if progress else None
        )
        wanted = ("hmdb", "gnps", *PUBLIC)
        # An unrelated damaged library must not stop this run.
        needed = {k: k in wanted and settings.get(k, k in INDEXES) for k in SOURCES}
        with self.open(needed) as active:
            installed = set(active)
        missing = [
            kind
            for kind in wanted
            if settings.get(kind, kind in INDEXES) and kind not in installed
        ]
        for i, kind in enumerate(missing):

            def tick(percent, message):
                if progress:
                    progress(5 + 0.95 * (100 * i + percent) / len(missing), message)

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
                        source = path.resolve().as_uri() + "?mode=ro"
                        try:
                            db = stack.enter_context(
                                closing(sqlite3.connect(source, uri=True))
                            )
                            # Reuse a single read snapshot for the thousands of
                            # narrow mass windows, avoiding a file lock per query.
                            db.execute("PRAGMA cache_size=-32768")
                            db.execute("BEGIN")
                            found = db.execute("SELECT manifest FROM metir_source")
                            info = json.loads(found.fetchone()[0])
                        except (sqlite3.DatabaseError, TypeError, ValueError) as exc:
                            # Skipping it silently would change the results.
                            raise ValueError(
                                f"The {TITLES.get(kind, kind.upper())} library is damaged. "
                                "Download or index it again in Auto-match settings."
                            ) from exc
                        active[kind] = (db, info)
            yield active

    def status(self):
        """Describe every installed library, also next to a damaged one."""
        found = {}
        for kind in SOURCES:
            try:
                with self.open({k: k == kind for k in SOURCES}) as active:
                    if kind in active:
                        found[kind] = active[kind][1]
            except ValueError:
                found[kind] = dict(filename="", count=0, skipped=0, damaged=True)
        return found
