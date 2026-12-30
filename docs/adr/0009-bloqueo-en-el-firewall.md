# 9. Los orígenes externos se bloquean en un firewall, con aprobación

**Estado:** aceptada. Completa la [decisión 3](0003-se-aisla-al-origen.md), que solo escalaba estos casos.

## Contexto

Un atacante situado fuera de la red no puede trasladarse a la cuarentena. Hasta ahora la alerta se
escalaba y una persona debía bloquearlo por su cuenta, sin plazo ni registro de cuándo retirarlo.

## Decisión

- **Un firewall une la red externa con la corporativa** y descarta con `nftables` el tráfico de las
  direcciones bloqueadas, en ambos sentidos y también en las conexiones ya abiertas.
- **Lo ordena el servicio de contención**, con las mismas garantías que un aislamiento: orden firmada,
  comprobación del resultado, 30 minutos como máximo y registro en la auditoría.
- **Siempre lo aprueba una persona.** La dirección de origen de un paquete externo puede estar
  falsificada: un bloqueo automático permitiría a un atacante cortar la comunicación con un tercero.
- **Nunca se bloquea una dirección propia.** El servicio rechaza las registradas y las de
  `INTERNAL_NETWORKS`, aunque la orden esté bien firmada.
- **El firewall se controla por un socket local** que solo comparte con el servicio de contención. No
  escucha en ninguna red.

## Alternativas

- **Bloqueo autónomo con un umbral más alto.** Un score alto demuestra que hubo un escaneo, no quién lo
  envió.
- **Reglas en el anfitrión.** Exige modificar el firewall del equipo que ejecuta Docker y depende del
  motor.
- **Vencimiento en `nftables`.** Lo admite, pero habría dos relojes. El plazo lo lleva el servicio, igual
  que en los aislamientos.

## Consecuencias

- Quien controle el backend puede bloquear direcciones externas legítimas durante 30 minutos, o
  mantenerlas bloqueadas.
- Si el firewall se reinicia pierde los bloqueos. El servicio lo detecta en unos segundos, cierra la
  contención y queda en la auditoría.
- Un atacante que cambia de dirección evita el bloqueo.
- El laboratorio no traduce direcciones. Detrás de un NAT, el sensor debe ver la dirección original.
