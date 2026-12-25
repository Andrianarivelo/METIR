"""Extended public MS² library: record checks, download and use by the odds."""

from contextlib import closing
from email.message import Message
import errno
import io as stdio
import sqlite3
import ssl
import urllib.error
import urllib.request

import pytest

from metir import automatch, catalogs, extended, io, open_world
from tests.test_gnps import MASS, NEG, POS, PROTON, block

COUSIN = dict(
    SMILES="N[C@@H](Cc1ccc2[nH]ccc2c1)C(=O)O",
    INCHIAUX="N/A",
    SUBMITTED_NAME="Look-alike [M+H]+",
)


def library(tmp_path, text, name="library.mgf"):
    source, target = tmp_path / name, tmp_path / (name + ".sqlite3")
    source.write_text(text, encoding="utf-8")
    return extended.build(source, target), target


def test_only_comparable_records_enter_and_every_refusal_is_counted(tmp_path):
    text = (
        block(1, ANALYZER="Orbitrap")
        + block(2, negative=True)
        + block(3, ANALYZER="Ion Trap")
        + block(4, SOURCE_INSTRUMENT="ESI-QTOF", **COUSIN)
        + block(5, MSLEVEL=3)
        + block(6, ADDUCT="[M+Fe]3+")
        + block(7, fragments="205.09 100")
        + block(1)
    )
    info, target = library(tmp_path, text)
    assert info["count"] == 3 and info["positive"] == 2 and info["structures"] == 2
    assert info["skipped"] == 5 and sum(info["reasons"].values()) == 5
    assert info["reasons"]["resolution"] == info["reasons"]["repeated"] == 1
    with closing(sqlite3.connect(target)) as db:
        hits = list(extended.matches(db, MASS - 0.001, MASS + 0.001, "POS"))
        assert {h["name"] for h in hits} == {"Synthetic tryptophan", "Look-alike"}
        assert all(h["source"] == "GNPS2" for h in hits)
        assert len(list(extended.matches(db, MASS - 1e-3, MASS + 1e-3, "NEG"))) == 1
        assert not list(extended.matches(db, MASS + 1, MASS + 2, "POS"))
        assert len(open_world.References([db], "POS").id) == 2


def test_stored_fragments_compare_exactly_like_the_original_ones(tmp_path):
    """Cleaning before storage saves space and must not change a comparison."""
    fragments = "\n".join(f"{50 + 1.37 * i:.4f} {(i * 37) % 101 + 1}" for i in range(100))
    text = block(1, fragments=fragments) + block(2)
    from metir import gnps

    source, plain = tmp_path / "a.mgf", tmp_path / "plain.sqlite3"
    source.write_text(text, encoding="utf-8")
    gnps.build(source, plain)
    _, target = library(tmp_path, text)
    with closing(sqlite3.connect(plain)) as a, closing(sqlite3.connect(target)) as b:
        one, two = (open_world.References([db], "POS") for db in (a, b))
    for field in ("mz", "p", "q", "entropy", "count", "precursor"):
        assert getattr(one, field) == pytest.approx(getattr(two, field), rel=1e-6)


@pytest.mark.parametrize(
    "deposited, shown",
    [
        ("Protoveratrine B CollisionEnergy:102040", "Protoveratrine B"),
        ('"Massbank:PB000122 Naringenin"', "Naringenin"),
        ("MassbankEU: Quercetin [M+H]+", "Quercetin"),
        ("NCGC00381030-01!Synthetic_CE20", "Synthetic"),
        ("Caffeine - 40.0 eV [M+H]+", "Caffeine"),
        ("Ophiopogonin D'", "Ophiopogonin D'"),
        ("1,2-Dimethyl[4,5-b]indole", "1,2-Dimethyl[4,5-b]indole"),
        ("1172267-16-1", "1172267-16-1"),
        ("Phenol, 4-[bis(2-iodoethyl)amino]-", "Phenol, 4-[bis(2-iodoethyl)amino]-"),
        ("Cysteine, S-[(6E,9E)-deca]- [2M+Na]+", "Cysteine, S-[(6E,9E)-deca]-"),
        ("Phenol, 4-[methyl(phenyl)amino]-", "Phenol, 4-[methyl(phenyl)amino]-"),
        ("Rutin [M-H2O+H]+", "Rutin"),
        ("NCGC00347591-02_C50H64O14_", ""),
        ("NCGC00380683-01_C19H18N4O7_9H-Purin-6-ol, 9-", "9H-Purin-6-ol, 9-"),
        ("Marchantin J|OTBAZAYHHTYKFG-UHFFFAOYSA-N|8-methoxy", "Marchantin J"),
    ],
)
def test_names_lose_acquisition_notes_only(deposited, shown):
    assert extended.tidy(deposited) == shown


def test_unit_mass_spectra_are_refused_by_label_and_by_data(tmp_path):
    accurate = "76.0393 3\n118.0651 13"
    text = "".join(
        block(i, SOURCE_INSTRUMENT=name, fragments=accurate)
        for i, name in enumerate(("LC-ESI-QQQ", "LC-ESI-IT", "QTRAP", "ESI-Ion Trap"))
    )
    text += block(7, ANALYZER="Orbitrap", fragments="77.1 3\n105.0 9\n118 13")
    text += block(8, ANALYZER="Orbitrap", fragments=accurate)
    text += block(9, SOURCE_INSTRUMENT="LC-ESI-ITFT", fragments=accurate)
    info, _ = library(tmp_path, text)
    assert info["count"] == 2 and info["reasons"] == {"resolution": 5}


def test_empty_file_leaves_no_library(tmp_path):
    with pytest.raises(ValueError, match="No compatible"):
        library(tmp_path, block(1, MSLEVEL=3))


class Response(stdio.BytesIO):
    def __init__(self, text, kind="text/plain"):
        super().__init__(text.encode())
        self.headers = Message()
        self.headers["Content-Type"] = kind
        self.headers["Content-Length"] = str(len(text.encode()))


@pytest.fixture
def provider(monkeypatch):
    """Two small collections, one of them unavailable at first."""
    monkeypatch.setattr(extended, "COLLECTIONS", {"GOOD": 3, "LATE": 1})
    pages = {"GOOD": Response(block(1) + block(2, negative=True))}

    def fake(request, timeout):
        assert request.full_url.startswith("https://library.gnps2.org/")
        name = request.full_url.split("/")[-2]
        if name not in pages:
            raise OSError("offline")
        pages[name].seek(0)
        return Response(pages[name].read().decode())

    monkeypatch.setattr(extended.urllib.request, "urlopen", fake)
    return pages


def test_one_unavailable_collection_does_not_waste_the_download(tmp_path, provider):
    catalog = catalogs.Catalog(tmp_path)
    ticks = []
    info = catalog.install(
        dict(source="extended", download=True), lambda v, _: ticks.append(v)
    )
    assert info["count"] == 2 and info["missing"] == ["LATE"]
    assert info["collections"] == {"GOOD": 2} and len(info["sha256"]) == 64
    assert ticks == sorted(ticks) and ticks[-1] <= 100
    assert catalog.status()["extended"]["count"] == 2
    provider["LATE"] = Response(block(9, **COUSIN))
    info = catalog.install(dict(source="extended", download=True))
    assert info["count"] == 3 and not info["missing"]
    # A total failure keeps the working library.
    provider.clear()
    with pytest.raises(ValueError):
        catalog.install(dict(source="extended", download=True))
    assert catalog.status()["extended"]["count"] == 3
    assert not list((tmp_path / "match-libraries").glob("incoming-*"))


def test_unusable_answers_are_retried_and_named(tmp_path, provider):
    """Error pages and cut files arrive with any label and a success code."""
    catalog, whole = catalogs.Catalog(tmp_path), block(9, **COUSIN)
    long = whole.replace("NAME=", "NAME=" + "x" * 70_000, 1)
    for text in ("<html>Busy</html>", '{"detail":"error"}', whole[:-12], long):
        provider["LATE"] = Response(text)
        info = catalog.install(dict(source="extended", download=True))
        assert info["count"] == 2 and info["missing"] == ["LATE"]
        assert info["collections"] == {"GOOD": 2} and not info["skipped"]


def test_an_update_never_shrinks_the_library(tmp_path, provider):
    catalog = catalogs.Catalog(tmp_path)
    provider["LATE"] = Response(block(9, **COUSIN))
    assert catalog.install(dict(source="extended", download=True))["count"] == 3
    for text in (None, "<html>Busy</html>"):
        provider.pop("GOOD")
        if text:
            provider["GOOD"] = Response(text)
        with pytest.raises(ValueError, match="did not deliver GOOD.*was kept"):
            catalog.install(dict(source="extended", download=True))
        assert catalog.status()["extended"]["count"] == 3
        provider["GOOD"] = Response("")


def test_no_connection_and_full_disk_are_explained(tmp_path, provider, monkeypatch):
    catalog = catalogs.Catalog(tmp_path)
    provider.clear()
    with pytest.raises(ValueError, match="could not be reached"):
        catalog.install(dict(source="extended", download=True))

    def full(*_):
        raise OSError(errno.ENOSPC, "No space left on device")

    provider["GOOD"] = Response(block(1))
    monkeypatch.setattr(catalogs, "_copy", full)
    with pytest.raises(ValueError, match="disk is full"):
        catalog.install(dict(source="extended", download=True))
    assert not catalog.status()


def test_an_unverified_connection_is_not_called_offline(tmp_path, monkeypatch):
    """One attempt is enough. The message must not blame the connection."""
    catalog, calls = catalogs.Catalog(tmp_path), []

    def refuse(request, timeout):
        calls.append(request.full_url)
        raise urllib.error.URLError(ssl.SSLCertVerificationError(1, "no issuer"))

    monkeypatch.setattr(extended.urllib.request, "urlopen", refuse)
    with pytest.raises(ValueError, match="could not be verified.*Nothing was changed"):
        catalog.install(dict(source="extended", download=True))
    assert len(calls) == 1 and not catalog.status()


def test_a_busy_server_is_not_called_unreachable(tmp_path, provider, monkeypatch):
    """The largest collections come first and are the most likely to time out."""
    names = ("BIG", "BIGGER", "BIGGEST", "GOOD")
    monkeypatch.setattr(extended, "COLLECTIONS", dict.fromkeys(names, 1))
    opened = urllib.request.urlopen

    def busy(request, timeout):
        if "GOOD" not in request.full_url:
            raise urllib.error.HTTPError(request.full_url, 504, "Timeout", {}, None)
        return opened(request, timeout)

    monkeypatch.setattr(urllib.request, "urlopen", busy)
    info = catalogs.Catalog(tmp_path).install(dict(source="extended", download=True))
    assert info["count"] == 2 and info["missing"] == list(names[:3])
    monkeypatch.setattr(extended, "COLLECTIONS", dict.fromkeys(names[:3], 1))
    with pytest.raises(ValueError, match="delivered no collection"):
        catalogs.Catalog(tmp_path / "new").install(
            dict(source="extended", download=True)
        )


def test_cancel_works_while_the_server_is_silent(tmp_path, provider):
    provider.clear()
    calls = []

    def cancel(_, message):
        calls.append(message)
        if len(calls) == 2:
            raise InterruptedError

    with pytest.raises(InterruptedError):
        catalogs.Catalog(tmp_path).install(
            dict(source="extended", download=True), cancel
        )
    assert all("Connecting" in message for message in calls)


def test_own_file_reports_its_progress(tmp_path):
    catalog, ticks = catalogs.Catalog(tmp_path), []
    raw = "".join(block(i) for i in range(1, 1201)).encode()
    token = catalog.upload(stdio.BytesIO(raw), len(raw))["token"]
    info = catalog.install(
        dict(source="extended", token=token, filename="own.mgf"),
        lambda value, _: ticks.append(value),
    )
    assert info["count"] == 1200 and info["collections"] == {"Local MGF": 1200}
    assert ticks == sorted(ticks) and any(50 < value < 90 for value in ticks)


def test_a_damaged_library_is_named_and_stops_only_the_odds(tmp_path, monkeypatch):
    catalog = catalogs.Catalog(tmp_path)
    monkeypatch.setattr(
        catalog, "install", lambda *_: pytest.fail("Nothing to download")
    )
    (tmp_path / "match-libraries").mkdir()
    (tmp_path / "match-libraries/extended.sqlite3").write_bytes(b"not a database" * 99)
    # Downloadable libraries count only when the run uses them.
    (tmp_path / "match-libraries/gnps.sqlite3").write_bytes(b"not a database" * 99)
    (tmp_path / "match-libraries/msdial_neg.sqlite3").write_bytes(b"broken" * 99)
    assert catalog.status()["extended"]["damaged"]
    opts = dict(chebi=False, rodents=False, hmdb=False, gnps=False, lipidmaps=False)
    opts.update(msdial=False, mist=False)
    for workflow in ("combined", "classic", "tiers"):
        automatch.match(study(), "POS", dict(opts, workflow=workflow), catalog=catalog)
    with pytest.raises(ValueError, match="Extended MS² library is damaged"):
        automatch.match(study(), "POS", dict(opts, workflow="odds"), catalog=catalog)


def study(mode="POS"):
    project = io.project("extended")
    feature = io.feature(project, mode, "1")
    feature.update(
        mz=MASS + (PROTON if mode == "POS" else -PROTON),
        fragment=dict(
            precursor=MASS + PROTON,
            adduct="",
            charge=1,
            peaks=[[76.1, 3], [118.064, 13], [146.06, 9]],
        ),
    )
    return project


def test_only_the_odds_read_the_extended_library(tmp_path, provider):
    catalog = catalogs.Catalog(tmp_path)
    catalog.install(dict(source="extended", download=True))
    keep = dict(autoDownload=False, chebi=False, rodents=False, hmdb=False)

    def run(**settings):
        return automatch.match(study(), "POS", {**keep, **settings}, catalog=catalog)

    report = run(workflow="odds")
    lead = report["rows"][0]
    assert lead["sources"] == {"GNPS2": "CCMSLIB00000000001"}
    assert lead["odds"]["reference"]["matched"] == 3
    assert "extended GNPS2" in report["methods"]["text"]
    assert report["sources"]["extended"]["count"] == 2
    assert not run(workflow="odds", extended=False)["rows"]
    for workflow in ("combined", "classic", "tiers"):
        report = run(workflow=workflow, extended=True)
        assert not report["rows"] and "extended" not in report["settings"]
        assert "extended" not in report["sources"]
    with pytest.raises(ValueError, match="extended"):
        run(workflow="odds", extended="yes")


def test_large_runs_find_the_same_structures(tmp_path, provider, monkeypatch):
    """Above 500 ions the masses are looked up in memory."""
    catalog = catalogs.Catalog(tmp_path)
    catalog.install(dict(source="extended", download=True))
    project = study()
    first = project["features"]["POS/1"]
    for i in range(2, 503):
        io.feature(project, "POS", str(i)).update(mz=400 + i / 7)
    report = automatch.match(
        project,
        "POS",
        dict(autoDownload=False, chebi=False, rodents=False, workflow="odds"),
        catalog=catalog,
    )
    lead = next(r for r in report["rows"] if r["key"] == first["key"])
    assert lead["sources"] == {"GNPS2": "CCMSLIB00000000001"}
