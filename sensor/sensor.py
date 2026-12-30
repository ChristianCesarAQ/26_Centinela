"""Proceso principal del sensor: captura, puntuación y emisión de alertas."""

import time

from alert_client import AlertClient
from capture import capture
from config import BACKEND_URL, CA_PATH, CAPTURE_FILTER, INTERFACE
from episodes import EpisodeTracker
from features import WINDOW_SECONDS, FlowAggregator
from model import score_vector, usual_max
from transport import tls_context

SETTLE_SECONDS = 3
REMINDER_SECONDS = 15 * 60
# Un escaneo de un puerto por segundo llena la ventana con unos diez: exigir que el alcance se
# duplicara impediría avisar de nuevo.
REACH_GROWTH = 1.5


class Detector:
    """Puntúa la actividad de cada origen y emite una alerta por episodio anómalo.

    La alerta es única por origen, y no por destino, porque el origen es lo que se puntúa y
    lo que puede aislarse. Sus métricas son las mismas que evaluó el modelo.
    """

    def __init__(self, client, score=score_vector, clock=time.monotonic, usual=usual_max):
        self._client = client
        self._score = score
        self._clock = clock
        self._usual = usual
        self._episodes = EpisodeTracker(
            WINDOW_SECONDS, SETTLE_SECONDS, REMINDER_SECONDS, REACH_GROWTH
        )

    def on_window_update(self, src_ip, vector, main_target):
        result = self._score(vector)
        if result["prediction"] != -1:
            return
        reach = vector["dst_ports_distinct"] + vector["dst_ips_distinct"]
        if not self._episodes.should_alert(src_ip, reach, self._clock()):
            return
        print(f"[{src_ip} -> {main_target}] ANOMALÍA score={result['score']:.4f} {vector}")
        self._client.send(src_ip, main_target, vector, result["score"], self._usual(vector))


def main():
    try:
        client = AlertClient(tls_context(BACKEND_URL, CA_PATH))
    except (ValueError, OSError) as error:
        raise SystemExit(f"No se puede conectar con el backend de forma segura: {error}") from error
    aggregator = FlowAggregator(Detector(client).on_window_update)
    print(f"Sensor escuchando en {INTERFACE} (filtro: {CAPTURE_FILTER})")
    client.start()
    aggregator.start()
    capture(aggregator.handle_packet)


if __name__ == "__main__":
    main()
