#!/bin/sh
# Prueba de punta a punta en contenedores: detección, análisis, aislamiento real y
# liberación. No requiere .env ni detener el laboratorio. Tarda unos dos minutos.
# Uso: scripts/test-e2e.sh
set -eu

cd "$(dirname "$0")/.."
work=$(mktemp -d)
export E2E_SECRETS="$work/secrets"
mkdir -p "$E2E_SECRETS"
{
  echo "POSTGRES_PASSWORD=e2e"
  echo "SENSOR_API_KEY=$(openssl rand -hex 32)"
  echo "BOOTSTRAP_ADMIN_EMAIL=admin@example.com"
  echo "BOOTSTRAP_ADMIN_PASSWORD=$(openssl rand -hex 16)"
  echo "CONTAINMENT_DRY_RUN=false"
  echo "CONTAINMENT_CORPORATE_NETWORK=e2e-vlan-corp"
  echo "CONTAINMENT_QUARANTINE_NETWORK=e2e-vlan-quarantine"
} > "$work/env"

compose() {
  docker compose -p centinela-e2e --env-file "$work/env" \
    -f docker-compose.yml -f tests/e2e/compose.yml --profile attack "$@" </dev/null
}

finish() {
  status=$?
  trap - EXIT
  if [ "$status" -ne 0 ]; then
    compose logs --tail 40 backend containment docker-proxy firewall sensor >&2 || true
  fi
  compose --profile setup down -v --remove-orphans >/dev/null 2>&1 || true
  rm -rf "$work"
  exit "$status"
}
trap finish EXIT
trap 'exit 130' INT TERM

ok() { echo "  ✓ $1"; }

fail() {
  echo "  ✗ $1" >&2
  exit 1
}

net=172.31.250
outsider=198.51.100.66

query() { compose exec -T postgres psql -U centinela -d centinela -Atc "$1"; }

# Última alerta de un origen: estado, prioridad e intentos de análisis pendientes.
alert_of() {
  query "SELECT a.status || ' ' || a.priority || ' ' || coalesce(j.attempts::text, '-')
         FROM alerts a LEFT JOIN analysis_jobs j USING (alert_id)
         WHERE host(a.source_ip) = '$1' ORDER BY a.received_at DESC LIMIT 1"
}

# wait_alert <origen> <estado esperado> <segundos>
wait_alert() {
  deadline=$(($(date +%s) + $3))
  while :; do
    current=$(alert_of "$1")
    case $current in "$2"*) return 0 ;; esac
    [ "$(date +%s)" -lt "$deadline" ] || fail "se esperaba '$2' y la alerta está '$current'"
    sleep 1
  done
}

networks_of() {
  docker inspect -f '{{range $name, $_ := .NetworkSettings.Networks}}{{$name}} {{end}}' \
    "$(compose ps -q "$1")"
}

reachable() { compose exec -T client-a ping -c 1 -W 1 "$net.$1" >/dev/null 2>&1; }

port_scan() {
  compose exec -T "$1" sh -c \
    "for port in \$(seq 1 150); do nc -z -w 1 $net.$2 \$port & done; wait" || true
}

# Realiza una operación de administrador con la API, como desde el panel.
administer() {
  compose exec -T backend python -c '
import json, os, sys, urllib.request
from http.cookiejar import CookieJar
web = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
def post(path, body, **headers):
    headers["Content-Type"] = "application/json"
    request = urllib.request.Request(
        "http://localhost:8000" + path, json.dumps(body).encode(), headers
    )
    return json.load(web.open(request))
session = post("/auth/login", {
    "email": os.environ["BOOTSTRAP_ADMIN_EMAIL"],
    "password": os.environ["BOOTSTRAP_ADMIN_PASSWORD"],
})
post(sys.argv[1], {}, **{"X-CSRF-Token": session["csrf_token"]})
' "$1" || fail "falló la operación $1"
}

echo "Preparación"
compose run --rm --build keygen >/dev/null 2>&1 || fail "no se generaron las claves"
compose up -d --build --wait --quiet-pull \
  backend sensor containment quarantine llm attacker client-a client-b client-c client-d firewall outsider \
  >"$work/up.log" 2>&1 || {
  tail -n 30 "$work/up.log" >&2
  fail "los servicios no arrancaron"
}
reachable 66 || fail "el atacante no está en la red corporativa"
ok "servicios en marcha"

echo "Un equipo interno escanea a otro"
compose exec -T attacker nmap -n -Pn -p 1-1000 172.31.250.12 >/dev/null
wait_alert $net.66 contained 30
ports=$(query "SELECT max(f.dst_ports_distinct) FROM alert_features f JOIN alerts a USING (alert_id)
               WHERE host(a.source_ip) = '172.31.250.66'")
[ "$ports" -ge 900 ] || fail "el sensor solo vio $ports de los 1000 puertos"
ok "el sensor observa el escaneo completo ($ports puertos)"
[ "$(networks_of attacker)" = "e2e-vlan-quarantine " ] || fail "el atacante no está en cuarentena"
if reachable 66; then fail "el atacante sigue siendo accesible"; fi
ok "el atacante queda aislado de la red"
reachable 12 || fail "la víctima perdió la conexión"
[ -z "$(alert_of $net.12)" ] || fail "la víctima generó una alerta"
ok "la víctima conserva la conexión y no genera alertas"

echo "Un equipo protegido escanea a otro"
compose exec -T backend python -c '
import socket
for port in range(1, 151):
    with socket.socket() as probe:
        probe.settimeout(0.2)
        probe.connect_ex(("172.31.250.13", port))'
wait_alert $net.2 "escalated critical" 30
networks_of backend | grep -q e2e-vlan-corp || fail "se aisló un equipo protegido"
ok "se escala con prioridad crítica y no se aísla"

echo "Un equipo externo escanea a otro interno"
reaches() {
  compose exec -T outsider nmap -n -sn -PE --max-retries 1 "$net.$1" 2>&1 | grep -q "Host is up"
}
reaches 14 || fail "no hay ruta desde el exterior"
compose exec -T outsider nmap -n -Pn -p 1-300 $net.14 >/dev/null
wait_alert $outsider "pending_approval normal" 30
reaches 14 || fail "se bloqueó sin aprobación"
ok "se propone bloquearlo y se espera a un administrador"
administer "/alerts/$(query "SELECT alert_id FROM alerts WHERE host(source_ip) = '$outsider'
                             ORDER BY received_at DESC LIMIT 1")/approve"
wait_alert $outsider contained 5
if reaches 14; then fail "la dirección bloqueada sigue entrando"; fi
if compose exec -T client-d ping -c 1 -W 1 $outsider >/dev/null 2>&1; then
  fail "la red sigue saliendo hacia la dirección bloqueada"
fi
reachable 14 || fail "la víctima perdió la conexión"
[ "$(networks_of client-d)" = "e2e-vlan-corp " ] || fail "se aisló a la víctima"
ok "tras aprobarlo, el firewall corta su tráfico sin afectar a la víctima"
administer "/actions/$(query "SELECT action_id FROM actions WHERE action_type = 'block_ip'")/release"
wait_alert $outsider reverted 5
reaches 14 || fail "la dirección sigue bloqueada tras liberarla"
ok "al liberarla, recupera el acceso"

echo "El modelo deja de responder"
compose stop -t 1 llm >/dev/null 2>&1
port_scan client-c 14
wait_alert $net.13 "received normal 1" 30
ok "la alerta se conserva en la cola"
compose start llm >/dev/null 2>&1
wait_alert $net.13 contained 60
ok "se analiza y contiene cuando el modelo vuelve"

echo "Se recrea el contenedor de un equipo aislado"
compose up -d --force-recreate --no-deps client-c >/dev/null 2>&1
wait_alert $net.13 reverted 45
lost=$(query "SELECT count(*) FROM audit_events WHERE event_type = 'containment_lost'")
[ "$lost" = 1 ] || fail "la contención perdida no consta en la auditoría"
ok "la contención se cierra al comprobar que ya no está vigente"
port_scan client-c 14
wait_alert $net.13 contained 30
[ "$(networks_of client-c)" = "e2e-vlan-quarantine " ] || fail "el equipo no volvió a aislarse"
ok "si reincide, vuelve a quedar aislado"

echo "Vence la contención con el backend y la base de datos detenidos"
# Se usa la contención recién creada: la primera puede haber vencido durante los casos previos.
compose stop -t 1 backend postgres >/dev/null 2>&1
[ "$(networks_of client-c)" = "e2e-vlan-quarantine " ] || fail "el equipo ya no estaba aislado"
deadline=$(($(date +%s) + 75))
until [ "$(networks_of client-c)" = "e2e-vlan-corp " ]; do
  [ "$(date +%s)" -lt "$deadline" ] || fail "el equipo no volvió a su red"
  sleep 1
done
reachable 13 || fail "el equipo no recuperó su dirección"
ok "el equipo vuelve a la red con la misma dirección"
compose up -d --wait backend >/dev/null 2>&1 || fail "el backend no volvió a arrancar"
wait_alert $net.13 reverted 30
wait_alert $net.66 reverted 30
ok "el panel refleja la liberación cuando el backend vuelve"

echo "Se compromete el backend"
# Con la clave privada se puede firmar cualquier orden, pero no eludir los límites del servicio.
signed_order() {
  compose exec -T backend python -c '
import sys
from app.containment import ContainmentError, gateway_from_env
gateway = gateway_from_env()
try:
    gateway.client.send(getattr(gateway.signer, sys.argv[1])("x" * 43, sys.argv[2], 30))
    print("ejecutada")
except ContainmentError as error:
    print(error)' "$1" "$2"
}
result=$(signed_order isolate $net.2)
case $result in *protegido*) ;; *) fail "el servicio aceptó aislar un equipo protegido: $result" ;; esac
ok "el servicio se niega a aislar un equipo protegido"
result=$(signed_order block $net.12)
case $result in *"red propia"*) ;; *) fail "el servicio aceptó bloquear la red propia: $result" ;; esac
ok "el servicio se niega a bloquear una dirección de la red propia"
if compose exec -T backend sh -c 'ls /var/run/docker.sock' >/dev/null 2>&1; then
  fail "el backend tiene acceso al socket de Docker"
fi
if compose exec -T backend python -c 'import socket; socket.create_connection(("docker-proxy", 2375), 2)' \
  >/dev/null 2>&1; then
  fail "el backend alcanza el filtro de Docker"
fi
ok "el backend no tiene acceso a Docker"

echo "Se compromete el servicio de contención"
allowed=$(compose exec -T containment python -c '
import docker
client = docker.APIClient("tcp://docker-proxy:2375", version="auto")
target = client.containers()[0]["Id"]
attempts = {
    "inspeccionar": lambda: client.inspect_container(target),
    "ejecutar": lambda: client.exec_create(target, "id"),
    "crear": lambda: client.create_container("alpine:3.25"),
    "eliminar": lambda: client.remove_container(target, force=True),
    "usar otra red": lambda: client.connect_container_to_network(target, "bridge"),
}
allowed = []
for name, attempt in attempts.items():
    try:
        attempt()
        allowed.append(name)
    except docker.errors.APIError as error:
        if error.response.status_code not in (403, 405):
            allowed.append(f"{name} ({error.response.status_code})")
print(", ".join(allowed) or "ninguna")')
[ "$allowed" = ninguna ] || fail "el filtro de Docker permite: $allowed"
ok "el filtro de Docker solo permite mover contenedores entre las dos redes"

echo "Se altera la auditoría"
audit() { compose exec -T backend python -m app.audit 2>&1; }
# Da tiempo a que el testigo reciba la última huella.
sleep 11
result=$(audit) || fail "la auditoría intacta no se da por válida: $result"
query "UPDATE audit_events SET entity_id = 'otro' WHERE chain_position = 2" >/dev/null
if result=$(audit); then fail "no se detectó un registro modificado"; fi
case $result in *ALTERADA*) ;; *) fail "la comprobación falló por otro motivo: $result" ;; esac
ok "se detecta un registro modificado"
query "UPDATE audit_events SET chain_position = NULL, chain_hash = NULL" >/dev/null
query "SELECT seal_audit_event(audit_id) FROM (SELECT audit_id FROM audit_events ORDER BY 1) e" >/dev/null
if result=$(audit); then fail "no se detectó una cadena rehecha"; fi
case $result in *"se rehízo"*) ;; *) fail "la comprobación falló por otro motivo: $result" ;; esac
ok "se detecta aunque se rehaga la cadena completa"

echo "Tiempos del primer caso, desde la observación"
query "SELECT '  recepción ' || round(extract(epoch FROM a.received_at - a.observed_at), 2)
           || ' s · decisión ' || round(extract(epoch FROM d.evaluated_at - a.observed_at), 2)
           || ' s · aislamiento ' || round(extract(epoch FROM x.executed_at - a.observed_at), 2)
           || ' s · liberación ' || round(extract(epoch FROM x.released_at - a.observed_at)) || ' s'
       FROM alerts a JOIN policy_decisions d USING (alert_id) JOIN actions x USING (decision_id)
       WHERE host(a.source_ip) = '172.31.250.66'"
echo "Prueba completada"
