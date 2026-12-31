# Órdenes de contención

Autoriza los aislamientos y bloqueos, firma las órdenes y refleja en la base de datos lo que ocurre. No modifica
la red: eso corresponde al [servicio de contención](../../../containment/README.md), un proceso aparte.

## Recorrido de una orden

1. **Autorizar.** `contain` exige una decisión autónoma o aprobada por un administrador y comprueba que
   el equipo está registrado, no está protegido y no está ya aislado. Si es un bloqueo, comprueba que la
   dirección es externa y no está ya bloqueada.
2. **Firmar y guardar.** La orden se firma con ECDSA P-256 y se guarda con la acción, en estado
   `pending`, antes de enviarla.
3. **Enviar.** El servicio la comprueba, la ejecuta y devuelve el estado de la contención.
4. **Actualizar.** `ContainmentMonitor` consulta el servicio cada cinco segundos y refleja las
   liberaciones por vencimiento.

Los datos de la orden salen de la base de datos, nunca del modelo de lenguaje. Cada paso queda en la
auditoría.

| Acción | Alerta | Significado |
|---|---|---|
| `pending` | `approved` | Autorizada, sin confirmar |
| `executed` | `contained` | Contención comprobada |
| `failed` | `approved` | No se pudo contener; un administrador puede reintentarlo |
| `released` | `reverted` | El equipo volvió a su red o terminó el bloqueo |

## Si el servicio no responde

- **Al contener**, la acción queda `pending`. El monitor pregunta si se ejecutó y, si no llegó, repite la
  misma orden mientras siga vigente. Después de un minuto la da por fallida.
- **Al liberar**, la contención sigue activa y puede reintentarse. Vencerá igualmente a su hora.
- **Un equipo aislado reaparece en su red**, por ejemplo al recrear su contenedor. El servicio cierra la
  contención y se registra `containment_lost`. No se vuelve a aislar: si reincide, habrá otra alerta.

## Pruebas

```bash
./scripts/test-backend.sh 26_centinela-backend tests.test_containment
```

Las pruebas usan el servicio real con una red simulada, de modo que comprueban también que ambos se
entienden.
