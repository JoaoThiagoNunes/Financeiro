#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT}"

if [[ ! -d .venv ]]; then
  python3 -m venv .venv
fi
# shellcheck disable=SC1091
source .venv/bin/activate
pip install -r requirements.txt
export DATA_DIR="${ROOT}/data"
export SECRET_KEY="${SECRET_KEY:-dev-secret-change-me}"
exec uvicorn app.main:app --host 0.0.0.0 --port "${APP_PORT:-8080}" --reload
