"""Open this file in VS Code and choose Run Python File after installation."""

from pathlib import Path
import os
import sys

# An editor may still be using system Python after a first install. Switch to
# the project environment before importing the application and its dependencies.
if __name__ == "__main__":
    if not getattr(sys, "frozen", False):
        root = Path(__file__).resolve().parent
        venv = root / ".venv"
        python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        if python.is_file() and Path(sys.prefix).resolve() != venv.resolve():
            os.execv(
                str(python), [str(python), str(Path(__file__).resolve()), *sys.argv[1:]]
            )
    from metir.__main__ import main

    main()
