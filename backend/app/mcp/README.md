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
| `__init__.py`  | API pública del paquete MCP                                        |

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
CLI arbitrarios.

La selección se hace con `MCP_DRY_RUN`:

- `true` o ausente: usa `DryRunQuarantineExecutor`;
- cualquier otro valor: permite seleccionar el adaptador Docker.

La ejecución real debe mantenerse desactivada hasta validar el entorno de
Docker, las redes y el mecanismo de reversión TTL.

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
| `MCP_DRY_RUN`          |               No | `true` mantiene la ejecución simulada       |

En Docker Compose las claves se esperan en `/run/secrets`. El Compose monta la
carpeta local `./secrets` como solo lectura; los archivos PEM deben existir
localmente y están excluidos por `.gitignore`.

No se deben pegar claves privadas en `.env.example`, en el código ni en una
imagen Docker.

## Estado actual y trabajo posterior

Este bloque deja implementados los contratos, la firma, la autorización
persistida, la ejecución segura y la selección dry-run/Docker. Todavía queda
la integración de producción con el endpoint o un worker MCP que:

- obtenga decisiones autorizadas;
- cree y ejecute acciones;
- confirme el resultado;
- gestione la reversión automática por TTL;
- exponga herramientas MCP mediante el transporte elegido;
- añada pruebas end-to-end con PostgreSQL y Docker;
- documente la operación final para colaboradores.

No debe marcarse una alerta como `contained` desde el endpoint antes de que
`execute_persisted_action()` confirme el resultado del adaptador.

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
