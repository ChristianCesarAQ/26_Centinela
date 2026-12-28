# Centinela-IA

Sistema de detección de anomalías de red y contención automatizada asistida por IA. Captura tráfico en tiempo real, puntúa comportamiento anómalo con un modelo entrenado solo con tráfico normal y, en su diseño completo, recupera contexto organizacional vía RAG, razona con un agente orquestado en LangGraph y ejecuta contención mediante un servidor MCP con comandos autenticados (ECDSA) sobre una VLAN de cuarentena.

## Esquema de seguridad (diseño)

El diseño criptográfico usa el patrón híbrido estándar: **ECC (ECDSA, curva
P-256)** para firmar y autenticar cada comando de contención antes de su
ejecución (con protección anti-repetición vía timestamp + nonce), y **AES-256-GCM**
para cifrar en reposo la bitácora de incidentes. La firma y los contratos MCP
están implementados; la integración final de ejecución y reversión TTL continúa
en desarrollo.

## Integrantes

| Apellidos y nombres            |
| ------------------------------ |
| Aguirre Quispe Rosa María      |
| Aguirre Quispe Christian Cesar |
| Alviz Mamani Antonela Melani   |
| Paredes Olanda Emerson Juan    |

## Tecnologías utilizadas

| Componente                             | Tecnología                      | Versión                                          |
| -------------------------------------- | ------------------------------- | ------------------------------------------------ |
| Orquestación                           | Docker Compose                  | —                                                |
| Sensor de tráfico                      | Python                          | 3.14-slim                                        |
| Captura de paquetes                    | Scapy                           | 2.8.0                                            |
| Backend / API                          | Python + FastAPI + Uvicorn      | Python 3.11-slim, FastAPI 0.141.1, Uvicorn 0.54.0 |
| Detección de anomalías (en desarrollo) | scikit-learn (mezcla gaussiana) | 1.10.0                                           |
| Frontend                               | React + Vite + Tailwind CSS     | React 19.2.8, Vite 8.3.0, Tailwind 4.3.3         |
| Runtime frontend                       | Node.js                         | 22-slim                                          |
| Generador de ataque                    | nmap sobre kali-rolling         | Nmap 7.99                                       |
| Razonamiento (en desarrollo)           | LangGraph + RAG (Chroma)        | LangGraph 1.2.12, ChromaDB 1.5.9, Sentence Transformers 6.1.0, PyTorch 2.14.1+cpu, OpenAI 3.24.0 |
| Actuación (en desarrollo)              | Servidor MCP + Docker SDK       | MCP 2.3.0, Docker SDK 7.2.0                      |
| Seguridad (parcialmente implementada)  | ECC (ECDSA P-256) + AES-256-GCM | —                                                |

## Estructura del proyecto

```
Centinela/
├── backend/ # FastAPI + MCP server + agente LangGraph + RAG (Chroma)
├── sensor/ # Captura de tráfico (Scapy), detector y su evaluación
├── attacker/ # Contenedor con nmap para pruebas de ataque
├── frontend/ # React + Vite + Tailwind (panel de alertas)
├── docs/ # Documentacion técnica
├── scripts/ # Instalación y pruebas
└── docker-compose.yml
```

## Requisitos previos

- Docker Desktop (o Docker Engine) instalado
- Git

## Instalación

```bash
git clone https://github.com/ChristianCesarAQ/26_Centinela.git && cd 26_Centinela
./scripts/setup.sh tu-correo@ejemplo.com
docker compose up -d --build
```

`setup.sh` crea `.env` con claves aleatorias y genera las claves que firman las órdenes de
contención, sin modificar lo que ya exista. En Windows debe ejecutarse desde WSL o Git Bash.
La primera construcción descarga el modelo de embeddings y tarda varios minutos.

El panel queda disponible en http://localhost:5173. La contraseña inicial es el valor de
`BOOTSTRAP_ADMIN_PASSWORD` en `.env`.

Para que el agente analice las alertas hay que definir en `.env` `AGENT_MODEL` y
`OPENAI_API_KEY`, y repetir `docker compose up -d`. Sin un modelo, las alertas se registran
igualmente y esperan la revisión de un administrador. La contención se simula mientras
`MCP_DRY_RUN` sea `true`. El resto de opciones se describe en
[docs/configuracion.md](docs/configuracion.md).

Al arrancar, el backend valida la configuración y aplica las migraciones pendientes. La
imagen del sensor entrena el modelo a partir de `sensor/data/baseline.jsonl`.

### Desarrollo del panel

```bash
docker compose -f docker-compose.yml -f compose.dev.yml up -d --build frontend
```

Sustituye el panel compilado por el servidor de desarrollo de Vite, que recarga la página al
editar `frontend/src`.

Las IPs de `vlan-corp` son fijas y deben coincidir con `backend/inventory.json`.
Por eso `docker compose run backend ...` falla con *Address already in use* si
el servicio `backend` está levantado: detenlo antes o usa `docker compose exec`.

Esto levanta:

- `backend` en http://localhost:8000 (API)
- `frontend` en http://localhost:5173 (panel React)
- `sensor` capturando trafico en la red `vlan-corp`
- `client-a` y `client-b`, hosts de prueba

Verifica que todo esté arriba con:

```bash
docker compose ps
curl http://localhost:8000/health
curl http://localhost:8000/health/ready
```

## Probar un ataque simulado

```bash
docker compose --profile attack up -d --build attacker
docker exec -it attacker ./scan.sh client-b
```

El sensor lo detecta y la alerta aparece en el panel con `attacker` como origen. Con
`MCP_DRY_RUN=false`, el equipo aislado es el atacante, no `client-b`. Para seguir la detección:

```bash
docker compose logs -f sensor
```

## Evaluación

```bash
./scripts/evaluate-detector.sh    # ¿distingue los ataques del uso legítimo?
./scripts/evaluate-decisions.sh   # ¿aísla a quien debe?
```

El primero compara el modelo con una regla simple sobre tráfico grabado y etiquetado. Con `--experiments`
repite las pruebas con las que se eligió. El segundo mide la decisión final sobre alertas
etiquetadas, con respuestas guardadas de un modelo de lenguaje real. El método, los resultados y sus límites están en [docs/evaluacion.md](docs/evaluacion.md).

## Prueba de punta a punta

```bash
./scripts/test-e2e.sh
```

Levanta un entorno propio, independiente del laboratorio, y comprueba el recorrido completo con
aislamiento real: detección, análisis, cuarentena del atacante y liberación automática. También
verifica que un equipo protegido o externo se escala sin aislarlo y que ninguna alerta se pierde si el modelo de
lenguaje deja de responder. El modelo es simulado, por lo que no evalúa la calidad del análisis.
