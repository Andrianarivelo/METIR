"""Manage the official SIRIUS 6 application in the local user's tools folder.

The browser cannot specify an executable, an arbitrary URL or credentials.
Users who already installed SIRIUS can point METIR_SIRIUS at its CLI.
The official account window handles authentication and license selection.
"""

from hashlib import sha256
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.request
import zipfile

VERSION = "6.6.4"
ROOT = Path.home() / ".metir" / "tools" / f"sirius-{VERSION}"
RELEASE = f"https://github.com/sirius-ms/sirius/releases/download/v{VERSION}"
# Sizes and digests from the upstream GitHub release. On macOS use the signed
# application installed by the user, preserving the app bundle and symlinks.
PACKAGES = {
    ("win32", "x86_64"): (
        "win-x64",
        421630313,
        "dd4eab206e93ea992c1dd5c9520a989c338acdf4e94f20d93188dad22656e9b8",
    ),
    ("linux", "x86_64"): (
        "linux-x64",
        461233269,
        "76df8d1f87827939d8e59bde7c8bb359be59ea402f9895d53f249d8c4ba8d39f",
    ),
    ("linux", "arm64"): (
        "linux-arm64",
        448014683,
        "88f568bc9ab4f4b0816bbbfcb943adfb0f8afb11cdfff61ab4ff238fed9d5ac9",
    ),
}
EXE = "sirius.exe" if os.name == "nt" else "sirius"
HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_INSTALL = threading.Lock()


def package():
    """Choose one pinned native distribution for the current machine."""
    arch = platform.machine().lower()
    return PACKAGES.get(
        (sys.platform, {"amd64": "x86_64", "aarch64": "arm64"}.get(arch, arch))
    )


def executable():
    """Only trust desktop configuration, an installed copy or the system PATH."""
    explicit = os.environ.get("METIR_SIRIUS")
    paths = [Path(explicit)] if explicit else [ROOT / EXE, ROOT / "bin" / EXE]
    if not explicit:
        if sys.platform == "darwin":
            paths.append(Path("/Applications/SIRIUS.app/Contents/MacOS/sirius"))
        if os.name == "nt":
            for env in ("ProgramFiles", "LOCALAPPDATA"):
                base = Path(os.environ.get(env, ""))
                paths.extend(
                    [base / "SIRIUS" / EXE, base / "Programs" / "SIRIUS" / EXE]
                )
        found = shutil.which(EXE)
        if found and Path(found).parent != Path.cwd():
            paths.append(Path(found))
    for path in paths:
        if path.is_absolute() and path.is_file() and os.access(path, os.X_OK):
            return path
    return None


def _gui(cli):
    """Locate only the GUI shipped beside the trusted SIRIUS executable."""
    if cli:
        for name in ("sirius-gui.exe", "sirius-gui", "SIRIUS"):
            gui = cli.with_name(name)
            if gui.is_file() and os.access(gui, os.X_OK):
                return gui
    return None


def status():
    """No login request or connection is made when a page opens."""
    cli, dist = executable(), package()
    return dict(
        available=bool(cli),
        gui=bool(_gui(cli)),
        version=VERSION if not cli or ROOT in cli.parents else "configured",
        downloadMB=round(dist[1] / 1e6)
        if dist and not os.getenv("METIR_SIRIUS")
        else 0,
    )


def account(open_gui=False):
    """Open the vendor login UI or report sign-in without returning account data."""
    cli = executable()
    if not cli:
        raise ValueError("Install SIRIUS first or set METIR_SIRIUS to its executable.")
    if open_gui:
        gui = _gui(cli)
        if not gui:
            raise ValueError(
                "Open SIRIUS and sign in under Account, then check sign-in again."
            )
        # The user explicitly requested an interactive login window. No project
        # path, analysis command or personal data is passed to the GUI.
        subprocess.Popen(
            [str(gui)],
            cwd=gui.parent,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return dict(opened=True)
    try:
        process = subprocess.run(
            [str(cli), "login", "--show"],
            timeout=45,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            creationflags=HIDDEN,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError(
            "Could not check the SIRIUS account. Verify the installation and connection."
        ) from exc
    message = process.stdout.decode("utf-8", "replace").lower()
    if any(
        s in message
        for s in ("not logged in", "no login found", "login error", "please login")
    ):
        return dict(signedIn=False)
    if process.returncode or not any(
        s in message
        for s in (
            "logged in",
            "subscription",
            "user id",
            "user-id",
            "license id",
            "username",
            "email:",
        )
    ):
        return dict(signedIn=None)
    return dict(signedIn=True)


def install(settings, progress):
    """Verify the upstream archive before publishing a new private installation."""
    if settings.get("version") != VERSION:
        raise ValueError("Confirm the SIRIUS version to install.")
    with _INSTALL:
        info = status()
        if info["available"]:
            return info
        if not info["downloadMB"] or ROOT.exists():
            raise ValueError(
                "Install the official SIRIUS 6 application and set METIR_SIRIUS to the CLI path."
            )
        suffix, size, digest = package()
        url = f"{RELEASE}/sirius-{VERSION}-{suffix}.zip"
        ROOT.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=ROOT.parent) as tmp:
            archive = Path(tmp) / "sirius.zip"
            actual = sha256()
            with (
                urllib.request.urlopen(url, timeout=70) as src,
                archive.open("xb") as dest,
            ):
                while data := src.read(1024**2):
                    if dest.tell() + len(data) > size:
                        raise ValueError("Unexpected SIRIUS archive size.")
                    actual.update(data)
                    dest.write(data)
                    progress(
                        3 + 76 * dest.tell() / size,
                        f"Downloading SIRIUS {VERSION} · {dest.tell() / 1e6:.0f} MB",
                    )
            if actual.hexdigest() != digest or archive.stat().st_size != size:
                raise ValueError("SIRIUS download failed validation. Try again.")
            stage = Path(tmp) / "app"
            with zipfile.ZipFile(archive) as z:
                for i, item in enumerate(z.infolist()):
                    if i % 20 == 0:
                        progress(
                            80 + 18 * i / len(z.filelist),
                            "Installing verified SIRIUS package",
                        )
                    path = Path(z.extract(item, stage))
                    if item.external_attr >> 16 & 0o111:
                        path.chmod(0o755)
            options = [p for p in stage.rglob(EXE) if p.is_file()]
            if len(options) != 1:
                raise ValueError("No unique SIRIUS CLI in the verified release.")
            target = options[0].parent
            if target.name == "bin":
                target = target.parent
            progress(99, "Saving the SIRIUS application")
            target.rename(ROOT)
        return status()
