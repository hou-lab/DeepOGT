#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
export PYTHONDONTWRITEBYTECODE=1
bash -n install.sh bin/deepogt
./env/bin/python tests/test_smoke.py
PATTERN='test_*.py'
if [ "${DEEPOGT_E2E:-1}" = 1 ]; then
  PATTERN='test_[!p]*.py'
fi
./env/bin/python -m unittest discover -s tests -p "$PATTERN" -v
if [ "${DEEPOGT_E2E:-1}" = 1 ]; then
  ./env/bin/python tests/test_pipeline.py
else
  echo "end-to-end tests skipped; set DEEPOGT_E2E=0 to disable"
fi
