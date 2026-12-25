"""Downloads need trusted certificates, also on a Mac without Python."""

import os
import ssl
from types import SimpleNamespace
import urllib.error

import certifi
import pytest

from metir import certificates


@pytest.fixture
def computer(monkeypatch, tmp_path):
    """Emulate a Mac. OpenSSL reads its two places from the environment."""
    monkeypatch.setattr(certificates, "sys", SimpleNamespace(platform="darwin"))
    monkeypatch.setenv("SSL_CERT_FILE", str(tmp_path / "absent.pem"))
    monkeypatch.setenv("SSL_CERT_DIR", str(tmp_path / "certs"))
    return tmp_path


def test_a_computer_without_certificates_uses_the_bundled_ones(computer):
    with pytest.raises(RuntimeError, match="No trusted certificates"):
        certificates.check()
    (computer / "certs").mkdir()  # A folder without certificates is no help either.
    (computer / "certs" / ".DS_Store").touch()
    certificates.prepare()
    assert os.environ["SSL_CERT_FILE"] == certifi.where() == certificates.check()
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.set_default_verify_paths()
    assert context.cert_store_stats()["x509_ca"] > 50


@pytest.mark.parametrize("folder", [False, True])
def test_certificates_of_the_computer_stay_in_use(computer, folder):
    """A company network can depend on its own certificate."""
    own = computer / ("certs/5f15c80c.0" if folder else "absent.pem")
    own.parent.mkdir(exist_ok=True)
    own.write_bytes(open(certifi.where(), "rb").read())
    before = os.environ["SSL_CERT_FILE"]
    certificates.prepare()
    assert os.environ["SSL_CERT_FILE"] == before
    assert certificates.check() == str(own.parent if folder else own)


def test_damaged_certificates_are_reported(computer):
    (computer / "absent.pem").write_text("not a certificate")
    with pytest.raises(ssl.SSLError):
        certificates.check()


def test_only_certificate_problems_are_explained_as_such():
    wrong = ssl.SSLCertVerificationError(1, "no issuer")
    for exc in (wrong, urllib.error.URLError(wrong)):
        assert "HMDB could not be verified" in certificates.refused(exc, "HMDB")
    for exc in (OSError("offline"), urllib.error.URLError("offline"), ValueError()):
        assert certificates.refused(exc, "HMDB") is None


def test_windows_keeps_its_own_store(computer, monkeypatch):
    monkeypatch.setattr(certificates, "sys", SimpleNamespace(platform="win32"))
    certificates.prepare()
    assert os.environ["SSL_CERT_FILE"].endswith("absent.pem")
    assert "Windows" in certificates.check()


def test_doctor_names_the_version_and_the_certificates(computer, monkeypatch, capsys):
    from metir import __version__, doctor

    monkeypatch.setattr(doctor.Path, "home", lambda: computer)
    certificates.prepare()
    doctor.check()
    text = capsys.readouterr().out
    assert f"METIR {__version__} doctor" in text
    assert "[OK] Secure downloads" in text and "cacert.pem" in text
