"""Same-origin API with ephemeral binary uploads. Bind to loopback in the native application."""

import base64
import functools
import json
import mimetypes
import shutil
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from . import io, chem
from .demo import demo
from .batches import Batches
from .fragment_link import FragmentBatch
from .workflow import Jobs, perform, preview
from .workspace import Library
from .desktop_files import StudyFiles
from .catalogs import Catalog

STATIC = Path(__file__).parent / "static"
LIMIT = 128 * 1024**2
# Large two-mode studies may contain several full result tables.
STUDY_LIMIT = 1024**3
demo = functools.lru_cache(maxsize=2)(demo)


def dispatch(path, data):
    if path == "/api/design":
        return preview(data)
    if path in ("/api/area-preview", "/api/spectra"):
        from . import openmsio

        content = base64.b64decode(data["bytes"], validate=True)
        if path == "/api/spectra":
            return openmsio.library(data["name"], content)
        table = openmsio.vendor_rows(data["name"], content)
        return {
            "columns": table["columns"],
            "first": table["rows"][0],
            "count": len(table["rows"]),
        }
    if path == "/api/offline":
        from .reference import lookup

        return lookup(data["query"])
    if path == "/api/sheet":
        from .metadata import prepare

        return prepare(data)
    if path == "/api/demo":
        return demo(dual=True) if data.get("dual") is True else demo()
    if path == "/api/new":
        return io.project(data.get("title", "New study")[:100])
    if path == "/api/draw":
        return dict(svg=chem.drawing(data["smiles"]))
    if path == "/api/pubchem":
        return chem.pubchem(data["key"])
    if path == "/api/subset":
        return io.subset(base64.b64decode(data["bytes"]), data["ids"], data["mode"])
    if path == "/api/classify":
        return chem.npclassifier(data["smiles"])
    if path == "/api/search":
        return chem.search(data["query"])
    p = data["project"]
    if path == "/api/block-pca":
        from .study_pca import block_scores

        return block_scores(p, data["mode"], data["keys"], data.get("factor", ""))
    if path in ("/api/explore", "/api/fit"):
        # Direct clients and cancellable UI jobs must use the same statistical code.
        return perform(
            dict(task=path.split("/")[-1], mode=data["mode"], project=p, settings=data),
            lambda *args: None,
        )
    if path == "/api/add":
        return io.add(
            p, data["mode"], data["kind"], data["name"], base64.b64decode(data["bytes"])
        )
    if path == "/api/confirm":
        return io.confirm(p, data["index"], data["term"].strip(), data["ids"])
    raise ValueError("Unknown request.")


class Handler(BaseHTTPRequestHandler):
    def local(self):
        """Persistent private studies and optional software are desktop-only."""
        return (
            not self.server.archive
            and self.server.server_address[0] == "127.0.0.1"
            and self.client_address[0] == "127.0.0.1"
            and self.headers.get("Host")
            in (
                f"127.0.0.1:{self.server.server_port}",
                f"localhost:{self.server.server_port}",
            )
        )

    def log_message(self, *args):
        pass

    def send(self, data, mime, status=200):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; object-src 'none'; base-uri 'none'",
        )
        try:
            self.end_headers()
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            # The user can leave a preview or restart the display while a
            # response is in flight. Never retry a completed project write.
            self.close_connection = True

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/api/info":
            return self.send(
                json.dumps(
                    dict(download=bool(self.server.archive), local=self.local())
                ).encode(),
                "application/json",
            )
        # Only expose the named release artifacts. Never expose the working tree,
        # project files or an arbitrary path passed by the browser.
        if self.server.archive and path in (
            "/METIR.zip",
            "/METIR-linux-x86_64.tar.gz",
            "/SHA256SUMS",
            "/tour.gif",
        ):
            artifact = self.server.archive.with_name(path[1:])
            if artifact.is_file():
                self.send_response(200)
                self.send_header(
                    "Content-Type",
                    {
                        ".zip": "application/zip",
                        ".gif": "image/gif",
                        ".gz": "application/gzip",
                    }.get(artifact.suffix, "text/plain"),
                )
                if artifact.suffix in (".zip", ".gz"):
                    self.send_header(
                        "Content-Disposition", f'attachment; filename="{artifact.name}"'
                    )
                self.send_header("Content-Length", str(artifact.stat().st_size))
                self.end_headers()
                with artifact.open("rb") as stream:
                    shutil.copyfileobj(stream, self.wfile, 1024 * 1024)
                return
        name = path.removeprefix("/") or "index.html"
        file = STATIC / name
        if not file.is_file() or file.resolve().parent != STATIC.resolve():
            return self.send(b"Not found", "text/plain", 404)
        self.send(
            file.read_bytes(),
            mimetypes.guess_type(name)[0] or "application/octet-stream",
        )

    def do_POST(self):
        try:
            binary = self.path in (
                "/api/lcms-file",
                "/api/match-upload",
                "/api/fragment-file",
            )
            mime = "application/octet-stream" if binary else "application/json"
            if (
                self.headers.get("X-Metir") != "studio"
                or self.headers.get_content_type() != mime
            ):
                raise ValueError("Expected a request from METIR.")
            if self.headers.get("Sec-Fetch-Site", "same-origin") not in (
                "same-origin",
                "none",
            ):
                raise ValueError("Cross-origin requests are disabled.")
            length = int(self.headers.get("Content-Length", 0))
            jobs = self.server.batches
            # Never start an acquisition transfer or external process on a
            # hosted preview. Only a loopback desktop can accept these files.
            if not self.local() and (
                self.path.startswith(
                    ("/api/fragment-", "/api/sirius-", "/api/spectrum-models")
                )
                or self.path
                in ("/api/lcms-file", "/api/lcms-start", "/api/lcms-finish")
            ):
                raise ValueError(
                    "Use METIR on this computer to process local injections."
                )
            if self.path == "/api/match-upload":
                if not self.local():
                    raise ValueError("Reference index installation is desktop only.")
                result = self.server.catalog.upload(self.rfile, length)
            elif binary:
                if not 0 < length <= 8 * 1024**3:
                    raise ValueError(
                        "Each injection must be nonempty and at most 8 GiB."
                    )
                if self.path == "/api/fragment-file":
                    jobs = self.server.fragments
                    self.connection.settimeout(120)
                result = jobs.add(
                    self.headers.get("X-Job"),
                    self.rfile,
                    length,
                    self.headers.get("X-Injection"),
                )
            else:
                persistence = self.local() and self.path in (
                    "/api/file/save",
                    "/api/file/metadata",
                    "/api/library/save",
                )
                limit = STUDY_LIMIT if persistence else LIMIT
                if not 0 < length <= limit:
                    raise ValueError(
                        f"Request exceeds {limit // 1024**2} MiB. Split your files."
                    )
                req = json.loads(self.rfile.read(length))
                if self.path == "/api/fragment-start":
                    result = self.server.fragments.begin(req)
                elif self.path == "/api/fragment-stop":
                    result = self.server.fragments.abort(req["token"])
                elif self.path == "/api/fragment-finish":
                    result = self.server.fragments.finish(req["token"])
                elif self.path == "/api/sirius-status":
                    from . import sirius_tool

                    result = sirius_tool.status()
                elif self.path == "/api/spectrum-models":
                    from . import ms2query_tool, mist_tool

                    mode = req.get("mode")
                    if mode not in ("POS", "NEG"):
                        raise ValueError("Choose POS or NEG.")
                    result = dict(
                        ms2query=ms2query_tool.status(mode), mist=mist_tool.status(mode)
                    )
                elif self.path == "/api/sirius-account":
                    from . import sirius_tool

                    result = sirius_tool.account(req.get("open") is True)
                elif self.path == "/api/lcms-start":
                    result = jobs.begin(req)
                elif self.path == "/api/lcms-stop":
                    result = jobs.abort(req["token"])
                elif self.path == "/api/lcms-finish":
                    result = jobs.finish(req["token"])
                elif self.path == "/api/lcms-status":
                    result = jobs.status(req["token"])
                elif self.path == "/api/lcms-cached":
                    result = jobs.cached(req)
                elif self.path == "/api/lcms-capabilities":
                    result = jobs.capabilities()
                elif self.path == "/api/lcms-install" and self.local():
                    result = jobs.install(req)
                elif self.path.startswith("/api/file/") and self.local():
                    # Paths come only from native dialogs, never from the page.
                    files, action = self.server.files, self.path.split("/")[-1]
                    if action == "info":
                        result = files.info()
                    elif action == "recent":
                        result = files.recent()
                    elif action == "open":
                        result = files.open(req)
                    elif action == "save":
                        result = files.save(req)
                    elif action == "metadata":
                        from .study_metadata import study_metadata

                        raw = req["text"].encode("utf-8")
                        result = study_metadata(json.loads(raw), req["name"], raw)
                    elif action == "view":
                        result = files.set_preferences(req)
                    else:
                        raise ValueError("Unknown file action.")
                elif self.path.startswith("/api/library/") and self.local():
                    result = self.server.library.request(self.path.split("/")[-1], req)
                elif self.path == "/api/doctor" and self.local():
                    from .doctor import report

                    result = report(self.server.catalog)
                elif self.path == "/api/match-sources":
                    result = self.server.catalog.status() if self.local() else {}
                elif self.path == "/api/match-validation" and self.local():
                    # Blinded truth is only accepted after a completed search.
                    # Never send it to the scorer, the project or a web service.
                    from .match_validation import validate

                    result = validate(req.get("report"), req.get("truth"))
                elif self.path == "/api/job-start":
                    # The client cannot choose a local path or impersonate the catalog.
                    req.pop("_catalog", None)
                    if (
                        req["task"]
                        in (
                            "match",
                            "index-library",
                            "doctor-setup",
                            "sirius-install",
                            "sirius-run",
                            "spectra-check",
                            "ms2query-install",
                            "mist-install",
                        )
                        and self.local()
                    ):
                        req["_catalog"] = self.server.catalog
                    result = self.server.jobs.begin(req)
                elif self.path == "/api/job-status":
                    result = self.server.jobs.poll(req["token"])
                elif self.path == "/api/job-cancel":
                    result = self.server.jobs.cancel(req["token"])
                else:
                    result = dispatch(self.path, req)
            # A study file is already JSON. Send it as read instead of re-encoding.
            payload = (
                result
                if isinstance(result, bytes)
                else json.dumps(result, allow_nan=False, separators=(",", ":")).encode()
            )
        except Exception as exc:
            self.send(
                json.dumps(
                    {
                        "error": str(exc)
                        or "No usable data found. Check the file format."
                    }
                ).encode(),
                "application/json",
                400,
            )
            return
        self.send(payload, "application/json")


def serve(host="127.0.0.1", port=0, archive=None, library_path=None):
    service = ThreadingHTTPServer((host, port), Handler)
    service.batches = Batches()
    service.fragments = FragmentBatch()
    service.jobs = Jobs()
    service.library = Library(library_path)
    service.catalog = Catalog(Path(service.library.path).parent)
    service.files = StudyFiles(Path(service.library.path).parent)
    service.archive = archive
    return service
