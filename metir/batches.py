"""Short-lived LC-MS jobs, scoped to one random capability per browser tab."""

import secrets
from tempfile import SpooledTemporaryFile
import threading
import time
from .lcms import Parameters, assemble, process


class Batches:
    def __init__(self):
        self._active = {}
        self._lock = threading.Lock()

    def begin(self, data):
        opts = Parameters.parse(data["settings"])
        mode = data["mode"]
        if mode not in ("POS", "NEG"):
            raise ValueError("Choose POS or NEG.")
        names = data["names"]
        if not isinstance(names, list) or not names or len(set(names)) != len(names):
            raise ValueError("Select distinct file names.")
        key = secrets.token_hex(24)
        with self._lock:
            self._active[key] = dict(
                mode=mode, settings=opts, names=names, runs=[], busy=False
            )
            self._expiry(key)
        return {"token": key}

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
        with self._lock:
            self._active.pop(key, None)
        return {}

    def add(self, key, reader, length):
        with self._lock:
            job = self._active.get(key)
            if not job or job["busy"] or len(job["runs"]) >= len(job["names"]):
                raise ValueError("LC-MS batch expired or already running.")
            job["busy"] = True
        name = job["names"][len(job["runs"])]
        try:
            # Browser files arrive as binary, never as multi-GB JSON/base64.
            # Large runs spill to an anonymous temporary file deleted on close.
            with SpooledTemporaryFile(max_size=16 * 1024**2) as raw:
                while length:
                    chunk = reader.read(min(length, 1024**2))
                    if not chunk:
                        raise ValueError("Incomplete mzML transfer.")
                    raw.write(chunk)
                    length -= len(chunk)
                raw.seek(0)
                run = process(raw, name, job["mode"], job["settings"])
            with self._lock:
                job["runs"].append(run)
                job.update(busy=False, touched=time.monotonic())
            return {
                "name": name,
                "peaks": len(run["peaks"]),
                "scans": run["summary"]["scans"],
            }
        except Exception as exc:
            self.abort(key)
            raise ValueError(f"{name} · {exc}") from exc

    def finish(self, key):
        with self._lock:
            job = self._active.pop(key, None)
        if not job or job["busy"] or len(job["runs"]) != len(job["names"]):
            raise ValueError("Run every injection before alignment.")
        return assemble(job["runs"], job["mode"], job["settings"])
