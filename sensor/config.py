"""Configuración compartida por la captura en vivo y la recogida de la línea base."""

import os

INTERFACE = os.environ.get("SENSOR_INTERFACE", "br-vlancorp")
