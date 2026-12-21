"""Caching must not change scientific decisions or depend on a feature ID."""

import sqlite3
from contextlib import closing
from hashlib import sha256
from types import SimpleNamespace
import pytest

from metir import automatch, hmdb, model_evidence
from metir.model_cache import ModelCache


def test_repeated_model_input_across_sessions(tmp_path, monkeypatch):
    """Reuse a large family and an empty result, then invalidate changed inputs."""
    monkeypatch.setattr(model_evidence, "_CACHE", model_evidence.OrderedDict())
    calls = []

    def search(scans, mode, cfg, progress):
        calls.append(list(scans))
        return dict(
            hits={
                k: [{"score": 0.8}] * 170 if scan["peaks"] else []
                for k, scan in scans.items()
            },
            stats={},
        )

    cache = ModelCache(tmp_path)
    scans = {
        "private-id": dict(peaks=[[100, 10]], candidates=["acid"]),
        "other": dict(peaks=[], candidates=[]),
    }
    info = dict(version="1", record="reference")
    opts = dict(mistFragmentPpm=20, mistMinPeaks=3, mistInstrument="test")

    def query():
        model_evidence._CACHE.clear()
        return model_evidence._search(
            SimpleNamespace(search=search, MAX_CANDIDATES=1000),
            "mist",
            scans,
            "POS",
            opts,
            info,
            None,
            cache,
        )

    fresh = query()
    scans["renamed"] = scans.pop("private-id")
    hits, stats, _ = query()
    assert stats["cached"] == 2 and hits["renamed"] == fresh[0]["private-id"]
    assert len(calls) == 1 and b"private-id" not in cache.path.read_bytes()
    scans["renamed"]["peaks"][0][1] += 1
    assert query()[1]["cached"] == 1
    scans["renamed"]["candidates"].append("competitor")
    assert query()[1]["cached"] == 1
    opts["mistMinPeaks"] = 4
    assert query()[1]["cached"] == 0
    info["version"] = "2"
    assert query()[1]["cached"] == 0
    with closing(sqlite3.connect(cache.path)) as db, db:
        db.execute("UPDATE predictions SET checksum=NULL")
    assert query()[1]["cached"] == 0


def test_cache_failures_are_nonfatal(tmp_path):
    """An unavailable cache should never discard the new model output."""
    c = ModelCache(tmp_path)
    c.path.write_bytes(b"invalid")
    token = sha256(b"test").digest()
    assert c.read({"f": token}) == {}
    c.write([(token, [{"score": 1}])])
    assert c.read({"f": token}) == {}


@pytest.mark.parametrize(
    "lo,hi", [(20, 20), (9, 20), (11, 19), (10.00001, 19.99999), (19, 31), (200, 300)]
)
def test_fast_windows_match_closed_sql_intervals(lo, hi):
    """Near-boundary masses and isomers retain exact order and multiplicity."""
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute(
            "CREATE TABLE metabolites(mass REAL,id,key,name,formula,smiles,locations,evidence)"
        )
        for i, mass in enumerate([20, 10, 20, 30]):
            db.execute(
                "INSERT INTO metabolites VALUES(?,?,?,?,?,?,?,?)",
                (mass, str(i), str(i), "a", "O", "O", "[]", ""),
            )
        select = automatch._mass_windows({"hmdb": (db, {})}, "POS", {})["hmdb"]
        assert list(select(lo, hi)) == hmdb.matches(db, lo, hi)
        assert list(select(lo, hi)) == hmdb.matches(db, lo, hi)
