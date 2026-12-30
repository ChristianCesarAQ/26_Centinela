# Decisiones de arquitectura

Cada archivo explica una decisión: qué problema había, qué se eligió, qué se descartó y qué cuesta.

| N.º | Decisión | Estado |
|---|---|---|
| [1](0001-la-ia-recomienda-las-reglas-deciden.md) | La IA recomienda y un motor de reglas decide | Aceptada |
| [2](0002-cuarentena-con-macvlan.md) | Cuarentena con una red `macvlan` privada | Aceptada |
| [3](0003-se-aisla-al-origen.md) | Se aísla al origen de la actividad, nunca al destino | Aceptada |
| [4](0004-cola-en-postgresql.md) | La cola de análisis vive en PostgreSQL | Aceptada |
| [5](0005-busqueda-hibrida.md) | Búsqueda híbrida en la base de conocimiento | Aceptada |
| [6](0006-servicio-de-contencion-separado.md) | Servicio de contención separado | Aceptada |
| [7](0007-entrada-cifrada-para-los-sensores.md) | Entrada cifrada y separada para los sensores | Aceptada |
| [8](0008-auditoria-encadenada-con-testigo.md) | Auditoría encadenada, con un testigo externo | Aceptada |
| [9](0009-bloqueo-en-el-firewall.md) | Los orígenes externos se bloquean en un firewall, con aprobación | Aceptada |
