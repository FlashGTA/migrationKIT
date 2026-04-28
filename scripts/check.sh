#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV_PYTHON="${ROOT_DIR}/.venv/bin/python"

if [ ! -x "${VENV_PYTHON}" ]; then
  echo "missing .venv; run 'make setup-dev' first" >&2
  exit 1
fi

if ! "${VENV_PYTHON}" -c "import pytest" >/dev/null 2>&1; then
  echo "missing pytest in .venv; run 'make setup-dev' first" >&2
  exit 1
fi

export PYTHONPATH="${ROOT_DIR}/src${PYTHONPATH:+:${PYTHONPATH}}"

"${VENV_PYTHON}" -m compileall "${ROOT_DIR}/src" "${ROOT_DIR}/tests"
"${VENV_PYTHON}" -m pytest -q
