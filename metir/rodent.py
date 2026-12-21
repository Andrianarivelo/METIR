"""Offline evidence of annotations reported by independent rodent studies.

An annotation is context for review. It cannot verify the identity of an ion
in the current experiment. Lack of a hit has no negative interpretation.
"""

from functools import lru_cache
import gzip
import json
from pathlib import Path
import re


INDEX = Path(__file__).parent / "data/rodent.json.gz"
KEY = re.compile(r"[A-Z]{14}-[A-Z]{10}-[A-Z]")


@lru_cache(maxsize=1)
def _index():
    """Share a small, read-only index across local scans."""
    with gzip.open(INDEX, "rt", encoding="utf-8") as file:
        return json.load(file)


def lookup(full_inchikey):
    """Return one independent description per study for a full key only."""
    key = str(full_inchikey or "").strip().upper()
    if not KEY.fullmatch(key):
        return []
    data = _index()
    return [dict(data["studies"][i]) for i in data["records"].get(key, ())]
