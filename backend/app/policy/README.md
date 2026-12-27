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
lista de hosts protegidos
        |
        v
confianza + score + límite horario
        |
        v
autonomous / approval_required / log_only / rejected
```

## Reglas actuales

- Solo se permite `quarantine_host`.
- `gateway`, `dns`, `backend` y `sensor` están protegidos y siempre se rechazan.
- El host debe existir.
- El score de anomalía y la confianza deben estar entre `0` y `1`.
- Los valores no numéricos, booleanos y no finitos se rechazan sin lanzar una
  excepción durante la evaluación.
- La acción debe ser reversible.
- El TTL por defecto es de 30 minutos.
- El TTL explícito debe estar entre 1 y 30 minutos.
- Los hosts protegidos se comparan sin distinguir mayúsculas y minúsculas ni
  espacios externos; una configuración sin hosts protegidos es inválida.
- Score alto (`>= 0.70`) y confianza alta (`>= 0.85`) permiten una acción
  autónoma si no se superaron 3 acciones autónomas en la última hora.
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
El contador de acciones se mantiene en memoria y está protegido para uso
concurrente dentro de un proceso. Antes de desplegar múltiples workers o
reiniciar el servicio, debe sustituirse por un almacenamiento compartido y
durable; de lo contrario, cada proceso tendría un contador independiente.

## Contrato de entrada

```python
ActionProposal(
    action="quarantine_host",
    host_id="client-a",
    anomaly_score=0.91,
    confidence=0.90,
    ttl_min=30,
    reversible=True,
    host_exists=True,
    observed_at=datetime.now(UTC),
)
```

## Decisiones

`PolicyDecision.decision.type` puede ser:

- `autonomous`: una capa de actuación podría ejecutar la cuarentena.
- `approval_required`: debe esperar aprobación administrativa.
- `log_only`: se registra el evento sin aislar.
- `rejected`: la propuesta viola una regla.

El motor todavía no ejecuta ninguna acción. La futura integración con MCP debe
aceptar únicamente una decisión `autonomous` o una decisión aprobada por el
administrador, y volver a validar el estado del host antes de actuar.
Después de una ejecución exitosa, la capa de actuación debe llamar a
`record_autonomous_action()` para actualizar el límite horario. Evaluar una
propuesta no consume el límite por sí solo.

El límite se protege con un bloqueo dentro del proceso. La reserva atómica
entre varios procesos y la persistencia después de reinicios quedan pendientes
para la integración futura con almacenamiento compartido.

`host_exists` debe provenir de un inventario confiable o de una consulta a la
capa de actuación; no debe aceptarse como una afirmación sin verificar del LLM.

## Pruebas

```powershell
docker compose run --rm backend python -m unittest tests.test_policy -v
```

Las pruebas no descargan modelos ni requieren Docker Engine: solo validan la
lógica determinista.
