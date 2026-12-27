"""Configuración del sensor, leída del entorno."""

import os
from pathlib import Path

# Los valores por defecto corresponden al laboratorio de docker-compose.yml.
INTERFACE = os.environ.get("SENSOR_INTERFACE") or "br-vlancorp"
BACKEND_URL = os.environ.get("BACKEND_URL") or "http://localhost:8000"
SENSOR_ID = os.environ.get("SENSOR_ID") or "sensor-lab"
API_KEY = os.environ.get("SENSOR_API_KEY") or None

# En Docker es un volumen, para que las alertas pendientes sobrevivan al contenedor.
SPOOL_DIR = Path(os.environ.get("SENSOR_SPOOL_DIR") or Path(__file__).parent / "spool")
