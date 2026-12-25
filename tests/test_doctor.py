"""Offline setup checks using disposable miniature indexes and no user data."""

from contextlib import closing, contextmanager
import json
from pathlib import Path
import sqlite3
import urllib.request

import pytest

from metir import catalogs, doctor, mist_tool, ms2query_tool, sirius_tool


def unexpected(*args, **kwargs):
    """No installer should contact a network service in an offline test."""
    pytest.fail("unexpected download or subprocess")


@pytest.fixture
def catalog(tmp_path, monkeypatch):
    """Force an unconfigured desktop independently of the local test machine."""
    monkeypatch.setattr(urllib.request, "urlopen", unexpected)
    monkeypatch.setattr(mist_tool, "ROOT", tmp_path / "mist")
    monkeypatch.setattr(ms2query_tool, "ROOT", tmp_path / "ms2query")
    monkeypatch.setattr(sirius_tool, "ROOT", tmp_path / "sirius")
    monkeypatch.setattr(sirius_tool, "executable", lambda: None)
    monkeypatch.setattr(sirius_tool, "account", unexpected)
    monkeypatch.setattr(ms2query_tool, "_platform", lambda: ("win32", "x86_64"))
    return doctor.catalogs.Catalog(tmp_path)


def create_index(catalog, source):
    """Exercise the real read-only manifest and data-table checks."""
    catalog.root.mkdir(exist_ok=True)
    file = catalog.root / (source + ".sqlite3")
    table = doctor.DATABASES[source][1]
    with closing(sqlite3.connect(file)) as db, db:
        db.execute("CREATE TABLE metir_source (manifest TEXT NOT NULL)")
        db.execute("INSERT INTO metir_source VALUES (?)", (json.dumps({"count": 1}),))
        db.execute(f"CREATE TABLE {table} (name TEXT NOT NULL)")
        db.execute(f"INSERT INTO {table} VALUES ('fixture')")


def indexed(report):
    """Look up individual checks without depending on display order."""
    return {entry["id"]: entry for entry in report["items"]}


def test_read_only_inventory(catalog):
    """No library folders are created until setup is actually requested."""
    report = doctor.report(catalog)
    items = indexed(report)
    assert not catalog.root.exists()
    assert items["bundled"]["state"] == "ready"
    assert items["gnps"]["downloadMB"] > 0
    assert 0 < items["msdial_neg"]["downloadMB"] < 100
    assert "fallback" in items["lipidmaps"]["detail"]
    assert items["ms2query_neg"]["installable"]
    assert report["downloadMB"] == sum(x["downloadMB"] for x in items.values())
    assert not report["errors"] and not report["installed"]
    for key in ("hmdb_ms", "metlin"):
        assert items[key]["state"] == "manual" and not items[key]["installable"]
    assert str(catalog.root) not in json.dumps(report)


def test_one_unreadable_source_does_not_hide_or_replace_another(catalog, monkeypatch):
    """Never infer that a broken user import is safe to overwrite."""
    create_index(catalog, "metlin")
    data = b"unreadable index"
    file = catalog.root / "hmdb.sqlite3"
    file.write_bytes(data)
    monkeypatch.setattr(catalog, "install", unexpected)
    report = doctor.setup(catalog, {"sources": ["hmdb"]})
    items = indexed(report)
    assert items["metlin"]["state"] == "ready"
    assert not items["hmdb"]["installable"] and items["hmdb"]["state"] == "error"
    assert report["errors"] and file.read_bytes() == data


@pytest.mark.parametrize(
    "settings",
    [
        {},
        [],
        {"sources": "gnps"},
        {"sources": []},
        {"sources": [[]]},
        {"sources": ["gnps", "metlin"]},
        {"sources": ["hmdb_ms"]},
        {"sources": ["../../outside"]},
        {"sources": ["gnps"], "url": "https://example.invalid/"},
        {"sources": ["gnps"], "project": {}},
    ],
)
def test_setup_rejects_nonpublic_or_unsafe_requests(catalog, settings):
    """Reject the entire request before processing any component."""
    with pytest.raises(ValueError, match="downloadable"):
        doctor.setup(catalog, settings)
    assert not catalog.root.exists()


def test_setup_reuses_success_and_reports_partial_failure(catalog, monkeypatch):
    """Retry just the failed provider after a partial network outage."""
    create_index(catalog, "lipidmaps")
    calls = []
    progress = []

    def install(settings, notify):
        source = settings["source"]
        assert settings == {"source": source, "download": True, "missingOnly": True}
        calls.append(source)
        notify(50, "start")
        notify(1, "retry")
        if source == "gnps" and calls.count("gnps") == 1:
            raise OSError("connection interrupted")
        create_index(catalog, source)

    monkeypatch.setattr(catalog, "install", install)
    request = {"sources": ["gnps", "hmdb", "lipidmaps", "hmdb"]}
    first = doctor.setup(
        catalog, request, lambda percent, msg: progress.append(percent)
    )
    assert first["installed"] == ["hmdb"]
    assert len(first["errors"]) == 1 and "GNPS" in first["errors"][0]
    assert progress == sorted(progress)
    assert progress[0] == 0 and progress[-1] == 100
    second = doctor.setup(catalog, request)
    assert second["installed"] == ["gnps"] and not second["errors"]
    assert calls.count("gnps") == 2 and calls.count("hmdb") == 1
    assert "lipidmaps" not in calls
    assert not doctor.setup(catalog, request)["installed"]


def test_cancellation_prevents_other_installs(catalog, monkeypatch):
    """Propagate cancellation from the worker rather than retrying another source."""
    called = []

    def stop(settings, progress):
        called.append(settings["source"])
        raise InterruptedError("cancelled")

    monkeypatch.setattr(catalog, "install", stop)
    with pytest.raises(InterruptedError):
        doctor.setup(catalog, {"sources": ["gnps", "hmdb"]})
    assert len(called) == 1


def test_install_verifies_final_state(catalog, monkeypatch):
    """A provider returning early is not evidence that a download succeeded."""
    monkeypatch.setattr(catalog, "install", lambda *_: {})
    result = doctor.setup(catalog, {"sources": ["gnps"]})
    assert not result["installed"] and result["errors"]


def test_frozen_mist_uses_private_python_and_never_relaunches_app(catalog, monkeypatch):
    """A compiled installation must never try to run METIR.exe as Python."""
    runtime = mist_tool.ROOT / "runtime"
    monkeypatch.setattr(mist_tool.sys, "frozen", True, raising=False)
    monkeypatch.setattr(mist_tool, "_process", unexpected)
    commands = []

    @contextmanager
    def provide(root, tick):
        assert root == mist_tool.ROOT
        tick(1, "checking installer")
        yield Path("verified-uv"), root

    def execute(command, directory, tick, *, tool):
        assert directory == mist_tool.ROOT and tool == "MIST"
        tick(1)
        commands.append(command)

    monkeypatch.setattr(ms2query_tool, "verified_installer", provide)
    monkeypatch.setattr(ms2query_tool, "_run", execute)
    mist_tool._environment(lambda *_: None)
    assert len(commands) == 1
    command = commands[0]
    assert command[0] == Path("verified-uv") and command[-1] == runtime
    assert "--managed-python" in command and "--seed" in command


def test_setup_tools_are_explicit_and_versioned(catalog, monkeypatch):
    """Database-only setup must never install model runtimes or trigger login."""
    calls = []
    monkeypatch.setattr(ms2query_tool, "install", lambda *args: calls.append(args[:2]))
    monkeypatch.setattr(mist_tool, "install", unexpected)
    monkeypatch.setattr(sirius_tool, "install", unexpected)
    monkeypatch.setattr(catalog, "install", unexpected)
    result = doctor.setup(catalog, {"sources": ["ms2query_neg"]})
    assert calls == [("NEG", {"confirm": ms2query_tool.VERSION})]
    assert result["errors"]  # The fake worker did not actually install the model.


def test_cli_download_modes(catalog, monkeypatch):
    """Only --all includes private model installers."""
    jobs = []

    def fake_setup(target, settings, report_progress):
        assert target is catalog
        jobs.append(set(settings["sources"]))
        report_progress(100, "done")
        return {"errors": []}

    monkeypatch.setattr(doctor, "setup", fake_setup)
    doctor._console_setup(catalog, False)
    doctor._console_setup(catalog, True)
    public = {*doctor.catalogs.INDEXES, *doctor.catalogs.PUBLIC}
    assert jobs[0] == public
    assert public.issubset(jobs[1])
    assert "ms2query_pos" in jobs[1] and "ms2query_neg" in jobs[1]
    assert "metlin" not in jobs[1] and "hmdb_ms" not in jobs[1]


def test_runtime_failure_reports_remedy(catalog, monkeypatch):
    """Missing native dependencies are visible without needing a network."""
    monkeypatch.setattr(doctor, "PACKAGES", ("nonexistent_package_for_doctor_test",))
    result = doctor.report(catalog)
    assert not result["ready"]
    runtime = indexed(result)["runtime"]
    assert runtime["state"] == "error" and "install.py" in runtime["detail"]


def test_setup_requires_local_desktop(catalog):
    """A hosted background job must not be able to start installations."""
    from metir.workflow import perform

    job = dict(
        task="doctor-setup", mode="POS", project={}, settings={"sources": ["bundled"]}
    )
    with pytest.raises(ValueError, match="local desktop"):
        perform(job, lambda *_: None)
    result = perform(dict(job, _catalog=catalog), lambda *_: None)
    assert indexed(result)["bundled"]["state"] == "ready" and not result["errors"]


def test_damaged_odds_weights_are_reported(tmp_path, monkeypatch):
    """A cut file must not look ready until the first Auto-match fails."""
    from metir import open_world

    def state():
        items = doctor.report(catalogs.Catalog(tmp_path))["items"]
        return next(i for i in items if i["id"] == "open_world")

    assert state()["state"] == "ready"
    broken = tmp_path / "open_world.npz"
    broken.write_bytes(open_world.DATA.read_bytes()[:5000])
    monkeypatch.setattr(open_world, "DATA", broken)
    open_world.model.cache_clear()
    try:
        assert state()["state"] == "error" and "Reinstall" in state()["detail"]
    finally:
        open_world.model.cache_clear()
