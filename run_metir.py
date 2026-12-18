"""Open this file in VS Code and choose Run Python File after installation."""

import os
import sys
from pathlib import Path


def local_python(root, prefix):
    """Use a local venv as a fallback without replacing a Conda interpreter."""
    # VS Code can invoke a Conda interpreter directly, without activating a
    # shell. Check the interpreter's own prefix instead of CONDA_DEFAULT_ENV.
    venv = root / ".venv"
    if (prefix / "conda-meta").is_dir() or prefix.resolve() == venv.resolve():
        return None
    python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    return python if python.is_file() else None


if __name__ == "__main__":
    if not getattr(sys, "frozen", False):
        script = Path(__file__).resolve()
        python = local_python(script.parent, Path(sys.prefix))
        if python:
            os.execv(str(python), [str(python), str(script), *sys.argv[1:]])
    from metir.__main__ import main

    main()
