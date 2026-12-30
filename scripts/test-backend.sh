#!/bin/sh
# Ejecuta las migraciones y los tests del backend contra una PostgreSQL desechable.
# Uso: scripts/test-backend.sh [imagen] [argumentos de unittest]
set -eu

image=${1:-26_centinela-backend}
[ $# -eq 0 ] || shift
[ $# -gt 0 ] || set -- discover -s tests

root=$(cd "$(dirname "$0")/.." && pwd)
postgres=centinela-test-pg-$$
trap 'docker stop "$postgres" >/dev/null 2>&1 || true' EXIT
trap 'exit 130' INT TERM

docker run -d --rm --name "$postgres" --network none \
  -e POSTGRES_DB=test -e POSTGRES_USER=test -e POSTGRES_PASSWORD=test \
  postgres:16-alpine >/dev/null

# Se comprueba por TCP porque la imagen arranca antes un servidor provisional que solo
# escucha en el socket local.
attempts=0
until docker exec "$postgres" pg_isready -q -h 127.0.0.1 -U test; do
  attempts=$((attempts + 1))
  if [ "$attempts" -ge 60 ]; then
    echo "PostgreSQL no respondió a tiempo" >&2
    exit 1
  fi
  sleep 0.5
done

# Ambos contenedores comparten una red sin salida: los tests no pueden depender de
# servicios externos ni alcanzar la base de datos del laboratorio.
docker run --rm --network "container:$postgres" \
  -e HF_HUB_OFFLINE=1 -e TRANSFORMERS_OFFLINE=1 \
  -e POSTGRES_HOST=127.0.0.1 -e POSTGRES_PORT=5432 \
  -e POSTGRES_DB=test -e POSTGRES_USER=test -e POSTGRES_PASSWORD=test \
  -v "$root/backend/app:/app/app:ro" \
  -v "$root/backend/alembic:/app/alembic:ro" \
  -v "$root/backend/tests:/app/tests:ro" \
  -v "$root/containment:/containment:ro" \
  -v "$root/sensor/transport.py:/sensor/transport.py:ro" \
  "$image" sh -c 'alembic upgrade head && exec python -m unittest "$@"' sh "$@"
