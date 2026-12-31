# Arquitectura

Centinela vigila una red, detecta equipos que se comportan de forma anómala y, si la evidencia
es suficiente, los aísla o los bloquea durante un tiempo limitado. Este documento explica qué hace cada pieza,
cómo viaja una alerta y dónde están los límites de confianza.

## Vista general

```mermaid
flowchart TB
  T[Tráfico de red] --> S[Sensor<br/>mezcla gaussiana]
  S -->|alerta autenticada<br/>TLS 1.3| A[API]
  A --> C[(Cola<br/>PostgreSQL)]
  C --> G[Agente<br/>LangGraph]
  R[(RAG<br/>políticas e incidentes)] --> G
  L[Modelo de lenguaje] <--> G
  G -->|propuesta| P{Motor de<br/>políticas}
  P -->|autónoma| E[Orden firmada<br/>ECDSA]
  P -->|requiere aprobación| H[Administrador]
  P -->|escalada| H
  H -->|aprueba| E
  E --> K[Servicio de<br/>contención]
  K -->|aísla un equipo interno| Q[Red de cuarentena]
  K -->|bloquea una IP externa| F[Firewall]
```

| Pieza | Responsabilidad | Lo que no puede hacer |
|---|---|---|
| [Sensor](../sensor/README.md) | Mide la actividad de cada equipo y alerta si se aleja de lo normal | Decidir qué se hace con la alerta |
| API | Valida y guarda las alertas; sirve al panel | Analizar durante la petición: solo encola |
| [Agente](../backend/app/agent/README.md) | Reúne contexto, consulta al modelo de lenguaje y formula una propuesta | Ejecutar acciones o elegir a quién se aísla |
| [RAG](../backend/app/rag/README.md) | Aporta incidentes y políticas internas parecidos al caso | Actuar como control de seguridad |
| [Motor de políticas](../backend/app/policy/README.md) | Decide con reglas fijas | Acceder a la red, a la base de datos o a Docker |
| [Órdenes](../backend/app/containment/README.md) | Comprueba la autorización, firma la orden y refleja su resultado | Modificar la red |
| [Servicio de contención](../containment/README.md) | Verifica la orden, aísla el equipo o bloquea la IP externa, y lo revierte al vencer | Emitir órdenes, aislar equipos protegidos o bloquear direcciones propias |
| Firewall | Une la red externa con la corporativa y descarta el tráfico de las IP bloqueadas | Decidir a quién bloquea |
| Panel | Muestra la alerta, los motivos y la decisión; permite aprobar, mantener o liberar | Saltarse los permisos de la API |

## Recorrido de una alerta

Un equipo de la red lanza un escaneo de mil puertos:

1. **Medir.** El sensor agrupa el tráfico de cada equipo en ventanas de 10 segundos y calcula
   puertos distintos, equipos contactados y conexiones fallidas.
2. **Detectar.** Un modelo entrenado solo con tráfico normal puntúa la ventana. Al superar 0,40
   empieza un episodio; el sensor espera tres segundos para reunir evidencia y envía una sola
   alerta. No la repite salvo que el alcance crezca un 50 % o pasen 15 minutos.
3. **Recibir.** La API comprueba la credencial del sensor y el formato, guarda la alerta con su
   trabajo de análisis en una misma transacción y responde `202`.
4. **Analizar.** El agente identifica el origen en el inventario, busca precedentes y pide al
   modelo una valoración con formato fijo: confianza, duración, justificación y documentos citados.
5. **Decidir.** El motor de políticas combina score, confianza, número de puertos, tipo de equipo
   y límite horario. El resultado es una de las decisiones de la tabla siguiente.
6. **Contener.** Si procede, el backend registra y firma una orden para ese equipo. El servicio de
   contención la verifica, la ejecuta y comprueba en Docker que el equipo está solo en la red de
   cuarentena.
7. **Liberar.** Al vencer el plazo, 30 minutos como máximo, el equipo vuelve a su red con la misma
   dirección. Un administrador puede liberarlo antes o mantenerlo aislado.

Si el escaneo viene de fuera, cambian dos pasos: la decisión siempre espera a un administrador y, en lugar
de aislar un equipo, el firewall bloquea la dirección de origen
([ADR 9](adr/0009-bloqueo-en-el-firewall.md)).

Todo lo anterior queda en la auditoría. Cada registro incluye una huella que depende del anterior, y el
servicio de contención conserva copia de las huellas. Para comprobar que nadie la ha alterado:

```bash
docker compose exec backend python -m app.audit
```

## Decisiones posibles

| Decisión | Cuándo | Consecuencia |
|---|---|---|
| `autonomous` | Score ≥ 0,70, confianza ≥ 0,85 y al menos 15 puertos distintos | Se aísla el origen sin esperar |
| `approval_required` | Score ≥ 0,40 y confianza ≥ 0,60, o no hay modelo de lenguaje. Siempre, si el origen es externo | Espera a un administrador |
| `log_only` | Evidencia insuficiente | Se registra |
| `escalated` | El origen está protegido o no figura en el inventario | Se avisa a una persona; no se aísla |
| `rejected` | La propuesta incumple una regla | No se ejecuta nada |

Hay dos frenos adicionales: a partir de tres aislamientos autónomos en una hora, o si la evidencia
tiene más de 15 minutos, la decisión pasa a requerir aprobación. Los umbrales se justifican en la
[evaluación](evaluacion.md).

## Estados

```mermaid
stateDiagram-v2
  [*] --> received
  received --> approved: decisión autónoma
  received --> pending_approval
  received --> logged
  received --> escalated
  received --> analysis_failed
  analysis_failed --> received: reintento
  pending_approval --> approved: un administrador aprueba
  pending_approval --> rejected: un administrador rechaza
  approved --> contained: contención comprobada
  approved --> rejected: un administrador lo descarta
  contained --> reverted: fin del plazo o liberación
  escalated --> resolved
```

`approved` significa autorizada; `contained`, ejecutada y comprobada. Si la ejecución falla, la
alerta sigue en `approved` y la acción queda en `failed`: el panel nunca muestra como aislado un
equipo que no lo está.

## Límites de confianza

- **Lo que observa el sensor es hostil.** Lo produce, en parte, el atacante. Al análisis llegan
  números y direcciones, no el contenido de los paquetes.
- **El sensor y el panel entran por puertas distintas.** El puerto de los sensores solo admite TLS 1.3 y
  solo recibe alertas ([ADR 7](adr/0007-entrada-cifrada-para-los-sensores.md)).
- **El modelo de lenguaje no es de confianza.** Devuelve datos que se validan campo a campo. No
  recibe herramientas ni elige el equipo afectado: lo fija la alerta y lo clasifica el inventario.
- **La decisión es determinista.** Con los mismos datos se obtiene el mismo resultado, y puede
  probarse sin red ni modelo ([ADR 1](adr/0001-la-ia-recomienda-las-reglas-deciden.md)).
- **La ejecución desconfía de la decisión.** La realiza otro proceso, con su propio inventario y su
  propio registro. Comprueba la firma, la vigencia y el equipo, y no ejecuta dos veces una orden
  ([ADR 6](adr/0006-servicio-de-contencion-separado.md)).
- **El backend no controla Docker.** Tiene la clave que firma las órdenes, pero no acceso al motor. El
  servicio de contención sí lo tiene, a través de un filtro que solo permite listar contenedores y
  moverlos entre dos redes.

El análisis de ataques y riesgos residuales está en el [modelo de amenazas](modelo-amenazas.md).

## Comportamiento ante fallos

| Falla | Qué ocurre |
|---|---|
| La API no responde | El sensor guarda hasta 1000 alertas en disco y las reenvía |
| El modelo de lenguaje no responde | La alerta sigue en cola: cinco intentos y, después, revisión manual |
| No hay modelo configurado | Las reglas deciden y siempre exigen aprobación |
| El RAG no está disponible | Se analiza sin contexto, con la confianza limitada para impedir una acción autónoma |
| El backend se reinicia durante un análisis | Otro intento retoma la alerta al vencer su plazo |
| El servicio de contención no responde | La orden se repite durante un minuto, sin ejecutarse dos veces; después, un administrador puede reintentarla |
| El backend o la base de datos se detienen con un equipo aislado | El servicio de contención lo libera a su hora |
| Docker falla al aislar | Se restaura la red original y se registra el error |
| El firewall no responde al bloquear | Se registra el error; un administrador puede reintentarlo |
| El firewall se reinicia | Pierde los bloqueos: se detecta en unos segundos, se cierran las contenciones y se audita |
| Un equipo aislado reaparece en su red | Se detecta en unos segundos, se cierra la contención y se audita |

## Despliegue de laboratorio

Docker Compose crea estas redes:

| Red | Contenido |
|---|---|
| `vlan-corp` | Equipos vigilados, con dirección fija registrada en `backend/inventory.json` |
| `vlan-quarantine` | Equipos aislados: sin salida y sin comunicación entre ellos ([ADR 2](adr/0002-cuarentena-con-macvlan.md)) |
| `internet` | Red externa simulada, con un rango reservado para documentación. Solo se une a `vlan-corp` a través del firewall |
| `vlan-mgmt` | Base de datos, API y panel |
| `vlan-control` | API y servicio de contención |
| `docker-api` | Servicio de contención y filtro del socket de Docker |

Las direcciones son fijas porque el inventario identifica a cada equipo por su IP; cambiar una
exige actualizar ambos archivos. El sensor usa la red del anfitrión para observar la interfaz de
`vlan-corp`. La configuración y los privilegios de cada servicio se describen en
[configuracion.md](configuracion.md).

## Pruebas

| Parte | Comando |
|---|---|
| Backend | `./scripts/test-backend.sh` |
| Servicio de contención | `./scripts/test-containment.sh` |
| Sensor | `./scripts/test-sensor.sh` |
| Calidad del detector | `./scripts/evaluate-detector.sh --check` |
| Decisiones de la política | `./scripts/evaluate-decisions.sh --check` |
| Panel, desde `frontend/` | `npm run lint`, `npm test` y `npm run build` |
| Recorrido completo con aislamiento y bloqueo reales | `./scripts/test-e2e.sh`, que crea y elimina su propio entorno |

La CI ejecuta todas menos la última. Para editar el panel con recarga automática:

```bash
docker compose -f docker-compose.yml -f compose.dev.yml up -d --build frontend
```

Para trasladar el sistema fuera de Docker, véase [redes-reales.md](redes-reales.md).
