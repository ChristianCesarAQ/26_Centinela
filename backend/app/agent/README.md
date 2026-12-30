# Agente de análisis

Convierte una alerta en una propuesta y la somete al motor de políticas. **No ejecuta acciones** ni
importa el código de contención: termina cuando la decisión queda registrada.

## Flujo

```mermaid
flowchart LR
  A[recibir_alerta] --> B[consultar_rag] --> C[analizar] --> D[generar_propuesta] --> E[evaluar_politica] --> F[registrar_resultado]
  A -.->|alerta inválida| F
  C -.->|respuesta inválida| F
```

| Nodo | Qué hace |
|---|---|
| `recibir_alerta` | Valida la alerta y busca su origen en el inventario |
| `consultar_rag` | Describe la alerta con palabras y recupera incidentes y políticas parecidos |
| `analizar` | Pide al modelo una valoración a partir de la alerta, las anteriores del mismo origen en la última hora y los documentos |
| `generar_propuesta` | Une la valoración con datos fiables: origen, score y puertos salen de la alerta |
| `evaluar_politica` | Obtiene la decisión del [motor de políticas](../policy/README.md) |
| `registrar_resultado` | Guarda el análisis, también si falló |

## Qué puede hacer el modelo

Solo responde un objeto JSON con confianza, duración, justificación y documentos citados. Se rechaza
si contiene campos desconocidos, valores fuera de rango o documentos que no se le entregaron. No
recibe herramientas y no elige el equipo afectado. Para indicar que la actividad parece legítima usa
una confianza baja.

## Ante un fallo

| Situación | Resultado |
|---|---|
| El modelo no responde o su respuesta no es válida | Sin propuesta. Se repite hasta cinco veces y después espera a una persona |
| El RAG no está disponible | Continúa sin contexto, con la confianza limitada a 0,84: no puede haber aislamiento autónomo |
| El historial no está disponible | Continúa y se lo indica al modelo |
| El inventario no está disponible | Sin propuesta |

Se registra el tipo de error, nunca su mensaje: el de un SDK puede incluir credenciales.

La cola y los reintentos están en [`app/alerts`](../alerts/processor.py); los motivos, en el
[ADR 4](../../../docs/adr/0004-cola-en-postgresql.md).

## Uso

El grafo depende de las interfaces de [`ports.py`](ports.py). En producción, los adaptadores usan
PostgreSQL; para probarlo sin base de datos:

```python
from app.agent import AgentDependencies, AlertAgent
from app.agent.adapters import (
    KnowledgeBaseRetriever, LoggingAnalysisRecorder, OpenAIChatModel, StaticHostInventory,
)
from app.policy import PolicyEngine

agent = AlertAgent(AgentDependencies(
    retriever=KnowledgeBaseRetriever(knowledge_base),
    model=OpenAIChatModel.from_env(),
    policy=PolicyEngine(),
    inventory=StaticHostInventory({"172.30.0.12": "client-b"}),
    recorder=LoggingAnalysisRecorder(),
))
record = agent.analyze(alert)
record.decision_type
```

Con umbrales distintos de los habituales, crea la configuración con
`AgentConfig.for_policy(policy.config)`.

Las variables del modelo se describen en
[configuracion.md](../../../docs/configuracion.md#modelo-de-lenguaje).

## Pruebas

```bash
./scripts/test-backend.sh 26_centinela-backend tests.test_agent   # flujo y errores, con un modelo simulado
./scripts/evaluate-decisions.sh                                   # decisiones con respuestas reales guardadas
```
