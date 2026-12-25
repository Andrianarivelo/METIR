"""Study files from native dialogs: allowlist, atomic saves, recent list and view settings."""

import json
import os
from hashlib import sha256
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
        features={
            "POS/1": {
                "key": "POS/1",
                "reference": {"name": "Caffeine", "method": "manual"},
            }
        },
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
    assert (
        json.loads(files.open(dict(path=reply["path"])))["project"]["title"] == "Given"
    )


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
    assert _filename("E\u0301tude plasma β") == "Étude plasma β.metir"
    assert _filename("हिन्दी") == "हिन्दी.metir"


@pytest.mark.parametrize("letter", ["A", "é", "血", "\U00020000"])
def test_a_long_title_in_any_script_can_be_saved(tmp_path, letter):
    """The metadata and temporary names add to the limit of 255 bytes."""
    path = tmp_path / _filename(letter * 100)
    assert path.stem == letter * len(path.stem) and len(path.stem) >= 45
    files = StudyFiles(tmp_path / "library")
    files.bridge = Bridge(str(path))
    files.save(dict(project=study(letter * 100), saveAs=True, name=letter * 100))
    assert files.bridge.suggested == path.name
    assert path.is_file() and path.with_suffix(".metadata.json").is_file()


def test_full_snapshot_has_a_readable_settings_companion(tmp_path):
    """Last-run settings, editable settings and view can differ and must survive."""
    data = study(
        "Essai LC-MS²",
        workspace={"page": "search", "mode": "POS"},
        processingSettings={"POS": {"minQC": 3}},
        processing={"POS": {"settings": {"minQC": 5}, "matrix": [[100, 200]]}},
        models={
            "POS": [
                {
                    "term": "group",
                    "seed": 42,
                    "design": {
                        "factors": ["group"],
                        "blocks": ["subject"],
                        "depth": 1,
                    },
                    "scores": [100, 200],
                }
            ]
        },
        pca={"NEG": {"settings": {"components": 4}, "seed": 21}},
        matchSettings={"POS": {"pinPolicy": "shared", "matrix": "plasma"}},
        matchFiles={"POS": {"msp": {"name": "local.msp", "text": "raw reference"}}},
        files=[{"name": r"D:\private\sample.csv", "kind": "mzmine"}],
        figures=[{"settings": {"color": "teal"}, "svg": "<svg></svg>"}],
        samples={"POS": {"s1": {"subject": "private ID"}}},
        history=[{"label": "Fit", "time": "2026-01-01"}],
        siriusRuns={"POS": {"options": {"formula": True, "api_key": "do not copy"}}},
        ms2Link={"POS": {"rtWindow": 0.1, "ppm": 5}},
    )
    data["matching"]["POS"]["settings"] = {"pinPolicy": "strong", "preview": False}
    path = tmp_path / "plasma.run.metir"
    files = StudyFiles(tmp_path)
    files.bridge = Bridge(str(path))
    raw = json.dumps(data, ensure_ascii=False, indent=1)
    result = files.save(dict(project=raw))
    assert path.read_text(encoding="utf-8") == raw
    metadata = tmp_path / "plasma.run.metadata.json"
    assert result["metadata"] == str(metadata)
    summary = json.loads(metadata.read_bytes())
    assert summary["studyFile"] == path.name and summary["title"] == data["title"]
    assert (
        summary["sha256"] == result["revision"] == sha256(path.read_bytes()).hexdigest()
    )
    assert summary["counts"]["manual"] == summary["counts"]["samples"]["POS"] == 1
    assert summary["files"][0]["name"] == "sample.csv"
    settings = summary["settings"]
    assert settings["processingSettings"] == data["processingSettings"]
    assert settings["processing"]["POS"] == {"settings": {"minQC": 5}}
    assert settings["matchSettings"] == data["matchSettings"]
    assert (
        settings["matching"]["POS"]["settings"] == data["matching"]["POS"]["settings"]
    )
    assert settings["workspace"] == data["workspace"]
    assert settings["pca"] == data["pca"]
    assert settings["models"]["POS"][0]["design"]["blocks"] == ["subject"]
    assert settings["figures"] == [{"settings": {"color": "teal"}}]
    assert settings["siriusRuns"]["POS"]["options"] == {"formula": True}
    assert settings["ms2Link"] == data["ms2Link"]
    for private in ["private", "do not copy", "raw reference", "scores", "<svg>"]:
        assert private not in json.dumps(summary)
    restored = json.loads(files.open(dict(path=str(path))))
    assert restored["project"] == data and restored["revision"] == result["revision"]


def test_old_revision_and_external_changes_never_overwrite_a_study(tmp_path):
    """A second writer must start from a current snapshot or save a copy."""
    files = StudyFiles(tmp_path)
    target = tmp_path / "study.metir"
    files.bridge = Bridge(str(target))
    first = files.save(dict(project=study()))
    newer = files.save(
        dict(project=study("Newer"), path=first["path"], revision=first["revision"])
    )
    assert newer["revision"] != first["revision"]
    sidecar = Path(newer["metadata"])
    snapshot = sidecar.read_bytes()
    with pytest.raises(ValueError, match="changed or moved"):
        files.save(
            dict(project=study("Stale"), path=first["path"], revision=first["revision"])
        )
    assert json.loads(target.read_bytes())["title"] == "Newer"
    target.write_bytes(b"edited outside")
    with pytest.raises(ValueError, match="changed or moved"):
        files.save(dict(project=study("Stale"), path=first["path"]))
    assert target.read_bytes() == b"edited outside" and sidecar.read_bytes() == snapshot
    assert not list(tmp_path.glob("*.tmp"))


def test_conflicting_json_and_implicitly_added_extension_are_protected(tmp_path):
    """Never claim a pre-existing, unrelated metadata file or unseen filename."""
    target = tmp_path / "biology.metir"
    json_file = tmp_path / "biology.metadata.json"
    json_file.write_bytes(b'{"other":"project"}')
    files = StudyFiles(tmp_path)
    files.bridge = Bridge(str(target), str(json_file), str(tmp_path / "biology"))
    with pytest.raises(ValueError, match="belongs to another file"):
        files.save(dict(project=study()))
    assert not target.exists()
    with pytest.raises(ValueError, match="metadata"):
        files.save(dict(project=study()))
    assert json.loads(json_file.read_bytes()) == {"other": "project"}
    target.write_bytes(b"existing")
    with pytest.raises(ValueError, match="already exists"):
        files.save(dict(project=study()))
    assert target.read_bytes() == b"existing"


@pytest.mark.parametrize("fail_file", ["new", "existing", "metadata"])
def test_pair_rollback_on_write_error(tmp_path, monkeypatch, fail_file):
    """A full disk or locked destination cannot leave a mixed-version pair."""
    files = StudyFiles(tmp_path)
    target = tmp_path / "out.metir"
    companion = target.with_suffix(".metadata.json")
    files.bridge = Bridge(str(target), str(target))
    if fail_file != "new":
        files.save(dict(project=study()))
        original = (target.read_bytes(), companion.read_bytes())
    real_replace = os.replace

    def fail(source, destination):
        if destination == (companion if fail_file == "metadata" else target):
            raise PermissionError("locked")
        real_replace(source, destination)

    monkeypatch.setattr(os, "replace", fail)
    with pytest.raises(PermissionError, match="locked"):
        files.save(dict(project=study("New title")))
    if fail_file == "new":
        assert not target.exists() and not companion.exists()
    else:
        assert (target.read_bytes(), companion.read_bytes()) == original
    assert not list(tmp_path.glob("*.tmp"))


def test_last_folder_survives_restart_and_linked_save(tmp_path):
    """Automatic saves keep the folder used for the last explicit pick."""
    files = StudyFiles(tmp_path)
    target = tmp_path / "study.metir"
    files.bridge = Bridge(str(target))
    files.save(dict(project=study()))
    imported = tmp_path / "imported data"
    imported.mkdir()
    files.remember_folder(imported)
    files.set_preferences({"autoSave": True})
    files.save(dict(project=study("Auto"), path=str(target)))
    reopened = StudyFiles(tmp_path)
    assert reopened.preferences()["autoSave"] is True
    assert reopened.start_folder() == str(imported)
    with pytest.raises(ValueError, match="Choose the file again"):
        reopened.known(str(imported / "raw.csv"))
    imported.rmdir()
    assert reopened.start_folder() == str(tmp_path)


def test_native_imports_share_one_folder_without_authorizing_their_paths(
    tmp_path, monkeypatch
):
    """Test Qt HTML picker handling without showing any GUI or opening real files."""
    from metir.__main__ import _choose_files

    page = pytest.importorskip("PySide6.QtWebEngineCore").QWebEnginePage
    dialog = pytest.importorskip("PySide6.QtWidgets").QFileDialog
    mode = page.FileSelectionMode
    files = StudyFiles(tmp_path)
    start = tmp_path / "folder"
    start.mkdir()
    files.remember_folder(start)
    answers = [str(tmp_path / "1.raw"), str(tmp_path / "2.raw")]

    def multiple(win, title, initial, extensions):
        assert initial == str(start) and "*.raw" in extensions
        return answers, ""

    monkeypatch.setattr(dialog, "getOpenFileNames", multiple)
    assert (
        _choose_files(None, files, mode.FileSelectOpenMultiple, [], [".raw"]) == answers
    )
    assert files.start_folder() == str(tmp_path)
    assert not files.recent()
    monkeypatch.setattr(dialog, "getOpenFileName", lambda *args: ("", ""))
    assert _choose_files(None, files, mode.FileSelectOpen, [], ["text/csv"]) == []
    assert files.start_folder() == str(tmp_path)
    monkeypatch.setattr(dialog, "getExistingDirectory", lambda *args: str(start))
    assert _choose_files(None, files, mode.FileSelectUploadFolder, [], []) == [
        str(start)
    ]
    assert files.start_folder() == str(start)
