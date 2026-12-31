#!/bin/sh
# Ejecuta los tests del servicio de contención dentro de su imagen, sin red ni Docker.
# Uso: scripts/test-containment.sh [imagen]
set -eu

image=${1:-26_centinela-containment}
root=$(cd "$(dirname "$0")/.." && pwd)

# httpx2 solo lo necesita el cliente de pruebas y no forma parte de la imagen.
docker build -q -t centinela-containment-tests --build-arg "IMAGE=$image" - >/dev/null <<'DOCKERFILE'
ARG IMAGE
FROM $IMAGE
USER root
RUN pip install --no-cache-dir --root-user-action ignore httpx2==2.18.2
USER containment
DOCKERFILE

docker run --rm --network none -v "$root/containment:/src:ro" -v "$root/firewall:/firewall:ro" -w /src \
  -e PYTHONPATH=/src:/src/tests -e PYTHONDONTWRITEBYTECODE=1 \
  centinela-containment-tests python -m unittest discover -s tests
