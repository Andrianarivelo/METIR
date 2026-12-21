"""Exercise offline lookup and automatic repair without touching installed data."""

from io import BytesIO
from zipfile import ZipFile, ZipInfo

import pytest

from metir import (
    automatch,
    bundled,
    catalogs,
    hmdb,
    io,
    match_library,
    pathways,
    reference,
    rodent,
)

PACKAGE = bundled.PACKAGE
TRYPTOPHAN = "QIVBCDIJIAJPQS-VIFPVBQESA-N"


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    """Prevent both network access and stale in-memory lookups across tests."""
    monkeypatch.setattr(bundled, "PACKAGE", tmp_path / "package")
    monkeypatch.setattr(bundled, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(
        catalogs.urllib.request,
        "urlopen",
        lambda *_a, **_kw: pytest.fail("Unexpected download"),
    )
    readers = (
        reference._read_index,
        hmdb._crossrefs,
        rodent._index,
        pathways._read_crosswalk,
        match_library._catalogue,
    )
    for read in readers:
        read.cache_clear()
    yield
    for read in readers:
        read.cache_clear()


def _mirror():
    """Recreate the exact pinned ZIP from tracked data, including its line endings."""
    payload = BytesIO()
    with ZipFile(payload, "w") as archive:
        for name in (
            "chebi.json.gz",
            "chebi_hmdb.json.gz",
            "rodent.json.gz",
            "NOTICE.txt",
            "RODENT_NOTICE.txt",
            "panels.tsv",
        ):
            member = ZipInfo(name)
            member.create_system = 0
            data = (PACKAGE / name).read_bytes()
            if not name.endswith(".gz"):
                data = data.replace(b"\r\n", b"\n")
                if name != "RODENT_NOTICE.txt":
                    data = data.replace(b"\n", b"\r\n")
            archive.writestr(member, data)
    payload.seek(0)
    payload.headers = {}
    return payload


def test_offline_then_repair_all_tables_once(isolated, monkeypatch):
    """A missing file should not be remembered as a successful empty result."""
    assert not reference._index()[0]
    assert not match_library._catalogue()[0]
    assert not hmdb.crossrefs("16828")
    assert not rodent.lookup(TRYPTOPHAN)
    assert not pathways._crosswalk()
    with pytest.raises(ValueError, match="panels unavailable"):
        pathways._catalog("panels", "")
    assert bundled.ensure(dict(chebi=False, rodents=False)) == []
    assert bundled.ensure(dict(autoDownload=False)) == []
    assert not bundled.CACHE.exists()

    calls = []

    def download(request, timeout):
        calls.append(request.full_url)
        return _mirror()

    monkeypatch.setattr(catalogs.urllib.request, "urlopen", download)
    bundled.PACKAGE.mkdir()
    damaged = bundled.PACKAGE / "rodent.json.gz"
    damaged.write_bytes(b"broken")
    assert bundled.ensure({}) == []
    assert bundled.ensure({}) == []
    assert calls == [catalogs.drive_url(bundled.DRIVE_ID)]
    assert damaged.read_bytes() == b"broken"
    assert bundled.resolve(damaged.name).parent == bundled.CACHE
    assert match_library._catalogue()[0]["16828"]["key"] == TRYPTOPHAN
    assert "HMDB0000929" in hmdb.crossrefs("16828")
    assert rodent.lookup(TRYPTOPHAN)
    assert pathways._crosswalk()[TRYPTOPHAN] == "C00078"
    assert pathways._catalog("panels", "")
    monkeypatch.setattr(bundled, "PACKAGE", PACKAGE)
    assert all(bundled.resolve(name).parent == PACKAGE for name in bundled.FILES)


def test_failed_repair_still_matches_local_hmdb(isolated, tmp_path, monkeypatch):
    """A corrupt transfer cannot supply endorsements or prevent other matching."""
    catalog = catalogs.Catalog(tmp_path)
    table = (
        "id,name,formula,mass,inchikey,biofluids\n"
        f"HMDB0000929,Test,C11H12N2O2,204.089878,{TRYPTOPHAN},Blood\n"
    ).encode()
    catalog.install(dict(source="hmdb", **catalog.upload(BytesIO(table), len(table))))
    project = io.project()
    io.feature(project, "POS", "1").update(mz=205.09715409)
    options = dict(gnps=False, adducts=["[M+H]+"], species="Rat", matrix="plasma")
    offline = automatch.match(project, "POS", options, catalog=catalog)
    assert set(offline["sources"]) == {"hmdb"}

    def corrupt(*args, **kwargs):
        response = _mirror()
        response.getbuffer()[80] ^= 1
        return response

    monkeypatch.setattr(catalogs.urllib.request, "urlopen", corrupt)
    result = automatch.match(
        project, "POS", dict(options, autoDownload=True), catalog=catalog
    )
    assert "integrity" in result["warnings"][0]
    assert set(result["sources"]) == {"hmdb"}
    assert result["rows"][0]["evidence"]["human"]["points"] == 4
    assert result["rows"][0]["evidence"]["rodent"]["status"] == "missing"
    assert not list(bundled.CACHE.iterdir())


def test_cancel_repair(isolated, monkeypatch):
    """Cancellation must interrupt setup and leave no partial files."""

    def cancel(*args):
        raise InterruptedError

    monkeypatch.setattr(catalogs, "_verified_download", cancel)
    with pytest.raises(InterruptedError):
        bundled.ensure({})
    assert not list(bundled.CACHE.iterdir())
