# Orquestador de alertas (LangGraph)

Procesa una alerta validada, consulta el RAG, pide un análisis al modelo de
lenguaje y envía una propuesta estructurada al Policy Engine. **No ejecuta
acciones**: termina en la decisión de política y la registra. No importa MCP ni
Docker.

## Flujo

```text
recibir_alerta ──(alerta inválida / inventario caído)──────────┐
      │                                                        │
consultar_rag        (si falla: sigue sin contexto)            │
      │                                                        │
   analizar ──(el modelo falla o responde algo inválido)───────┤
      │                                                        │
generar_propuesta    (determinista)                            │
      │                                                        │
evaluar_politica     PolicyEngine.evaluate()                   │
      │                                                        │
registrar_resultado ◄──────────────────────────────────────────┘
```

| Nodo | Qué hace |
|---|---|
| `recibir_alerta` | Valida el contrato `AnomalyAlert` (instancia, JSON o dict) y resuelve el origen en el inventario |
| `consultar_rag` | Describe la alerta en lenguaje natural y busca incidentes y políticas |
| `analizar` | Envía al modelo la alerta, las anteriores del mismo origen en la última hora y el contexto, y valida la respuesta con `LLMAssessment` |
| `generar_propuesta` | Construye la `ActionProposal` con datos confiables |
| `evaluar_politica` | Llama al Policy Engine; es el único destino de una propuesta |
| `registrar_resultado` | Construye un `AnalysisRecord` y lo entrega al registrador |

## Seguridad

- El modelo no recibe `tools` ni funciones: solo puede devolver un objeto JSON.
- La respuesta se valida con `LLMAssessment` (`strict`, `extra="forbid"`):
  campos desconocidos, acciones distintas de `quarantine_host`, confianza fuera
  de `[0, 1]`, tipos incorrectos o texto que no sea JSON se rechazan.
- El modelo **no elige el host, el score ni la reversibilidad**. El
  objetivo es siempre el origen de la alerta (`source_ip`), clasificado según el
  inventario; el score sale de la alerta y `reversible` es siempre `True`. El modelo solo aporta
  confianza, TTL, justificación y precedentes.
- Los `precedent_ids` deben estar entre los documentos que devolvió el RAG; si
  el modelo cita uno inventado, la respuesta se rechaza.
- La única arista que sale de `generar_propuesta` va a `evaluar_politica`
  (verificado en las pruebas).
- Ante cualquier error el análisis termina **sin propuesta** y queda registrado
  como `failed` o `invalid_input`.
- Los errores registrados guardan solo el tipo de excepción, nunca su mensaje:
  el mensaje de un SDK puede incluir datos de credenciales. La clave del modelo
  la lee el SDK de la variable de entorno; no pasa por el estado del grafo.

## Manejo de errores

| Situación | Resultado |
|---|---|
| Alerta que no cumple el contrato | `invalid_input`; no se consulta el RAG ni el modelo |
| Inventario no disponible | `failed`; no se consulta el RAG ni el modelo |
| RAG no disponible | Sigue sin contexto. La confianza se limita a `degraded_confidence_cap` (0,84), así que como mucho se pide aprobación |
| Historial de alertas no disponible | Sigue sin él; el modelo lo sabe y el error queda registrado |
| RAG sin precedentes relevantes | Normal: el modelo recibe "no se encontraron precedentes" |
| El modelo lanza una excepción | `failed`, sin propuesta |
| Respuesta inválida del modelo | `failed`, sin propuesta |
| El Policy Engine falla | `failed`, sin decisión |
| El registrador falla | La excepción se propaga: un resultado sin registrar no debe usarse para actuar |

Para que el modelo diga "no aislar" usa una confianza baja: el Policy Engine la
convierte en `log_only`.

## Puertos y adaptadores

El grafo depende solo de las interfaces de `ports.py`. El procesador de alertas usa los
adaptadores de PostgreSQL; los demás sirven para pruebas y demostraciones.

| Puerto | Con PostgreSQL | Sin base de datos |
|---|---|---|
| `ContextRetriever` | `KnowledgeBaseRetriever` sobre `KnowledgeBase.search` | `UnavailableRetriever` si el RAG no arrancó |
| `AssessmentModel` | `OpenAIChatModel` (SDK de OpenAI o servidor compatible) | Igual |
| `PolicyEvaluator` | `PostgreSQLPolicyEvaluator` (límite horario desde `policy_decisions`) | `PolicyEngine` (contador en memoria) |
| `HostInventory` | `PostgreSQLHostInventory` | `StaticHostInventory` (mapa IP → nombre) |
| `AlertHistory` | `PerCallAlertHistory` | Opcional: sin él, el modelo no recibe la actividad previa |
| `AnalysisRecorder` | `PostgreSQLAnalysisRecorder` | `LoggingAnalysisRecorder` / `InMemoryAnalysisRecorder` |

### A quién se aísla

`AnomalyAlert` distingue `source_ip`, que inició la actividad, y `target_ip`, su
destino principal. La contención se aplica solo al **origen**. Aislar al destino
permitiría a un atacante desconectar un servidor con solo escanearlo.

| Origen | Decisión con evidencia suficiente |
|---|---|
| Interno, registrado | Aislamiento autónomo o con aprobación |
| Protegido | Se escala con prioridad crítica: nunca se aísla y puede estar comprometido |
| Interno, no registrado | Se escala con prioridad alta: hay que identificarlo |
| Externo | Se escala con la recomendación de bloquearlo en el firewall |

Todas las alertas se registran, también las dirigidas a equipos protegidos, que
reciben prioridad alta. Un equipo atacado que resulta comprometido se aísla
cuando empieza a actuar como origen.

`INTERNAL_NETWORKS` define qué direcciones se consideran internas. Centinela no
bloquea orígenes externos: haría falta integrar un firewall.

**Suplantación de IP.** El origen de un paquete puede falsificarse para provocar
el aislamiento de un tercero. Lo limitan la lista de equipos protegidos, el
máximo de aislamientos autónomos por hora y la liberación automática, pero no lo
impiden. En una red real corresponde al switch (DHCP Snooping, IP Source Guard).

`backend/inventory.json` es la fuente de verdad: al arrancar, `app.db.seed` lo
carga en `hosts` y `sensors`, y lo que deja de figurar pierde su registro.
`save_alert` crea un host al verlo en una alerta, pero sin `is_registered`, así
que para el inventario ese host no existe. Las IPs coinciden con las direcciones
fijas de `vlan-corp` en `docker-compose.yml`. El sensor usa la red del host, por
lo que su tráfico sale con la IP del `gateway`, y el DNS de Docker no tiene IP en
esa red; por eso `sensor` y `dns` no aparecen en el archivo.

### Límite de acciones autónomas

`PostgreSQLPolicyEvaluator` cuenta las decisiones `autonomous` de la última hora
en `policy_decisions`. Una decisión cuenta desde que se registra, aunque su
contención falle. Un bloqueo de PostgreSQL hasta el commit evita que dos
alertas simultáneas ocupen el mismo cupo.

### Contrato con la bitácora

`AnalysisRecord` (en `models.py`) es lo que se registra de cada análisis: campos
planos y sin secretos, pensados para mapearse a una tabla. Incluye la
confianza del modelo (`model_confidence`) y la que recibió el Policy Engine
(`confidence`), que difieren cuando el RAG no estaba disponible.

## Uso

```python
from app.agent import AgentDependencies, AlertAgent
from app.agent.adapters import (
    KnowledgeBaseRetriever, LoggingAnalysisRecorder, OpenAIChatModel, StaticHostInventory,
)
from app.policy import PolicyEngine

agent = AlertAgent(AgentDependencies(
    retriever=KnowledgeBaseRetriever(app.state.kb),
    model=OpenAIChatModel.from_env(),
    policy=PolicyEngine(),
    inventory=StaticHostInventory({"172.18.0.3": "client-b"}),
    recorder=LoggingAnalysisRecorder(),
))
record = agent.analyze(alert)  # AnomalyAlert, JSON o dict
record.decision_type           # autonomous / approval_required / log_only / escalated / rejected / None
```

Si el `PolicyEngine` usa umbrales distintos a los por defecto, crea la
configuración con `AgentConfig.for_policy(policy.config)`. `AlertAgent` se niega
a arrancar si el tope de confianza sin RAG permitiría una acción autónoma.

### Procesamiento en segundo plano

`POST /alerts` solo registra la alerta y responde `202`. El análisis lo realiza
[`app/alerts/processor.py`](../alerts/processor.py), que consume una cola en PostgreSQL
(`analysis_jobs`):

| Situación | Resultado |
|---|---|
| El modelo responde | Se guardan el análisis y la decisión, y la alerta sale de la cola |
| El modelo o la contención no están disponibles | Hasta 5 intentos, con esperas de 30 s, 1, 2 y 4 min |
| Se agotan los intentos | Estado `analysis_failed`; un administrador puede reintentar desde el panel |
| El backend se interrumpe durante un análisis | Otro proceso lo retoma al vencer su plazo |
| No hay un modelo configurado | Se decide solo con reglas, que exigen revisión humana |
| La evidencia tiene más de 15 minutos | Nunca se aísla de forma autónoma |

El grafo no ejecuta acciones. Si la decisión es `autonomous`, el procesador la confirma en
la base de datos y después firma y ejecuta la contención con `app.mcp`. Si esta falla, la
acción queda `failed` y la alerta conserva `approved`.

## Configuración del modelo

Sin `AGENT_MODEL` y `OPENAI_API_KEY` el agente no consulta ningún modelo.

| Variable | Uso |
|---|---|
| `OPENAI_API_KEY` | Clave del proveedor (la lee el SDK) |
| `OPENAI_BASE_URL` | Opcional: servidor compatible con la API de OpenAI |
| `AGENT_MODEL` | Nombre del modelo |
| `AGENT_TEMPERATURE` | Opcional; si no se define no se envía |
| `AGENT_TIMEOUT_S` | Tiempo máximo por llamada (por defecto 30) |
| `AGENT_MAX_RETRIES` | Reintentos del SDK (por defecto 1) |

## Pruebas

```powershell
docker compose run --rm --build -v "${PWD}\backend\tests:/app/tests" backend sh -c "alembic upgrade head && python -m unittest tests.test_agent tests.test_alert_api tests.test_seed tests.test_db -v"
```

`tests/` no está en la imagen, por eso se monta. `tests.test_db` revierte sus
cambios al terminar y se salta fuera de Docker si no hay PostgreSQL configurado.

Usan un RAG, un modelo y un inventario simulados con el Policy Engine real. No
descargan modelos ni llaman a ningún LLM. Cubren el flujo completo, la consulta
al RAG con los datos de la alerta, respuestas inválidas del modelo, errores del
RAG, del modelo, del inventario y de la política, hosts protegidos o
desconocidos, y que el paquete no importe MCP ni Docker.
