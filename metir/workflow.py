"""Background work shared by matrix import, preprocessing and statistical views."""

import base64
import secrets
import threading
import time

from . import io


def perform(data, progress):
    """Compute on a private request copy. Only a successful result is published."""
    mode = data["mode"]
    if mode not in ("POS", "NEG"):
        raise ValueError("Choose POS or NEG.")
    project, task = data["project"], data["task"]
    options = data.get("settings", {})
    progress(2, "Validating inputs")
    if task == "dual":
        from .dual import run

        return run(project, options, progress)
    if task == "pathways":
        from .pathways import run

        return run(project, mode, options, progress)
    if task == "scan":
        from .reference import scan

        return scan(project, mode, options, progress)
    if task == "insights":
        from .insights import run

        return run(project, mode, options, progress)
    if task == "mzmine":
        return io.add(
            project,
            mode,
            task,
            data["name"],
            base64.b64decode(data["bytes"]),
            progress,
            mapping=data.get("mapping"),
        )
    if task == "processing":
        from .preprocess import run

        return run(project, mode, options, progress)
    if task == "pca":
        from .study_pca import run

        return run(project, mode, options, progress)
    if task == "fit":
        return io.analyse(
            project,
            mode,
            options["factors"],
            options["permutations"],
            options["scaling"],
            progress,
        )
    if task == "explore":
        from .stats import explore

        progress(12, "Selecting biological samples")
        features, samples = io.analysis_inputs(project, mode)
        progress(35, "Fitting PCA and Welch tests")
        return explore(
            features,
            samples,
            options["factor"],
            options["contrasts"],
            options["normalization"],
            options["missing"],
            options["scaling"],
            progress,
        )
    raise ValueError("Unknown workflow step.")


class Jobs:
    """Poll a private token. Bound concurrent work and release abandoned results."""

    def __init__(self):
        self._lock = threading.Lock()
        self._jobs = {}

    def begin(self, data):
        """Start work without blocking the server or the desktop event loop."""
        key = secrets.token_hex(24)
        with self._lock:
            if len(self._jobs) >= 4:
                raise ValueError("Four active analyses. Wait for one to finish.")
            self._jobs[key] = dict(
                percent=0, message="Preparing", done=False, touched=time.monotonic()
            )

        def update(percent, message, **extra):
            """Check cooperative cancellation at each processing milestone."""
            with self._lock:
                job = self._jobs.get(key)
                if job is None or time.monotonic() - job["touched"] > 600:
                    self._jobs.pop(key, None)
                    raise InterruptedError("Analysis cancelled.")
                job.update(percent=max(0, min(100, percent)), message=message, **extra)

        def worker():
            """Leave failed analyses and expired tabs with no partial result."""
            try:
                result = perform(data, update)
                update(100, "Complete", done=True, result=result)
            except Exception as exc:
                with self._lock:
                    if key in self._jobs:
                        self._jobs[key].update(
                            done=True, error=str(exc) or "Analysis failed."
                        )
            finally:
                # The job can be collected once. A closed tab cannot pin a matrix forever.
                timer = threading.Timer(600, self.cancel, args=(key,))
                timer.daemon = True
                timer.start()

        threading.Thread(target=worker, daemon=True).start()
        return dict(token=key)

    def poll(self, key):
        """Read only progress until the final response is ready."""
        with self._lock:
            job = self._jobs.get(key)
            if job is None:
                raise ValueError("Analysis expired or cancelled.")
            job["touched"] = time.monotonic()
            if job["done"]:
                self._jobs.pop(key)
            return job.copy()

    def cancel(self, key):
        """A cancelled worker cannot publish over a later fit."""
        with self._lock:
            self._jobs.pop(key, None)
        return {}
