"""Resolve the shipped reference tables offline, with explicit repair on demand."""

from functools import lru_cache
from hashlib import sha256
from http.client import HTTPException
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from zipfile import BadZipFile, ZipFile

DRIVE_ID = "1ord-KtmmfqGSSItqXk0U_dBJiCKGjQo_"
SIZE = 2614035
SHA256 = "73d61d9962f1d6aa6c2f08842f0f8e82b82bcd16528bd73dbcb0976f08c73d4b"
PACKAGE = Path(__file__).with_name("data")
CACHE = Path.home() / ".metir" / "reference" / SHA256[:16]
FILES = {
    "chebi.json.gz": "b71e15d831d2a84401281e52cc55f75d75ac4105014c3beb03cd7d50f260366e",
    "chebi_hmdb.json.gz": "1fd94ff799a31eabbaee740f7f237aaa1877eb6affa4b286a8be9d877c6e1721",
    "rodent.json.gz": "065551fcc0bb6c3176045679142ba566455e82e5882d634205e69cf18cbb7fe4",
    "panels.tsv": "2f86d5bb8c9c8c826492b30c4a62c7410af853835ad6d2d674f82be1c4346bcc",
}
_LOCK = Lock()


@lru_cache(maxsize=12)
def _digest(path, modified, size):
    """Hash once per file revision. Git can change line endings in the TSV."""
    data = path.read_bytes()
    if path.suffix == ".tsv":
        data = data.replace(b"\r\n", b"\n")
    return sha256(data).hexdigest()


def resolve(name):
    """Prefer the installed copy. A damaged reference must never earn points."""
    expected = FILES[name]
    for path in (PACKAGE / name, CACHE / name):
        try:
            info = path.stat()
            if (
                info.st_size <= SIZE
                and _digest(path, info.st_mtime_ns, info.st_size) == expected
            ):
                return path
        except OSError:
            continue
    raise FileNotFoundError(f"Missing or damaged METIR reference {name}.")


def available(name):
    """Check a reference without initiating a download or decoding its records."""
    if name not in FILES:
        return False
    try:
        resolve(name)
        return True
    except FileNotFoundError:
        return False


def ensure(settings, progress=None):
    """Repair active references once. A failed transfer leaves other sources usable."""
    from . import catalogs

    if settings.get("autoDownload", True) is not True:
        return []
    chebi = settings.get("chebi", True)
    active = {
        "chebi.json.gz": chebi,
        "chebi_hmdb.json.gz": chebi and settings.get("hmdb", True),
        "rodent.json.gz": settings.get("rodents", True),
        "panels.tsv": chebi,
    }
    with _LOCK:
        missing = [k for k, enabled in active.items() if enabled and not available(k)]
        if not missing:
            return []
        try:
            CACHE.mkdir(parents=True, mode=0o700, exist_ok=True)
            with TemporaryDirectory(dir=CACHE) as folder:
                archive = Path(folder) / "references.zip"
                catalogs._verified_download(
                    catalogs.drive_url(DRIVE_ID),
                    archive,
                    SIZE,
                    SHA256,
                    progress,
                    "METIR reference tables",
                )
                # Only read fixed names from the verified ZIP. Atomic replacements
                # let concurrent scans use complete files even after interruption.
                with ZipFile(archive) as source:
                    for name in (*FILES, "NOTICE.txt", "RODENT_NOTICE.txt"):
                        path = Path(folder) / name
                        path.write_bytes(source.read(name))
                        path.replace(CACHE / name)
            # Standards may have been loaded before a repair of any bundle member.
            from . import match_library

            match_library._catalogue.cache_clear()
        except InterruptedError:
            raise
        except (OSError, ValueError, HTTPException, BadZipFile, KeyError) as error:
            return [f"Could not restore {', '.join(missing)}. {error}"]
    return []
