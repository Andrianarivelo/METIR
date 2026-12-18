#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then exec python3 install.py; fi
exec .venv/bin/python run_metir.py "$@"
