"""Proceso principal del sensor: captura, puntuación y emisión de alertas."""

import time

from scapy.all import sniff

from alert_client import AlertClient
from config import INTERFACE
from episodes import is_new_anomaly
from features import FlowAggregator, WINDOW_SECONDS
from model import score_vector

_log_state = {}
client = AlertClient()


def on_window_update(src_ip, vector, target_vectors):
    """Puntúa la actividad de un origen y emite una alerta por cada destino afectado.

    El modelo evalúa el comportamiento conjunto del origen, por lo que todos los
    destinos de la ventana comparten el mismo score.
    """
    result = score_vector(vector)
    label = "ANOMALÍA" if result["prediction"] == -1 else "normal"
    now = time.monotonic()

    for target_ip, target_vector in target_vectors.items():
        key = (src_ip, target_ip)
        previous = _log_state.get(key)
        # Tras un periodo sin tráfico, la observación anterior ya no describe el estado
        # actual y se trata como un par nuevo.
        if previous is not None and now - previous[1] >= WINDOW_SECONDS:
            previous = None
        first_sample = previous is None
        label_changed = previous is not None and previous[0] != label

        if first_sample or label_changed:
            print(
                f"[{src_ip} -> {target_ip}] {label} "
                f"score={result['score']:.4f} {target_vector}"
            )
        if is_new_anomaly(previous, label, now, WINDOW_SECONDS):
            client.send(src_ip, target_ip, target_vector, result["score"])
        _log_state[key] = (label, now)


aggregator = FlowAggregator(on_window_update)


def handle_packet(packet):
    aggregator.handle_packet(packet)


if __name__ == "__main__":
    print(f"Sensor escuchando en {INTERFACE}")
    aggregator.start()
    sniff(iface=INTERFACE, prn=handle_packet, store=False)
