# Centinela-IA

Sistema de detección de anomalías de red y contención automatizada asistida por IA. Captura tráfico en tiempo real, puntúa comportamiento anómalo con Isolation Forest y, en su diseño completo, recupera contexto organizacional vía RAG, razona con un agente orquestado en LangGraph y ejecuta contención mediante un servidor MCP con comandos autenticados (ECDSA) sobre una VLAN de cuarentena.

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
| Sensor de tráfico                      | Python                          | 3.11-slim                                        |
| Captura de paquetes                    | Scapy                           | 2.8.0                                            |
| Backend / API                          | Python + FastAPI + Uvicorn      | Python 3.11-slim, FastAPI 0.141.1, Uvicorn 0.54.0 |
| Detección de anomalías (en desarrollo) | scikit-learn (Isolation Forest) | 1.9.1                                            |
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
├── sensor/ # Captura de trafico (scapy) + Isolation Forest
├── attacker/ # Contenedor con nmap para pruebas de ataque
├── frontend/ # React + Vite + Tailwind (panel de alertas)
├── docs/ # Documentacion técnica
└── docker-compose.yml
```

## Requisitos previos

- Docker Desktop (o Docker Engine) instalado
- Git

## Setup rapido (primera vez)

1. Clona el repositorio y crea tu `.env` a partir de la plantilla:

   ```bash
   git clone https://github.com/ChristianCesarAQ/Centinela.git
   cd Centinela
   cp .env.example .env
   ```

   En PowerShell usa `Copy-Item .env.example .env` en lugar de `cp`. El archivo
   `.env` es local y no debe subirse al repositorio.

2. Completa `.env` siguiendo sus comentarios. Como mínimo define
   `POSTGRES_PASSWORD`, `SENSOR_API_KEY` y el administrador inicial
   (`BOOTSTRAP_ADMIN_EMAIL` y `BOOTSTRAP_ADMIN_PASSWORD`). Define también
   `AGENT_MODEL` y `OPENAI_API_KEY` para que `POST /alerts` pueda analizar
   alertas; sin ellas responde 503.

3. Genera las claves de firma MCP (solo la primera vez):

   ```bash
   docker compose run --rm mcp-keygen
   ```

   Crea `secrets/mcp-private-key.pem` y `secrets/mcp-public-key.pem`, que Git
   ignora; si ya existen, no las reemplaza. La primera ejecución construye la
   imagen del backend y tarda varios minutos. Sin estas claves `POST /alerts`
   responde 503 (*Contención MCP no disponible*).

4. Construye y levanta el entorno:

   ```bash
   docker compose up -d --build
   ```

   El backend ejecuta las migraciones de Alembic antes de iniciar la API. La
   imagen del sensor entrena el modelo Isolation Forest durante el build a
   partir de `sensor/data/baseline.jsonl`; el modelo entrenado no se versiona.

La API operativa expone consultas paginadas para hosts, alertas, acciones y
auditoría. También permite aprobar o rechazar alertas pendientes; las
aprobaciones reutilizan la autorización, firma y ejecución MCP existentes. La
identidad administrativa es provisional hasta integrar autenticación.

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

Con esto corriendo, revisa los logs del sensor para confirmar la captura:

```bash
docker compose logs -f sensor
```
