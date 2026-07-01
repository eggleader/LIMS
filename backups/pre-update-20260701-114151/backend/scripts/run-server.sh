#!/usr/bin/env bash
# LIMS 平台启动脚本（供 systemd 或手动调用）
set -euo pipefail

ROOT="/data/LIMS/backend"
PY="/data/user/guojindan/softwares/xvirmin/bin"
export PATH="${PY}:${PATH}"

cd "${ROOT}"
mkdir -p "${ROOT}/logs"

WORKERS="${UVICORN_WORKERS:-2}"

exec "${PY}/uvicorn" app.main:app \
  --host 0.0.0.0 \
  --port 8000 \
  --log-level info \
  --workers "${WORKERS}"
