"""Turn the native PyInstaller output into installers and verify installed copies.

Run after tools/build.py and tools/notices.py. --verify is for disposable CI
runners only. It runs the actual installer, including apt on Ubuntu.
"""

import argparse
import os
import platform
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist" / "METIR"
OUT = ROOT / "installers"
VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["project"][
    "version"
]


def run(*args, **kwargs):
    """Stop the build on any failed tool, including an installer or smoke test."""
    subprocess.run(args, check=True, **kwargs)


def test_installed(exe, directory):
    # Launch outside the checkout so files in the source tree cannot mask
    # missing modules, database records, Java libraries or WebEngine resources.
    print("Checking installed copy", exe, flush=True)
    env = os.environ.copy()
    for name in ("PYTHONPATH", "PYTHONHOME", "JAVA_HOME", "VIRTUAL_ENV"):
        env.pop(name, None)
    env["QTWEBENGINE_CHROMIUM_FLAGS"] = "--disable-gpu"
    # The build machine has Python's certificate folder. Most Macs do not.
    env["SSL_CERT_FILE"] = env["SSL_CERT_DIR"] = str(Path(directory) / "absent")
    for flag, expected in (("--doctor", "Ready."), ("--smoke-test", "[OK] Desktop")):
        launch = (
            ["xvfb-run", "-a"]
            if sys.platform == "linux" and flag == "--smoke-test"
            else []
        )
        # A GUI application can exit cleanly before web content has rendered.
        # Require the explicit completion line in addition to the exit code.
        result = subprocess.run(
            [*launch, exe, flag],
            cwd=directory,
            check=False,
            env=env,
            stdout=subprocess.PIPE,
            timeout=150,
        )
        output = result.stdout.decode("utf-8", errors="replace")
        print(output, flush=True)
        result.check_returncode()
        if expected not in output:
            raise RuntimeError(f"No completion message for {flag}")
        if (
            flag == "--doctor"
            and sys.platform != "win32"
            and not re.search(r"\[OK\] Secure downloads .*cacert\.pem", output)
        ):
            raise RuntimeError("The installed copy has no certificates of its own")


def windows(work, verify):
    compiler = shutil.which("iscc") or (
        Path(os.environ["ProgramFiles(x86)"]) / "Inno Setup 6" / "ISCC.exe"
    )
    run(compiler, "/Qp", f"/DVersion={VERSION}", ROOT / "packaging/windows.iss")
    if verify:
        target = work / "METIR Studio"
        flags = ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"]
        run(OUT / "METIR-Windows-x64-Setup.exe", *flags, "/SP-", f"/DIR={target}")
        test_installed(target / "METIR.exe", work)
        run(target / "unins000.exe", *flags)
        if (target / "METIR.exe").exists():
            raise RuntimeError("The uninstaller left the executable installed")


def macos(work, verify):
    arch = platform.machine()
    if arch not in {"arm64", "x86_64"}:
        raise RuntimeError(f"Unknown Mac architecture {arch}")
    image = OUT / f"METIR-macOS-{arch}.dmg"
    stage = work / "disk"
    stage.mkdir()
    bundle = stage / "METIR.app"
    run("ditto", DIST.with_suffix(".app"), bundle)
    shutil.copytree(DIST / "licenses", bundle / "Contents/Resources/licenses")
    plist = bundle / "Contents/Info.plist"
    info = plistlib.loads(plist.read_bytes())
    info.update(CFBundleShortVersionString=VERSION, CFBundleVersion=VERSION)
    plist.write_bytes(plistlib.dumps(info))
    # Refresh the local ad-hoc signature after adding notices. No Developer ID
    # certificate or Apple notarization is implied by this integrity check.
    run("codesign", "--force", "--sign", "-", bundle)
    run("codesign", "--verify", bundle)
    (stage / "Applications").symlink_to("/Applications")
    run(
        "hdiutil",
        "create",
        "-ov",
        "-volname",
        "METIR",
        "-srcfolder",
        stage,
        "-format",
        "UDZO",
        "-o",
        image,
    )
    if verify:
        run("hdiutil", "verify", image)
        mount = work / "mounted"
        target = work / "Test Applications" / "METIR.app"
        run("hdiutil", "attach", "-readonly", "-nobrowse", "-mountpoint", mount, image)
        try:
            if (mount / "Applications").readlink() != Path("/Applications"):
                raise RuntimeError("Missing Applications shortcut")
            run("ditto", mount / "METIR.app", target)
        finally:
            run("hdiutil", "detach", mount)
        run("codesign", "--verify", target)
        test_installed(target / "Contents/MacOS/METIR", work)


def linux(work, verify):
    if platform.machine() != "x86_64":
        raise RuntimeError("The Debian package targets amd64")
    package = OUT / "METIR-Linux-amd64.deb"
    tree = work / "deb"
    shutil.copytree(DIST, tree / "opt/metir", symlinks=True)
    (tree / "usr/bin").mkdir(parents=True)
    (tree / "usr/bin/metir").symlink_to("/opt/metir/METIR")
    shared = tree / "usr/share"
    icons = shared / "icons/hicolor/512x512/apps"
    icons.mkdir(parents=True)
    from PIL import Image

    with Image.open(ROOT / "build/METIR.png") as icon:
        icon.resize((512, 512), Image.Resampling.LANCZOS).save(icons / "metir.png")
    (shared / "applications").mkdir()
    (shared / "applications/metir.desktop").write_text(
        "[Desktop Entry]\nType=Application\nName=METIR Studio\n"
        "Comment=Explore LC-MS studies and review molecular candidates\n"
        "Exec=/usr/bin/metir\nIcon=metir\nTerminal=false\nCategories=Science;Biology;\n"
    )
    size = subprocess.check_output(["du", "-sk", tree], text=True).split()[0]
    (tree / "DEBIAN").mkdir()
    (tree / "DEBIAN/control").write_text(
        f"Package: metir-studio\nVersion: {VERSION}\nArchitecture: amd64\n"
        f"Installed-Size: {size}\nSection: science\nPriority: optional\n"
        "Maintainer: METIR contributors <noreply@github.com>\n"
        "Homepage: https://github.com/Andrianarivelo/METIR\n"
        "Depends: libc6 (>= 2.39), libegl1, libgl1, libnss3, libnspr4, libx11-xcb1, "
        "libxkbcommon-x11-0, libxcb-cursor0, libxcb-icccm4, libxcb-keysyms1, "
        "libxcb-image0, libxcb-render-util0, libxcb-xinerama0, libxcb-randr0, libxcb-shape0, "
        "libasound2t64 | libasound2, libpulse0, libdbus-1-3, libxcomposite1, libxdamage1, "
        "libxrandr2, libfontconfig1, libxfixes3, libdrm2, libgbm1, libxtst6, "
        "libatk-bridge2.0-0t64 | libatk-bridge2.0-0, libcups2t64 | libcups2\n"
        "Description: METIR Studio desktop for metabolomics analysis\n"
    )
    # A restrictive local umask must not produce a root-only installation.
    run("chmod", "-R", "a+rX,go-w", tree)
    run("dpkg-deb", "--root-owner-group", "-Zgzip", "-z3", "--build", tree, package)
    # A second option for users without administrator privileges.
    archive = OUT / "METIR-Linux-x86_64.tar.gz"
    run("tar", "-czf", archive, "-C", DIST.parent, "METIR")
    if verify:
        # Check the unpacked portable copy before apt installs any missing
        # shared libraries for the system package on this runner.
        run("tar", "-xzf", archive, "-C", work)
        test_installed(work / "METIR/METIR", work)
        run("sudo", "apt-get", "install", "-y", package)
        test_installed(Path("/usr/bin/metir"), work)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--verify", action="store_true", help="Install and test on a fresh CI runner"
    )
    args = parser.parse_args()
    if not (DIST / "licenses").is_dir():
        parser.error("Build METIR and run tools/notices.py first")
    OUT.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="metir-package-") as work:
        builder = {"darwin": macos, "win32": windows, "linux": linux}[sys.platform]
        builder(Path(work), args.verify)


if __name__ == "__main__":
    main()
