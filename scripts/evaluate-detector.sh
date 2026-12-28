#!/bin/sh
# Evalúa el detector con el tráfico grabado, dentro de la imagen del sensor y sin red.
# Uso: scripts/evaluate-detector.sh [partición] [--json]
# La variable IMAGE permite comparar otra imagen del sensor.
set -eu

root=$(cd "$(dirname "$0")/.." && pwd)

# Se trabaja sobre una copia para entrenar el modelo con el código y los datos actuales.
docker run --rm --network none -v "$root/sensor:/src:ro" -e SENSOR_SPOOL_DIR=/tmp/spool \
  "${IMAGE:-26_centinela-sensor}" \
  sh -c 'cp -r /src /tmp/sensor && cd /tmp/sensor && python train_model.py >&2 \
    && exec python -m evaluation.evaluate "$@"' sh "$@"
