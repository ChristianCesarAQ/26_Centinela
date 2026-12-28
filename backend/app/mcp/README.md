# Contención

Ejecuta y revierte los aislamientos ya autorizados. No interpreta alertas ni decide.

> El nombre del paquete procede del diseño: un servicio MCP separado. Hoy las órdenes se ejecutan
> dentro del backend. `server.py` está escrito para la versión 1 de la biblioteca `mcp`, **no arranca
> con la instalada** y ningún componente lo usa. El cambio está propuesto en el
> [ADR 6](../../../docs/adr/0006-servicio-de-contencion-separado.md).

## Recorrido de una orden

1. **Crear.** `create_signed_action` exige una decisión autónoma o aprobada por un administrador y
   comprueba que el equipo está registrado, no está protegido y no está ya aislado.
2. **Firmar.** La orden incluye decisión, alerta, equipo, duración, caducidad y un identificador de un
   solo uso. Se firma con ECDSA P-256 y se guarda como `pending`.
3. **Verificar.** `SignedCommandExecutor` comprueba la firma, la vigencia y el tipo de acción.
4. **Ejecutar.** El contenedor pasa de `vlan-corp` a `vlan-quarantine`. Después se vuelve a leer: debe
   estar solo en esa red. Si algo falla, se restaura la anterior.
5. **Liberar.** `worker.py` lo devuelve a su red, con la misma IP, al vencer el plazo.

Los datos de la orden salen de la base de datos, nunca del modelo de lenguaje. Cada paso queda en la
auditoría.

| Acción | Alerta | Significado |
|---|---|---|
| `pending` | `approved` | Autorizada, sin ejecutar |
| `executed` | `contained` | Aislamiento comprobado |
| `failed` | `approved` | No se pudo aislar; un administrador puede reintentarlo |
| `released` | `reverted` | El equipo volvió a su red |

## Simulada o real

`MCP_DRY_RUN` elige el mecanismo. Con `true`, el valor por defecto, se registra lo que se habría hecho
sin tocar la red. Con `false` se mueven contenedores. Cualquier otro valor detiene el arranque. El
panel indica siempre cuál está activo.

Un mecanismo nuevo, como un switch, implementa las tres operaciones de `QuarantineExecutor`
([`execution.py`](execution.py)).

## Casos especiales

- **Un equipo aislado reaparece en su red**, por ejemplo al recrear el contenedor. El proceso lo
  detecta en su siguiente revisión, cierra la contención y registra `containment_lost`. No lo vuelve a
  aislar: si reincide, habrá otra alerta.
- **Un contenedor conectado a varias redes** se rechaza sin modificarlo, porque seguiría comunicado.
- **Mantener o liberar a mano.** Un administrador puede anular el vencimiento o adelantar la
  liberación desde el panel.
- **Docker no responde al liberar.** La contención sigue abierta y se reintenta en cada revisión.

## Claves

`./scripts/setup.sh` genera el par en `secrets/`, que Git ignora. Para sustituirlo, véase
[configuracion.md](../../../docs/configuracion.md#claves-de-firma). Los riesgos de dar acceso al socket
de Docker se explican en el [modelo de amenazas](../../../docs/modelo-amenazas.md#riesgos-abiertos).

## Pruebas

```bash
./scripts/test-backend.sh 26_centinela-backend tests.test_mcp_contracts tests.test_mcp_execution
./scripts/test-e2e.sh   # aislamiento y liberación reales, en un entorno propio
```
