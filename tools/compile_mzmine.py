"""Rebuild the embedded Java classes with JDK 21. End users need no compiler."""

import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

here = Path(__file__).resolve().parents[1] / "metir" / "mzmine"


def build():
    compiler = (
        ["javac"]
        if shutil.which("javac")
        else ["java", "-m", "jdk.compiler/com.sun.tools.javac.Main"]
    )
    with tempfile.TemporaryDirectory() as work:
        subprocess.run(
            compiler
            + [
                "-source",
                "21",
                "-target",
                "21",
                "-encoding",
                "UTF-8",
                "-d",
                work,
                *sorted(here.glob("*.java")),
            ],
            check=True,
        )
        with zipfile.ZipFile(here / "engine.jar", "w") as archive:
            for path in sorted(Path(work).rglob("*.class")):
                archive.writestr(
                    zipfile.ZipInfo(path.relative_to(work).as_posix()),
                    path.read_bytes(),
                )
            archive.writestr(
                zipfile.ZipInfo("META-INF/LICENSE.txt"),
                (here / "LICENSE.txt").read_bytes(),
            )


if __name__ == "__main__":
    build()
