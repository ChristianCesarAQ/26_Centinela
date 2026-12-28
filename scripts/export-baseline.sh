#!/bin/sh
# Regenera la línea base del sensor a partir de la partición de entrenamiento.
# Uso: scripts/export-baseline.sh
set -eu

root=$(cd "$(dirname "$0")/.." && pwd)
output="$root/sensor/data/baseline.jsonl"

docker run --rm --network none -v "$root/sensor:/src:ro" -w /src \
  -e PYTHONDONTWRITEBYTECODE=1 "${IMAGE:-26_centinela-sensor}" \
  python -m evaluation.export_baseline > "$output.tmp"
mv "$output.tmp" "$output"
