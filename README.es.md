# Centinela-IA

**Detecta equipos que exploran una red interna y los aísla durante un tiempo limitado. La IA aconseja;
unas reglas fijas deciden.**

[![CI](https://github.com/ChristianCesarAQ/26_Centinela/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/ChristianCesarAQ/26_Centinela/actions/workflows/ci.yml)

[English](README.md)

![Un equipo escanea la red, el sistema lo detecta, decide aislarlo, explica por qué y lo devuelve a su red](docs/img/demo.gif)

## El problema

Quien consigue entrar en un equipo suele explorar la red desde él para buscar el siguiente objetivo. El
firewall perimetral no lo ve, porque ese tráfico no sale. Alguien tiene que darse cuenta, distinguir si es un
ataque o una copia de seguridad y desconectar el equipo sin estropear nada más.

Centinela lo hace en un laboratorio de contenedores, desde el paquete hasta la cuarentena, y deja registrado
por qué tomó cada decisión.

## Qué lo hace diferente

- **La IA no puede actuar.** El modelo de lenguaje devuelve una valoración y una explicación. Decide un motor de
  políticas determinista, y el modelo no recibe herramientas ni elige el equipo afectado.
  [Por qué](docs/adr/0001-la-ia-recomienda-las-reglas-deciden.md)
- **No puede usarse contra las víctimas.** Solo se aísla al origen de la actividad. Aislar al destino permitiría
  desconectar un servidor con solo escanearlo. [Por qué](docs/adr/0003-se-aisla-al-origen.md)
- **El aislamiento es real, comprobado y temporal.** El contenedor cambia de red, se verifica el resultado y vuelve
  en 30 minutos como máximo.
- **Está medido, también lo que no funcionó.** El primer modelo era peor que una regla simple y se sustituyó, y la
  IA no mejora la decisión frente a las reglas solas. [Evaluación](docs/evaluacion.md)

## Cómo funciona

```mermaid
flowchart LR
  S[Sensor<br/>detecta lo inusual] -->|alerta| G[Agente de IA<br/>valora y explica]
  R[(Políticas e<br/>incidentes previos)] --> G
  G -->|propuesta| P{Motor de políticas<br/>decide}
  P -->|caso claro| Q[Cuarentena<br/>30 min como máximo]
  P -->|duda u origen externo| H[Administrador]
  H -->|aprueba| Q
  H -->|aprueba, si es externo| F[Bloqueo en el firewall<br/>30 min como máximo]
```

El sensor aprende solo de tráfico normal y mide puertos, equipos contactados y conexiones fallidas. Los detalles
están en [arquitectura.md](docs/arquitectura.md).

## Resultados

| Pregunta | Resultado |
|---|---|
| ¿El detector mejora a una regla simple? | Sí en barridos de red: 15 de 15 frente a 10 de 15. En escaneos de puertos empatan |
| ¿Cuánto mejoró respecto al primer modelo? | F1 de 0,42 a 0,96; falsas alarmas de 40 a 0,6 por equipo y hora |
| ¿Se aislaría a equipos legítimos? | 0 de 75 alertas legítimas; antes, 67. Los 14 escaneos rápidos se siguen aislando solos |
| ¿Mejora la IA la decisión? | **No.** Sin ella se aíslan los mismos ataques. Aporta una explicación a quien revisa |
| ¿Cuánto tarda? | Unos 5 segundos desde la observación hasta el aislamiento, casi todos de espera al modelo de lenguaje |

Medido con tráfico sintético en un laboratorio. Las cifras comparan alternativas; no predicen el comportamiento en
una red real. Método, límites y comandos para repetirlo: [evaluacion.md](docs/evaluacion.md).

## Inicio rápido

Requiere Git y Docker. En Windows, desde WSL o Git Bash.

```bash
git clone https://github.com/ChristianCesarAQ/26_Centinela.git && cd 26_Centinela
./scripts/setup.sh tu-correo@ejemplo.com
docker compose up -d --build
```

La primera construcción descarga un modelo de embeddings y tarda varios minutos. Después, entra en
http://localhost:5173 con ese correo y el valor de `BOOTSTRAP_ADMIN_PASSWORD` en `.env`.

Sin un modelo de lenguaje, cada alerta relevante espera tu aprobación. Para activarlo, define `AGENT_MODEL` y
`OPENAI_API_KEY` en `.env` y repite `docker compose up -d`; también sirve un servidor local compatible.
[Todas las opciones](docs/configuracion.md)

## Probar un ataque

1. La contención es simulada por defecto. Para mover contenedores de verdad, define `CONTAINMENT_DRY_RUN=false` en `.env` y
   ejecuta `docker compose up -d`.
2. Escanea un equipo del laboratorio desde otro:

   ```bash
   docker compose --profile attack up -d --build attacker
   docker exec -it attacker ./scan.sh client-b
   ```

3. La alerta aparece en el panel en unos segundos, con `attacker` como origen. Ábrela para ver la evidencia y la
   decisión, y apruébala si espera por ti.
4. En *Hosts*, `attacker` está en cuarentena y `client-b` sigue funcionando. Libéralo o espera a que venza el plazo.

Para probar un ataque desde fuera de la red, usa `outsider`, que solo llega a ella a través del firewall. La alerta
espera tu aprobación y, al darla, el firewall bloquea su dirección:

```bash
docker compose --profile attack up -d --build outsider
docker exec -it outsider ./scan.sh 172.30.0.14
```

Escanea solo redes en las que tengas autorización.

## Del laboratorio a una red real

La detección y la decisión no dependen de Docker. Cambian los dos extremos:

| Pieza | En el laboratorio | En una red real |
|---|---|---|
| Captura | Puente de Docker | Puerto espejo o TAP |
| Identidad del equipo | IP fija | MAC, puerto del switch o 802.1X |
| Aislamiento | Mover el contenedor de red | NAC por RADIUS, switch o EDR |
| Bloqueo de un origen externo | Contenedor con `nftables` | API del firewall perimetral |

Esta parte es diseño y no se ha probado en equipos físicos. Lo que faltaría se explica en
[redes-reales.md](docs/redes-reales.md).

## Limitaciones

- Es un laboratorio, no un producto. No sustituye a un firewall, un IDS o un EDR.
- Solo detecta la exploración de la red, no el uso de credenciales robadas ni la fuga de datos.
- Un escaneo muy lento, de menos de un puerto por segundo, puede dar una sola alerta con poca evidencia.
- Falsificar la IP de origen puede provocar el aislamiento de otro equipo; debe impedirlo la propia red.
- Quien controle el backend puede firmar órdenes y aislar equipos corrientes, aunque no los protegidos.
  [Modelo de amenazas](docs/modelo-amenazas.md)

## Documentación

[Arquitectura](docs/arquitectura.md) · [Decisiones](docs/adr/README.md) · [Evaluación](docs/evaluacion.md) ·
[Modelo de amenazas](docs/modelo-amenazas.md) · [Redes reales](docs/redes-reales.md) ·
[Configuración](docs/configuracion.md)

La versión 1.0.0 se desarrolló en equipo; ver los
[colaboradores](https://github.com/ChristianCesarAQ/26_Centinela/graphs/contributors).
