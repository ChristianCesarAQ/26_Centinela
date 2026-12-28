#!/bin/sh
# Actualiza las alertas con las que se evalúan las decisiones del agente.
# Uso: scripts/export-alerts.sh [partición]
set -eu

root=$(cd "$(dirname "$0")/.." && pwd)
output=$(mktemp)
trap 'rm -f "$output"' EXIT

docker run --rm --network none -v "$root/sensor:/src:ro" -e SENSOR_SPOOL_DIR=/tmp/spool \
  "${IMAGE:-26_centinela-sensor}" \
  sh -c 'cp -r /src /tmp/sensor && cd /tmp/sensor && python train_model.py >&2 \
    && exec python -W ignore -m evaluation.export_alerts "$1"' sh "${1:-decisions}" >"$output"
mkdir -p "$root/backend/decision_eval"
cat "$output" >"$root/backend/decision_eval/alerts.json"
