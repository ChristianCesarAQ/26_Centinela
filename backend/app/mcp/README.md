# Capa MCP de contención

Esta carpeta contiene los contratos, la autenticación criptográfica y los
adaptadores de ejecución para las acciones de contención de Centinela-IA.

La responsabilidad de MCP es **ejecutar una autorización ya tomada**. MCP no
interpreta alertas, no consulta al LLM para decidir y no sustituye al
`PolicyEngine`.

## Flujo de seguridad

```text
AnomalyAlert
    |
    v
LangGraph + RAG + LLM
    |
    v
ActionProposal
    |
    v
PolicyEngine
    |
    +-- rejected / log_only / approval_required -> no ejecución
    |
    +-- autonomous -> alerta approved
                              |
                              v
                       Action pending
                              |
                              v
                  ActionCommand firmado con ECDSA
                              |
                              v
                   validación MCP y ejecución
                              |
                    +---------+---------+
                    |                   |
                 éxito                error
                    |                   |
             Action executed      Action failed
             Alert contained      Alert no contained
```

`approved` significa que la política autorizó la acción. La alerta solo pasa a
`contained` después de que el adaptador confirme una ejecución exitosa.

## Componentes

| Archivo        | Responsabilidad                                                    |
| -------------- | ------------------------------------------------------------------ |
| `contracts.py` | Contratos estrictos de `quarantine_host` y del comando firmado     |
| `signing.py`   | Firma y verificación ECDSA P-256                                   |
| `actions.py`   | Crea acciones persistidas y sincroniza su resultado con PostgreSQL |
| `execution.py` | Valida comandos y delega únicamente a adaptadores permitidos       |
| `server.py`   | Expone la herramienta MCP `quarantine_host` por el transporte configurado |
| `worker.py`   | Revierte contenciones cuyo TTL ya terminó                         |
| `keygen.py`   | Genera el par de claves PEM durante la instalación                |
| `__init__.py` | API pública del paquete MCP                                        |

## Contrato `ActionCommand`

`ActionCommand` es el objeto autorizado que se firma. Contiene:

- `action_type`: actualmente solo `quarantine_host`;
- `decision_id`: decisión de `policy_decisions`;
- `alert_id`: alerta de origen;
- `target_host_id`: ID del host en PostgreSQL;
- `target_ip`: IP resuelta desde el inventario persistido;
- `ttl_min`: duración de la cuarentena, entre 1 y 30 minutos;
- `nonce`: identificador único anti-repetición;
- `issued_at` y `expires_at`: ventana temporal del comando.

El LLM no construye directamente este comando. Sus datos se derivan de la
alerta validada, el inventario y la decisión persistida.

El contrato rechaza campos adicionales, tipos incorrectos, IDs no positivos,
IP inválida, TTL fuera de rango, nonce demasiado corto y una expiración que no
siga a la emisión.

## Firma ECDSA P-256

Los comandos se firman con ECDSA usando la curva `secp256r1` (P-256) y
SHA-256:

```text
ActionCommand
    -> JSON determinista (claves ordenadas y separadores estables)
    -> ECDSA P-256 + SHA-256
    -> DER codificado en Base64 URL-safe
```

El componente emisor necesita la clave privada. El componente verificador
puede funcionar únicamente con la clave pública. Una modificación de cualquier
campo firmado invalida la verificación.

Las claves se cargan desde archivos PEM externos mediante
`CommandSigner.from_env()`. No se generan, escriben ni almacenan claves en el
repositorio.

ECDSA verifica integridad y autenticidad del emisor, pero no concede
autorización por sí mismo. La autorización se valida además contra
`policy_decisions`, `alerts`, `hosts` y `actions`.

## Creación persistida de una acción

`create_signed_action()` realiza estas comprobaciones usando la misma
`Session` que controla la transacción:

1. La decisión existe y tiene un host objetivo.
2. La alerta asociada está en estado `approved`.
3. La decisión es `autonomous`.
4. No existe otra acción para la decisión.
5. El host existe y no está protegido.
6. Se genera un nonce aleatorio.
7. Se crea y firma el `ActionCommand`.
8. Se guarda `Action` en estado `pending`.

La restricción única de `actions.command_nonce` protege la unicidad en la base
de datos. La consulta bloquea la decisión y la acción existente para evitar
duplicaciones concurrentes dentro de la transacción.

## Ejecución y estados

`execute_persisted_action()` localiza la acción por `decision_id` y nonce,
comprueba que siga en `pending` y que la firma coincida con la firma guardada.
Después delega en `SignedCommandExecutor`.

`SignedCommandExecutor` valida, antes de llamar al adaptador:

- firma ECDSA;
- ventana `issued_at`/`expires_at`;
- tipo de acción permitido.

Si el adaptador falla:

```text
Action pending -> failed
```

Si termina correctamente:

```text
Action pending -> executed
Alert approved -> contained
```

Ambos resultados generan un `AuditEvent`.

## Adaptadores de ejecución

### `DryRunQuarantineExecutor`

Es el adaptador seguro para desarrollo y pruebas. No toca Docker, redes ni
contenedores; devuelve un resultado descriptivo.

### `DockerQuarantineExecutor`

Busca exactamente un contenedor en `vlan-corp` cuya IP coincida con el objetivo,
lo desconecta de esa red y lo conecta a `vlan-quarantine`. No acepta comandos
CLI arbitrarios. Al liberarlo, o si la cuarentena falla a medias, lo reconecta a
`vlan-corp` con la misma IP: `backend/inventory.json` registra los hosts por su
IP fija y con otra dirección el inventario dejaría de reconocerlo.

Después de cada cambio vuelve a leer el contenedor y exige que esté solo en la red
esperada; si no, restaura la anterior y devuelve error. Rechaza, sin modificarlo, un
host conectado además a otras redes, porque seguiría comunicado por ellas. Un host
que quedó sin ninguna red se recupera al liberarlo.

`vlan-quarantine` es una red `macvlan` en modo `private` e interna: el host aislado
no llega a Internet, a `vlan-corp`, a `mcp-worker` ni a otros hosts en cuarentena.

La selección se hace con `MCP_DRY_RUN`:

- `true` o ausente: usa `DryRunQuarantineExecutor`;
- `false`: permite seleccionar el adaptador Docker;
- cualquier otro valor: rechaza la configuración.

La ejecución real debe mantenerse desactivada hasta validar el entorno de
Docker, las redes y el mecanismo de reversión TTL.

El selector es fail-closed: solo acepta `true` o `false`. Cualquier otro valor
de `MCP_DRY_RUN` detiene la configuración, y `false` exige un cliente Docker
disponible. El adaptador exige encontrar exactamente un contenedor, comprueba
las dos redes y trata de restaurar la red original si una operación parcial
falla. Esto reduce el riesgo de mover accidentalmente un contenedor equivocado
o dejarlo en un estado de red incompleto.

## Configuración

Las variables se declaran en la raíz [`.env.example`](../../../.env.example).
`.env` es local y está ignorado por Git.

| Variable               |      Obligatoria | Uso                                         |
| ---------------------- | ---------------: | ------------------------------------------- |
| `OPENAI_API_KEY`       | Para usar el LLM | Credencial del proveedor; nunca se versiona |
| `OPENAI_BASE_URL`      |               No | Endpoint compatible alternativo             |
| `AGENT_MODEL`          | Para usar el LLM | Nombre exacto del modelo disponible         |
| `AGENT_TEMPERATURE`    |               No | Temperatura enviada al SDK                  |
| `AGENT_TIMEOUT_S`      |               No | Timeout de la llamada al LLM                |
| `AGENT_MAX_RETRIES`    |               No | Reintentos del SDK                          |
| `MCP_PRIVATE_KEY_PATH` |      Para firmar | Ruta al PEM privado del emisor              |
| `MCP_PUBLIC_KEY_PATH`  |   Para verificar | Ruta al PEM público del verificador         |
| `MCP_DRY_RUN`              | No | `true` mantiene la ejecución simulada |
| `MCP_TRANSPORT`            | No | Transporte del servidor MCP; por defecto `stdio` |
| `MCP_TTL_CHECK_INTERVAL_S` | No | Segundos entre ciclos del worker TTL |

En Docker Compose las claves se esperan en `/run/secrets`. El Compose monta la
carpeta local `./secrets` como solo lectura; los archivos PEM deben existir
localmente y están excluidos por `.gitignore`.

Para crearlas, una sola vez:

```bash
docker compose run --rm mcp-keygen
```

El servicio `mcp-keygen` (perfil `setup`) usa la imagen del backend sin red,
monta `./secrets` con escritura y ejecuta `python -m app.mcp.keygen /keys`.
Genera un par P-256 nuevo: la privada en PKCS#8, creada con permisos `600`
cuando el sistema de archivos los admite, y la pública en SubjectPublicKeyInfo. Si el par ya existe no lo modifica; si
solo existe uno de los dos archivos, se detiene sin tocarlo. Para rotar las
claves:

```bash
docker compose run --rm mcp-keygen python -m app.mcp.keygen /keys --force
```

El backend vuelve a leer las claves en cada alerta y cada aprobación, así que
no hace falta reiniciarlo. Las acciones pendientes firmadas con la clave
anterior dejarán de verificarse.

Para ejecutar contra los contenedores del laboratorio, `backend` y
`mcp-worker` montan `/var/run/docker.sock`. `backend` ejecuta la acción
autorizada y `mcp-worker` realiza la reversión TTL; el worker también está
conectado a `vlan-quarantine` para que Compose cree esa red al levantar el
entorno.

El socket Docker equivale a privilegios elevados sobre el motor. Por eso este
montaje queda limitado al laboratorio y `MCP_DRY_RUN=true` debe mantenerse
durante las pruebas iniciales. No se debe exponer el socket por TCP ni publicar
el servidor MCP directamente a Internet.

No se deben pegar claves privadas en `.env.example`, en el código ni en una
imagen Docker.

## Integración final

`POST /alerts` ejecuta la fase de contención solo cuando la decisión persistida
es `autonomous`. En ese caso crea una acción firmada, la ejecuta con el
adaptador seleccionado y confirma `approved -> contained` únicamente después
de recibir un resultado exitoso. Si el adaptador falla, la acción queda
`failed`, la alerta conserva `approved` y el endpoint responde `503`.

El servidor MCP se inicia con:

```powershell
$env:PYTHONPATH="backend"
python -m app.mcp.server
```

Su única herramienta recibe `decision_id`, `nonce` y `signature`. El host y la
IP se recuperan desde PostgreSQL; por eso el cliente no puede redirigir la
acción a otro objetivo. La acción debe existir en estado `pending` y la firma
debe coincidir con la registrada.

El worker de TTL se inicia con:

```powershell
$env:PYTHONPATH="backend"
python -m app.mcp.worker
```

Busca acciones `executed` cuyo TTL expiró, revierte el contenedor a
`vlan-corp`, cambia la acción a `released` y la alerta a `reverted`. Si Docker
falla, conserva la acción `executed`, audita el error y reintentará en el
siguiente ciclo.

## Controles manuales de contención

Las rutas `POST /actions/{action_id}/keep` y
`POST /actions/{action_id}/release` requieren una sesión de administrador y
`X-CSRF-Token`.

- `keep` desactiva el vencimiento automático de la acción sin modificar el TTL
  original de la decisión; el worker deja de seleccionarla.
- `release` devuelve el contenedor a `vlan-corp`, conserva su IP del inventario,
  marca la acción como `released`, transiciona la alerta a `reverted` y registra
  la operación en auditoría.
- Ambas operaciones solo aplican a acciones ejecutadas. `keep` rechaza acciones
  cuyo TTL ya venció; `release` es idempotente para una acción ya liberada.
- Si Docker no completa la liberación, la API responde `503`, registra el fallo
  y conserva la acción ejecutada para permitir un reintento.

La fecha de expiración efectiva se guarda en `actions.expires_at`. Las acciones
ejecutadas que ya existían al aplicar la migración reciben una fecha calculada
desde su `executed_at` y el TTL registrado; una fecha nula significa que la
reversión automática está desactivada.

## Pruebas

Pruebas unitarias sin Docker:

```powershell
$env:PYTHONPATH="backend"
python -m unittest backend/tests/test_mcp_contracts.py backend/tests/test_mcp_execution.py -v
```

Las pruebas PostgreSQL de acciones requieren migraciones aplicadas y
`DATABASE_URL`:

```powershell
docker run --rm `
  --network centinela_vlan-mgmt `
  -e DATABASE_URL="postgresql+psycopg://usuario:clave@centinela-postgres:5432/centinela" `
  -e PYTHONPATH=/app `
  -v "${PWD}\backend:/app" `
  centinela-backend `
  python -m unittest discover -s /app/tests -p "test_db.py" -v
```

Las claves, contraseñas y valores reales deben sustituirse solo en el entorno
local
