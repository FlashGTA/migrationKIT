#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

"${ROOT_DIR}/scripts/bootstrap-dev.sh"
"${ROOT_DIR}/.venv/bin/python" -m compileall "${ROOT_DIR}/src" "${ROOT_DIR}/tests"
"${ROOT_DIR}/.venv/bin/python" -m pytest -q
