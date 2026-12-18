"""Optional local Thermo RAW conversion. No spectra are sent to the Internet.

The desktop installs a specific upstream release only on explicit request.
The vendor libraries are never distributed with the application. The parser
sees only a private copy named input.raw, never a browser-provided path.
"""

import hashlib
import os
import platform
import subprocess
import sys
import tempfile
import threading
import zipfile
from contextlib import contextmanager
from pathlib import Path
from urllib.request import urlopen

VERSION = "v.2.0.0-dev"
RELEASE = (
    f"https://github.com/CompOmics/ThermoRawFileParser/releases/download/{VERSION}"
)
INSTALL = Path.home() / ".metir" / "tools" / f"ThermoRawFileParser-{VERSION}"
# Size and SHA-256 published on the tagged CompOmics GitHub release. Pin
# both so a new upstream build cannot silently change the conversion method.
ARCHIVES = {
    ("win32", "x86_64"): (
        "win",
        51090469,
        "c5629c42c55ff7fbfa1d0ed1ba71fbb30681ab3eb4acd0ed80042c016c6d3602",
    ),
    ("linux", "x86_64"): (
        "linux",
        48627521,
        "19566762ce6759a93cee9aa4cef50de1e9ae2ad9078bd95826e8e733d4bb0d52",
    ),
    ("darwin", "x86_64"): (
        "osx",
        47167070,
        "98bc806d5f45f32684d77d379c720bfd25aafe04cebcd4dc07f185fbc1942c59",
    ),
    ("darwin", "arm64"): (
        "osx-arm64",
        33261378,
        "6167aca5c4d44bbf35f986192bc249aba9760e138d13bba27791c2da591ac087",
    ),
}
PARSER = "ThermoRawFileParser" + (".exe" if os.name == "nt" else "")
SIGNATURE = b"\x01\xa1" + "Finnigan".encode("utf-16le")
_INSTALL_LOCK = threading.Lock()


def _archive():
    """Resolve the current platform to a pinned, self-contained release."""
    machine = platform.machine().lower()
    return ARCHIVES.get((sys.platform, "x86_64" if machine == "amd64" else machine))


def _executable():
    """Only trust a locally configured absolute executable or our install."""
    path = Path(os.environ.get("METIR_THERMO_PARSER") or INSTALL / PARSER)
    if path.is_absolute() and path.is_file() and os.access(path, os.X_OK):
        return path
    return None


def capabilities():
    """Report support without exposing filesystem paths to the renderer."""
    path = _executable()
    archive = _archive()
    return {
        "available": bool(path),
        "version": VERSION if path == INSTALL / PARSER or not path else "configured",
        "downloadMB": round(archive[1] / 1e6)
        if archive and not os.environ.get("METIR_THERMO_PARSER")
        else None,
    }


def install(request):
    """Stage a verified upstream ZIP, then publish it without replacing files."""
    if request.get("confirm") != VERSION:
        raise ValueError("Confirm the ThermoRawFileParser download first.")
    with _INSTALL_LOCK:
        info = capabilities()
        if info["available"]:
            return info
        if not info["downloadMB"] or INSTALL.exists():
            raise ValueError(
                "Set METIR_THERMO_PARSER to a working absolute executable path, "
                "or convert the injections to mzML first."
            )
        suffix, size, digest = _archive()
        url = f"{RELEASE}/ThermoRawFileParser-{VERSION}-{suffix}.zip"
        INSTALL.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=INSTALL.parent) as tmp:
            path = Path(tmp) / "parser.zip"
            actual = hashlib.sha256()
            with urlopen(url, timeout=90) as response, path.open("wb") as target:
                while chunk := response.read(1024**2):
                    if target.tell() + len(chunk) > size:
                        raise ValueError("Parser download exceeds the published size.")
                    target.write(chunk)
                    actual.update(chunk)
            if actual.hexdigest() != digest or path.stat().st_size != size:
                raise ValueError("Parser download failed SHA-256 verification.")
            # Only a byte-identical copy of a pinned archive reaches extraction.
            stage = Path(tmp) / "app"
            with zipfile.ZipFile(path) as archive:
                archive.extractall(stage)
            (stage / PARSER).chmod(0o755)
            stage.rename(INSTALL)
        return capabilities()


@contextmanager
def converted(chunks, *, profile=False, ms1_only=False, progress=None):
    """Stream plain, uncompressed mzML while the vendor tool reads a copy.

    The tool requires a seekable RAW file. Keeping its output in a pipe saves
    writing a second, often much larger file and overlaps conversion and XML
    decoding. On errors, release the child before removing its working files.
    """
    exe = _executable()
    if not exe:
        raise ValueError(
            "Install ThermoRawFileParser in LC-MS setup or import converted mzML."
        )
    with tempfile.TemporaryDirectory(prefix="metir-raw-") as directory:
        source = Path(directory) / "input.raw"
        with source.open("w+b") as output:
            for block in chunks:
                output.write(block)
            output.seek(0)
            if output.read(len(SIGNATURE)) != SIGNATURE:
                raise ValueError(
                    "Expected a Thermo Finnigan .raw file. Convert other formats to mzML."
                )
        if progress:
            progress(0.1, "Opening Thermo RAW")
        args = [str(exe), f"-i={source}", "-s", "-f=1", "-z"]
        if profile:
            args.append("-p")
        if ms1_only:
            args.append("-L=1")
        # A frozen Linux package may have its own library search path. The
        # independent .NET runtime should see the original system libraries.
        env = os.environ.copy()
        if getattr(sys, "frozen", False) and sys.platform == "linux":
            env["LD_LIBRARY_PATH"] = env.get("LD_LIBRARY_PATH_ORIG", "")
        with subprocess.Popen(
            args,
            cwd=directory,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ) as process:
            # Bound a stalled converter, even when its stdout never opens.
            watchdog = threading.Timer(3600, process.kill)
            watchdog.daemon = True
            watchdog.start()
            try:
                yield process.stdout
                if process.wait():
                    raise ValueError(
                        "ThermoRawFileParser failed. Check the original file and converter."
                    )
            finally:
                watchdog.cancel()
                if process.poll() is None:
                    process.kill()
