"""Study files from native dialogs: allowlist, atomic saves, recent list and view settings."""

import json
from pathlib import Path

import pytest

from metir.desktop_files import MAX_RECENT, StudyFiles, _filename


class Bridge:
    """Stands in for the Qt dialogs. Each call pops the next answer."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.zooms = []

    def open_path(self):
        return self.answers.pop(0)

    def save_path(self, suggested):
        self.suggested = suggested
        return self.answers.pop(0)

    def zoom(self, factor):
        self.zooms.append(factor)


def study(title="Plasma", **extra):
    """Minimal v1 project with an Auto-match result and one pinned feature."""
    return dict(
        version=1,
        title=title,
        features={"POS/1": {"key": "POS/1", "reference": {"name": "Caffeine", "method": "manual"}}},
        matching={"POS": {"rows": [{"key": "POS/1", "rank": 1, "score": 91.5}]}},
        **extra,
    )


def test_save_as_then_save_overwrites_without_asking(tmp_path):
    files = StudyFiles(tmp_path)
    target = tmp_path / "out" / "study.metir"
    target.parent.mkdir()
    files.bridge = Bridge(str(target))
    first = files.save(dict(project=study(), saveAs=True, name="Plasma.metir"))
    assert first["path"] == str(target.resolve())
    assert files.bridge.suggested == "Plasma.metir"
    saved = json.loads(target.read_text(encoding="utf-8"))
    # Auto-match rows and pins are written exactly as sent.
    assert saved["matching"] == study()["matching"]
    assert saved["features"]["POS/1"]["reference"]["method"] == "manual"
    # A second save to the known path asks nothing and replaces the file.
    files.save(dict(project=study("Renamed"), path=first["path"]))
    assert json.loads(target.read_text(encoding="utf-8"))["title"] == "Renamed"
    assert not list(target.parent.glob("*.tmp"))


def test_unknown_paths_are_refused(tmp_path):
    files = StudyFiles(tmp_path)
    files.bridge = Bridge()
    with pytest.raises(ValueError, match="Choose the file again"):
        files.save(dict(project=study(), path=str(tmp_path / "elsewhere.metir")))
    with pytest.raises(ValueError, match="Choose the file again"):
        files.open(dict(path=str(tmp_path / "elsewhere.metir")))


def test_open_returns_original_bytes_and_remembers(tmp_path):
    source = tmp_path / "given.metir"
    text = json.dumps(study("Given"))
    source.write_text(text, encoding="utf-8")
    files = StudyFiles(tmp_path)
    files.bridge = Bridge(str(source))
    reply = json.loads(files.open({}))
    assert reply["name"] == "given.metir" and reply["project"] == json.loads(text)
    assert [r["name"] for r in files.recent()] == ["given.metir"]
    # Reopening by path is now allowed.
    assert json.loads(files.open(dict(path=reply["path"])))["project"]["title"] == "Given"


def test_open_rejects_non_studies_and_cancel(tmp_path):
    bad = tmp_path / "notes.metir"
    bad.write_text('{"version": 2}', encoding="utf-8")
    files = StudyFiles(tmp_path)
    files.bridge = Bridge(None, str(bad))
    assert json.loads(files.open({})) == {"cancelled": True}
    with pytest.raises(ValueError, match="METIR v1"):
        files.open({})


def test_save_adds_suffix_and_cancel_writes_nothing(tmp_path):
    files = StudyFiles(tmp_path)
    files.bridge = Bridge(None, str(tmp_path / "noext"))
    assert files.save(dict(project=study(), saveAs=True)) == {"cancelled": True}
    out = files.save(dict(project=study(), saveAs=True))
    assert out["name"] == "noext.metir" and Path(out["path"]).is_file()


def test_recent_is_bounded_and_skips_missing(tmp_path):
    files = StudyFiles(tmp_path)
    for i in range(MAX_RECENT + 3):
        path = tmp_path / f"s{i}.metir"
        path.write_text("{}", encoding="utf-8")
        files.remember(path)
    rows = files.recent()
    assert len(rows) == MAX_RECENT and rows[0]["name"] == f"s{MAX_RECENT + 2}.metir"
    (tmp_path / rows[0]["name"]).unlink()
    assert len(files.recent()) == MAX_RECENT - 1


def test_without_bridge_dialogs_are_refused(tmp_path):
    files = StudyFiles(tmp_path)
    assert files.info()["native"] is False
    with pytest.raises(ValueError, match="desktop window"):
        files.save(dict(project=study(), saveAs=True))


def test_view_preferences_are_clamped_and_forwarded(tmp_path):
    files = StudyFiles(tmp_path)
    files.bridge = Bridge()
    assert files.set_preferences(dict(zoom=9, compactNav=1, other="x")) == dict(
        zoom=2.0, compactNav=True
    )
    assert files.bridge.zooms == [2.0]
    assert StudyFiles(tmp_path).preferences() == dict(zoom=2.0, compactNav=True)


def test_damaged_store_is_ignored(tmp_path):
    (tmp_path / "recent_files.json").write_text("not json", encoding="utf-8")
    assert StudyFiles(tmp_path).recent() == []


def test_filename_is_safe():
    assert _filename('a/b:c*"d') == "a_b_c__d.metir"
    assert _filename("  ") == "study.metir"
    assert _filename("Plasma.metir") == "Plasma.metir"
