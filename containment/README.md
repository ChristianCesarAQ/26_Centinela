# Servicio de contención

Aísla y libera equipos. Es el único componente que modifica la red: recibe órdenes firmadas, comprueba
que puede ejecutarlas y verifica el resultado. No interpreta alertas ni decide.

## API

Solo es accesible desde el backend, por una red propia.

| Petición | Función |
|---|---|
| `POST /orders` | Ejecuta una orden firmada: `isolate`, `keep` (anula el vencimiento) o `release` |
| `GET /containments/{id}` | Estado de una contención |
| `GET /status` | Indica si la contención es simulada |
| `POST /audit/anchors`, `GET /audit/anchors` | Añade o consulta huellas de la auditoría del backend. No pueden modificarse |

La orden es un JWT firmado con ES256 y válido durante un minuto. Contiene la operación, el
identificador de la contención y, al aislar, la dirección y el plazo.

| Respuesta | Motivo |
|---|---|
| `403` | Firma, vigencia o contenido no válidos |
| `404` | La contención no existe |
| `409` | Equipo protegido, sin registrar o ya aislado |
| `503` | No se pudo devolver el equipo a su red; puede repetirse |

## Garantías

- **Comprueba lo que hace.** Un equipo solo consta como aislado si Docker lo sitúa únicamente en la red
  de cuarentena. Si algo falla, recupera su red y su dirección.
- **Libera al vencer el plazo**, aunque se reinicie o el emisor no esté disponible. Revisa cada cinco
  segundos y reintenta los fallos.
- **No ejecuta dos veces una orden.** Repetirla devuelve el estado de su contención. Liberar una
  contención antigua no afecta a otra posterior del mismo equipo.
- **Resuelve las interrupciones.** Registra el equipo antes de moverlo; si se detiene a mitad, comprueba
  la red al volver.
- **Rechaza lo que quedaría a medias.** Un contenedor conectado a otras redes seguiría comunicado, así
  que no se modifica.

## Estructura

| Archivo | Contenido |
|---|---|
| `api.py` | Rutas, arranque y revisión periódica |
| `orders.py` | Verificación de las órdenes |
| `service.py` | Límites y ciclo de vida |
| `registry.py` | Registro en SQLite |
| `mechanism.py` | Cambios en la red |
| `inventory.py` | Equipos que pueden aislarse |
| `witness.py` | Huellas de la auditoría ([ADR 8](../docs/adr/0008-auditoria-encadenada-con-testigo.md)) |

Otro mecanismo, como un switch, implementa las cuatro operaciones de `Mechanism`
([`mechanism.py`](mechanism.py)).

## Pruebas

```bash
./scripts/test-containment.sh   # sin red ni Docker
./scripts/test-e2e.sh           # aislamiento y liberación reales, en un entorno propio
```

El motivo de separar este servicio está en el
[ADR 6](../docs/adr/0006-servicio-de-contencion-separado.md); su configuración, en
[configuracion.md](../docs/configuracion.md#contención).
