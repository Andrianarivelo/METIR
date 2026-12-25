"""Study files chosen in native dialogs, recent files and desktop view preferences.

The browser never sends an arbitrary filesystem path that the server then
reads or writes. A path becomes usable only after the person picked it in a
native Open or Save dialog of the desktop shell. Those paths are remembered in
a small allowlist (the recent-files list) next to the local study library, so
File > Open recent and a silent File > Save can reuse them in later sessions.

Hosted previews and plain browsers have no dialog bridge. There, the studio
falls back to the browser's own file chooser and downloads.
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
import unicodedata
from datetime import datetime, timezone
from hashlib import file_digest, sha256
from pathlib import Path

from .study_metadata import SCHEMA, study_metadata

# --- Configuration ---------------------------------------------------------
MAX_RECENT = 12  # entries kept in File > Open recent
SUFFIXES = (".metir", ".json")  # study formats accepted by Open and Save
ZOOM_RANGE = (0.5, 2.0)  # bounds for the stored desktop zoom factor


class DialogBridge:
    """Interface the desktop shell implements to show native file dialogs.

    Each method runs on a server thread and must block until the person has
    answered. It returns an absolute path string, or None when cancelled.
    """

    def open_path(self) -> str | None:  # pragma: no cover - interface
        raise NotImplementedError

    def save_path(self, suggested: str) -> str | None:  # pragma: no cover
        raise NotImplementedError

    def zoom(self, factor: float) -> None:  # pragma: no cover - optional
        """Apply a page zoom factor natively. Optional for a bridge."""


class StudyFiles:
    """Recent study files and the dialog bridge for one local server.

    Parameters
    ----------
    folder : Path
        Folder of the local study library. ``recent_files.json`` is stored there.
    """

    def __init__(self, folder: Path):
        self.store = Path(folder) / "recent_files.json"
        self.bridge: DialogBridge | None = None
        # One dialog at a time. Two windows racing for a dialog would be confusing.
        self.dialog_lock = threading.Lock()
        self.lock = threading.Lock()
        # Serialize opens and saves without holding a lock across the GUI dialog.
        self.io_lock = threading.Lock()
        self._revisions = {}

    # ------------------------------------------------------------------ store
    def _read(self) -> dict:
        """Load the store, tolerating a missing or damaged file."""
        try:
            data = json.loads(self.store.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _write(self, data: dict) -> None:
        """Replace the store atomically so a crash never leaves half a file."""
        self.store.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        _atomic_write(self.store, json.dumps(data, indent=1).encode("utf-8"))

    def remember(self, path: Path, title: str = "", *, update_folder=True) -> None:
        """Move a dialog-chosen path to the top of the recent list."""
        key = str(Path(path).resolve())
        with self.lock:
            data = self._read()
            rows = [r for r in data.get("recent", []) if r.get("path") != key]
            rows.insert(
                0,
                dict(
                    path=key,
                    name=Path(key).name,
                    title=str(title)[:150],
                    stamp=datetime.now(timezone.utc).isoformat(),
                ),
            )
            data["recent"] = rows[:MAX_RECENT]
            if update_folder:
                data["lastFolder"] = str(Path(key).parent)
            self._write(data)

    def start_folder(self) -> str:
        """Use the last directory chosen for any file, including imports."""
        state = self._read()
        candidates = [state.get("lastFolder")]
        candidates += [
            str(Path(row["path"]).parent)
            for row in state.get("recent", [])
            if isinstance(row, dict) and isinstance(row.get("path"), str)
        ]
        for folder in candidates:
            if (
                isinstance(folder, str)
                and Path(folder).is_absolute()
                and Path(folder).is_dir()
            ):
                return folder
        return str(Path.home())

    def remember_folder(self, directory: Path) -> None:
        """Remember a GUI choice without granting read/write access to the files."""
        folder = Path(directory).absolute()
        if not folder.is_dir():
            return
        with self.lock:
            state = self._read()
            if state.get("lastFolder") != str(folder):
                state["lastFolder"] = str(folder)
                self._write(state)

    def forget(self, path: str) -> None:
        """Remove one entry, for example after the file was deleted."""
        with self.lock:
            data = self._read()
            data["recent"] = [
                r for r in data.get("recent", []) if r.get("path") != path
            ]
            self._write(data)

    def recent(self) -> list[dict]:
        """Recent files that still exist, newest first."""
        rows = []
        for r in self._read().get("recent", []):
            path = Path(r.get("path", ""))
            if path.is_file():
                rows.append({**r, "size": path.stat().st_size})
        return rows

    def known(self, path: str) -> Path:
        """Return the path only if a native dialog produced it earlier."""
        key = str(Path(path).resolve())
        if not any(r.get("path") == key for r in self._read().get("recent", [])):
            raise ValueError("Choose the file again with File > Open or Save as.")
        return Path(key)

    # ------------------------------------------------------------ preferences
    def preferences(self) -> dict:
        return dict(self._read().get("view", {}))

    def set_preferences(self, view: dict) -> dict:
        """Store a few view settings. Only known keys and safe values are kept."""
        clean = {}
        if "zoom" in view:
            zoom = float(view["zoom"])
            clean["zoom"] = min(max(zoom, ZOOM_RANGE[0]), ZOOM_RANGE[1])
        if "compactNav" in view:
            clean["compactNav"] = bool(view["compactNav"])
        if "autoSave" in view:
            clean["autoSave"] = bool(view["autoSave"])
        with self.lock:
            data = self._read()
            data["view"] = {**data.get("view", {}), **clean}
            self._write(data)
        if "zoom" in clean and self.bridge:
            self.bridge.zoom(clean["zoom"])
        return data["view"]

    # ------------------------------------------------------------------ files
    def info(self) -> dict:
        return dict(native=self.bridge is not None, view=self.preferences())

    def open(self, data: dict) -> bytes:
        """Return ``{"path","name","project"}`` as JSON bytes, read without copying.

        ``data["path"]`` reopens a recent file. Without it, the native Open
        dialog asks for one. The project text is checked once and then sent as
        is, so a large study is not decoded and encoded twice.
        """
        if data.get("path"):
            path = self.known(data["path"])
        else:
            path = self._ask(lambda b: b.open_path())
            if path is None:
                return b'{"cancelled":true}'
        if path.suffix.lower() not in SUFFIXES:
            raise ValueError("Choose a .metir study file.")
        with self.io_lock:
            if not path.is_file():
                self.forget(str(path))
                raise ValueError(f"{path.name} no longer exists.")
            raw = path.read_bytes()
            project = json.loads(raw)
            if not isinstance(project, dict) or project.get("version") != 1:
                raise ValueError("Choose a METIR v1 project.")
            self.remember(path, project.get("title", ""))
            revision = self._revisions[path] = sha256(raw).hexdigest()
        head = json.dumps(dict(path=str(path), name=path.name, revision=revision))[:-1]
        # A leading UTF-8 BOM is valid at file start only, not inside a JSON object.
        return (
            head.encode("utf-8")
            + b',"project":'
            + raw.removeprefix(b"\xef\xbb\xbf")
            + b"}"
        )

    def save(self, data: dict) -> dict:
        """Write the study to its known path, or ask for one with Save as."""
        project = data["project"]
        if isinstance(project, str):
            raw = project.encode("utf-8")
            project = json.loads(raw)
        else:
            raw = json.dumps(
                project, separators=(",", ":"), ensure_ascii=False, allow_nan=False
            ).encode("utf-8")
        if not isinstance(project, dict) or project.get("version") != 1:
            raise ValueError("Incomplete project snapshot.")
        linked = bool(data.get("path") and not data.get("saveAs"))
        if linked:
            path = self.known(data["path"])
        else:
            suggested = _filename(data.get("name") or project.get("title") or "study")
            path = self._ask(lambda b: b.save_path(suggested))
            if path is None:
                return dict(cancelled=True)
            if path.suffix.lower() not in SUFFIXES:
                path = path.with_name(path.name + ".metir")
                if path.exists() or path.is_symlink():
                    raise ValueError(
                        f"{path.name} already exists. Select that file explicitly."
                    )
        if path.name.lower().endswith(".metadata.json") or path == self.store.resolve():
            raise ValueError(
                "Choose a study name other than a metadata or preferences file."
            )
        companion = path.with_suffix(".metadata.json")
        metadata = study_metadata(project, path.name, raw)
        detail = json.dumps(
            metadata, indent=2, ensure_ascii=False, allow_nan=False
        ).encode("utf-8")
        with self.io_lock:
            revision = (
                (data.get("revision") or self._revisions.get(path)) if linked else None
            )
            _save_pair(path, raw, companion, detail, revision)
            self._revisions[path] = metadata["sha256"]
            # A background save must not undo the most recent import folder.
            self.remember(path, project.get("title", ""), update_folder=not linked)
        return dict(
            path=str(path),
            name=path.name,
            bytes=len(raw),
            metadata=str(companion),
            revision=metadata["sha256"],
        )

    def _ask(self, call) -> Path | None:
        """Run one native dialog through the bridge, serialised across requests."""
        if self.bridge is None:
            raise ValueError("Native file dialogs need the METIR desktop window.")
        if not self.dialog_lock.acquire(timeout=1):
            raise ValueError("Another file dialog is already open.")
        try:
            answer = call(self.bridge)
        finally:
            self.dialog_lock.release()
        return Path(answer).resolve() if answer else None


def _filename(title: str) -> str:
    """A safe default file name derived from the study title or a file name."""
    for suffix in SUFFIXES:
        if title.lower().endswith(suffix):
            title = title[: -len(suffix)]
    keep = "".join(
        c if c.isalnum() or c in " -_.()" or unicodedata.category(c)[0] == "M" else "_"
        for c in unicodedata.normalize("NFC", title)
    ).strip(" .")
    # File systems count bytes. Leave room for the metadata and temporary suffix.
    keep = keep[:80].encode("utf-8")[:180].decode("utf-8", "ignore").strip(" .")
    return (keep or "study") + ".metir"


def _atomic_write(path: Path, content: bytes) -> None:
    """Write next to the target, flush to disk, then replace in one step."""
    staged = _stage(path, content)
    try:
        os.replace(staged, path)
    finally:
        staged.unlink(missing_ok=True)


def _stage(path: Path, content: bytes) -> Path:
    """Fully materialize one new file before replacing either of the originals."""
    path = Path(path)
    handle, temp = tempfile.mkstemp(
        prefix="." + path.name, suffix=".tmp", dir=path.parent
    )
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        return Path(temp)
    except BaseException:
        try:
            os.unlink(temp)
        except OSError:
            pass
        raise


def _previous_metadata(path: Path, companion: Path) -> bytes | None:
    """Do not overwrite a foreign, user-authored or symlinked JSON file."""
    if not companion.is_symlink():
        if not companion.exists():
            return None
        if companion.is_file():
            previous = companion.read_bytes()
            try:
                record = json.loads(previous)
            except ValueError:
                record = None
            if (
                isinstance(record, dict)
                and record.get("schema") == SCHEMA
                and record.get("studyFile") == path.name
            ):
                return previous
    raise ValueError(
        f"{companion.name} belongs to another file. Choose Save as and a different study name."
    )


def _matches_revision(path: Path, revision: str) -> bool:
    """Check edits by another window or program without loading a second study."""
    if not path.is_file() or path.is_symlink():
        return False
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest() == revision


def _save_pair(
    path: Path, raw: bytes, companion: Path, detail: bytes, revision: str | None
) -> None:
    """Publish the study last, with rollback if the second replace fails.

    The study is a complete snapshot even if the device loses power between
    renames. The sidecar hash identifies exactly which snapshot it describes.
    """
    previous = _previous_metadata(path, companion)
    staged = _stage(path, raw)
    try:
        if revision is not None and not _matches_revision(path, revision):
            raise ValueError(
                f"{path.name} changed or moved since it was opened. "
                "Choose Save as to preserve your changes in another file."
            )
        _atomic_write(companion, detail)
        try:
            os.replace(staged, path)
        except BaseException:
            if previous is None:
                companion.unlink(missing_ok=True)
            else:
                _atomic_write(companion, previous)
            raise
    finally:
        staged.unlink(missing_ok=True)
