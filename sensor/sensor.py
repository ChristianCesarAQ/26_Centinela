import time

from scapy.all import sniff

from alert_client import AlertClient
from features import FlowAggregator
from model import score_vector

ANOMALY_LOG_INTERVAL = 30
_log_state = {}
client = AlertClient()


def on_window_update(src_ip, vector):
    result = score_vector(vector)
    label = "ANOMALÍA" if result["prediction"] == -1 else "normal"
    now = time.monotonic()

    previous = _log_state.get(src_ip)
    first_sample = previous is None
    label_changed = previous is not None and previous[0] != label
    anomaly_reminder = (
        label == "ANOMALÍA"
        and previous is not None
        and now - previous[1] >= ANOMALY_LOG_INTERVAL
    )

    if first_sample or label_changed or anomaly_reminder:
        print(f"[{src_ip}] {label} score={result['score']:.4f} {vector}")
        _log_state[src_ip] = (label, now)
        # Se aprovecha el mismo filtro del log: solo las anomalías nuevas o
        # recordadas cada 30 s llegan al backend, no un POST por segundo.
        if label == "ANOMALÍA":
            client.send(src_ip, vector, result["score"])


aggregator = FlowAggregator(on_window_update)


def handle_packet(packet):
    aggregator.handle_packet(packet)


if __name__ == "__main__":
    print("Sensor escuchando...")
    aggregator.start()
    sniff(iface="br-vlancorp", prn=handle_packet, store=False)
