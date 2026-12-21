"""Exercise the desktop reference catalog with offline, synthetic libraries."""

from hashlib import sha256
from io import BytesIO
import sqlite3
from unittest.mock import Mock

import pytest

from metir import catalogs, gnps, hmdb


KEY = "QIVBCDIJIAJPQS-VIFPVBQESA-N"
MGF = b"""BEGIN IONS
SPECTRUMID=CCMSLIB00000000001
NAME=Synthetic tryptophan
SMILES=N[C@@H](Cc1c[nH]c2ccccc12)C(=O)O
PEPMASS=205.097154
ADDUCT=[M+H]+
76.1 3
118.064 13
146.06 9
END IONS
"""
TABLE = (
    "accession,name,formula,monoisotopic_mass,inchikey,biofluids\n"
    f"HMDB0000001,Synthetic tryptophan,C11H12N2O2,204.08987762,{KEY},Blood\n"
).encode()


@pytest.fixture
def catalog(tmp_path, monkeypatch):
    """Keep the tests offline and prevent delayed expiry threads from lingering."""
    monkeypatch.setattr(catalogs.threading.Timer, "start", lambda self: None)
    monkeypatch.setattr(
        catalogs.urllib.request, "urlopen", Mock(side_effect=AssertionError("network"))
    )
    return catalogs.Catalog(tmp_path / "study library #1")


def _upload(catalog, data=MGF, source="gnps", name="reference.mgf"):
    """Use only the upload token to locate the staged file on the server."""
    stream = BytesIO(data)
    token = catalog.upload(stream, len(data))
    assert stream.tell() == len(data) and set(token) == {"token"}
    return dict(token, source=source, filename=name)


def test_install_reopen_and_select_local_indexes(catalog):
    """A fresh session can match against both read-only libraries by full key."""
    assert catalog.status() == {}
    request = _upload(catalog, name="../references/synthetic.mgf")
    ticks = []
    manifest = catalog.install(request, lambda p, msg: ticks.append(p))
    assert ticks == sorted(ticks) and 0 < ticks[0] <= ticks[-1] <= 100
    assert manifest["sha256"] == sha256(MGF).hexdigest()
    assert manifest["filename"] == "synthetic.mgf" and manifest["count"] == 1
    with pytest.raises(ValueError, match="expired"):
        catalog.install(request)
    other = catalog.install(_upload(catalog, TABLE, "hmdb", "test.csv"))
    assert other["sha256"] == sha256(TABLE).hexdigest()
    assert not list(catalog.root.glob("incoming-*"))

    restarted = catalogs.Catalog(catalog.root.parent)
    assert restarted.status() == {"gnps": manifest, "hmdb": other}
    with restarted.open({}) as active:
        db, meta = active["gnps"]
        assert meta == manifest
        refs = gnps.matches(db, 204.089, 204.09, "POS", "[M+H]+")
        assert len(refs) == 1 and refs[0]["key"] == KEY
        hits = hmdb.lookup_key(active["hmdb"][0], refs[0]["key"])
        assert hits[0]["locations"] == ["Blood"]
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            db.execute("DELETE FROM spectra")
    with pytest.raises(sqlite3.ProgrammingError):
        db.execute("SELECT 1")
    with restarted.open({"gnps": False}) as active:
        assert set(active) == {"hmdb"}
    with restarted.open({"gnps": False, "hmdb": False}) as active:
        assert not active


def test_cancelled_and_truncated_replacements_leave_old_library(catalog):
    """Neither a partial parse nor cancellation may affect the published index."""
    original = catalog.install(_upload(catalog))
    replacement = MGF.replace(b"00000000001", b"00000000002")
    with pytest.raises(ValueError, match="Incomplete"):
        catalog.install(_upload(catalog, replacement + b"BEGIN IONS\n"))
    assert catalog.status() == {"gnps": original}

    def interrupt(percent, message):
        if percent >= 98:
            assert catalog.status() == {"gnps": original}
            raise RuntimeError("cancelled")

    with pytest.raises(RuntimeError, match="cancelled"):
        catalog.install(_upload(catalog, replacement), interrupt)
    assert catalog.status() == {"gnps": original}
    assert not list(catalog.root.glob("incoming-*"))
    # The build lock must also be released after both failure paths.
    final = catalog.install(_upload(catalog, replacement))
    assert final["sha256"] == sha256(replacement).hexdigest()
    assert catalog.status() == {"gnps": final}


def test_locked_index_reports_actionable_error_and_preserves_scan(catalog, monkeypatch):
    """Simulate a Windows file lock on platforms that permit replacing open files."""
    original = catalog.install(_upload(catalog))
    with catalog.open({}) as active, monkeypatch.context() as patch:
        patch.setattr(
            catalogs.Path, "replace", Mock(side_effect=PermissionError("private path"))
        )
        with pytest.raises(ValueError, match="active scans") as exc:
            catalog.install(_upload(catalog))
        assert "private path" not in str(exc.value)
        db, _ = active["gnps"]
        assert gnps.matches(db, 204.089, 204.09, "POS", "[M+H]+")[0]["key"] == KEY
    assert catalog.status() == {"gnps": original}
    assert not list(catalog.root.glob("incoming-*"))


def test_expired_unknown_or_incomplete_upload_is_not_usable(catalog):
    """Upload tokens are local to the catalog, short-lived and single use."""
    request = _upload(catalog)
    with pytest.raises(ValueError, match="expired"):
        catalog.install(dict(request, token="../source"))
    catalog._expire(request["token"])
    with pytest.raises(ValueError, match="expired"):
        catalog.install(request)
    for bad_size in (0, -1, len(MGF) + 1, catalogs.MAX_BYTES + 1):
        with pytest.raises(ValueError):
            catalog.upload(BytesIO(MGF), bad_size)
    assert not catalog.status() and not list(catalog.root.glob("incoming-*"))


@pytest.mark.parametrize("with_length", [True, False])
def test_download_uses_only_public_get_and_indexes_stream(
    catalog, monkeypatch, with_length
):
    """Use a mocked GNPS response with and without a Content-Length header."""
    response = BytesIO(MGF)
    response.headers = {"Content-Length": str(len(MGF))} if with_length else {}
    fetch = Mock(return_value=response)
    monkeypatch.setattr(catalogs.urllib.request, "urlopen", fetch)
    monkeypatch.setattr(catalogs, "CHUNK", 32)
    ticks = []
    manifest = catalog.install(
        dict(source="gnps", download=True, filename="private.mgf", url="invalid"),
        lambda p, msg: ticks.append(p),
    )
    fetch.assert_called_once()
    req = fetch.call_args.args[0]
    assert req.full_url == catalogs.GNPS_URL
    assert req.get_method() == "GET" and req.data is None
    assert req.get_header("User-agent") == catalogs.USER_AGENT
    assert fetch.call_args.kwargs["timeout"] > 0 and response.closed
    assert ticks == sorted(ticks) and 0 < ticks[0] < 30 <= ticks[-1] <= 100
    assert manifest["sha256"] == sha256(MGF).hexdigest()
    assert manifest["filename"] == "GNPS-LIBRARY"
    assert catalog.status() == {"gnps": manifest}
    assert not list(catalog.root.glob("incoming-*"))


def test_short_download_keeps_existing_library(catalog, monkeypatch):
    """Reject a short HTTP transfer even if it ends on a valid MGF boundary."""
    original = catalog.install(_upload(catalog))
    response = BytesIO(MGF)
    response.headers = {"Content-Length": str(2 * len(MGF))}
    monkeypatch.setattr(catalogs.urllib.request, "urlopen", Mock(return_value=response))
    with pytest.raises(ValueError, match="Incomplete"):
        catalog.install(dict(source="gnps", download=True))
    assert response.closed and catalog.status() == {"gnps": original}
    assert not list(catalog.root.glob("incoming-*"))
