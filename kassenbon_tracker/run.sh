#!/bin/sh
set -eu

export DATA_DIR="${DATA_DIR:-/data}"
mkdir -p "${DATA_DIR}" "${DATA_DIR}/pdfs"

exec /opt/venv/bin/uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8099}" --proxy-headers --forwarded-allow-ips="*"
