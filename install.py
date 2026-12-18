"""One local environment per checkout. Install, check, then start the desktop."""

from pathlib import Path
import subprocess
import sys
import venv


def main():
    if not (3, 11) <= sys.version_info[:2] <= (3, 14):
        raise SystemExit("Install 64-bit Python 3.11–3.14. Python 3.12 is recommended.")
    here = Path(__file__).resolve().parent
    target = here / ".venv"
    exe = target / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    if not exe.exists():
        print("Creating a private Python environment in this folder…", flush=True)
        venv.create(target, with_pip=True)
    subprocess.run([exe, "-m", "pip", "install", "-e", str(here)], check=True)
    subprocess.run([exe, here / "run_metir.py", "--doctor"], check=True)
    if "--no-launch" not in sys.argv:
        subprocess.run([exe, here / "run_metir.py"], check=True)


if __name__ == "__main__":
    main()
