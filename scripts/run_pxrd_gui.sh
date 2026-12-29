#!/usr/bin/env bash
# Launch from any working directory using the active Python/Conda environment.
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
exec "${PYTHON:-python}" "$ROOT/run_pxrd.py" "$@"
