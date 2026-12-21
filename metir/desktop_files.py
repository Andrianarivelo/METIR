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
from datetime import datetime, timezone
from pathlib import Path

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

    def remember(self, path: Path, title: str = "") -> None:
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
            self._write(data)

    def forget(self, path: str) -> None:
        """Remove one entry, for example after the file was deleted."""
        with self.lock:
            data = self._read()
            data["recent"] = [r for r in data.get("recent", []) if r.get("path") != path]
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
        if not path.is_file():
            self.forget(str(path))
            raise ValueError(f"{path.name} no longer exists.")
        raw = path.read_bytes()
        project = json.loads(raw)
        if not isinstance(project, dict) or project.get("version") != 1:
            raise ValueError("Choose a METIR v1 project.")
        self.remember(path, project.get("title", ""))
        head = json.dumps(dict(path=str(path), name=path.name))[:-1]
        return head.encode("utf-8") + b',"project":' + raw + b"}"

    def save(self, data: dict) -> dict:
        """Write the study to its known path, or ask for one with Save as."""
        project = data["project"]
        if not isinstance(project, dict) or project.get("version") != 1:
            raise ValueError("Incomplete project snapshot.")
        if data.get("path") and not data.get("saveAs"):
            path = self.known(data["path"])
        else:
            suggested = _filename(data.get("name") or project.get("title") or "study")
            path = self._ask(lambda b: b.save_path(suggested))
            if path is None:
                return dict(cancelled=True)
            if path.suffix.lower() not in SUFFIXES:
                path = path.with_name(path.name + ".metir")
        content = json.dumps(project, separators=(",", ":"), ensure_ascii=False)
        _atomic_write(path, content.encode("utf-8"))
        self.remember(path, project.get("title", ""))
        return dict(path=str(path), name=path.name, bytes=path.stat().st_size)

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
    keep = "".join(c if c.isalnum() or c in " -_.()" else "_" for c in title).strip(" .")
    return (keep or "study")[:80] + ".metir"


def _atomic_write(path: Path, content: bytes) -> None:
    """Write next to the target, flush to disk, then replace in one step."""
    path = Path(path)
    handle, temp = tempfile.mkstemp(prefix="." + path.name, suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    except BaseException:
        try:
            os.unlink(temp)
        except OSError:
            pass
        raise
