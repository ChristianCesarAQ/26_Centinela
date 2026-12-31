#!/bin/sh
# Prepara la primera ejecución: crea .env con claves aleatorias y genera las claves de
# firma y los certificados. Conserva lo que ya exista, por lo que puede repetirse sin riesgo.
# Uso: scripts/setup.sh [correo del administrador]
set -eu
umask 077

cd "$(dirname "$0")/.."
email=${1:-admin@centinela.local}
case $email in
  *[!A-Za-z0-9@._+-]* | *@*@* | @* | *@ | *@.* | *.)
    echo "Correo no válido: $email" >&2
    exit 1
    ;;
  *@*.*) ;;
  *)
    echo "Correo no válido: $email" >&2
    exit 1
    ;;
esac

if ! docker compose version >/dev/null 2>&1 || ! docker info >/dev/null 2>&1; then
  echo "Docker no está disponible: instálalo o inícialo y repite el comando." >&2
  exit 1
fi

random_key() {
  od -An -N32 -tx1 /dev/urandom | tr -d ' \n'
}

if [ -e .env ]; then
  echo ".env ya existe: se conserva sin cambios."
  if grep -q '^MCP_' .env; then
    echo "Aviso: las variables MCP_* ya no se utilizan. Cambia MCP_DRY_RUN por" >&2
    echo "CONTAINMENT_DRY_RUN y elimina las demás; sin ella, la contención se simula." >&2
  fi
else
  # PostgreSQL solo aplica la contraseña al crear su volumen. Con uno anterior, una clave
  # nueva impediría la conexión.
  project=$(docker compose --env-file .env.example config --no-interpolate | sed -n 's/^name: //p')
  volume=$(docker volume ls -q \
    --filter "label=com.docker.compose.project=$project" \
    --filter "label=com.docker.compose.volume=postgres-data")
  if [ -n "$volume" ]; then
    echo "Falta .env, pero existe una base de datos anterior ($volume)." >&2
    echo "Recupera el .env original, o elimina el volumen si no necesitas sus datos." >&2
    exit 1
  fi

  temporary=.env.$$
  trap 'rm -f "$temporary"' EXIT
  sed \
    -e "s/^POSTGRES_PASSWORD=$/&$(random_key)/" \
    -e "s/^BOOTSTRAP_ADMIN_EMAIL=$/&$email/" \
    -e "s/^BOOTSTRAP_ADMIN_PASSWORD=$/&$(random_key)/" \
    -e "s/^SENSOR_API_KEY=$/&$(random_key)/" \
    .env.example >"$temporary"
  mv "$temporary" .env
  echo ".env creado. Acceso al panel: $email, con la contraseña BOOTSTRAP_ADMIN_PASSWORD de .env."
  echo "Para analizar alertas, completa AGENT_MODEL y OPENAI_API_KEY."
fi

docker compose run --rm keygen
echo "Listo. Inicia el laboratorio con: docker compose up -d --build"
