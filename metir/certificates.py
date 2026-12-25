"""Find trusted certificates for downloads on every desktop."""

import os
import ssl
import sys
from pathlib import Path


def _system():
    """Return the file or folder OpenSSL would read. Empty places do not count."""
    paths = ssl.get_default_verify_paths()
    if paths.cafile and Path(paths.cafile).stat().st_size:
        return paths.cafile
    # OpenSSL finds a certificate in a folder by its hash, such as 5f15c80c.0.
    if paths.capath and any(Path(paths.capath).glob("*.[0-9]")):
        return paths.capath
    return None


def prepare():
    """Use the bundled certificates if this computer offers none to Python.

    OpenSSL looks in the folder of the machine that built it. That folder is
    absent on a Mac without python.org Python and on several Linux systems.
    Windows reads its own certificate store. A setting of the user stays.
    """
    if sys.platform == "win32" or _system():
        return
    try:
        import certifi
    except ImportError:  # Older source installs. Doctor reports the problem.
        return
    os.environ["SSL_CERT_FILE"] = certifi.where()


def refused(exc, provider):
    """Say that a provider could not be verified, or return None for other errors."""
    if isinstance(getattr(exc, "reason", exc), ssl.SSLCertVerificationError):
        return (
            f"The connection to {provider} could not be verified. A company network or "
            "missing certificates can cause this. Nothing was changed."
        )
    return None


def check():
    """Name the certificates in use, or explain why downloads will fail."""
    if sys.platform == "win32":
        return "Windows certificate store"
    found = _system()
    if not found:
        raise RuntimeError(
            "No trusted certificates were found. Reinstall METIR to download libraries."
        )
    if Path(found).is_file():
        # A damaged file raises here. A later download would only fail.
        ssl.create_default_context(cafile=found)
    return found
