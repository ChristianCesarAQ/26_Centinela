# 3. Se aísla al origen de la actividad, nunca al destino

**Estado:** aceptada (diciembre de 2026). Sustituye el comportamiento anterior, que aislaba al
destino.

## Contexto

Una alerta tiene un origen, que inicia la actividad, y un destino, que la recibe. La versión 1.0.0
aislaba al destino, pensando en un atacante externo al que no se puede desconectar.

Eso convierte la defensa en un arma: para dejar un servidor sin conexión bastaría con escanearlo.

## Decisión

| Origen | Acción |
|---|---|
| Interno, registrado y no protegido | Puede aislarse, de forma autónoma o con aprobación |
| Protegido | Se escala con prioridad crítica: puede estar comprometido |
| Interno sin registrar | Se escala con prioridad alta: hay que identificarlo |
| Externo | Se propone bloquearlo en el firewall ([decisión 9](0009-bloqueo-en-el-firewall.md)); hasta la versión 1.1.0 se escalaba |

El destino no se aísla. Si acaba comprometido y empieza a explorar la red, será el origen de otra
alerta.

## Alternativas

- **Aislar a ambos.** Mantiene el problema: el atacante elige a quién se desconecta.
- **Aislar al destino si es externo el origen.** Un escaneo no demuestra que el destino esté
  comprometido.

## Consecuencias

- Atacar un equipo no provoca su aislamiento.
- El inventario pasa a ser una pieza de seguridad: un equipo esencial debe figurar como protegido.
- Falsificar la dirección de origen sigue siendo posible
  ([modelo de amenazas](../modelo-amenazas.md#ataques-contra-el-propio-sistema)).
- Frenar un origen externo exige un mecanismo distinto del aislamiento.
