# Contrato de API frontend ↔ backend (borrador)

> Estado: contrato de referencia del frontend; algunas formas de ejemplo son mock.
> Base: `http://localhost:8000`. JSON en `snake_case`. Fechas en ISO 8601 (UTC).
> Las rutas operativas requieren sesión; las escrituras requieren CSRF.

## Convenciones

- Errores: formato por defecto de FastAPI, `{"detail": "mensaje"}`.
  Códigos usados: `404` (no existe), `409` (la acción ya no aplica, ej. alerta ya resuelta).
- El backend necesita `CORSMiddleware` permitiendo `http://localhost:5173`.
- El frontend actualizará los datos por polling (cada ~5 s). Más adelante se puede pasar a SSE.
- El **backend es la autoridad** de la decisión (`status`). El frontend dibuja las
  bandas de score según los umbrales actuales 0,40 / 0,70. El score no es una
  probabilidad calibrada.

## Rutas

| Método | Ruta | Descripción | Respuesta |
|---|---|---|---|
| GET | `/hosts` | Lista de hosts | `Host[]` |
| POST | `/hosts/{id}/release` | Saca un host de cuarentena | `Host` |
| GET | `/alerts` | Alertas, más recientes primero | `Alert[]` |
| GET | `/alerts/unread-count` | Alertas no leídas para el usuario autenticado | `{"count": number}` |
| POST | `/alerts/{id}/read` | Marca una alerta como leída para el usuario actual (idempotente; requiere CSRF) | `204 No Content` |
| POST | `/alerts/{id}/approve` | Aprueba la contención propuesta | `Alert` |
| POST | `/alerts/{id}/reject` | Rechaza la propuesta | `Alert` |
| POST | `/alerts/{id}/contain` | Repite una contención aprobada que falló (administrador; requiere CSRF) | `Alert` |
| POST | `/alerts/{id}/resolve` | Cierra una alerta escalada (administrador; requiere CSRF) | `{"alert_id", "alert_status"}` |
| POST | `/alerts/{id}/retry` | Repite un análisis fallido (administrador; requiere CSRF) | `202`, `{"alert_id", "alert_status"}` |
| POST | `/alerts/{id}/keep` | Confirma una contención y cancela la reversión automática | `Alert` |
| POST | `/alerts/{id}/revert` | Revierte la contención ahora | `Alert` |
| GET | `/containment` | Modo de las próximas contenciones | `{"simulated": boolean}` |
| GET | `/knowledge/documents` | Documentos que consulta el agente (solo lectura) | `KnowledgeDocument[]` |
| GET | `/audit-log` | Bitácora encadenada | `AuditLog` |

## Formas de los datos

La respuesta operativa de `GET /alerts` incluye `is_read` por usuario. El detalle
también lo incluye. Abrir el detalle marca la alerta como leída; el contador consulta
`/alerts/unread-count` para incluir alertas fuera de la página visible. Las lecturas
se guardan en la base de datos y no cambian el estado operativo de la alerta.

El backend omite el análisis LLM para scores menores a 0,40: registra la alerta como
`logged` con una razón explícita. Todas las alertas se registran, sean cuales sean su
origen y su destino.
El sensor emite una alerta por origen a los 3 segundos de cada episodio anómalo, que
termina tras 10 segundos sin anomalías. Mientras dura, solo la repite si el alcance
crece un 50 % o cada 15 minutos.
Las alertas críticas sin atender encabezan `GET /alerts`.

### Host

```json
{
  "id": "client-a",
  "name": "client-a",
  "ip": "172.18.0.5",
  "segments": ["vlan-corp"],
  "status": "normal",
  "last_score": 0.18,
  "whitelisted": false
}
```

`status`: `"normal"` | `"quarantined"`. `last_score`: 0 a 1.

### Alert

```json
{
  "id": "A-104",
  "host_ref": 2,
  "host_id": "client-a",
  "source_ip": "172.18.0.66",
  "source_host": "attacker",
  "origin_kind": "registered",
  "priority": "normal",
  "score": 0.81,
  "status": "pending_approval",
  "is_read": false,
  "detected_at": "2026-10-13T15:20:00Z",
  "features": {
    "dst_ports_distinct": 1000,
    "dst_ips_distinct": 1,
    "failed_connections": 975,
    "syn_count": 2100,
    "syn_ack_ratio": 84,
    "pkt_count": 2140,
    "mean_pkt_size": 58
  },
  "usual_max": {
    "dst_ports_distinct": 4,
    "dst_ips_distinct": 13,
    "failed_connections": 0
  },
  "retrieved_context": {
    "text": "Incidente #23: mismo patrón desde este host...",
    "source": { "document_id": "incidente-001", "fragment_index": 0 }
  },
  "reasoning": "El patrón coincide con un escaneo TCP SYN...",
  "policy_checks": [
    { "rule": "Host fuera de la lista blanca", "passed": true },
    { "rule": "Acciones esta hora: 1 de 5", "passed": true },
    { "rule": "Acción reversible", "passed": true }
  ],
  "action_host": "attacker",
  "containment_expires_at": null
}
```

- `source_ip` y `source_host` identifican el origen de la actividad; `host_id`, su
  destino principal.
- `origin_kind`: `"registered"` | `"protected"` | `"unregistered"` | `"external"`, según
  el inventario al recibir la alerta. `null` en las anteriores a este campo.
- `priority`: `"normal"` | `"high"` | `"critical"`.
- `action_host` es el equipo sobre el que se propone o ejecuta una acción: el origen, o
  `null` si no puede aislarse.
- En la respuesta HTTP sin adaptar, `host_id` es el ID numérico y la decisión contiene
  `action_host_id` / `action_host_name`. El frontend adapta esos valores a `host_ref`,
  nombres de host y los campos anteriores.
- `status`: `"received"` (en cola de análisis) | `"analysis_failed"` | `"pending_approval"` | `"contained"` | `"log_only"` | `"approved"` (autorizada, sin completar) | `"rejected"` | `"reverted"` | `"escalated"` | `"resolved"`.
- `features`: los atributos de la actividad del origen hacia todos sus destinos
  (`sensor/features.py`). `failed_connections` falta en las alertas anteriores a esa métrica.
  La interfaz decide qué etiqueta mostrar para cada clave.
- `usual_max`: máximos habituales de la línea base entre equipos que contactan un número
  parecido de destinos. La interfaz destaca los valores que los superan; si ninguno lo hace, lo
  inusual es la combinación. Es `null` en las alertas anteriores a este campo.
- `retrieved_context`: `null` si el RAG no encontró nada relevante.
- `containment_expires_at`: fecha en que la contención se revierte sola (30 min tras
  contener). `null` si no hay contención activa o ya fue confirmada con `/keep`.
  El frontend calcula la cuenta regresiva con esta fecha, no con un contador propio.

- `containment_simulated`: si la contención activa solo se simuló. Conserva el modo con el que
  se ejecutó, aunque la configuración cambie después. En la API es `simulated` en cada acción
  y `containment_simulated` en cada host en cuarentena; es `null` si no llegó a ejecutarse.

### KnowledgeDocument

```json
{
  "id": "politica-contencion",
  "name": "Política de contención",
  "type": "Política",
  "updated_at": "2026-09-10",
  "source": "backend/knowledge/politica_contencion.txt",
  "indexed": true,
  "fragments": [
    { "title": "Sección 2: Escaneos", "text": "Más de 30 puertos en menos de 10 s...", "used_in_alert": "A-103" }
  ]
}
```

`used_in_alert` es `null` si ningún alerta usó ese fragmento.

### AuditLog

```json
{
  "chain_valid": true,
  "entries": [
    {
      "index": 1,
      "event": "Contención automática",
      "detail": "client-b movido a vlan-quarantine, puntaje 0,91",
      "timestamp": "2026-10-13T15:06:00Z",
      "prev_hash": "000...0",
      "hash": "9f2c...e1"
    }
  ]
}
```

`hash` = SHA-256 (hex) de la entrada, incluyendo `prev_hash`. `chain_valid` lo calcula
el backend al recorrer la cadena; el frontend solo lo muestra.

## Preguntas para el equipo

1. ¿`approve` ejecuta la contención de inmediato y devuelve la alerta ya en `contained`?
2. ¿Los textos (`reasoning`, `policy_checks`) los genera el backend en español?
3. ¿Se usa polling o SSE para las alertas nuevas?