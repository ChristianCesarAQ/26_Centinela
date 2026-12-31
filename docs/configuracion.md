# Configuración

La configuración se lee de `.env`, en la raíz del repositorio. `scripts/setup.sh` lo crea
con claves aleatorias y no modifica uno existente. El archivo contiene credenciales: Git
lo ignora y no debe compartirse.

El backend valida todas las variables antes de arrancar. Si alguna no es válida, se detiene
y muestra su nombre, sin revelar el valor. Una variable vacía equivale a no definirla.

Para aplicar un cambio en `.env`:

```bash
docker compose up -d
```

## Variables principales

Son las que incluye `.env.example`.

| Variable | Obligatoria | Descripción |
|---|---|---|
| `POSTGRES_PASSWORD` | Sí | Contraseña de la base de datos. PostgreSQL la fija al crear el volumen: cambiarla después en `.env` no la modifica en la base |
| `BOOTSTRAP_ADMIN_EMAIL` | Primer arranque | Correo del primer administrador. Se ignora si ya existe uno |
| `BOOTSTRAP_ADMIN_PASSWORD` | Primer arranque | Su contraseña. Conviene borrarla de `.env` una vez creada la cuenta |
| `SENSOR_API_KEY` | Para recibir alertas | Credencial compartida entre el sensor y la API; mínimo 32 caracteres. Sin ella, la API rechaza las alertas |
| `AGENT_MODEL` | Para el análisis con IA | Nombre exacto del modelo de lenguaje. Sin él, las alertas se resuelven con reglas y requieren revisión humana |
| `OPENAI_API_KEY` | Para el análisis con IA | Credencial del proveedor. Un servidor local compatible puede aceptar cualquier texto |
| `CONTAINMENT_DRY_RUN` | No | `true` (por defecto) simula la contención; `false` cambia de red los contenedores y bloquea direcciones en el firewall |

## Opciones avanzadas

No es necesario definirlas. Para usar una, añádela a `.env`.

### Modelo de lenguaje

| Variable | Por defecto | Descripción |
|---|---|---|
| `OPENAI_BASE_URL` | `https://api.openai.com/v1` | Dirección de otro servidor compatible con la API de OpenAI, por ejemplo `http://host.docker.internal:11434/v1` |
| `AGENT_TEMPERATURE` | La del modelo | Entre 0 y 2 |
| `AGENT_TIMEOUT_S` | `30` | Segundos de espera por intento |
| `AGENT_MAX_RETRIES` | `1` | Reintentos si la llamada falla |

Si la consulta sigue fallando, la alerta permanece en cola y se repite más tarde, hasta cinco
veces. Después queda como «Análisis fallido» y puede reintentarse desde el panel.

### Contención

| Variable | Por defecto | Descripción |
|---|---|---|
| `CONTAINMENT_CORPORATE_NETWORK` | `vlan-corp` | Red de Docker en la que están los equipos vigilados |
| `CONTAINMENT_QUARANTINE_NETWORK` | `vlan-quarantine` | Red de Docker a la que se trasladan los equipos aislados |
| `INTERNAL_NETWORKS` | Rangos privados (RFC 1918 y RFC 4193) | Redes propias en notación CIDR, separadas por comas. Un origen interno que falta en el inventario se escala con prioridad alta; uno externo, con prioridad normal, y puede bloquearse. Las direcciones de estas redes nunca se bloquean |

### Acceso al panel

| Variable | Por defecto | Descripción |
|---|---|---|
| `AUTH_SESSION_TTL_HOURS` | `8` | Duración de la sesión, entre 1 y 168 horas |
| `AUTH_ALLOWED_ORIGINS` | `http://localhost:5173` | Direcciones desde las que el panel puede llamar a la API, separadas por comas. Fuera de localhost deben usar HTTPS |
| `AUTH_COOKIE_SECURE` | `false` | Limita la cookie de sesión a HTTPS. Debe ser `true` si algún origen no es localhost |
| `AUTH_ALLOW_REGISTRATION` | `false` | Permite crear cuentas con rol `analyst` mediante `POST /auth/register` |

### Sensor

| Variable | Por defecto | Descripción |
|---|---|---|
| `SENSOR_INTERFACE` | `br-vlancorp` | Interfaz de red que se captura |
| `SENSOR_CAPTURE_FILTER` | Tráfico IP, salvo el del anfitrión con la API | Expresión BPF que decide qué se analiza. Conviene excluir el tráfico propio de Centinela |
| `SENSOR_CA_PATH` | `/run/secrets/ca-certificate.pem` | Certificado de la autoridad con la que se comprueba la identidad de la API |
| `SENSOR_ID` | `sensor-lab` | Identificador del sensor. Debe existir en `backend/inventory.json` |
| `BACKEND_URL` | `https://localhost:8443` | Dirección a la que se envían las alertas. Debe usar HTTPS y su nombre debe figurar en el [certificado](#certificado-de-la-api) |

### Base de datos

| Variable | Por defecto | Descripción |
|---|---|---|
| `POSTGRES_DB` | `centinela` | Nombre de la base de datos |
| `POSTGRES_USER` | `centinela` | Usuario propietario |

Ambas se aplican únicamente al crear el volumen de PostgreSQL.

### Panel

Se fijan al compilar el frontend, no en `.env`.

| Variable | Por defecto | Descripción |
|---|---|---|
| `VITE_API_BASE_URL` | `http://localhost:8000` | Dirección de la API |
| `VITE_USE_MOCK` | `false` | Sustituye las alertas y los hosts por datos de ejemplo |

## Exposición y privilegios

La API, el panel y la entrada de los sensores se publican solo en `127.0.0.1`: no son accesibles
desde otros equipos de la red. PostgreSQL no publica ningún puerto.

Los sensores usan un puerto propio, `8443`, que solo admite TLS 1.3 y solo recibe alertas. La API del
panel, en el `8000`, no las acepta.

| Servicio | Usuario | Capacidades de Linux |
|---|---|---|
| `frontend` | Sin privilegios | Ninguna; sistema de archivos de solo lectura |
| `containment` | Sin privilegios | Ninguna; sistema de archivos de solo lectura |
| `firewall` | `root` | Solo `NET_ADMIN`, para sus propias reglas; sistema de archivos de solo lectura |
| `docker-proxy` | `root` | Ninguna; sistema de archivos de solo lectura |
| `backend` | `root` | Ninguna |
| `sensor` | `root` | Solo `NET_RAW` |

Solo `docker-proxy` accede al socket de Docker, que concede control sobre el anfitrión. Es un filtro:
admite listar contenedores y moverlos entre las dos redes de la contención, y rechaza lo demás. El
sensor usa `root` para capturar paquetes. El laboratorio debe ejecutarse en un equipo de confianza.

## Claves de firma

`scripts/setup.sh` genera en `secrets/` el par de claves que firma las órdenes de contención.
El backend recibe solo la privada y el servicio de contención, solo la pública. Para sustituirlo:

```bash
docker compose run --rm keygen python -m app.containment.keygen /keys --force
docker compose up -d --force-recreate backend containment
```

Las órdenes pendientes firmadas con la clave anterior dejan de ser válidas.

## Certificado de la API

`scripts/setup.sh` crea también una autoridad certificadora propia de la instalación y,
con ella, el certificado con el que la API se identifica ante los sensores.

| Archivo de `secrets/` | Quién lo recibe |
|---|---|
| `ca-private-key.pem` | Ningún servicio. Permite emitir certificados: conviene guardarlo fuera del equipo |
| `ca-certificate.pem` | El sensor, que solo confía en esta autoridad |
| `api-private-key.pem`, `api-certificate.pem` | El backend |

El certificado dura 13 meses. El backend avisa en su registro cuando faltan 30 días; para renovarlo,
ejecuta `docker compose run --rm keygen` y reinicia el backend. Los sensores no cambian. Si venciera, conservarían en disco
hasta 1000 alertas y las enviarían después.

Para un sensor en otro equipo, el certificado debe incluir el nombre o la dirección que use para
conectar, y el puerto `8443` debe publicarse en esa red:

```bash
docker compose run --rm keygen python -m app.tls /keys --name centinela.example --name 192.0.2.10
```

## Actualizar desde la versión 1.1

1. Libera desde el panel los equipos aislados: el servicio nuevo no conoce las contenciones anteriores.
2. En `.env`, cambia `MCP_DRY_RUN` por `CONTAINMENT_DRY_RUN` y elimina las demás variables `MCP_*`. Sin
   este cambio, la contención se simula.
3. Si defines `BACKEND_URL`, cámbiala a la dirección HTTPS del puerto `8443`.
4. Genera las claves y el certificado, y sustituye los contenedores:

```bash
docker compose run --rm --build keygen
docker compose up -d --build --remove-orphans
```

Los archivos `secrets/mcp-*.pem` ya no se utilizan y pueden borrarse.
