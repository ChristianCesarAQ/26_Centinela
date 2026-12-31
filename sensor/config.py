"""Configuración del sensor, leída del entorno."""

import os
from pathlib import Path

# Los valores por defecto corresponden al laboratorio de docker-compose.yml.
INTERFACE = os.environ.get("SENSOR_INTERFACE") or "br-vlancorp"
# Expresión BPF. Excluye las peticiones que el sensor y el panel hacen a la API desde el
# propio equipo anfitrión; el resto del tráfico hacia el backend sí se vigila.
CAPTURE_FILTER = (
    os.environ.get("SENSOR_CAPTURE_FILTER")
    or "ip and not (host 172.30.0.1 and host 172.30.0.2 and tcp port (8000 or 8443))"
)
BACKEND_URL = os.environ.get("BACKEND_URL") or "https://localhost:8443"
# Certificado de la autoridad que identifica al backend.
CA_PATH = os.environ.get("SENSOR_CA_PATH") or "/run/secrets/ca-certificate.pem"
SENSOR_ID = os.environ.get("SENSOR_ID") or "sensor-lab"
API_KEY = os.environ.get("SENSOR_API_KEY") or None

# En Docker es un volumen, para que las alertas pendientes sobrevivan al contenedor.
SPOOL_DIR = Path(os.environ.get("SENSOR_SPOOL_DIR") or Path(__file__).parent / "spool")
