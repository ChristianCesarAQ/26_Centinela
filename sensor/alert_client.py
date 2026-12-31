"""Entrega asíncrona de alertas al backend.

La captura de paquetes no puede esperar a la red, por lo que cada alerta se guarda en
disco y un hilo independiente la envía. Mientras el backend no responda, las alertas se
conservan y se reintentan en orden.
"""

import json
import threading
import time
import urllib.error
import urllib.request
import uuid
from datetime import UTC, datetime, timedelta

from config import API_KEY, BACKEND_URL, SENSOR_ID, SPOOL_DIR
from features import WINDOW_SECONDS
from spool import Spool, SpoolFull

REQUEST_TIMEOUT_S = 10
BACKOFF_BASE_S = 2
MAX_BACKOFF_S = 60
MAX_PENDING = 1000

# El contenido de la alerta no es admisible: repetir el envío daría el mismo resultado. Los
# demás errores, incluida una credencial incorrecta, pueden corregirse sin perder alertas.
REJECTED_STATUS = (400, 413, 422)


def _log(message):
    print(f"[envío] {message}")


class AlertClient:
    """Envía las alertas pendientes con reintentos y espera exponencial."""

    def __init__(
        self,
        tls,
        backend_url=BACKEND_URL,
        sensor_id=SENSOR_ID,
        api_key=API_KEY,
        spool_dir=SPOOL_DIR,
    ):
        self._tls = tls
        self._url = backend_url.rstrip("/") + "/alerts"
        self._sensor_id = sensor_id
        self._api_key = api_key
        self._spool = Spool(spool_dir, MAX_PENDING)
        self._new_alert = threading.Event()

        if self._api_key is None:
            _log("SENSOR_API_KEY no definida: el backend rechazará las alertas")

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def send(self, src_ip, target_ip, vector, score, usual=None):
        """Guarda la alerta para su envío, sin interrumpir la captura si no es posible."""
        payload = self._build_payload(src_ip, target_ip, vector, score, usual)
        try:
            self._spool.add(payload["alert_id"], json.dumps(payload).encode("utf-8"))
        except SpoolFull:
            _log(f"{MAX_PENDING} alertas pendientes: se descarta la de {src_ip} -> {target_ip}")
        except OSError as error:
            _log(f"no se pudo guardar la alerta de {src_ip} -> {target_ip}: {error}")
        self._new_alert.set()

    def deliver_pending(self):
        """Envía las alertas en orden; devuelve False si el backend no las admite ahora."""
        for path in self._spool.pending():
            outcome = self._post(path.read_bytes())
            if outcome == "retry":
                return False
            _log(f"alerta {path.stem.split('-', 1)[1]}: {outcome}")
            self._spool.remove(path)
        return True

    def _build_payload(self, src_ip, target_ip, vector, score, usual):
        window_end = datetime.now(UTC)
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
                "failed_connections": int(vector["failed_connections"]),
                "syn_count": int(vector["syn_count"]),
                "syn_ack_ratio": float(vector["syn_ack_ratio"]),
                "pkt_count": int(vector["pkt_count"]),
                "mean_pkt_size": float(vector["mean_pkt_size"]),
            },
            "anomaly_score": float(score),
            "usual_max": usual,
        }

    def _run(self):
        failures = 0
        while True:
            # Se desactiva antes de leer el almacén para no pasar por alto una alerta
            # guardada durante la entrega.
            self._new_alert.clear()
            try:
                delivered = self.deliver_pending()
            except OSError as error:
                _log(f"no se pudo leer una alerta pendiente: {error}")
                delivered = False
            if delivered:
                failures = 0
                self._new_alert.wait()
            else:
                failures += 1
                time.sleep(min(BACKOFF_BASE_S**failures, MAX_BACKOFF_S))

    def _post(self, body):
        """Realiza un intento y devuelve su resultado, o ``retry`` si debe repetirse."""
        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["X-Sensor-Key"] = self._api_key
        request = urllib.request.Request(self._url, data=body, headers=headers, method="POST")

        try:
            with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_S, context=self._tls):
                return "entregada"
        except urllib.error.HTTPError as error:
            detail = error.read(300).decode("utf-8", errors="replace")
            if error.code == 409:
                return "ya estaba registrada"
            if error.code in REJECTED_STATUS:
                return f"rechazada por el backend ({error.code}): {detail}"
            _log(f"el backend respondió {error.code}, se reintentará: {detail}")
            return "retry"
        except OSError as error:
            _log(f"sin conexión con el backend, se reintentará: {error}")
            return "retry"
