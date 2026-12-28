#!/bin/sh
# Evalúa las decisiones del agente sobre alertas etiquetadas.
# Uso: scripts/evaluate-decisions.sh               compara límites con las respuestas guardadas
#      scripts/evaluate-decisions.sh --check       falla si la política aísla a un inocente
#      scripts/evaluate-decisions.sh --estimate    tamaño de las consultas, sin enviarlas
#      scripts/evaluate-decisions.sh --collect N   consulta al modelo de .env; tiene coste
set -eu

cd "$(dirname "$0")/.."
model_env=$(mktemp)
trap 'rm -f "$model_env"' EXIT
network=none
if [ "${1:-}" = --collect ]; then
  network=bridge
  # Solo la configuración del modelo: el contenedor no necesita los demás secretos.
  sed -nE "/^(AGENT|OPENAI)_[A-Z_]+=./{s/=[\"'](.*)[\"']\$/=\\1/;p;}" .env >"$model_env"
fi

docker run --rm --network "$network" --env-file "$model_env" -e HF_HUB_OFFLINE=1 \
  -v "$PWD/backend/app:/app/app:ro" -v "$PWD/backend/knowledge:/app/knowledge:ro" \
  -v "$PWD/backend/decision_eval:/app/decision_eval" \
  "${IMAGE:-26_centinela-backend}" python -m app.agent.evaluate "$@"
