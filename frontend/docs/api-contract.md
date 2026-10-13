# Contrato de API frontend ↔ backend (borrador)

> Estado: **propuesta**, pendiente de revisión por el equipo de backend.
> Base: `http://localhost:8000`. JSON en `snake_case`. Fechas en ISO 8601 (UTC).
> Fase actual: sin autenticación ni permisos. El frontend usa datos mock
> (`frontend/src/data/mock/`) con exactamente estas formas.

## Convenciones

- Errores: formato por defecto de FastAPI, `{"detail": "mensaje"}`.
  Códigos usados: `404` (no existe), `409` (la acción ya no aplica, ej. alerta ya resuelta).
- El backend necesita `CORSMiddleware` permitiendo `http://localhost:5173`.
- El frontend actualizará los datos por polling (cada ~5 s). Más adelante se puede pasar a SSE.
- El **backend es la autoridad** de la decisión (`status`). El frontend solo usa los
  umbrales 0,60 / 0,85 para dibujar la escala de colores.

## Rutas

| Método | Ruta | Descripción | Respuesta |
|---|---|---|---|
| GET | `/hosts` | Lista de hosts | `Host[]` |
| POST | `/hosts/{id}/release` | Saca un host de cuarentena | `Host` |
| GET | `/alerts` | Alertas, más recientes primero | `Alert[]` |
| POST | `/alerts/{id}/approve` | Aprueba la contención propuesta | `Alert` |
| POST | `/alerts/{id}/reject` | Rechaza la propuesta | `Alert` |
| POST | `/alerts/{id}/keep` | Confirma una contención y cancela la reversión automática | `Alert` |
| POST | `/alerts/{id}/revert` | Revierte la contención ahora | `Alert` |
| GET | `/knowledge/documents` | Documentos que consulta el agente (solo lectura) | `KnowledgeDocument[]` |
| GET | `/audit-log` | Bitácora encadenada | `AuditLog` |

## Formas de los datos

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
  "host_id": "client-a",
  "score": 0.81,
  "status": "pending_approval",
  "detected_at": "2026-10-13T15:20:00Z",
  "features": {
    "dst_ports_distinct": 1000,
    "dst_ips_distinct": 1,
    "syn_count": 2100,
    "syn_ack_ratio": 84,
    "pkt_count": 2140,
    "mean_pkt_size": 58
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
  "containment_expires_at": null
}
```

- `status`: `"pending_approval"` | `"contained"` | `"log_only"` | `"rejected"` | `"reverted"`.
- `features`: los 6 atributos del dossier (`sensor/features.py`). La interfaz decide
  qué etiqueta mostrar para cada clave.
- `retrieved_context`: `null` si el RAG no encontró nada relevante.
- `containment_expires_at`: fecha en que la contención se revierte sola (30 min tras
  contener). `null` si no hay contención activa o ya fue confirmada con `/keep`.
  El frontend calcula la cuenta regresiva con esta fecha, no con un contador propio.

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