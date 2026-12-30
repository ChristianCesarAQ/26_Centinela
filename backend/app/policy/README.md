# Motor de políticas

Decide qué se hace con una propuesta de contención. Es código determinista: no consulta al modelo de
lenguaje, la red, la base de datos ni Docker. Con los mismos datos devuelve siempre la misma decisión.

## Reglas

Se aplican en este orden:

1. **Validez.** Se rechaza una acción que no corresponda al origen (`quarantine_host` para un equipo
   interno, `block_ip` para uno externo), irreversible, con valores fuera de rango o con una duración que
   no esté entre 1 y 30 minutos.
2. **Tipo de origen.** Un equipo protegido o sin registrar no se aísla: se escala si el score
   llega a 0,40. Una confianza baja evita la escalada, salvo en un equipo protegido, porque un modelo
   equivocado no debe ocultar que un equipo crítico está comprometido.
3. **Ya contenido.** Si el origen ya está aislado o bloqueado, solo se registra.
4. **Origen externo.** Bloquearlo siempre requiere aprobación
   ([ADR 9](../../../docs/adr/0009-bloqueo-en-el-firewall.md)).
5. **Evidencia.** Decide entre aislar, pedir aprobación o registrar.

| Decisión | Condición |
|---|---|
| `autonomous` | Score ≥ 0,70, confianza ≥ 0,85 y al menos 15 puertos distintos |
| `approval_required` | Score ≥ 0,40 y confianza ≥ 0,60, o sin valoración del modelo |
| `log_only` | El resto |
| `escalated` | El origen no puede aislarse y la evidencia merece atención |
| `rejected` | La propuesta no es válida |

Una decisión autónoma pasa a requerir aprobación si ya hubo tres en la última hora o si la
observación tiene más de 15 minutos.

El mínimo de 15 puertos existe porque la confianza del modelo no distingue un barrido de un servidor
de monitorización; véase la
[evaluación](../../../docs/evaluacion.md#cuánto-tráfico-legítimo-se-aislaría-por-error).

## Uso

```python
from app.policy import ActionProposal, PolicyEngine

decision = PolicyEngine().evaluate(ActionProposal(
    action="quarantine_host",
    host_id="client-a",
    anomaly_score=0.91,
    dst_ports_distinct=121,
    confidence=0.90,
    ttl_min=30,
    reversible=True,
    observed_at=datetime.now(UTC),
))
decision.decision.type     # autonomous
decision.decision.reason   # motivo que se muestra en el panel
```

Los límites están en `PolicyConfig` ([`models.py`](models.py)). Al modificarlos hay que repetir
`./scripts/evaluate-decisions.sh --check`.

`PolicyEngine` no recuerda las decisiones anteriores entre procesos. En producción,
`PostgreSQLPolicyEvaluator` obtiene de la base de datos las de la última hora y bloquea la consulta
para que dos alertas simultáneas no ocupen el mismo cupo.

Los equipos protegidos son los marcados en `backend/inventory.json`, además de una lista mínima en
`PolicyConfig`: basta una de las dos fuentes.

## Pruebas

```bash
./scripts/test-backend.sh 26_centinela-backend tests.test_policy
```
