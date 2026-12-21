"""Build public METIR indexes from the exact published archives, never a study."""

import argparse
import gzip
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import tempfile
from contextlib import closing

from metir import catalogs, lipidmaps, msdial


def digest(path):
    """Fingerprint a large artifact without loading it into memory."""
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def build(kind, source, destination):
    """Package one versioned, attributed, integrity-checked reference database."""
    url, size, expected, _ = catalogs.PUBLIC[kind]
    if source.stat().st_size != size or digest(source) != expected:
        raise ValueError(f"Expected the exact publisher file from {url}")
    destination.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination) as folder:
        path = Path(folder) / "index.sqlite3"
        if kind == "lipidmaps":
            info = lipidmaps.build(source, path)
        else:
            info = msdial.build(source, path, mode=kind[-3:].upper())
            info.update(
                attribution="Hiroshi Tsugawa, Lipidblast files (VS69), filtered and indexed by METIR",
                license="https://creativecommons.org/licenses/by/4.0/",
            )
        info.update(sha256=expected, sourceUrl=url)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("CREATE TABLE metir_source (manifest TEXT NOT NULL)")
            db.execute("INSERT INTO metir_source VALUES (?)", (json.dumps(info),))
        with closing(sqlite3.connect(path)) as db:
            if db.execute("PRAGMA quick_check").fetchone() != ("ok",):
                raise ValueError("Reference index failed validation.")
        name = f"{kind}-v{info['version']}.sqlite3.gz"
        archive = Path(folder) / name
        with path.open("rb") as src, archive.open("wb") as file:
            with gzip.GzipFile(
                filename="", mode="wb", fileobj=file, mtime=0, compresslevel=6
            ) as dst:
                shutil.copyfileobj(src, dst, 1 << 20)
        print(
            name,
            archive.stat().st_size,
            digest(archive),
            path.stat().st_size,
            digest(path),
            flush=True,
        )
        archive.replace(destination / name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=catalogs.PUBLIC)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    build(args.kind, args.source, args.destination)
