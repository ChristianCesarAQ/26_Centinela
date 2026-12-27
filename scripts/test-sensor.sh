#!/bin/sh
# Ejecuta los tests del sensor dentro de su imagen, sin red.
# Uso: scripts/test-sensor.sh [imagen]
set -eu

image=${1:-26_centinela-sensor}
root=$(cd "$(dirname "$0")/.." && pwd)

docker run --rm --network none -v "$root/sensor:/src:ro" -w /src -e PYTHONPATH=/src \
  -e PYTHONDONTWRITEBYTECODE=1 -e SENSOR_SPOOL_DIR=/tmp/spool \
  "$image" python -m unittest discover -s tests
