"""Entrega asíncrona de alertas al backend.

La captura de paquetes no puede esperar a la red, por lo que las alertas se encolan y un
hilo independiente las envía. La cola reside en memoria: las alertas pendientes se
pierden si el sensor se detiene o si se agotan los reintentos.
"""

import json
import os
import queue
import threading
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone

from features import WINDOW_SECONDS

DEFAULT_BACKEND_URL = "http://localhost:8000"
DEFAULT_SENSOR_ID = "sensor-lab"

# El backend responde una vez terminado el análisis. El margen cubre los dos intentos de
# 30 s que, por defecto, dedica a consultar al modelo.
REQUEST_TIMEOUT_S = 90
MAX_ATTEMPTS = 4
BACKOFF_BASE_S = 2
QUEUE_SIZE = 100


def _log(message):
    print(f"[envío] {message}")


class AlertClient:
    """Cola de envío con reintentos y espera exponencial."""

    def __init__(self, backend_url=None, sensor_id=None, api_key=None):
        base = backend_url or os.environ.get("BACKEND_URL") or DEFAULT_BACKEND_URL
        self._url = base.rstrip("/") + "/alerts"
        self._sensor_id = sensor_id or os.environ.get("SENSOR_ID") or DEFAULT_SENSOR_ID
        self._api_key = api_key or os.environ.get("SENSOR_API_KEY") or None
        self._queue = queue.Queue(maxsize=QUEUE_SIZE)

        if self._api_key is None:
            _log("SENSOR_API_KEY no definida: el backend con autenticación rechazará las alertas")

        threading.Thread(target=self._run, daemon=True).start()

    def send(self, src_ip, target_ip, vector, score):
        """Encola la alerta sin bloquear; con la cola llena se descarta y se notifica."""
        payload = self._build_payload(src_ip, target_ip, vector, score)
        try:
            self._queue.put_nowait(payload)
        except queue.Full:
            _log(f"cola llena, se descarta la alerta de {src_ip} -> {target_ip}")

    def _build_payload(self, src_ip, target_ip, vector, score):
        window_end = datetime.now(timezone.utc)
        window_start = window_end - timedelta(seconds=WINDOW_SECONDS)
        return {
            "alert_id": str(uuid.uuid4()),
            "sensor_id": self._sensor_id,
            "source_ip": src_ip,
            "target_ip": target_ip,
            "observed_at": window_end.isoformat(),
            "window_start": window_start.isoformat(),
            "window_end": window_end.isoformat(),
            "features": {
                "dst_ports_distinct": int(vector["dst_ports_distinct"]),
                "dst_ips_distinct": int(vector["dst_ips_distinct"]),
                "syn_count": int(vector["syn_count"]),
                "syn_ack_ratio": float(vector["syn_ack_ratio"]),
                "pkt_count": int(vector["pkt_count"]),
                "mean_pkt_size": float(vector["mean_pkt_size"]),
            },
            "anomaly_score": float(score),
        }

    def _run(self):
        while True:
            self._deliver(self._queue.get())

    def _deliver(self, payload):
        # El cuerpo se serializa una sola vez para que todos los intentos compartan
        # identificador y ventana, y el backend pueda reconocerlos como la misma alerta.
        body = json.dumps(payload).encode("utf-8")
        source_ip = payload["source_ip"]
        target_ip = payload["target_ip"]

        for attempt in range(1, MAX_ATTEMPTS + 1):
            outcome = self._post(body)
            if outcome == "ok":
                _log(f"alerta de {source_ip} -> {target_ip} entregada")
                return
            if outcome == "duplicate":
                _log(f"alerta de {source_ip} -> {target_ip} ya estaba registrada")
                return
            if outcome == "fatal":
                return
            if attempt < MAX_ATTEMPTS:
                time.sleep(BACKOFF_BASE_S**attempt)

        _log(
            f"alerta de {source_ip} -> {target_ip} "
            f"descartada tras {MAX_ATTEMPTS} intentos"
        )

    def _post(self, body):
        """Realiza un intento y clasifica el resultado.

        Solo se reintentan los errores del servidor y de conexión; un 4xx indica que la
        alerta fue rechazada y repetirla produciría la misma respuesta.
        """
        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["X-Sensor-Key"] = self._api_key
        request = urllib.request.Request(
            self._url, data=body, headers=headers, method="POST"
        )

        try:
            with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_S):
                return "ok"
        except urllib.error.HTTPError as error:
            detail = error.read(300).decode("utf-8", errors="replace")
            if error.code == 409:
                return "duplicate"
            if error.code >= 500:
                _log(f"el backend respondió {error.code}, se reintentará: {detail}")
                return "retry"
            _log(f"el backend rechazó la alerta ({error.code}): {detail}")
            return "fatal"
        except OSError as error:
            _log(f"sin conexión con el backend, se reintentará: {error}")
            return "retry"
