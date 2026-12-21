"""Install METIR, verify the environment and optionally launch the desktop."""

import argparse
import os
import shutil
import subprocess
import sys
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def install_conda():
    """Create the named environment or refresh it after a source update."""
    # In a Conda prompt 'conda' can be a shell function. Prefer the actual
    # executable exported by activation so this also works from VS Code.
    conda = os.environ.get("CONDA_EXE") or shutil.which("conda")
    if not conda:
        raise SystemExit(
            "Conda was not found. Open a Miniforge or Anaconda prompt and run "
            "python install.py --conda, or use python install.py for .venv."
        )
    print("Creating or updating the Conda environment 'metir'…", flush=True)
    # 'env update' also creates missing environments. Never prune user tools.
    # Run beside the YAML because its editable pip requirement refers to '.'.
    subprocess.run(
        [conda, "env", "update", "--name", "metir", "--file", "environment.yml"],
        cwd=ROOT,
        check=True,
    )
    # Conda sets platform-specific paths for native libraries during activation.
    return [conda, "run", "--no-capture-output", "--name", "metir", "python"]


def install_venv():
    """Keep the original per-checkout installation for plain Python users."""
    if not (3, 11) <= sys.version_info[:2] <= (3, 14):
        raise SystemExit("Install 64-bit Python 3.11–3.14. Python 3.12 is recommended.")
    target = ROOT / ".venv"
    exe = target / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    if not exe.exists():
        print("Creating a private Python environment in this folder…", flush=True)
        venv.create(target, with_pip=True)
    subprocess.run([exe, "-m", "pip", "install", "-e", str(ROOT)], check=True)
    return [exe]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--conda",
        action="store_true",
        help="Create or update the 'metir' Conda environment with Python 3.12.",
    )
    parser.add_argument(
        "--no-launch", action="store_true", help="Stop after the doctor check."
    )
    setup = parser.add_mutually_exclusive_group()
    setup.add_argument(
        "--databases",
        action="store_true",
        help="Download missing databases for both polarities, including noncommercial HMDB.",
    )
    setup.add_argument(
        "--all",
        dest="all_tools",
        action="store_true",
        help="Include databases, SIRIUS, MIST and both MS2Query models where supported (several GB).",
    )
    args = parser.parse_args()
    python = install_conda() if args.conda else install_venv()
    launch = [*python, ROOT / "run_metir.py"]
    extra = ["--all"] if args.all_tools else ["--databases"] if args.databases else []
    subprocess.run([*launch, "--doctor", *extra], cwd=ROOT, check=True)
    if args.conda:
        print(
            "To start METIR again, activate metir and run python run_metir.py.",
            flush=True,
        )
    if not args.no_launch:
        subprocess.run(launch, cwd=ROOT, check=True)


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        raise SystemExit(
            "Setup stopped. Check the message above, then retry with the same options. "
            "Completed downloads are reused."
        ) from exc
