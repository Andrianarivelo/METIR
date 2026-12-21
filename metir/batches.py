"""Short-lived LC-MS jobs, scoped to one random capability per browser tab."""

import secrets
import threading
import time
from collections import deque
from tempfile import SpooledTemporaryFile

from . import raw
from .lcms import Parameters, assemble, process, validate_name


class Batches:
    """Track independent injections by index, preserving the user's input order."""

    capabilities = staticmethod(raw.capabilities)
    install = staticmethod(raw.install)

    def __init__(self):
        self._active = {}
        # A browser may poll while the HTTP worker is still serializing a
        # completed study. Remember only recent tokens, never the study data.
        self._finished = deque(maxlen=32)
        # Processed injections of recent alignments, kept in memory only for
        # this app session. They let the sample manager remove or replace
        # injections and re-align exactly, without reading the files again.
        self._kept = {}
        self._lock = threading.Lock()

    # Aligned batches held in memory at most, oldest dropped first. Re-aligned
    # batches share the same run objects, so this does not multiply memory.
    KEEP = 4

    def begin(self, data):
        """Check the whole selection before any multi-GB binary uploads."""
        opts = Parameters.parse(data["settings"])
        mode = data["mode"]
        if mode not in ("POS", "NEG"):
            raise ValueError("Choose POS or NEG.")
        names = data["names"]
        reused = self._reuse(data.get("reuse"), mode, opts, names)
        if not isinstance(names, list) or not (names or reused):
            raise ValueError("Select one or more injections.")
        for name in names:
            validate_name(name)
        if len(set(names)) != len(names):
            raise ValueError("Select distinct file names.")
        if (
            any(n.lower().endswith(".raw") for n in names)
            and not raw.capabilities()["available"]
        ):
            raise ValueError(
                "Install ThermoRawFileParser in LC-MS setup or import converted mzML."
            )
        workers = data.get("workers", 1)
        if type(workers) is not int or workers not in (1, 2):
            raise ValueError("Choose one or two parallel injections.")
        key = secrets.token_hex(24)
        with self._lock:
            self._active[key] = dict(
                mode=mode,
                settings=opts,
                names=names,
                reused=reused,
                order=[n for n in data.get("order") or [] if isinstance(n, str)],
                runs={},
                busy={},
                workers=min(workers, len(names)),
                started=time.monotonic(),
            )
            self._expiry(key)
        return {"token": key}

    def cached(self, data):
        """Report which injections of an aligned batch are still in memory."""
        with self._lock:
            kept = self._kept.get(data.get("batch") or "")
            return {"names": sorted(kept["runs"]) if kept else []}

    def _reuse(self, reuse, mode, opts, names):
        """Return cached runs to re-align with new uploads, by file name.

        A freshly uploaded file with the same name replaces the cached one.
        Re-alignment must use the original settings, otherwise cached peak
        lists and new ones would come from different detection thresholds.
        """
        if not reuse:
            return {}
        keep = reuse.get("keep")
        if not isinstance(keep, list) or len(set(keep)) != len(keep):
            raise ValueError("Select distinct injections to keep.")
        with self._lock:
            kept = self._kept.get(reuse.get("batch") or "")
        if not kept or kept["mode"] != mode:
            raise ValueError(
                "The processed injections are no longer in memory. "
                "Select the original files again."
            )
        if kept["settings"] != opts:
            raise ValueError("Re-alignment must use the original parameters.")
        missing = [n for n in keep if n not in kept["runs"]]
        if missing:
            raise ValueError("Select the original files for " + ", ".join(missing))
        return {n: kept["runs"][n] for n in keep if n not in names}

    def _expiry(self, key):
        """Clear abandoned partial uploads even if the tab was closed."""
        self._active[key]["touched"] = time.monotonic()

        def expire():
            with self._lock:
                if key not in self._active:
                    return
                job = self._active[key]
                if job["busy"] or time.monotonic() - job["touched"] < 900:
                    self._expiry(key)
                else:
                    self._active.pop(key, None)

        timer = threading.Timer(901, expire)
        timer.daemon = True
        timer.start()

    def abort(self, key):
        """Invalidate the token. Active stages stop at the next progress check."""
        with self._lock:
            self._active.pop(key, None)
        return {}

    def status(self, key):
        """Return measured progress without copying any chromatograms or spectra."""
        with self._lock:
            job = self._active.get(key)
            if not job and key in self._finished:
                return {"finished": True}
            if not job:
                raise ValueError("LC-MS batch expired.")
            runs = job["runs"]
            steps = [job["busy"][i] for i in sorted(job["busy"])]
            total = len(job["names"])
            return dict(
                completed=len(runs),
                total=total,
                progress=(len(runs) + sum(s["progress"] for s in steps)) / (total + 1),
                steps=steps,
                peaks=sum(r["summary"]["peaks"] for r in runs.values()),
                scans=sum(r["summary"]["scans"] for r in runs.values()),
            )

    def _reporter(self, key, index, name):
        """Replace an immutable snapshot for this file on each milestone."""

        def update(fraction, stage):
            with self._lock:
                job = self._active.get(key)
                if not job:
                    raise ValueError("LC-MS batch cancelled.")
                job["busy"][index] = dict(name=name, stage=stage, progress=fraction)

        return update

    def add(self, key, reader, length, index=None):
        """Accept a bounded upload and process it in this HTTP worker."""
        with self._lock:
            job = self._active.get(key)
            if not job or len(job["busy"]) >= job["workers"]:
                raise ValueError("LC-MS batch expired or already running.")
            # Sequential clients can omit the index. Concurrent requests use
            # explicit positions, independent of the order in which they arrive.
            slot = int(index) if index is not None else len(job["runs"])
            if (
                not 0 <= slot < len(job["names"])
                or slot in job["busy"]
                or slot in job["runs"]
            ):
                raise ValueError("Unknown or duplicate injection index.")
            name = job["names"][slot]
            job["busy"][slot] = dict(name=name, stage="Receiving injection", progress=0)
        progress = self._reporter(key, slot, name)

        def chunks():
            """Read only the declared request body. Never buffer the whole file."""
            remaining = length
            while remaining:
                block = reader.read(min(remaining, 1024**2))
                if not block:
                    raise ValueError("Incomplete injection transfer.")
                remaining -= len(block)
                progress(0.1 * (length - remaining) / length, "Receiving injection")
                yield block

        try:
            if name.lower().endswith(".raw"):
                # The converter makes its own private, seekable copy.
                run = process(chunks(), name, job["mode"], job["settings"], progress)
            else:
                with SpooledTemporaryFile(max_size=16 * 1024**2) as upload:
                    for block in chunks():
                        upload.write(block)
                    upload.seek(0)
                    run = process(upload, name, job["mode"], job["settings"], progress)
            with self._lock:
                if key not in self._active:
                    raise ValueError("LC-MS batch cancelled.")
                job["runs"][slot] = run
                job["busy"].pop(slot)
                job["touched"] = time.monotonic()
            return {
                "name": name,
                "peaks": len(run["peaks"]),
                "scans": run["summary"]["scans"],
            }
        except Exception as exc:
            self.abort(key)
            raise ValueError(f"{name} · {exc}") from exc

    def finish(self, key):
        """Publish a single complete result after deterministic alignment."""
        with self._lock:
            job = self._active.get(key)
            if not job or job["busy"] or len(job["runs"]) != len(job["names"]):
                raise ValueError("Run every injection before alignment.")
            job["busy"][-1] = dict(name="Alignment", stage="Starting", progress=0)
            runs = [job["runs"][i] for i in range(len(job["names"]))] + list(
                job["reused"].values()
            )
            # List kept injections in their previous order, new ones last.
            order = {n: i for i, n in enumerate(job["order"])}
            runs.sort(key=lambda r: order.get(r["summary"]["name"], len(order)))
        alignment = time.monotonic()
        try:
            result = assemble(
                runs, job["mode"], job["settings"], self._reporter(key, -1, "Alignment")
            )
            completed = time.monotonic()
            result["raw"][job["mode"]].update(
                workers=job["workers"],
                elapsedSeconds=round(completed - job["started"], 3),
                alignmentSeconds=round(completed - alignment, 3),
            )
            batch = secrets.token_hex(16)
            result["raw"][job["mode"]]["batch"] = batch
            with self._lock:
                if key not in self._active:
                    raise ValueError("LC-MS batch cancelled.")
                self._finished.append(key)
                self._kept[batch] = dict(
                    mode=job["mode"],
                    settings=job["settings"],
                    runs={r["summary"]["name"]: r for r in runs},
                )
                while len(self._kept) > self.KEEP:
                    self._kept.pop(next(iter(self._kept)))
            return result
        finally:
            self.abort(key)
