#!/bin/sh
set -eu

# Load Home Assistant S6-overlay container environment (SUPERVISOR_TOKEN) once when present
if [ -z "${KT_CONTENV_LOADED:-}" ] && [ -z "${SUPERVISOR_TOKEN:-}" ]; then
    export KT_CONTENV_LOADED=1
    if [ -x /command/with-contenv ]; then
        exec /command/with-contenv /app/run.sh "$@"
    elif [ -x /usr/bin/with-contenv ]; then
        exec /usr/bin/with-contenv /app/run.sh "$@"
    fi
fi

if [ -z "${SUPERVISOR_TOKEN:-}" ] && [ -f /run/s6/container_environment/SUPERVISOR_TOKEN ]; then
    export SUPERVISOR_TOKEN="$(cat /run/s6/container_environment/SUPERVISOR_TOKEN)"
fi

export DATA_DIR="${DATA_DIR:-/data}"
mkdir -p "${DATA_DIR}" "${DATA_DIR}/pdfs"

exec /opt/venv/bin/uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8099}" --proxy-headers --forwarded-allow-ips="*"
