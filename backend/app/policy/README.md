# Motor de políticas

El motor de políticas es un guardrail determinista. Valida propuestas de
contención antes de que otro componente pueda ejecutar una acción. No llama a
Docker, MCP, LangGraph ni a un modelo de lenguaje.

## Flujo

```text
propuesta estructurada
        |
        v
validación de acción, host, score, TTL y reversibilidad
        |
        v
tipo de origen: ¿puede aislarse?
        |
        v
confianza + score + puertos + límite horario
        |
        v
autonomous / approval_required / log_only / escalated / rejected
```

## Reglas actuales

- Solo se permite `quarantine_host`.
- `gateway`, `dns`, `backend` y `sensor` están protegidos y nunca se aíslan, igual
  que los que marca el inventario.
- Un origen protegido, ajeno al inventario o externo se escala a una persona si el
  score es medio o alto. En los dos últimos casos, una confianza baja del modelo
  basta para solo registrarlo; en un equipo protegido, no.
- Si el origen ya está aislado, la alerta solo se registra.
- El score de anomalía y la confianza deben estar entre `0` y `1`.
- Los valores no numéricos, booleanos y no finitos se rechazan sin lanzar una
  excepción durante la evaluación.
- La acción debe ser reversible.
- El TTL por defecto es de 30 minutos.
- El TTL explícito debe estar entre 1 y 30 minutos.
- Los hosts protegidos se comparan sin distinguir mayúsculas y minúsculas ni
  espacios externos; una configuración sin hosts protegidos es inválida.
- Score alto (`>= 0.70`) y confianza alta (`>= 0.85`) permiten una acción
  autónoma si la actividad abarca al menos 15 puertos distintos y no se superaron 3 acciones
  autónomas en la última hora. Con menos puertos se exige aprobación: un barrido y un equipo de
  monitorización son casi iguales, y la confianza del modelo no los distingue
  ([evaluación](../../../docs/evaluacion.md#de-la-alerta-a-la-decisión)).
- Score y confianza medios (`>= 0.40` y `>= 0.60`) requieren aprobación.
- Los demás casos se registran sin ejecutar una acción.
- Si se alcanza el límite horario, una acción autónoma pasa a aprobación.
- Si la observación tiene más de 15 minutos, una acción autónoma pasa a aprobación.
- Sin valoración del modelo (`confidence=None`), un score medio o alto requiere
  aprobación y uno bajo solo se registra; nunca hay acción autónoma.

Los umbrales y límites viven en `PolicyConfig` para que puedan cambiarse con
una decisión explícita del equipo y puedan probarse sin modificar el motor.
El procesador de alertas calcula el límite desde PostgreSQL con
`PostgreSQLPolicyEvaluator`, así que lo siguiente solo aplica al usar
`PolicyEngine` directamente.
En ese caso el contador vive en la memoria del proceso y solo avanza al llamar a
`record_autonomous_action()`; evaluar una propuesta no lo consume.

## Contrato de entrada

```python
ActionProposal(
    action="quarantine_host",
    host_id="client-a",
    anomaly_score=0.91,
    dst_ports_distinct=121,
    confidence=0.90,
    ttl_min=30,
    reversible=True,
    host_kind=HostKind.REGISTERED,
    observed_at=datetime.now(UTC),
)
```

## Decisiones

`PolicyDecision.decision.type` puede ser:

- `autonomous`: una capa de actuación podría ejecutar la cuarentena.
- `approval_required`: debe esperar aprobación administrativa.
- `log_only`: se registra el evento sin aislar.
- `escalated`: el origen no puede aislarse y debe intervenir una persona.
- `rejected`: la propuesta viola una regla.

El motor no ejecuta acciones. `app/mcp/actions.py` solo firma un comando si la
decisión persistida es `autonomous` o la aprobó un administrador, y vuelve a
comprobar que el host está registrado, no está protegido y no está ya aislado.

`host_kind` procede del inventario (`app/alerts/hosts.py`); el modelo no puede
influir en él.

## Pruebas

```powershell
docker compose run --rm backend python -m unittest tests.test_policy -v
```

Las pruebas no descargan modelos ni requieren Docker Engine: solo validan la
lógica determinista.
